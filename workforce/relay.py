"""Project-scoped local mailbox bridge. Network packets never select commands."""

import base64, hashlib, json, os, platform, re, socket, tempfile, uuid
from pathlib import Path


def valid_id(v):
    return isinstance(v, str) and re.fullmatch("[a-f0-9]{12}", v)


def decode(code):
    if not code.startswith("MR1."):
        raise ValueError("Paste the Windows pairing code from Connect worker")
    data = json.loads(base64.urlsafe_b64decode(code[4:]))
    if not data["server"].startswith("https://"):
        raise ValueError("Pairing requires HTTPS")
    return data


def pair(code, client_type):
    data = decode(code)
    c = client_type(data["server"], data["ticket"], data["certificate"])
    result = c.call("pair", machine=socket.gethostname(), os=platform.system())
    if not valid_id(result["agent"]):
        raise ValueError("Invalid identity")
    return {**result, "server": data["server"], "certificate": data["certificate"]}


def put(path, data):
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    os.replace(tmp, path)


def exchange(client, cfg, ready):
    if not cfg.get("relay_root"):
        return
    root = Path(cfg["relay_root"])
    ids = [pid for pid in sorted(ready) if valid_id(pid)]
    for pid in ids:
        box = root / pid
        for name in ["outbox", "inbox", "sent", "rejected"]:
            (box / name).mkdir(exist_ok=True, parents=True)
        for f in list((box / "outbox").glob("*.json"))[:12]:
            try:
                if f.is_symlink() or f.stat().st_size > 64000:
                    raise ValueError("Invalid message")
                doc = json.loads(f.read_text(encoding="utf-8-sig"))
                if not isinstance(doc, dict):
                    raise ValueError("Invalid message")
                client.call(
                    "send",
                    project=pid,
                    to=doc.get("to"),
                    text=doc.get("text"),
                    key=f.name,
                )
            except ValueError as e:
                if str(e).startswith(("HTTP 5", "HTTP 401")):
                    raise
                f.replace(box / "rejected" / f.name)
            else:
                f.replace(box / "sent" / f.name)
    for m in client.call("receive", projects=ids)["messages"]:
        if m["project"] not in ids or not re.fullmatch("[a-f0-9]{64}", m["id"]):
            raise ValueError("Invalid delivery")
        path = root / m["project"] / "inbox" / (m["id"] + ".json")
        if not path.exists():
            put(path, m)
        client.call("ack", id=m["id"])


# The fixed three-module Runtime Client bundle also runs without the hub package.
def check(condition, message):
    if not condition:
        raise ValueError(message)


CHUNK = 96 * 1024
LIMIT = 64 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def clean_name(x):
    check(
        isinstance(x, str)
        and 0 < len(x) <= 140
        and x.strip(". ") == x
        and not re.search(r'[<>:"/\\|?*\x00-\x1f]', x),
        "Choose a plain file name.",
    )
    check(
        x.split(".")[0].upper()
        not in {
            "CON",
            "NUL",
            "AUX",
            "PRN",
            *[f"{p}{i}" for p in ("COM", "LPT") for i in range(10)],
        },
        "Reserved file name.",
    )
    return x


def send(call, path, scope, kind="File", source=""):
    path = Path(path)
    check(
        not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= LIMIT,
        "Choose a regular file within the transfer limit.",
    )
    with path.open("rb") as f:
        h = hashlib.sha256()
        parts = []
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
            parts.append(digest(block))
        offer = call(
            "offer",
            dict(
                name=clean_name(path.name),
                scope=scope,
                kind=kind,
                source=source,
                bytes=f.tell(),
                sha=h.hexdigest(),
                parts=parts,
            ),
        )
        if offer["status"] != "Uploading":
            return offer
        for i in offer["missing"]:
            f.seek(i * CHUNK)
            block = f.read(CHUNK)
            check(digest(block) == parts[i], "The source changed.")
            call(
                "put",
                dict(id=offer["id"], index=i, body=base64.b64encode(block).decode()),
            )
        return call("finish", dict(id=offer["id"]))


