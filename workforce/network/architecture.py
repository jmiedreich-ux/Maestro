"""Project-scoped evidence. Scanning reads pinned blobs, never a checkout or executable."""
import ast
import base64
from collections import Counter, defaultdict
import hashlib
import json
import posixpath as posix
import re
import subprocess
import time
from urllib.parse import quote

from model import check
from relay import source_path
from . import github_link as gh, sprints

POLICY = "source-2"
PARSER = "imports-1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS scans(project TEXT,repo TEXT,branch TEXT,state TEXT,at REAL,
 PRIMARY KEY(project,repo));
CREATE TABLE IF NOT EXISTS snapshots(project TEXT,repo TEXT,origin TEXT,revision TEXT,at REAL,data TEXT,
 PRIMARY KEY(project,repo,origin,revision,at));
CREATE TABLE IF NOT EXISTS imports(project TEXT,repo TEXT,resolver TEXT,blob TEXT,refs TEXT,
 PRIMARY KEY(project,repo,resolver,blob));
"""


def compare(before, after):
    result = {k: [] for k in ("added", "changed", "removed", "unknown", "renamed")}
    if not before or not after or before["repo"] != after["repo"]:
        return dict(result, available=False)
    a, b = before["files"], after["files"]
    trusted = (before.get("policy") == after.get("policy") == POLICY and
               before.get("branch") == after.get("branch") and
               all(x.get("commit") for x in (before, after)))
    complete = trusted and all(x.get("inventory") for x in (before, after))
    for name in sorted(a.keys() | b.keys()):
        if a.get(name) == b.get(name):
            continue
        if name in a and name in b:
            key = "changed" if trusted else "unknown"
        elif complete:
            key = "added" if name in b else "removed"
        else:
            key = "unknown"
        result[key].append(name)
    left, right = Counter(a.values()), Counter(b.values())
    moved = {b[k]: k for k in result["added"] if left[b[k]] == right[b[k]] == 1}
    result["renamed"] = [[k, moved[a[k]]] for k in result["removed"] if a[k] in moved]
    result["removed"] = [k for k in result["removed"] if a[k] not in moved]
    result["added"] = [k for k in result["added"] if b[k] not in moved]
    return dict(result, available=True, complete=bool(complete))


def refs(name, text):
    """Extract only dependency names and locations. Never retain source text."""
    suffix = posix.splitext(name)[1]
    out = []
    if suffix == ".py":
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                out.extend(("python", x.name, node.lineno) for x in node.names)
            if isinstance(node, ast.ImportFrom):
                prefix = "." * node.level + (node.module or "")
                if node.module:
                    out.append(("python", prefix, node.lineno))
                out.extend(("python", prefix + ("." if node.module else "") + x.name,
                            node.lineno) for x in node.names if x.name != "*")
    else:
        patterns = {
            "script": r"""(?:\bfrom\s*|\b(?:import|require)\s*\(?\s*|<script[^>]*src=)['"]([.\/\w-]+)['"]""",
            "project": r"""<ProjectReference\s+Include=['"]([. \w/\\-]+)['"]""",
            "namespace": r'\bnamespace\s+([\w.]+)',
            "using": r'(?:\busing\s+|clr-namespace:)([\w.]+)',
            "markup": r"""Source=['"]([\w./\\-]+\.xaml)['"]""",
        }
        for kind, pattern in patterns.items():
            for match in re.finditer(pattern, text):
                out.append((kind, match[1], text.count("\n", 0, match.start()) + 1))
                if len(out) >= 600:
                    raise ValueError("Reference budget")
    return out[:600]


def resolve(files, parsed):
    spaces, edges, lines = defaultdict(list), [], {}
    for path, names in parsed.items():
        for k, ref, _ in names:
            if k == "namespace":
                spaces[ref].append(path)
    for path, names in sorted(parsed.items()):
        directory = posix.dirname(path)
        for kind, name, line in names:
            if kind == "namespace":
                continue
            if kind == "using":
                targets = spaces[name] if len(spaces[name]) == 1 else []
            else:
                roots = [directory]
                if kind == "python":
                    level = len(name) - len(name.lstrip("."))
                    if level:
                        roots = [posix.join(directory, *[".."] * (level - 1))]
                    else:
                        roots = list(dict.fromkeys(["", directory, posix.dirname(directory),
                                                    path.split("/")[0], "src"]))
                    name = name.lstrip(".").replace(".", "/")
                    ext = [".py", "/__init__.py"]
                else:
                    name = name.replace("\\", "/")
                    if kind == "script" and not name.startswith((".", "/")):
                        continue
                    ext = ["", ".js", ".ts", ".tsx", ".jsx", "/index.js", "/index.ts"]
                targets = {posix.normpath(posix.join(r, name,)) + e for r in roots for e in ext}
                targets = [x for x in targets if x in files]
            if len(targets) == 1 and targets[0] != path:
                target = targets[0]
                key = path + "\n" + target
                if key not in lines:
                    edges.append([path, target])
                    lines[key] = [kind, line]
                    if len(edges) >= 12000:
                        return edges, lines
    return edges, lines


def analyze(lib, p, repo, files, sizes):
    cache, parsed, skipped, updates = {}, {}, Counter(), {}
    key = (p["id"], p["repo"], PARSER)
    with lib.tx() as db:
        for blob, data in db.execute("SELECT blob,refs FROM imports WHERE project=? AND repo=? AND resolver=?", key):
            cache[blob] = json.loads(data)
    budget, remote = 32 * 1024**2, 24
    for path, blob in sorted(files.items()):
        size = sizes.get(path)
        if size is None or size > min(500000, budget):
            skipped["Content size limit"] += 1
            continue
        if blob in cache:
            parsed[path] = cache[blob]
            continue
        try:
            data = None
            if repo == sprints.REPO and sprints.CACHE.is_dir():
                r = subprocess.run(["git", "--git-dir="+str(sprints.CACHE), "cat-file", "blob", blob],
                                   capture_output=True, timeout=3)
                if not r.returncode:
                    data = r.stdout
            if data is None:
                if not remote:
                    skipped["Remote read limit"] += 1
                    continue
                remote -= 1
                doc = gh.api("repos/"+repo+"/git/blobs/"+blob)
                data = base64.b64decode(doc["content"])
            check(len(data) == size and hashlib.sha1(b"blob %d\0" % size+data).hexdigest() == blob,
                  "Blob changed")
            budget -= size
            parsed[path] = updates[blob] = refs(path, data.decode("utf-8-sig"))
        except (OSError, KeyError, ValueError, SyntaxError, RecursionError, subprocess.TimeoutExpired):
            skipped["Unreadable or unsupported content"] += 1
    with lib.tx(True) as db:
        db.executemany("INSERT OR REPLACE INTO imports VALUES(?,?,?,?,?)",
                       [(*key, b, json.dumps(v)) for b, v in updates.items()])
    edges, lines = resolve(files, parsed)
    if len(edges) >= 12000:
        skipped["Dependency limit"] += 1
    return dict(edges=edges, lines=lines, parsed=len(parsed), skipped=dict(skipped))


def request(lib, p, branch="", state="Queued"):
    check(p.get("repo") and p["status"] == "active", "Choose an active linked project.")
    if branch:
        check(re.fullmatch(r"[A-Za-z0-9_.\-/]{1,150}", branch) and ".." not in branch,
              "Choose a valid branch.")
    with lib.tx(True) as db:
        db.execute("INSERT OR REPLACE INTO scans VALUES(?,?,?,?,?)",
                   (p["id"], p["repo"], branch, state, time.time()))


def status(db, p):
    row = db.execute("SELECT branch,state,at FROM scans WHERE project=? AND repo=?",
                     (p["id"], p.get("repo",""))).fetchone()
    return dict(row) if row else {}


def refresh(lib, p, branch="", guard=None):
    from .enrichment import current_map, record
    repo = gh.repository(p["repo"])
    base = "repos/" + repo
    branch = branch or gh.api(base)["default_branch"]
    head = gh.api(base + "/commits/" + quote(branch, safe=""))["sha"]
    with lib.tx() as db:
        old = current_map(db, p, "github")
    same = (old.get("commit")==head and old.get("branch")==branch and old.get("policy")==POLICY
            and old.get("parser")==PARSER and not old.get("partial"))
    if not same:
        tree = gh.api(base + "/git/trees/" + head + "?recursive=1")
        entries = [x for x in tree["tree"] if x["type"]=="blob" and x["mode"] in ("100644","100755")
                   and source_path(x["path"])]
        counts = Counter(x["path"].casefold() for x in entries)
        files = {x["path"]: x["sha"] for x in entries[:12000] if counts[x["path"].casefold()]==1}
        inventory = not tree.get("truncated") and len(files)==len(entries)
        facts = analyze(lib, p, repo, files, {x["path"]: x.get("size") for x in entries})
        if not inventory:
            facts["skipped"]["Truncated inventory or ambiguous paths"] = len(entries)-len(files) or None
        old = dict(files=files, commit=head, branch=branch, inventory=inventory, policy=POLICY,
                   parser=PARSER, partial=bool(facts["skipped"]), **facts)
    if guard and not guard():
        return False
    with lib.tx(True) as db:
        if status(db, p).get("state") == "Queued":
            return False
        if not same:
            record(db, p, "github", old)
        db.execute("INSERT OR REPLACE INTO scans VALUES(?,?,?,?,?)",
                   (p["id"], p["repo"], branch, "Partial" if old["partial"] else "Ready", time.time()))
    return True

def maintain(hub, stop, projects):
    from .enrichment import current_map
    lib = hub.library
    for p in projects.values():
        if stop.is_set() or not gh.enabled:
            break
        if p["status"] != "active" or not p.get("repo"):
            continue
        with lib.tx() as db:
            last = status(db, p)
            previous = current_map(db, p, "github")
        if last.get("state") not in (None, "Queued", "Scanning") and time.time()-last["at"] < 300:
            continue
        branch = last.get("branch", previous.get("branch",""))
        try:
            request(lib, p, branch, "Scanning")
            hub.changed()
            def valid():
                if stop.is_set() or not gh.enabled:
                    return False
                now = hub.store.run("state", {})["projects"].get(p["id"], {})
                return now.get("repo")==p["repo"] and now.get("status")=="active"
            if valid():
                refresh(lib, p, branch, valid)
        except Exception:
            with lib.tx(True) as db:
                db.execute("UPDATE scans SET state='Failed',at=? WHERE project=? AND repo=? AND state='Scanning'",
                           (time.time(), p["id"], p["repo"]))
        hub.changed()


def boundaries(files):
    roots = {posix.dirname(f) for f in files if f.endswith(("proj", "/__init__.py", "/__main__.py"))}
    def part(path):
        folder = posix.dirname(path)
        here = folder
        while here:
            if here in roots:
                return here
            here = posix.dirname(here)
        return "/".join(folder.split("/")[:3]) or "Root"
    return part


def evidence(scan, component):
    proofs = {}
    for src, dst in scan.get("edges", []):
        a, b = component(src), component(dst)
        if a == b:
            continue
        kind, line = scan.get("lines", {}).get(src+"\n"+dst, ("reference", None))
        proofs.setdefault((a,b), dict(source=a, target=b, path=src, file=dst, kind=kind, line=line))
    return list(proofs.values())
