"""Isolated source, resumable work, host-run checks and exact-tree handoff."""

import json, subprocess, hashlib, stat, shutil, time, tempfile
from . import crew, delivery as d
from model import check


def inventory(root):
    result = {}
    for path in root.rglob("*"):
        mode = path.lstat().st_mode
        check(not stat.S_ISLNK(mode), "Links cannot be delivered.")
        if stat.S_ISDIR(mode):
            continue
        check(
            stat.S_ISREG(mode)
            and path.stat().st_nlink == 1
            and path.stat().st_size <= 16000000,
            "Unsupported working file.",
        )
        result[path.relative_to(root).as_posix()] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return result


def prepare(tree, folder, base):
    root = folder / "work"
    if (folder / "baseline.json").exists():
        meta = json.loads((folder / "baseline.json").read_text())
        check(
            meta["base"] == base and root.is_dir() and not root.is_symlink(),
            "Saved work needs a baseline check.",
        )
        return root, meta["files"]
    check(not root.exists(), "Incomplete checkout. Preserve it for inspection.")
    root.mkdir()
    for name in d.git(tree, "ls-files", "-z").rstrip("\0").split("\0"):
        src = tree / name
        if (
            d.source_review.SENSITIVE.search(name)
            or not src.is_file()
            or src.resolve() != src
            or src.stat().st_size > 16000000
        ):
            continue
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
    files = inventory(root)
    crew.saved(folder / "baseline.json", dict(base=base, files=files))
    return root, files


def stage(root, tree, original, paths):
    current = inventory(root)
    changed = sorted(
        k for k in current.keys() | original.keys() if current.get(k) != original.get(k)
    )
    from .settings_files import source_options
    settings=source_options()
    check(changed and (not settings["files"] or len(changed)<=settings["files"]), "Check changed file count in Source check.")
    for name in changed:
        target = d.file_path(tree, name, paths)
        check(
            name in current and (target.exists() == (name in original)),
            "Missing, hidden or deleted source.",
        )
        data = (root / name).read_bytes()
        check(
            len(data) <= settings["file_bytes"] and b"\0" not in data, "Expected a bounded text change."
        )
        text = data.decode()
        old = target.read_text() if target.exists() else ""
        previous = set(old.splitlines())
        check(
            not any(
                d.source_review.RISK.search(line)
                for line in text.splitlines()
                if line not in previous
            ),
            "Check changed lines for private data.",
        )
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.write_bytes(data)
    d.git(tree, "add", "--", *changed)
    check(
        set(
            d.git(tree, "diff", "--cached", "--name-only", "-z").strip("\0").split("\0")
        )
        == set(changed),
        "Unexpected source changes.",
    )
    d.git(tree, "diff", "--cached", "--check")
    return changed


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
    for name in (files if settings["syntax_checks"] else []):
        path = tree / d.safe(name)
        ext = path.suffix.lower()
        if ext == ".py":
            compile(path.read_bytes(), name, "exec")
            checks.append("Python compile")
        elif ext == ".js":
            isolated(tree, ["node", "--check", name], beat)
            checks.append("JavaScript syntax")
        elif ext == ".sh":
            isolated(tree, ["bash", "-n", name], beat)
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


def develop(bundle, tools, beat):
    j = bundle["job"]
    repo = j["repository"]
    paths = bundle["execution"]["approved_paths"]
    base, head, branch = d.setup(repo)
    baseline = j.get("resume_from") or bundle["execution"].get("base") or head
    from . import workspaces
    import worker
    folder=workspaces.path(j["agent"],j["project"])
    with worker.project_lock(folder),d.checkout(base,baseline) as tree:
        root=workspaces.refresh(folder,tree,baseline)
        original=json.loads((folder/"checkout.json").read_bytes())["files"]
        bundle["checkout"]=dict(folder=str(root),revision=baseline)
        bundle["delivery_target"]=dict(paths=paths,temporary_directory="/tmp",git_metadata=False)
        beat()
        answer = crew.run(bundle, root, tools, beat, True)
        if answer.get("assignments"):
            check(
                inventory(root) == original,
                "Work in progress retained. Do not mix edits and delegation.",
            )
            return answer
        # An inspection may legitimately return findings without a patch.
        if inventory(root) == original:
            return answer
        if not answer.get("ok", True):
            return answer
        beat()
        files = stage(root, tree, original, paths)
        checks = verify(tree, files, beat)
        beat()
        d.git(tree, "commit", "-m", "Maestro task " + j["id"])
        commit = d.git(tree, "rev-parse", "HEAD")
        d.git(
            base,
            "update-ref",
            "refs/maestro/tasks/" + j["id"] + "/" + str(j["attempt"]),
            commit,
        )
        answer["artifact"] = dict(
            commit=commit,
            base=baseline,
            branch=branch,
            files=files,
            repo=repo,
            checks=checks,
        )
        return answer
