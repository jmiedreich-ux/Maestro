"""Verify an integrated Git tree before delivery."""

import json, subprocess, time, tempfile
from . import delivery as d
from model import check


def isolated(tree, argv, beat):
    from .settings_files import source_options
    seconds=source_options()["verification_seconds"]
    # No host home, credentials, service sockets, Git metadata or network.
    cmd = [
        "/usr/bin/bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--size",
        "536870912",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        str(tree),
        "/src",
        "--ro-bind",
        "/dev/null",
        "/src/.git",
        "--chdir",
        "/src",
        "--",
        "/usr/bin/prlimit",
        "--cpu=100",
        "--nofile=512",
        "--fsize=4194304",
        "--as=4294967296",
        "--",
        *argv,
    ]
    with tempfile.TemporaryFile() as log:
        start = time.monotonic()
        with subprocess.Popen(
            cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        ) as proc:
            try:
                while proc.poll() is None:
                    try:
                        proc.wait(6)
                    except subprocess.TimeoutExpired:
                        beat()
                        check(
                            time.monotonic() - start < seconds,
                            "Verification took too long.",
                        )
            finally:
                if proc.poll() is None:
                    proc.kill()
        if proc.returncode:
            log.seek(max(0, log.tell() - 700))
            from .evidence import safe

            raise ValueError(
                "Verification failed: " + safe(log.read().decode(errors="replace"))
            )


def verify(tree, files, beat):
    from .settings_files import source_options
    settings=source_options()
    checks = []
    binary = set()
    if settings["syntax_checks"]:
        stats = d.git(tree, "diff", "--cached", "--no-renames", "--numstat", "-z", "--")
        binary = {row[4:] for row in stats.split("\0") if row.startswith("-\t-\t")}
    for name in (files if settings["syntax_checks"] else []):
        path = tree / d.safe(name)
        # Git still verifies the full index, including deletions and binary
        # blobs. Only present, regular text files have syntax to check.
        if name in binary or path.resolve() != path or not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext == ".py":
            compile(path.read_bytes(), name, "exec")
            checks.append("Python compile")
        elif ext == ".js":
            isolated(tree, ["node", "--check", "./" + name], beat)
            checks.append("JavaScript syntax")
        elif ext == ".sh":
            isolated(tree, ["bash", "-n", "./" + name], beat)
            checks.append("Shell syntax")
        elif ext == ".json":
            json.loads(path.read_bytes())
            checks.append("JSON parse")
        elif ext in {".xml", ".csproj", ".xaml"}:
            import xml.etree.ElementTree as ET

            ET.fromstring(path.read_bytes())
            checks.append("XML parse")
    hook = tree / ".maestro/verify.sh"
    if settings["repository_hook"] and hook.is_file() and hook.resolve() == hook:
        isolated(tree, ["bash", "-eu", ".maestro/verify.sh"], beat)
        checks.append("repository verification")
    if (
        set(files)
        & {
            "workforce/worker.py",
            "workforce/engines.py",
            "workforce/relay.py",
            "workforce/release.json",
            "workforce/releases.py",
        }
        and (tree / "workforce/release.json").is_file()
    ):
        isolated(
            tree,
            [
                "python3",
                "-I",
                "-B",
                "-c",
                "import sys; sys.path.insert(0,'/src/workforce'); import releases; releases.published()",
            ],
            beat,
        )
        checks.append("Runtime Client package integrity")
    return sorted(set(checks)) or ["Git diff only"]