def receive(call, item, root):
    meta = call("manifest", dict(id=item))
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(not root.is_symlink(), "Choose a private cache.")
    folder = root / meta["sha"]
    check(
        len(meta["sha"]) == 64 and all(x in "0123456789abcdef" for x in meta["sha"]),
        "Invalid digest.",
    )
    folder.mkdir(mode=0o700, exist_ok=True)
    check(
        not folder.is_symlink() and folder.resolve().parent == root.resolve(),
        "Unsafe destination.",
    )
    target = folder / clean_name(meta["name"])
    check(not target.is_symlink(), "Unsafe destination.")
    if target.is_file() and digest(target.read_bytes()) == meta["sha"]:
        return target
    temp = folder / ".partial"
    check(not temp.is_symlink(), "Unsafe staging file.")
    with temp.open("r+b" if temp.exists() else "x+b") as f:
        h = hashlib.sha256()
        for i, sha in enumerate(meta["parts"]):
            f.seek(i * CHUNK)
            block = f.read(CHUNK)
            if digest(block) != sha:
                block = base64.b64decode(
                    call("get", dict(id=item, index=i))["body"], validate=True
                )
                check(digest(block) == sha, "Damaged chunk.")
                f.seek(i * CHUNK)
                f.write(block)
            h.update(block)
        check(
            h.hexdigest() == meta["sha"] and f.tell() == meta["bytes"],
            "Incomplete download.",
        )
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    temp.replace(target)
    return target


def sync(client, root):
    """Refresh approved files only. Explicit drop folders are the sole upload source."""
    import json

    def call(action, payload):
        return client.call("fabric", action=action, payload=payload)

    identity = client.call("identity")
    actor = identity["identity"]["id"]
    root = Path(root)
    root.mkdir(mode=0o700, exist_ok=True, parents=True)
    check(
        not root.is_symlink() and root.resolve().parent == root.parent.resolve(),
        "Choose a private agent folder.",
    )
    scopes = ["personal/" + actor] + [
        "project/" + p["id"] for p in identity["projects"]
    ]
    catalog = call("catalog", {})["items"]
    if getattr(client, "fabric_guide", False):
        guide = receive(call, "fabric-guide", root / "guide")
        client.guide_sha = digest(guide.read_bytes())
    allowed = set(scopes + ["workspace"])
    current = []
    for row in catalog:
        if row["status"] != "Published" or row["scope"] not in allowed:
            continue
        base = root / "received" / row["scope"]
        check(base.resolve().is_relative_to(root.resolve()), "Invalid scope path.")
        dest = base / row["sha"] / clean_name(row["name"])
        if (
            not dest.is_file()
            or dest.is_symlink()
            or digest(dest.read_bytes()) != row["sha"]
        ):
            dest = receive(call, row["id"], base)
        current.append(
            dict(
                id=row["id"],
                scope=row["scope"],
                sha=row["sha"],
                version=row["version"],
                path=str(dest.relative_to(root)),
            )
        )
    with tempfile.NamedTemporaryFile(
        mode="w", dir=root, delete=False, encoding="utf-8"
    ) as f:
        json.dump(current, f)
    Path(f.name).replace(root / "index.json")
    if getattr(client, "fabric_guide", False):
        call("receipt", dict(sha=client.guide_sha, files=len(current)))
    for scope in scopes:
        drop = root / "outbox" / scope
        check(drop.resolve().is_relative_to(root.resolve()), "Invalid outbox.")
        drop.mkdir(mode=0o700, exist_ok=True, parents=True)
        for path in drop.iterdir():
            if (
                path.name.startswith(".")
                or path.is_symlink()
                or not path.is_file()
                or path.stat().st_nlink != 1
            ):
                continue
            if not 0 < path.stat().st_size <= LIMIT:
                continue
            try:
                clean_name(path.name)
            except ValueError:
                continue
            sha = digest(path.read_bytes())
            if any(
                x["name"] == path.name
                and x["sha"] == sha
                and x["scope"] == scope
                and x["status"] in ("Published", "Pending")
                for x in catalog
            ):
                continue
            receipt = root / (
                "submitted-" + digest((scope + "/" + path.name + sha).encode())
            )
            if receipt.exists():
                continue
            sent = send(call, path, scope, "File", "Runtime Client outbox")
            if sent["status"] in ("Pending", "Published"):
                receipt.touch(mode=0o600, exist_ok=True)


def watch(client, root, stop, projects=None):
    import logging

    while not stop.is_set():
        try:
            sync(client, root)
        except (OSError, ValueError, RuntimeError, KeyError, TimeoutError):
            logging.warning("Library synchronization paused. Will retry on next cycle.")
        if projects:
            try:
                survey(client, projects())
            except (ValueError, RuntimeError, OSError, KeyError, PermissionError):
                logging.warning("Architecture sync deferred.")
        stop.wait(60)


# Architecture observations contain paths, import edges and Git blob identities,
# never the body of a source file. Do not execute builds or repository scripts.
SOURCE_TYPES = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".cs",
    ".xaml",
    ".csproj",
    ".vbproj",
    ".fsproj",
    ".go",
    ".rs",
    ".java",
    ".cpp",
    ".h",
    ".hpp",
    ".c",
    ".css",
    ".html",
    ".swift",
    ".kt",
    ".vue",
    ".rb",
    ".php",
}
SKIP_DIRS = {
    "obj",
    "bin",
    "node_modules",
    "target",
    "dist",
    "build",
    "vendor",
    "__pycache__",
    "venv",
    "packages",
    "coverage",
    "mailbox",
    "outbox",
}


