"""Worker dashboard updates and the separately packaged Windows session host."""

import hashlib, json, re
from pathlib import Path

FILES = ("worker.py", "engines.py", "relay.py")
VERSION = "0.7.0"
ROOT = Path(__file__).resolve().parent
HOST_MODULES = ("__init__", "base", "manager", "host", "team_tools", "link", "desktop",
                "codex", "claude", "decisions", "host_files", "worktrees", "versions")


def host_sources(root=ROOT):
    """Only explicitly named program files can enter an installer or upgrade."""
    windows = root / "windows" if (root / "windows" / "build.py").is_file() else root
    modules = HOST_MODULES + (("qwen",) if (root / "v2/qwen.py").is_file() else ())
    paths = {f"v2/{m}.py": root / "v2" / (m + ".py") for m in modules}
    paths.update({name: windows / name for name in ("companion.py", "requirements.txt")})
    return paths


def host_record(root=ROOT):
    files = {}
    for name, path in host_sources(root).items():
        source = path.read_text(encoding="utf8")
        if name.endswith(".py"):
            compile(source, name, "exec")
        files[name] = hashlib.sha256(source.encode("utf8")).hexdigest()
    return {"version": VERSION, "sha256": files}


def verify_host(root=ROOT):
    files = host_sources(root)
    manifest = files["companion.py"].with_name("host-release.json")
    if json.loads(manifest.read_text(encoding="utf8")) != host_record(root):
        raise ValueError("Windows session host integrity check failed")
    return dict(files, **{"host-release.json": manifest})


def fingerprint(files):
    h = hashlib.sha256()
    for name in FILES:
        data = files[name].encode("utf-8")
        h.update(name.encode() + b"\0" + len(data).to_bytes(8, "big") + data)
    return h.hexdigest()


def bundle(path=ROOT):
    files = {name: (path / name).read_text(encoding="utf-8") for name in FILES}
    return dict(version=VERSION, digest=fingerprint(files), files=files)


def valid(meta):
    return (
        isinstance(meta, dict)
        and set(meta) == {"version", "digest"}
        and isinstance(meta["version"], str)
        and bool(re.fullmatch(r"\d{1,6}\.\d{1,6}\.\d{1,6}", meta["version"]))
        and isinstance(meta["digest"], str)
        and bool(re.fullmatch("[0-9a-f]{64}", meta["digest"]))
    )


def verify(package, expected):
    if not valid(expected) or any(package.get(k) != v for k, v in expected.items()):
        raise ValueError("Unexpected release")
    files = package["files"]
    if set(files) != set(FILES) or fingerprint(files) != expected["digest"]:
        raise ValueError("Release integrity check failed")
    for name, src in files.items():
        compile(src, name, "exec")
    return files


def published():
    package = bundle()
    meta = json.loads((ROOT / "release.json").read_text(encoding="utf-8"))
    verify(package, meta)
    return meta


if __name__ == "__main__":
    host = host_record()
    package = bundle()
    package.pop("files")
    (ROOT / "release.json").write_text(
        json.dumps(package, indent=2) + "\n", encoding="utf-8"
    )
    (ROOT / "windows/host-release.json").write_text(
        json.dumps(host, indent=2) + "\n", encoding="utf-8"
    )
