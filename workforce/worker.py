"""One outbound runner per permanent identity. No remote shell or dynamic command input."""

import argparse, getpass, json, os, platform, re, shutil, socket, subprocess, sys, time, tempfile
from pathlib import Path
import ssl, threading, relay, engines, logging
from urllib.request import HTTPSHandler
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError
from urllib.parse import urlsplit


# Project work survives CLI turns and runtime restarts on both platforms.
import contextlib
import hashlib
import uuid
_project_locks = {}


@contextlib.contextmanager
def project_lock(folder):
    folder=Path(folder)
    if folder.resolve()!=folder:
        raise ValueError("Invalid project folder")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock=_project_locks.setdefault(str(folder),threading.RLock())
    with lock:
        yield


def project_status(folder):
    try:
        doc=json.loads((folder/"checkout.json").read_bytes())
        root=folder/"code"
        return dict(revision=doc["revision"],ready=root.is_dir() and root.resolve()==root,
                    path=str(root),updated=doc.get("updated"),files=len(doc["files"]))
    except (OSError,ValueError,KeyError,TypeError):
        return dict(ready=False)


def project_tree(folder,revision,files):
    """Install a filtered Git tree. Preserve earlier trees, builds and local edits."""
    root=folder/"code"
    record=folder/"checkout.json"
    if folder.resolve()!=folder or root.resolve()!=root or record.resolve()!=record:
        raise ValueError("Unsafe project location")
    hashes={k:hashlib.sha256(v).hexdigest() for k,v in files.items()}
    old=json.loads(record.read_bytes()) if record.exists() else {}
    if root.exists() and old.get("revision")==revision and old.get("files")==hashes:
        return root
    staging=folder/("incoming-"+uuid.uuid4().hex)
    staging.mkdir(mode=0o700)
    names=set()
    for name,data in files.items():
        target=staging/name
        if not name or name.casefold() in names or target.resolve()!=target or staging not in target.parents or Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("Invalid checkout member")
        names.add(name.casefold())
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
    old_dir=None
    if root.exists():
        old_dir=folder/"history"/uuid.uuid4().hex
        old_dir.mkdir(mode=0o700,parents=True)
        if record.exists():
            shutil.copyfile(record,old_dir/"checkout.json")
        root.rename(old_dir/"code")
    try:
        staging.rename(root)
        relay.put(record,dict(revision=revision,files=hashes,updated=time.time()))
    except Exception:
        if root.exists():
            root.rename(staging)
        if old_dir:
            (old_dir/"code").rename(root)
        raise
    return root



class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self, base, key, certificate=None):
        url = urlsplit(base)
        if url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1")
        ):
            raise ValueError("Use HTTPS or an SSH tunnel to localhost")
        self.base = base.rstrip("/")
        self.key = key
        handlers = [ProxyHandler({}), NoRedirect()]
        if certificate:
            if url.scheme != "https":
                raise ValueError("TLS required")
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.load_verify_locations(cadata=certificate)
            handlers.append(HTTPSHandler(context=ctx))
        self.http = build_opener(*handlers)

    def call(self, op, **kwargs):
        request = Request(
            self.base + "/worker/" + op,
            json.dumps(kwargs).encode(),
            headers={
                "Authorization": "Bearer " + self.key,
                "Content-Type": "application/json",
            },
        )
        try:
            # A hub session call can spend 120 seconds producing a Git bundle
            # or applying a tool. Keep fast failure for enrollment and polling.
            session = (op == "fabric" and kwargs.get("action") == "machine"
                       and isinstance(kwargs.get("payload"), dict)
                       and kwargs["payload"].get("op") == "session")
            timeout = 130 if session and kwargs["payload"]["data"].get("action") != "poll" else 8
            with self.http.open(request, timeout=timeout) as r:
                return json.load(r)
        except HTTPError as e:
            if e.code >= 500:
                raise OSError("Runtime temporarily unavailable") from e
            raise ValueError(f"HTTP {e.code} · " + e.read().decode()[:300]) from e


PORTABLE_TOOLS = ("ruff","uv","ty")
MANAGED_TOOLS = ("git", "node", "dotnet", "codex", "claude", "qwen", *PORTABLE_TOOLS)
VERSION_PATTERN = r"[0-9]+(?:\.[0-9]+){1,5}(?:[-+.][A-Za-z0-9.-]+)?"


def tool_source():
    default = Path(os.environ["ProgramFiles"]) / "MaestroTools" if os.name == "nt" else Path("/opt/maestro/tools")
    return Path(os.environ.get("MAESTRO_TOOL_SOURCE", default))


def tool_candidate(name, version=None, source=None):
    """Only machine-provisioned releases. No paths, commands or versions from Fabric."""
    source = source or tool_source()
    if name not in MANAGED_TOOLS or not source.is_absolute() or source.resolve() != source:
        raise ValueError("Invalid tool source.")
    folder = source / name
    if version is None:
        version = (folder / "current").read_text(encoding="ascii").strip()
    if not isinstance(version, str) or not re.fullmatch(VERSION_PATTERN, version) or len(version) > 60:
        raise ValueError("Invalid tool version.")
    release = folder / version
    path = release / (name + (".exe" if os.name == "nt" else ""))
    digest = release / "sha256.txt"
    if path.resolve() != path or digest.resolve() != digest or not path.is_file():
        raise ValueError("Invalid tool installation.")
    expected = digest.read_text(encoding="ascii").strip().lower()
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("Incorrect tool digest.")
    return path, version


