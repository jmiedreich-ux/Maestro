"""Stable service host. Try the worker and session host together and retain the previous release."""

from pathlib import Path
import json, logging, os, subprocess, sys, tempfile, time
import releases

ROOT = Path(__file__).resolve().parent


def save(path, doc):
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, delete=False, encoding="utf8"
    ) as f:
        json.dump(doc, f)
        f.flush()
        os.fsync(f.fileno())
    Path(f.name).replace(path)


def read(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf8"))


def folder(root, meta):
    if not releases.valid(meta):
        raise ValueError("Bad version record")
    if meta == read(root / "release.json", None):
        return root
    return root / "data" / "releases" / meta["digest"]


def validate(root, meta):
    if "pair" in meta:
        current = dict(meta)
        digest = current.pop("pair")
        if not releases.valid({"version":current["version"],"digest":digest}):
            raise ValueError("Invalid release digest")
        return releases.installed_pair(root / "data" / "combined" / digest, current, digest)
    source = folder(root, meta)
    if source != root and (
        source.is_symlink()
        or source.is_junction()
        or set(p.name for p in source.iterdir()) != set(releases.FILES)
    ):
        raise ValueError("Unexpected release contents")
    package = releases.bundle(source)
    package["version"] = meta["version"]
    releases.verify(package, meta)
    return source


def stage(root, package, target):
    files = releases.verify(package, target)
    dest = folder(root, target)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            for name, src in files.items():
                (Path(tmp) / name).write_text(src, encoding="utf8", newline="\n")
            Path(tmp).rename(dest)
    validate(root, target)


def activate(root, client, request, state, probe):
    # Keep the current version authoritative until the trial process proves it can reconnect.
    current = state["current"]
    action = request["request"]
    target = request["target"]
    outcome = "failed"
    try:
        if request.get("rollback"):
            previous = state.get("previous")
            if previous and state.get("request")==action:
                validate(root,previous)
                state=dict(current=previous,request=action,outcome="rolled back")
                save(root / "data" / "active.json",state)
                return state
            raise ValueError("No matching previous release.")
        package = client.call("fetch_release", request=action)
        if request.get("pair"):
            releases.stage_pair(root / "data" / "combined",package["pair_files"],target,request["pair"])
            target=dict(target,pair=request["pair"])
        else:
            stage(root, package, target)
        outcome = "rolled back"
        if probe(target):
            state = dict(current=target, previous=current)
            outcome = "installed"
    except Exception as exc:
        logging.error("Update could not complete (%s)", type(exc).__name__)
    state = dict(state, request=action, outcome=outcome)
    save(root / "data" / "active.json", state)
    logging.info("Update %s · %s", action, outcome)
    return state


def child(root, meta, stop, trial=False):
    validate(root, meta)
    # No command, arguments or executable names are provided by the remote worker.
    args = [
        sys.executable,
        "-B",
        str(root / "runner.py"),
        json.dumps(meta),
        "probe" if trial else "run",
    ]
    with subprocess.Popen(
        args,
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as proc:
        start = time.monotonic()
        while proc.poll() is None:
            if stop.wait(0.25) or (trial and time.monotonic() - start > 45):
                proc.stdin.close()
                try:
                    proc.wait(20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return -1
        return proc.returncode


def supervise(client, stop, root=ROOT):
    data = root / "data"
    pointer = data / "active.json"
    default = read(root / "release.json", None)
    state = read(pointer, dict(current=default))
    if (root / "host-release.json").exists():
        releases.verify_host(root)
        # An older dashboard update can otherwise shadow a freshly installed
        # worker. Leave the old pointer intact for installer rollback.
        current = state["current"]
        if releases.valid({k:v for k,v in current.items() if k!="pair"}) and tuple(map(int, current["version"].split("."))) < tuple(map(int, default["version"].split("."))):
            state = dict(current=default)
    while not stop.is_set():
        req = data / "requested.json"
        req.unlink(missing_ok=True)
        try:
            code = child(root, state["current"], stop)
        except (ValueError, OSError, SyntaxError):
            code = 1
        if stop.is_set():
            break
        if code == 42 and req.exists():
            request = read(req, None)
            state = activate(
                root,
                client,
                request,
                state,
                lambda meta: child(root, meta, stop, True) == 0,
            )
        elif code != 0 and state.get("previous"):
            state = dict(
                current=state["previous"],
                request=state.get("request"),
                outcome="rolled back",
            )
            save(pointer, state)
            logging.error("Worker exited unexpectedly. Restored prior release.")
        else:
            logging.warning("Worker exited (%s). Retrying in 15 seconds.", code)
            stop.wait(15)
