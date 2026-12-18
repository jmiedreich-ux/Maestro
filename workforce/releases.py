"""Runtime releases are built from three fixed modules on the paired server."""

import hashlib, json, re
from pathlib import Path

FILES = ("worker.py", "engines.py", "relay.py")
VERSION = "0.5.0"
ROOT = Path(__file__).resolve().parent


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
    package = bundle()
    package.pop("files")
    (ROOT / "release.json").write_text(
        json.dumps(package, indent=2) + "\n", encoding="utf-8"
    )