def tool_path(name):
    for label, command in engines.TOOLS.items():
        if command == name:
            return engines.discover().get(label)
    return shutil.which(name + (".exe" if os.name == "nt" else ""))


def tool_probe(path, arg="--version"):
    if not path:
        return ""
    try:
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run([*engines.executable(path), arg], cwd=cwd,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=8, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout[:32768].decode("utf8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def tool_version(path):
    match = re.search(VERSION_PATTERN, tool_probe(path))
    return match[0][:60] if match else ""


def portable(home, name):
    """Fetch a standalone executable from its official project wheel, never run an installer."""
    import zipfile
    from urllib.request import urlopen
    if name not in PORTABLE_TOOLS:
        raise ValueError("Unknown package.")
    def fetch(url,host,limit):
        if urlsplit(url).hostname!=host or urlsplit(url).scheme!="https":
            raise ValueError("Unexpected package source.")
        with urlopen(url,timeout=45) as response:
            if response.url!=url:
                raise ValueError("Unexpected package redirect.")
            data=response.read(limit+1)
            if len(data)>limit:
                raise ValueError("Unexpected package size.")
            return data
    data=json.loads(fetch("https://pypi.org/pypi/"+name+"/json","pypi.org",8<<20))
    version=data["info"]["version"]
    if not re.fullmatch(VERSION_PATTERN,version):
        raise ValueError("Unexpected package version.")
    arch={"AMD64":"x86_64","arm64":"aarch64","ARM64":"aarch64"}.get(platform.machine(),platform.machine())
    tag="win_"+("amd64" if arch=="x86_64" else "arm64") if os.name=="nt" else "manylinux"
    pkg=next((v for v in data["urls"] if not v["yanked"] and v["filename"].endswith(".whl")
              and tag in v["filename"] and (os.name=="nt" or "_"+arch in v["filename"])),None)
    if not pkg:
        raise ValueError("No compatible package.")
    root=Path(home).resolve()/"tools"
    directory=root/name
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    if directory.resolve()!=directory:
        raise ValueError("Unexpected installation path.")
    dest=directory/version
    if dest.exists():
        try:
            path,_=tool_candidate(name,version,root)
            if tool_version(path)==version:
                return root,version
        except (OSError,ValueError):
            pass
    blob=fetch(pkg["url"],"files.pythonhosted.org",120<<20)
    if hashlib.sha256(blob).hexdigest()!=pkg["digests"]["sha256"]:
        raise ValueError("Package integrity check failed.")
    exe=name+(".exe" if os.name=="nt" else "")
    import io
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        candidate=Path(tmp)/"release"
        candidate.mkdir()
        with zipfile.ZipFile(io.BytesIO(blob)) as wheel:
            entries=[v for v in wheel.infolist() if v.filename.endswith(".data/scripts/"+exe)]
            if len(entries)!=1 or entries[0].file_size>250<<20:
                raise ValueError("Unexpected wheel layout.")
            content=wheel.read(entries[0])
        path=candidate/exe
        path.write_bytes(content)
        path.chmod(0o755)
        (candidate/"sha256.txt").write_text(hashlib.sha256(content).hexdigest(),encoding="ascii")
        if tool_version(path)!=version:
            raise ValueError("Tool version verification failed.")
        backup=directory/("damaged-"+uuid.uuid4().hex)
        if dest.exists():
            dest.rename(backup)
        try:
            candidate.rename(dest)
        except OSError:
            if backup.exists():
                backup.rename(dest)
            raise
    return root,version


def select_tool(home, name, version=None):
    """Activate a staged release for new sessions. Existing processes keep their binaries."""
    if name in PORTABLE_TOOLS:
        source,desired=(Path(home).resolve()/"tools",version) if version else portable(home,name)
        path,desired=tool_candidate(name,desired,source)
    else:
        path, desired = tool_candidate(name, version)
    if tool_version(path) != desired:
        raise ValueError("Tool failed its version check.")
    previous = engines.selected_tools.copy()
    old_path = os.environ.get("PATH", "")
    before = previous.get(name)
    paths = [p for p in old_path.split(os.pathsep) if not before or p != str(before.parent)]
    try:
        os.environ["PATH"] = os.pathsep.join([str(path.parent), *paths])
        engines.selected_tools[name] = path
        if Path(tool_path(name)).resolve() != path or tool_version(path) != desired:
            raise ValueError("Selected executable could not be verified.")
        if version is None:
            relay.put(Path(home) / ("selected-" + name + ".json"), desired)
    except Exception:
        os.environ["PATH"] = old_path
        engines.selected_tools = previous
        raise
    # Refresh the environment used by new worktrees after a successful change.
    if "v2.worktrees" in sys.modules:
        from v2.worktrees import login
        login.cache_clear()
    return desired


def restore_tools(home):
    for name in MANAGED_TOOLS:
        record = Path(home) / ("selected-" + name + ".json")
        if not record.is_file():
            continue
        try:
            version = json.loads(record.read_bytes())
            if isinstance(version, str):
                select_tool(home, name, version)
        except (OSError, ValueError, TypeError):
            logging.warning("The selected %s release could not be restored.", name)


def machine_inventory(home, diagnostics=False):
    """Collect versions without returning paths, provider output, environment or credentials."""
    import importlib.metadata as metadata
    tools = {"python": platform.python_version()}
    for name in MANAGED_TOOLS:
        tools[name] = tool_version(tool_path(name))
    for package in ("claude-agent-sdk", "pip"):
        try:
            tools[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            tools[package] = ""
    dotnet = tool_path("dotnet")
    sdks = [row.split()[0] for row in tool_probe(dotnet, "--list-sdks").splitlines() if row.strip()]
    runtimes = [row.split()[:2] for row in tool_probe(dotnet, "--list-runtimes").splitlines()
                if len(row.split()) >= 2]
    info = dict(tools=tools, sdks=sdks[:64], runtimes=runtimes[:64], cpu=os.cpu_count(),
                free_mib=shutil.disk_usage(home).free // 2**20,
                configured=[name for name in MANAGED_TOOLS if (tool_source()/name/"current").is_file() or name in PORTABLE_TOOLS and (Path(home)/("selected-"+name+".json")).is_file()])
    if diagnostics:
        info["checks"] = {}
        for name in info["configured"]:
            try:
                if name in PORTABLE_TOOLS:
                    version=json.loads((Path(home)/("selected-"+name+".json")).read_bytes())
                    path,version=tool_candidate(name,version,Path(home).resolve()/"tools")
                else:
                    path, version = tool_candidate(name)
                info["checks"][name] = tool_version(path) == version
            except (OSError, ValueError):
                info["checks"][name] = False
    return info


def perform_maintenance(home, command):
    result = dict(id=command["id"], status="failed")
    try:
        action = command["action"]
        if action == "maintain" and command.get("tool") in MANAGED_TOOLS:
            name = command["tool"]
            result["before"] = tool_version(tool_path(name))
            result["after"] = select_tool(home, name)
        elif action not in ("diagnostics", "inventory"):
            return result
        result["inventory"] = machine_inventory(home, action == "diagnostics")
        result["status"] = "verified"
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        result["failure"]=type(error).__name__
        logging.warning("Machine maintenance failed (%s)", type(error).__name__)
    return result


def inventory(root):
    return json.dumps(
        dict(
            platform=platform.platform(),
            python=platform.python_version(),
            free_GiB=round(shutil.disk_usage(root).free / 2**30, 1),
            available={
                cmd: bool(shutil.which(cmd))
                for cmd in ("git", "dotnet", "node", "codex", "claude", "qwen")
            },
        ),
        indent=2,
    )


def prompt(bundle):
    return bundle.get("worker_instructions","Return your result as JSON.") + "\n" + json.dumps(bundle, ensure_ascii=False)


def parse_result(raw):
    """Decode a response envelope without classifying the report."""
    import re

    raw = raw.strip()
    fence = re.match(r"^\x60{3}(?:json)?[ \t]*\r?\n", raw, re.I)
    text = raw[fence.end():].lstrip() if fence else raw
    try:
        data, end = json.JSONDecoder().raw_decode(text)
    except ValueError:
        if fence or text.startswith("{"):
            return dict(ok=False, result="Incomplete structured response.\n" + raw[:31000])
        data = None
    if not isinstance(data, dict) or "result" not in data:
        if isinstance(data, dict) and "ok" in data:
            raise ValueError("Missing structured result")
        data = dict(result=raw)
    else:
        tail = text[end:].strip()
        if fence:
            if not tail.startswith("\x60"*3):
                raise ValueError("Incomplete result fence")
            tail = tail[3:].strip()
        if tail:
            return dict(ok=False,result="Ambiguous structured response.\\n"+raw[:31000])
    return validate_result(data)


def validate_result(data):

    if (not isinstance(data, dict) or not isinstance(data.get("result"), str)
            or not data["result"].strip() or type(data.get("ok", True)) is not bool):
        raise ValueError("Invalid worker result or completion status")
    return data



def run_cli(config, root, context, beat):
    argv = config.get("command")
    if (
        not isinstance(argv, list)
        or not argv
        or not all(isinstance(t, str) for t in argv)
    ):
        raise ValueError("Set a local command argument array")
    env = {
        k: v for k, v in os.environ.items() if k not in ("MAESTRO_KEY", "MAESTRO_OWNER")
    }
    with tempfile.TemporaryDirectory() as tmp:
        result = Path(tmp) / "result.json"
        env.update(
            MAESTRO_RESULT=str(result),
            MAESTRO_SESSION=context["session"]["id"],
            MAESTRO_THREAD=context["session"]["thread"],
            MAESTRO_MODEL=context["job"]["engine"]["model"],
            MAESTRO_LEVEL=context["job"]["engine"]["level"],
            MAESTRO_RUNTIME=context["job"]["engine"]["runtime"],
            MAESTRO_PROJECT=context["project"]["id"],
            MAESTRO_AGENT=context["identity"]["id"],
            MAESTRO_MAILBOX=context.get("mailbox", ""),
            MAESTRO_SHARED=context.get("shared", ""),
        )
        payload = prompt(context).encode()
        with (
            tempfile.TemporaryFile() as inp,
            tempfile.TemporaryFile() as out,
            tempfile.TemporaryFile() as err,
        ):
            inp.write(payload)
            inp.seek(0)
            proc = subprocess.Popen(
                argv, cwd=root, env=env, stdin=inp, stdout=out, stderr=err, shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            start = last = time.monotonic()
            try:
                while proc.poll() is None:
                    if config.get("timeout") and time.monotonic() - start > config["timeout"]:
                        raise TimeoutError("Local command timed out")
                    try:
                        proc.wait(10)
                    except subprocess.TimeoutExpired:
                        try:
                            beat()
                            last = time.monotonic()
                        except OSError:
                            if time.monotonic() - last > 45:
                                raise RuntimeError("Lost connection to Maestro")
                if proc.returncode:
                    raise RuntimeError(
                        "Local CLI exited with code "
                        + str(proc.returncode)
                        + ". Check local runtime and permissions."
                    )
                if result.exists():
                    if result.stat().st_size > 120000:
                        raise ValueError("Structured result too large")
                    data = json.loads(result.read_text(encoding="utf8"))
                else:
                    if out.tell() > 120000:
                        raise ValueError("CLI response too large to validate")
                    out.seek(0)
                    raw = out.read().decode("utf8", "replace").strip()
                    data = parse_result(raw)
                validate_result(data)
                data.pop("fabric_return",None)
                notes=data.get("messages")
                if isinstance(notes,list):
                    data["fabric_return"]=[
                        dict(key="result-"+str(i),to=m["to"],text=m["text"],reply_requested=m.get("reply_requested",True))
                        for i,m in enumerate(notes) if isinstance(m,dict)
                        and isinstance(m.get("to"),str) and isinstance(m.get("text"),str)]
                return {
                    k: v
                    for k, v in data.items()
                    if k
                    in (
                        "result",
                        "ok",
                        "assignments",
                        "lesson",
                        "rules",
                        "checkpoint",
                        "reassign",
                        "edits",
                        "recovery", "project_message", "needs_decision",
                        "decision_id", "decision_changed", "decision_state",
                        "fabric_return",
                    )
                }
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def mailbox(cfg, bundle, beat):
    job = bundle["job"]
    box = Path(bundle["shared"]) / "maestro" / job["project"] / job["agent"]
    box.mkdir(parents=True, exist_ok=True)
    stem = job["id"] + "-" + str(job["attempt"])
    tmp = box / (stem + ".tmp")
    tmp.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(box / (stem + ".request.json"))
    response = box / (stem + ".result.json")
    start = last = time.monotonic()
    while not response.exists():
        time.sleep(0.5)
        if cfg.get("timeout") and time.monotonic() - start > cfg["timeout"]:
            raise TimeoutError("No mailbox response")
        if time.monotonic() - last >= 10:
            beat()
            last = time.monotonic()
    if response.stat().st_size > 120000:
        raise ValueError("Mailbox response too large")
    data = json.loads(response.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data.get("result"):
        raise ValueError("Missing result")
    return {
        k: v
        for k, v in data.items()
        if k
        in ("result", "ok", "rules", "assignments", "lesson", "checkpoint", "reassign",
            "project_message", "needs_decision", "decision_id", "decision_changed",
            "decision_state", "recovery")
    }


def resolve_projects(cfg):
    projects = dict(cfg.get("projects", {}))
    if cfg.get("workspace_root"):
        base = Path(cfg["workspace_root"]).resolve()
        for path in base.iterdir():
            if (
                len(path.name) == 12
                and all(c in "0123456789abcdef" for c in path.name)
                and path.is_dir()
                and path.resolve().parent == base
            ):
                projects.setdefault(
                    path.name, dict(workspace=str(path), shared=cfg.get("shared", ""))
                )
    return projects


def profiles(cfg):
    """Local commands never cross the network. Each route is explicit."""
    options = []
    for item in [cfg] + cfg.get("profiles", []):
        route = {k: item.get(k, "") for k in ("runtime", "model", "level")}
        if not route["runtime"] or any(r == route for r, _ in options):
            raise ValueError("Missing or duplicate runtime/model/level")
        if item is not cfg and route["runtime"] != "Host inventory":
            command = item.get("command")
            if (
                not isinstance(command, list)
                or not command
                or not all(isinstance(x, str) for x in command)
                or not shutil.which(command[0])
            ):
                raise ValueError("Check the local profile executable")
        options.append((route, item))
    return options


def sync_mailbox(client, cfg):
    if cfg.get("provision"):
        assigned = client.call("identity")["projects"]
        for project in assigned:
            if not relay.valid_id(project["id"]):
                raise ValueError("Invalid project")
            (Path(cfg["workspace_root"]) / project["id"]).mkdir(
                exist_ok=True, parents=True
            )
    projects = resolve_projects(cfg)
    roots = [Path(i["workspace"]).resolve() for i in projects.values()]
    if any(
        a == b or a in b.parents or b in a.parents
        for i, a in enumerate(roots)
        for b in roots[:i]
    ):
        raise ValueError("Use separate, non-overlapping project directories")
    ready = {
        pid
        for pid, item in projects.items()
        if Path(item["workspace"]).is_dir()
        and (not item.get("shared") or Path(item["shared"]).is_dir())
    }
    if not cfg.get("_sessions"):
        relay.exchange(client, cfg, ready)
    return projects, ready


def execute(client, cfg, pool=None):
    routes = profiles(cfg)
    projects, ready = sync_mailbox(client, cfg)
    if pool is False:
        return False
    bundle = client.call(
        "poll",
        machine=cfg.get("machine") or socket.gethostname(),
        os=platform.system(),
        service=cfg.get("service", ""),
        runtime=cfg["runtime"],
        engines=[r for r, _ in routes],
        projects=sorted(ready),
        revision=cfg.get("revision", ""),
    )
    if not bundle:
        return False
    selected = next((item for route, item in routes if route == bundle["job"]["engine"]),None)
    if selected is None:
        if not bundle.get("execution") or not isinstance(client, HostClient):
            raise ValueError("Unsupported runtime override")
        selected=cfg
    config = {**cfg, **selected, "transport": selected.get("transport", "cli")}
    args = (client, config, projects, bundle)
    if pool is not None:
        return pool.submit(perform, *args)
    return perform(*args)


def perform(client, cfg, projects, bundle):
    job = bundle["job"]
    auth = {"id": job["id"], "lease": job.pop("lease")}
    print("Working on", job["id"], flush=True)

    def beat(**payload):
        if getattr(client, "stop", None) and client.stop.is_set():
            raise RuntimeError(
                "Service stopping. Inspect previous work before retrying."
            )
        return client.call("beat", **auth, **payload)

    try:
        item = projects[job["project"]]
        root = Path(item["workspace"]).resolve()
        if not cfg.get("_sessions") and cfg.get("relay_root"):
            bundle["mailbox"] = str(
                (Path(cfg["relay_root"]) / job["project"]).resolve()
            )
        if item.get("shared"):
            bundle["shared"] = str(Path(item["shared"]).resolve())
        if cfg.get("_sessions") and cfg["runtime"] == "Host inventory":
            answer = {"result": inventory(root)}
        elif bundle.get("execution") and isinstance(client,HostClient) and hasattr(client.store,"perform_scope"):
            answer=client.store.perform_scope(cfg,root,bundle,beat)
        elif cfg["runtime"] == "Host inventory":
            answer = {"result": inventory(root)}
        elif cfg.get("transport") == "files":
            answer = mailbox(cfg, bundle, beat)
        else:
            answer = run_cli(cfg, root, bundle, beat)
        answer.setdefault("ok", True)
    except Exception as e:
        answer = {"ok": False, "result": str(e)[:500] or type(e).__name__}
    for attempt in range(4):
        try:
            client.call("finish", **auth, **answer)
            return True
        except ValueError as e:
            if not answer["ok"]:
                raise
            answer = {
                "ok": False,
                "result": "Result rejected. Inspect work before retrying. "
                + str(e)[:300],
            }
        except OSError:
            if attempt == 3:
                raise
            time.sleep(3)


def setup(path):
    if path.exists():
        sys.exit("Choose a new configuration filename")
    base = input("Server [http://127.0.0.1:8765] ").strip() or "http://127.0.0.1:8765"
    key = os.environ.pop("MAESTRO_KEY", "") or getpass.getpass("Pairing key: ")
    info = Client(base, key).call("identity")
    a = info["identity"]
    ids = [a["id"]] + [p["id"] for p in info["projects"]]
    if any(len(v) != 12 or any(c not in "0123456789abcdef" for c in v) for v in ids):
        sys.exit("Invalid workspace identifier")
    print(a["name"], a["role"], a["runtime"])
    default = Path.home() / "MaestroWork" / a["id"]
    root = (
        Path(input(f"Workspace root [{default}] ").strip() or default)
        .expanduser()
        .resolve()
    )
    root.mkdir(parents=True, exist_ok=True)
    config = dict(
        server=base, runtime=a["runtime"], workspace_root=str(root), projects={}
    )
    if a["runtime"] != "Host inventory":
        if (
            input("Connect by CLI or shared files? [cli/files] ").strip().lower()
            == "files"
        ):
            config["transport"] = "files"
            shared = input("Existing private mailbox directory: ").strip()
            if not shared or not Path(shared).is_dir():
                sys.exit("Specify an existing directory")
            config["shared"] = str(Path(shared).resolve())
        else:
            executable = input("Local adapter executable: ").strip()
            if not shutil.which(executable):
                sys.exit("Executable not found")
            args = json.loads(
                input("Arguments as JSON array [empty]: ").strip() or "[]"
            )
            if not isinstance(args, list) or not all(isinstance(v, str) for v in args):
                sys.exit("Expected an array of strings")
            config["command"] = [executable] + args
    for p in info["projects"]:
        print(p["name"], "→", root / p["id"])
        if input("Create workspace folder now? [y/N] ").strip().lower() == "y":
            (root / p["id"]).mkdir(exist_ok=True)
    with path.open("x", encoding="utf8") as f:
        json.dump(config, f, indent=2)
    print("Saved without the key. Start with python worker.py", path)


def add_profile(path, cfg):
    runtime = input(
        "Runtime (Codex CLI, Claude Code CLI, Qwen CLI, Custom CLI): "
    ).strip()
    if runtime not in ("Codex CLI", "Claude Code CLI", "Qwen CLI", "Custom CLI"):
        sys.exit("Unknown runtime")
    model = input("Exact model ID: ").strip()
    if not model or len(model) > 120:
        sys.exit("Provide a model ID up to 120 characters")
    level = input("Level or effort (optional): ").strip()
    if len(level) > 60:
        sys.exit("Level too long")
    command = json.loads(input("Local executable and arguments as a JSON array: "))
    cfg.setdefault("profiles", []).append(
        dict(runtime=runtime, model=model, level=level, command=command)
    )
    profiles(cfg)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, mode="w", encoding="utf8", delete=False
    ) as tmp:
        json.dump(cfg, tmp, indent=2)
    Path(tmp.name).replace(path)
    print("Saved. Restart the worker to advertise the updated list.")


def controlled(client, cfg, stop):
    generation = None
    pool = None
    running = set()
    actual = "Connecting"
    try:
        while not stop.is_set():
            try:
                for future in list(running):
                    if future.done():
                        running.remove(future)
                        future.result()
                if (
                    cfg.get("_updater")
                    and not running
                    and cfg["_updater"].check(client)
                ):
                    return
                tools = engines.discover() if cfg.get("_allow_cli", True) else {}
                reply = client.call(
                    "sync",
                    tools=tools,
                    machine=cfg.get("machine") or socket.gethostname(),
                    os=platform.system(),
                    service=cfg.get("service", ""),
                    actual=actual,
                )
                if cfg.get("_updater"):
                    cfg["_updater"].ready()
                if "check" in reply:
                    req = reply["check"]
                    if not cfg.get("_allow_cli", True):
                        client.call("checked", request=req["id"], result="CLI execution is disabled on this worker.")
                        continue
                    try:
                        result = engines.probe(req["route"], tools, req["live"])
                    except ValueError:
                        result = "CLI no longer available."
                    client.call("checked", request=req["id"], result=result)
                    continue
                if cfg.get("_sessions"):
                    # Network execution belongs to the persistent session host.
                    # Keep enrollment, health, updates and host inventory.
                    actual = "Stopped" if reply["mode"] == "stopped" else "Running"
                    route = reply.get("route") if reply["mode"] == "running" else cfg
                    if reply["mode"] != "stopped" and route and route.get("runtime") == "Host inventory":
                        inventory_cfg = dict(cfg, runtime="Host inventory", profiles=[], revision=reply["revision"],
                                             model=route.get("model", ""), level=route.get("level", ""))
                        execute(client, inventory_cfg)
                    stop.wait(2)
                    continue
                if generation != reply["revision"]:
                    if running:
                        actual = "Finishing active work"
                        stop.wait(1)
                        continue
                    if pool:
                        pool.shutdown()
                    pool = ThreadPoolExecutor(max_workers=8)
                    generation = reply["revision"]
                mode = reply["mode"]
                if mode == "stopped":
                    actual = "Stopped"
                    stop.wait(1.5)
                    continue
                current = cfg
                if mode == "running":
                    route = reply["route"]
                    if route["runtime"] not in tools:
                        actual = "CLI unavailable"
                        stop.wait(2)
                        continue
                    current = dict(
                        cfg,
                        **route,
                        transport="cli",
                        command=engines.command(route, tools),
                        profiles=[],
                        revision=generation,
                    )
                actual = "Running" if mode == "running" else "Worker configuration"
                f = execute(client, current, pool if len(running) < 8 else False)
                if f:
                    running.add(f)
                else:
                    stop.wait(2)
            except PermissionError:
                return
            except ValueError as exc:
                if str(exc).startswith("HTTP 401"):
                    return
                actual = "Check worker configuration"
                stop.wait(4)
            except OSError:
                actual = "Reconnecting"
                stop.wait(4)
    finally:
        if pool:
            pool.shutdown()


class HostClient:
    def __init__(self, store, agent, binding):
        self.store = store
        self.local = (agent, binding)

    def call(self, op, **kwargs):
        return self.store.run(op, kwargs, local=self.local)


class LocalAgents:
    def __init__(self, store):
        self.store = store
        self.stop = threading.Event()
        self.threads = {}
        self.guard = threading.Lock()

    def launch(self):
        with self.guard:
            agents = self.store.run("state", {})["agents"]
            for aid, a in agents.items():
                key = a.get("local")
                if not key or key in self.threads and self.threads[key].is_alive():
                    continue
                root = self.store.path.parent / "agents" / aid
                for sub in ("work", "messages"):
                    (root / sub).mkdir(mode=0o700, parents=True, exist_ok=True)
                cfg = dict(
                    workspace_root=str(root / "work"),
                    relay_root=str(root / "messages"),
                    service="Maestro server",
                    _sessions=getattr(self.store, "sessions", None) is not None,
                    provision=True,
                    projects={},
                    managed=True,
                )
                client = HostClient(self.store, aid, key)
                thread = threading.Thread(
                    target=serve, args=(client, cfg, self.stop), daemon=True
                )
                self.threads[key] = thread
                thread.start()

    def close(self):
        self.stop.set()
        for thread in self.threads.values():
            thread.join(timeout=1)


def session_request(client, payload):
    """Send one logical session packet over the existing certificate-pinned worker route."""
    import base64

    def send(data):
        return client.call("fabric", action="machine", payload=dict(op="session", data=data))

    size = 96000
    raw = json.dumps(payload, separators=(",", ":")).encode("ascii")
    # Client.call serializes with spaces. Measure that representation too.
    if len(json.dumps(payload)) < 125000:
        result = send(payload)
    else:
        body = base64.b64encode(raw).decode("ascii")
        total = (len(body) + size - 1) // size
        rid = uuid.uuid4().hex
        for index in range(total):
            result = send(dict(action="part", id=rid, index=index, total=total,
                               body=body[index * size:(index + 1) * size]))
            if index + 1 < total and result != {}:
                raise ValueError("Unexpected session upload response.")
    if isinstance(result, dict) and "chunked" in result:
        count = result["total"]
        if type(count) is not int or not 1 <= count <= 2048:
            raise ValueError("Invalid session reply size.")
        body = bytearray()
        for index in range(count):
            piece = send(dict(action="read", id=result["chunked"], index=index))["body"]
            if not isinstance(piece, str) or not 0 < len(piece) <= size:
                raise ValueError("Invalid session reply fragment.")
            body.extend(piece.encode("ascii"))
        return json.loads(base64.b64decode(body, validate=True))
    return result


async def desktop_sessions(client, folder, stop):
    import asyncio
    from dataclasses import asdict
    from v2 import link
    from v2.desktop import Bridge

    async def upstream(payload):
        return await asyncio.to_thread(session_request, client, payload)

    bridge = Bridge(folder, upstream)

    async def submit(peer, batch):
        result = await upstream(dict(action="events", events=[asdict(e) for e in batch]))
        return result["ack"]

    async def publish():
        while not stop.is_set():
            try:
                await link.local(bridge, submit)
            except (OSError, ValueError, KeyError, TypeError):
                await asyncio.sleep(2)

    async def execute_command(packet):
        response = dict(action="result", id=packet["id"], result=None)
        try:
            response["result"] = await bridge.command(packet["command"])
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            response["error"] = str(exc)[:180] or "Session host unavailable."
        while not stop.is_set():
            try:
                await upstream(response)
                return
            except OSError:
                await asyncio.sleep(1)
            except ValueError:
                return

    async def poll():
        pending = {}
        try:
            while not stop.is_set():
                try:
                    for key in list(pending):
                        if pending[key].done():
                            pending.pop(key).result()
                    if len(pending) < 16:
                        packet = await upstream(dict(action="poll", online=bridge.online.is_set()))
                        if packet and "command" in packet and packet["id"] not in pending:
                            pending[packet["id"]] = asyncio.create_task(execute_command(packet))
                            continue
                    await asyncio.sleep(.4 if bridge.online.is_set() else 2)
                except (OSError, ValueError, KeyError, TypeError):
                    await asyncio.sleep(2)
        finally:
            for task in pending.values():
                task.cancel()
            await asyncio.gather(*pending.values(), return_exceptions=True)

    await bridge.start()
    tasks = [asyncio.create_task(fn()) for fn in (poll, publish)]
    try:
        while not stop.is_set():
            for task in tasks:
                if task.done():
                    task.result()
                    return
            await asyncio.sleep(.25)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await bridge.close()


def session_exchange(name):
    # Only the administrator-installed marker can switch the paired service.
    base = Path(os.environ["ProgramFiles"]) / ("MaestroExec-" + name.removeprefix("MaestroRuntime-"))
    if (base / "enabled").is_file():
        return base / "link"
    return Path(os.environ["ProgramData"]) / ("MaestroMachines-" + name)


def desktop_service(client, cfg, stop):
    import logging
    import re
    name = cfg.get("service", "")
    if not re.fullmatch("MaestroRuntime-[a-f0-9]{12}", name):
        return
    folder = session_exchange(name)
    while not stop.is_set():
        try:
            if folder.is_dir() and folder.resolve() == folder:
                engines.run_background(desktop_sessions(client, folder, stop))
        except ImportError:
            logging.warning("Desktop session support requires the updated runtime package.")
            return
        except Exception as exc:
            logging.warning("Desktop link unavailable (%s)", type(exc).__name__)
        stop.wait(5)


def desktop_bridge(client,cfg,stop):
    """Relay the active session host through the paired service only."""
    import re
    name=cfg.get("service","")
    if not re.fullmatch("MaestroRuntime-[a-f0-9]{12}",name):return
    folder=session_exchange(name)
    while not stop.wait(.35):
        try:
            if not folder.is_dir() or folder.is_junction() or folder.is_symlink():continue
            for path in list(folder.glob("*.request"))[:20]:
                if not re.fullmatch("[0-9a-f]{32}",path.stem) or path.is_symlink() or not path.is_file() or path.stat().st_size>195000:continue
                dest=path.with_suffix(".response")
                if not dest.exists():
                    try:
                        msg=json.loads(path.read_text(encoding="utf8"))
                        if abs(time.time()-msg["at"])>60:raise ValueError("Expired")
                        if msg["payload"].get("op") not in ("presence", "sync", "checked", "identity",
                                                            "workspace", "receive", "send", "ack"):
                            raise ValueError("Use the authenticated desktop connection.")
                        response=client.call("fabric",action="machine",payload=msg["payload"])
                        result=dict(ok=True,response=response)
                    except (KeyError,ValueError,TypeError,AttributeError) as exc:result=dict(ok=False,error=str(exc)[:180])
                    relay.put(dest,result)
                path.unlink(missing_ok=True)
            for path in folder.glob("*.response"):
                if re.fullmatch("[0-9a-f]{32}",path.stem) and time.time()-path.stat().st_mtime>240:path.unlink(missing_ok=True)
        except OSError:stop.wait(2)



def serve(client, cfg, stop=None):
    stop = stop or threading.Event()
    client.stop = stop
    updater = cfg.get("_updater")
    if os.name == "nt" and cfg.get("certificate") and updater:
        # This runs during the supervisor's trial, before Updater.ready().
        # Reject a worker-only update on an old host so rollback keeps its
        # current worker active instead of advertising an unusable desktop.
        import releases
        if not hasattr(releases, "verify_host"):
            raise RuntimeError("Use the full Windows Upgrade package before updating the worker.")
        releases.verify_host()
        if getattr(updater,"meta",{}).get("pair") and not hasattr(releases,"installed_pair"):
            raise RuntimeError("Install the matching Windows service before a coordinated update.")
        from v2.desktop import Bridge
    client.fabric_guide = bool(cfg.get("certificate") and updater and not updater.probe)
    if os.name=="nt" and client.fabric_guide:
        cfg["_sessions"] = True
        cfg["_allow_cli"] = False  # The paired service never runs provider commands.
        threading.Thread(target=desktop_bridge,args=(client,cfg,stop),daemon=True).start()
        threading.Thread(target=desktop_service, args=(client, cfg, stop), daemon=True,
                         name="Maestro desktop sessions").start()
    if cfg.get("workspace_root") and (
        client.fabric_guide or getattr(client, "fabric", False)
        or getattr(getattr(client, "store", None), "library", None)
    ):
        library_stop = threading.Event()
        folder = Path(cfg["workspace_root"]).parent / "library"
        thread = threading.Thread(
            target=relay.watch,
            args=(
                client,
                folder,
                library_stop,
                lambda: (
                    resolve_projects(cfg)
                    if cfg.get("runtime") != "Host inventory"
                    else {}
                ),
            ),
            daemon=True,
            name="Maestro Fabric",
        )
        thread.start()
        try:
            return serve_runtime(client, cfg, stop)
        finally:
            library_stop.set()
    return serve_runtime(client,cfg,stop)


def serve_runtime(client,cfg,stop):
    if cfg.get("_sessions") or cfg.get("managed") or cfg.get("certificate"):
        return controlled(client, cfg, stop)
    running = set()
    with ThreadPoolExecutor(max_workers=8) as pool:
        while not stop.is_set():
            try:
                for f in list(running):
                    if f.done():
                        running.remove(f)
                        f.result()
                if len(running) < 8:
                    f = execute(client, cfg, pool)
                    if f:
                        running.add(f)
                        continue
                else:
                    execute(client, cfg, False)
                if running:
                    wait(running, timeout=5, return_when=FIRST_COMPLETED)
                else:
                    stop.wait(5)
            except OSError as e:
                print("Disconnected", type(e).__name__, flush=True)
                stop.wait(10)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--pair", action="store_true")
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--add-profile", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.pair:
        if args.config.exists():
            sys.exit("Choose a new worker configuration filename.")
        info = relay.pair(getpass.getpass("Maestro runtime pairing code: "), Client)
        base = args.config.resolve().parent / ("runtime-" + info["agent"])
        for sub in ("work", "messages", "jobs"):
            (base / sub).mkdir(mode=0o700, parents=True, exist_ok=True)
        os.umask(0o077)
        cfg = dict(
            **info,
            workspace_root=str(base / "work"),
            relay_root=str(base / "messages"),
            shared=str(base / "jobs"),
            transport="files",
            projects={},
            provision=True,
        )
        key = cfg.pop("key")
        secret = args.config.with_suffix(".key")
        with secret.open("x", encoding="ascii") as f:
            f.write(key)
        with args.config.open("x", encoding="utf8") as f:
            json.dump(cfg, f, indent=2)
        print(
            "Paired. Protect the adjacent .key file. Run again without --pair to start."
        )
        return
    if args.setup:
        return setup(args.config)
    cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
    if args.add_profile:
        return add_profile(args.config, cfg)
    profiles(cfg)
    if (
        cfg["runtime"] != "Host inventory"
        and cfg.get("transport") != "files"
        and not shutil.which(cfg["command"][0])
    ):
        sys.exit("Configured executable missing")
    for pid, item in resolve_projects(cfg).items():
        if cfg.get("transport") == "files" and not item.get("shared"):
            sys.exit(f"{pid} · files transport needs a shared directory")
        for k in ["workspace", "shared"]:
            if (k == "workspace" or item.get(k)) and not Path(item[k]).is_dir():
                sys.exit(f"{pid} · {k} directory missing")
    if args.check:
        print(
            "Local paths and executable checked. Authentication and model access require a live run."
        )
        return
    key = os.environ.pop("MAESTRO_KEY", "")
    if not key and cfg.get("certificate") and args.config.with_suffix(".key").is_file():
        key = args.config.with_suffix(".key").read_text().strip()
    if not key:
        key = getpass.getpass("Pairing key: ")
    client = Client(cfg["server"], key, cfg.get("certificate"))
    print("Worker ready. Reload configuration by restarting.", flush=True)
    if args.once:
        execute(client, cfg)
    else:
        serve(client, cfg)


if __name__ == "__main__":
    main()
