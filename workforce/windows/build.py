"""Package the installer from the official embedded CPython x64 distribution."""

import argparse, hashlib, io, zipfile
from pathlib import Path
from urllib.request import urlopen

URL = "https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip"
SHA = "76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0"
HERE = Path(__file__).resolve().parent


def payload():
    import sys

    if str(HERE.parent) not in sys.path:
        sys.path.insert(0, str(HERE.parent))
    import releases

    releases.published()
    sources = releases.verify_host()
    for name in (*releases.FILES, "releases.py", "release.json"):
        sources[name] = HERE.parent / name
    return sources


def write_programs(z, folder, sources, extra=()):
    for name, path in {**sources, **{k: HERE / k for k in extra}}.items():
        raw = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        z.writestr(folder + "/" + name, raw)


SERVICE = ("Upgrade.cmd", "upgrade.py", "installer.py", "runner.py", "supervisor.py", "service.py")


def upgrade(output):
    sources = payload()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        write_programs(z, "Maestro-Upgrade", sources, SERVICE)
    print(output, hashlib.sha256(output.read_bytes()).hexdigest())


def companion(output):
    """User-session package. Its virtual environment stays outside Program Files."""
    sources = payload()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        write_programs(z, "Maestro-Companion", sources, ("README.md",))
    print(output, hashlib.sha256(output.read_bytes()).hexdigest())


def build(runtime, output):
    if hashlib.sha256(runtime).hexdigest() != SHA:
        raise ValueError("Embedded runtime checksum mismatch")
    sources = payload()
    folder = "Maestro-Runtime-Windows"
    with (
        zipfile.ZipFile(io.BytesIO(runtime)) as python,
        zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z,
    ):
        for name in python.namelist():
            z.writestr(folder + "/" + name, python.read(name))
        write_programs(z, folder, sources, (*SERVICE, "Setup.cmd", "Remove.cmd", "README.md"))
    print(output, hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", type=Path)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--upgrade", action="store_true")
    mode.add_argument("--companion", action="store_true")
    ap.add_argument("--output", type=Path, default=Path("Maestro-Runtime-x64.zip"))
    args = ap.parse_args()
    if args.companion:
        companion(args.output)
        raise SystemExit(0)
    if args.upgrade:
        upgrade(args.output)
        raise SystemExit(0)
    build(
        args.runtime.read_bytes() if args.runtime else urlopen(URL, timeout=120).read(),
        args.output,
    )
