"""Package the installer from the official embedded CPython x64 distribution."""

import argparse, hashlib, io, zipfile
from pathlib import Path
from urllib.request import urlopen

URL = "https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip"
SHA = "76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0"
HERE = Path(__file__).resolve().parent


def upgrade(output):
    import sys

    if str(HERE.parent) not in sys.path:
        sys.path.insert(0, str(HERE.parent))
    import releases

    releases.published()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for path in [
            HERE / name
            for name in (
                "Upgrade.cmd",
                "upgrade.py",
                "installer.py",
                "runner.py",
                "supervisor.py",
                "service.py",
            )
        ] + [
            HERE.parent / name
            for name in (*releases.FILES, "releases.py", "release.json")
        ]:
            z.writestr(
                "Maestro-Upgrade/" + path.name,
                path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"),
            )
    print(output, hashlib.sha256(output.read_bytes()).hexdigest())


def build(runtime, output):
    if hashlib.sha256(runtime).hexdigest() != SHA:
        raise ValueError("Embedded runtime checksum mismatch")
    folder = "Maestro-Runtime-Windows/"
    with (
        zipfile.ZipFile(io.BytesIO(runtime)) as python,
        zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z,
    ):
        for name in python.namelist():
            z.writestr(folder + name, python.read(name))
        for p in [
            HERE / name
            for name in (
                "installer.py",
                "runner.py",
                "supervisor.py",
                "Upgrade.cmd",
                "upgrade.py",
                "service.py",
                "Setup.cmd",
                "Remove.cmd",
                "README.md",
            )
        ] + [
            HERE.parent / name
            for name in (
                "worker.py",
                "relay.py",
                "engines.py",
                "releases.py",
                "release.json",
            )
        ]:
            z.writestr(
                folder + p.name,
                p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"),
            )
    print(output, hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", type=Path)
    ap.add_argument("--upgrade", action="store_true")
    ap.add_argument("--output", type=Path, default=Path("Maestro-Runtime-x64.zip"))
    args = ap.parse_args()
    if args.upgrade:
        upgrade(args.output)
        raise SystemExit(0)
    build(
        args.runtime.read_bytes() if args.runtime else urlopen(URL, timeout=120).read(),
        args.output,
    )