def source_path(name):
    p = Path(name)
    return (
        isinstance(name, str)
        and len(name) <= 240
        and not p.is_absolute()
        and not any(c in name for c in "\\:\0\n\r")
        and p.suffix.lower() in SOURCE_TYPES
        and all(
            x and not x.startswith(".") and x.lower() not in SKIP_DIRS
            for x in name.split("/")
        )
        and not re.search(
            r"(?i)(secrets?|credentials?|signing[._-]?key|passwords?|tokens?)[.-]", name
        )
    )


def inspect_tree(root):
    import ast, posixpath, stat

    root = Path(root)
    files = {}
    references = {}
    partial = False

    def linked(p):
        st = p.lstat()
        return stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 1024

    def incomplete(err):
        nonlocal partial
        partial = True

    if linked(root) or not root.is_dir():
        return None
    remaining = 32 * 1024 * 1024
    for folder, dirs, names in os.walk(root, onerror=incomplete):
        base = Path(folder)
        dirs[:] = sorted(
            x
            for x in dirs
            if not x.startswith(".")
            and x.lower() not in SKIP_DIRS
            and not linked(base / x)
        )
        for name in sorted(names):
            path = base / name
            rel = path.relative_to(root).as_posix()
            if not source_path(rel) or linked(path) or not path.is_file():
                continue
            if len(files) >= 850 or remaining <= 0:
                partial = True
                dirs.clear()
                break
            try:
                with path.open("rb") as f:
                    raw = f.read(1048577)
                if len(raw) > 1048576:
                    partial = True
                    continue
                remaining -= len(raw)
                files[rel] = hashlib.sha1(
                    b"blob " + str(len(raw)).encode() + b"\0" + raw
                ).hexdigest()
                src = raw.decode("utf-8-sig")
                parent = posixpath.dirname(rel)
                refs = set()
                if rel.endswith(".py"):
                    for node in ast.walk(ast.parse(src)):
                        if isinstance(node, ast.Import):
                            refs.update(n.name.replace(".", "/") for n in node.names)
                        if isinstance(node, ast.ImportFrom):
                            prefix = (
                                posixpath.join(parent, "../" * (node.level - 1))
                                if node.level
                                else ""
                            )
                            prefix = posixpath.join(
                                prefix, (node.module or "").replace(".", "/")
                            )
                            if node.module:
                                refs.add(prefix)
                            refs.update(
                                posixpath.join(prefix, n.name.replace(".", "/"))
                                for n in node.names
                            )
                else:
                    for value in re.findall(
                        r"""(?:\bfrom\s*|\bimport\s*|\brequire\s*\(\s*|#include\s*|ProjectReference\s+Include\s*=\s*|\bSource\s*=\s*)["']([^"'\n]+)["']""",
                        src,
                    ):
                        refs.add(posixpath.join(parent, value.replace("\\", "/")))
                references[rel] = sorted(posixpath.normpath(x) for x in refs)[:120]
            except (OSError, SyntaxError, UnicodeError, ValueError, RecursionError):
                partial = True
    edges = []
    for rel, refs in references.items():
        for ref in refs:
            dest = next(
                (
                    ref + ext
                    for ext in (
                        "",
                        ".py",
                        "/__init__.py",
                        ".js",
                        ".ts",
                        ".tsx",
                        "/index.js",
                        "/index.ts",
                    )
                    if ref + ext in files
                ),
                None,
            )
            if dest and dest != rel:
                edges.append([rel, dest])
    result = dict(files=files, edges=edges, partial=partial)
    while len(json.dumps(result)) > 115000 and edges:
        del edges[len(edges) // 2 :]
        result["partial"] = True
    while len(json.dumps(result)) > 115000:
        files.popitem()
        result["partial"] = True
    return result


def survey(client, projects):
    import time

    snapshots = getattr(client, "architecture", {})
    mapped = {p["id"] for p in client.call("identity")["projects"] if p.get("mapped")}
    for pid, item in projects.items():
        if pid not in mapped:
            continue
        if not valid_id(pid):
            continue
        try:
            scan = inspect_tree(item["workspace"])
            if scan is None:
                continue
            key = digest(json.dumps(scan, sort_keys=True).encode())
            prior = snapshots.get(pid)
            if prior and prior[0] == key and time.monotonic() - prior[1] < 900:
                continue
            client.call(
                "fabric", action="architecture", payload=dict(project=pid, **scan)
            )
            snapshots[pid] = (key, time.monotonic())
        except (ValueError, RuntimeError, KeyError, OSError, RecursionError):
            continue
    client.architecture = snapshots
