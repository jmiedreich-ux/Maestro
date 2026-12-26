"""Shared host entry point. A migrated interactive user runs desktop functions only."""

import asyncio, os, sys, json, time, tempfile, threading, subprocess, shutil, uuid, re, ctypes, logging
from pathlib import Path
from logging.handlers import RotatingFileHandler

SOURCE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("MAESTRO_COMPANION_HOME", SOURCE)).resolve()
sys.path.insert(0, str(SOURCE))
import worker, relay, engines, releases

VERSION = releases.VERSION
BACKGROUND = os.environ.get("MAESTRO_SESSION_SERVICE") == "1"


def install_root(service):
    return Path(os.environ["ProgramFiles"]) / ("MaestroExec-" + service.removeprefix("MaestroRuntime-"))


def desktop_only(service):
    return not BACKGROUND and (install_root(service) / "enabled").is_file()


def interactive_status(folder):
    try:
        status = folder / "interactive.json"
        if status.is_symlink() or status.stat().st_size > 2048:
            return {}
        data = json.loads(status.read_bytes())
        if abs(time.time() - data["at"]) < 15 and data["available"] is True:
            return data
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {}


def desktop_helper(service):
    """No CLI, pairing, model discovery, repository access or session database here."""
    folder = install_root(service) / "interactive"
    while desktop_only(service):
        try:
            online = desktop()
            state = dict(available=online, at=time.time(), version=VERSION)
            if online:
                user = ctypes.windll.user32
                state.update(width=user.GetSystemMetrics(0), height=user.GetSystemMetrics(1),
                             displays=user.GetSystemMetrics(80))
            relay.put(folder / "interactive.json", state)
        except OSError:
            pass
        time.sleep(5)
    return 42



def exchange(folder, payload):
    k = uuid.uuid4().hex
    req = folder / (k + ".request")
    resp = folder / (k + ".response")
    data = json.dumps(
        dict(at=time.time(), payload=payload), ensure_ascii=False
    ).encode()
    if len(data) > 194000:
        raise ValueError("Result too large. Return a smaller change.")
    tmp = req.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(req)
    try:
        for _ in range(400):
            if resp.exists():
                if resp.is_symlink() or resp.stat().st_size > 40000000:
                    raise ValueError("Invalid runtime response")
                result = json.loads(resp.read_bytes())
                if not result["ok"]:
                    raise ValueError(result["error"])
                return result["response"]
            time.sleep(0.15)
        raise OSError("Runtime did not answer")
    finally:
        req.unlink(missing_ok=True)
        resp.unlink(missing_ok=True)


def output(*cmd):
    return (
        subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=HOME,
            timeout=18,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=True,
        )
        .stdout.decode("utf-8", "replace")
        .strip()
    )


def desktop():
    u = ctypes.windll.user32
    u.OpenInputDesktop.restype = ctypes.c_void_p
    h = u.OpenInputDesktop(0, False, 1)
    if h:
        u.CloseDesktop(ctypes.c_void_p(h))
    return bool(h)


def claude_models(path):
    """Read the installed CLI's picker without submitting a conversation."""
    request = dict(type="control_request", request_id="catalog",
                   request=dict(subtype="initialize"))
    with tempfile.TemporaryDirectory() as folder:
        result = subprocess.run(
            [path, "-p", "--input-format", "stream-json", "--output-format",
             "stream-json", "--verbose", "--tools", "", "--no-session-persistence",
             "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
             "--setting-sources", "", "--disable-slash-commands"],
            input=(json.dumps(request) + "\n").encode(),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=folder,
            timeout=18, creationflags=subprocess.CREATE_NO_WINDOW, check=True,
        )
    models = {}
    for line in result.stdout.splitlines():
        if not line.startswith(b"{"):
            continue
        msg = json.loads(line)
        reply = msg.get("response") or {}
        if msg.get("type") != "control_response" or reply.get("request_id") != "catalog":
            continue
        for item in (reply.get("response") or {}).get("models", []):
            value = item.get("value", "")
            match = re.fullmatch(
                r"(Opus|Sonnet|Haiku|Fable) (\d+(?:\.\d+){0,2})",
                item.get("displayName", ""),
            )
            if not match:
                continue
            family = match[1].lower()
            mid = "claude-" + family + "-" + match[2].replace(".", "-")
            if value == family:
                value = mid
            elif not re.fullmatch(re.escape(mid) + r"(?:-\d{8})?", value):
                continue
            levels = item.get("supportedEffortLevels") or []
            models[value] = [v for v in engines.LEVELS["Claude Code CLI"] if v in levels]
    return models


def local_qwen():
    import http.client
    models={}
    for port in (18080,11434):
        connection=http.client.HTTPConnection("127.0.0.1",port,timeout=2)
        try:
            connection.request("GET","/v1/models")
            response=connection.getresponse()
            if response.status==200:
                for item in json.loads(response.read(1<<20))["data"]:
                    mid=item["id"]
                    if port==18080 and mid=="qwen4-local":
                        models["Qwen4 35B-A3B"]=[]
                    elif port==11434 and mid.lower().startswith("qwen"):
                        models[mid]=[]
        except (OSError, http.client.HTTPException,ValueError,TypeError,KeyError):
            pass
        finally:
            connection.close()
    return models


def discover():
    catalog = {}
    for name, path in engines.discover().items():
        if name not in ("Codex CLI", "Claude Code CLI","Qwen CLI"):
            continue
        try:
            command=[shutil.which("node"),path] if path.endswith(".js") else [path]
            version = re.search(r"\d+\.\d+\.\d+[\w.-]*", output(*command, "--version"))[0]
            models = {}
            if name=="Qwen CLI":
                if version=="0.30.8":
                    models=local_qwen()
            elif name == "Codex CLI":
                data = json.loads(output(path, "debug", "models"))
                for v in data["models"]:
                    if v["visibility"] == "list":
                        models[v["slug"]] = [
                            i["effort"]
                            for i in v["supported_reasoning_levels"]
                            if i["effort"] in engines.LEVELS[name]
                        ]
            else:
                try:
                    models = claude_models(path)
                except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError) as exc:
                    logging.warning("Claude picker: %s", type(exc).__name__)
                if not models and "--model" in output(path, "--help"):
                    models = {"default": []}
            if models:
                catalog[name] = dict(version=version, models=models)
        except Exception as exc:
            logging.warning("%s catalog: %s", name, type(exc).__name__)
    info = dict(
        catalog=catalog,
        tools=list(catalog),
        companion=VERSION,
        cpu=os.cpu_count(),
        git=bool(shutil.which("git")),
    )
    try:
        mem = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(mem)):
            info["memory"] = round(mem.value / 1048576)
        info["dotnet"] = output("dotnet.exe", "--version")
        info["wpf"] = "Microsoft.WindowsDesktop.App" in output(
            "dotnet.exe", "--list-runtimes"
        )
    except (OSError, subprocess.SubprocessError):
        pass
    return info


class Child:
    def __init__(self, folder, aid):
        self.folder, self.aid = folder, aid
        self.stop = threading.Event()

    def call(self, op, **data):
        if self.stop.is_set():
            raise PermissionError
        return exchange(self.folder, dict(agent=self.aid, op=op, data=data))


def workspace_status(rows):
    from v2.worktrees import git
    reported = {}
    for aid, project, folder in rows:
        tree = Path(folder)
        if not project or not tree.resolve().is_relative_to(HOME / "sessions" / "work"):
            continue
        status = dict(path=str(tree), ready=False)
        try:
            if (tree / ".git").is_file():
                status.update(revision=git(tree, "rev-parse", "HEAD"), ready=True)
        except (OSError, ValueError) as exc:
            status["error"] = type(exc).__name__
        reported.setdefault(aid, {})[project] = status
    return reported


class Switch(Exception):
    """The signed-in parent can now launch the selected release."""


def update_file():
    return HOME / "desktop-update.json"


def read_update():
    path=update_file()
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}


def record(data):
    f=update_file()
    tmp=f.with_name("desktop-update."+uuid.uuid4().hex+".tmp")
    tmp.write_text(json.dumps(data),encoding="utf8")
    tmp.replace(f)


def executable(pair):
    if not pair:
        return Path(os.environ.get("MAESTRO_BASE_PYTHON",sys.executable)), SOURCE if BACKGROUND else HOME
    root=HOME/"releases"/pair["digest"]
    releases.installed_pair(root,pair["target"],pair["digest"])
    exe=HOME/"environments"/pair["digest"]/"Scripts"/"python.exe" if pair["isolated"] else Path(os.environ.get("MAESTRO_BASE_PYTHON",sys.executable))
    return exe,root


def prepare(update):
    path=releases.stage_pair(HOME/"releases",update["files"],update["target"],update["digest"])
    dependencies=(path/"requirements.txt").read_text(encoding="utf8")
    if not all(re.fullmatch(r"[A-Za-z0-9._-]+==[A-Za-z0-9._+-]+",v.strip())
               for v in dependencies.splitlines() if v.strip()):
        raise ValueError("Unpinned dependency")
    pair={k:update[k] for k in ("id","target","digest")}
    pair["isolated"]=dependencies!=((SOURCE if BACKGROUND else HOME)/"requirements.txt").read_text(encoding="utf8")
    exe,src=executable(pair)
    if pair["isolated"]:
        env=exe.parents[1]
        if env.resolve()!=env:
            raise ValueError("Unexpected dependency directory.")
        subprocess.run([sys.executable,"-I","-m","venv",str(env)],check=True,timeout=120,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        subprocess.run([str(exe),"-I","-m","pip","--isolated","install","--disable-pip-version-check",
                        "--only-binary=:all:","--no-input","-r",str(path/"requirements.txt")],
                       cwd=path,check=True,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
    test=("import importlib.metadata as md, pathlib, claude_agent_sdk, releases, worker; "
          "from v2.host import Host; from v2.desktop import Companion; "
          "requirements=pathlib.Path('requirements.txt').read_text().splitlines(); "
          "assert all(md.version(k)==v for k,v in (line.split('==') for line in requirements if line.strip())); "
          "releases.verify_host(); releases.published()")
    subprocess.run([str(exe),"-B","-c",test],cwd=src,check=True,timeout=60,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    return pair


def restore_previous(state):
    record(dict(active=state.get("previous"),failed=state["active"]["id"]))


def supervise(service):
    # A second sign-in shortcut must never interpret the existing child's
    # instance lock as a failed trial and roll back a healthy release.
    import msvcrt
    with open(HOME / "launcher.lock","a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return 0
        return supervise_child(service)


def supervise_child(service):
    # Never launch a program from the shared transport folder. State and worktrees
    # belong to the interactive account and are never bundled into the release.
    while True:
        state=read_update()
        active=state.get("active")
        try:
            python,src=executable(active)
            env=dict(os.environ,MAESTRO_COMPANION_HOME=str(HOME),MAESTRO_BASE_PYTHON=sys.executable)
            code=subprocess.call([str(python),"-B",str(src/"companion.py"),service,"--child"],cwd=src,env=env,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        except (ValueError, OSError):
            code=1
        if code==42:
            continue
        if code and active and "previous" in state:
            restore_previous(state)
            continue
        return code


def occupied(manager):
    return any(r.state in ("Working","Starting","Waiting on owner") or r.active for r in manager.rooms.values())


async def update_desktop(update,manager,local):
    if not update or occupied(manager):
        return
    action=update.get("action")
    if action=="prepare":
        try:
            pair=await asyncio.to_thread(prepare,update)
            local.update(prepared=pair)
            local.pop("failed",None)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            logging.warning("Desktop staging failed (%s)",type(exc).__name__)
            local["failed"]=update["id"]
        record(local)
    elif action=="activate":
        pair=local.get("prepared") or {}
        if pair.get("id")!=update["id"] or pair.get("digest")!=update["digest"]:
            local["failed"]=update["id"]
            record(local)
            return
        record(dict(active=pair,previous=local.get("active")))
        raise Switch
    elif action=="rollback" and (local.get("active") or {}).get("id")==update["id"]:
        restore_previous(local)
        raise Switch


async def presence(folder, manager, ready, connected, service):
    """Keep machine discovery and agent health independent of chat traffic."""
    pool = {}
    due = 0
    task = None
    receipt = {}
    try:
        while True:
            try:
                if task and task.done():
                    receipt = task.result()
                    task = None
                    if receipt.get("after"):
                        due = 0
                if desktop_only(service) and not occupied(manager):
                    raise Switch
                if time.monotonic() >= due or getattr(manager, "refresh_providers", False):
                    manager.refresh_providers = False
                    info = await asyncio.to_thread(discover)
                    due = time.monotonic() + 300
                reported = await asyncio.to_thread(workspace_status, [
                    (s.spec.agent_id, s.spec.project, s.spec.cwd) for s in manager.rooms.values()])
                local=read_update()
                interactive = interactive_status(folder.parent / "interactive") if BACKGROUND else {}
                data = dict(info, desktop=bool(interactive) if BACKGROUND else desktop(),
                            execution="service" if BACKGROUND else "desktop",
                            interactive_version=interactive.get("version",""),
                            workspaces=reported,updater=1,busy=occupied(manager) or task is not None,
                            maintenance_version=1,maintenance=receipt,
                            ready=ready.is_set() and connected.is_set(),
                            prepared=(local.get("prepared") or {}).get("id",""),
                            active=(local.get("active") or {}).get("id",""),failed=local.get("failed",""))
                reply = await asyncio.to_thread(exchange, folder, dict(op="presence", data=data))
                receipt = {}
                command = reply.get("maintenance")
                if command and not task:
                    if command["action"] == "maintain" and occupied(manager):
                        receipt = dict(id=command["id"], status="failed")
                    else:
                        task = asyncio.create_task(asyncio.to_thread(worker.perform_maintenance, HOME, command))
                if BACKGROUND and data["ready"] and not (HOME/"connected.json").exists():
                    relay.put(HOME/"connected.json",dict(version=VERSION,at=time.time()))
                if not task:
                    await update_desktop(reply.get("update"),manager,local)
                if "idle_minutes" in reply:
                    manager.apply_idle(reply["idle_minutes"])
                members = {aid for aid in reply["members"] if relay.valid_id(aid)}
                for aid, (client, thread) in list(pool.items()):
                    if aid not in members:
                        client.stop.set()
                    if not thread.is_alive():
                        pool.pop(aid)
                for aid in members - pool.keys():
                    client = Child(folder, aid)
                    cfg = dict(service="Maestro Runtime" if BACKGROUND else "Maestro Desktop Companion", _sessions=True)
                    thread = threading.Thread(target=worker.serve,
                                              args=(client, cfg, client.stop), daemon=True)
                    pool[aid] = (client, thread)
                    thread.start()
            except Switch:
                raise
            except Exception as exc:
                logging.warning("Presence unavailable (%s)", type(exc).__name__)
            await asyncio.sleep(6)
    finally:
        if task:
            await task
        for client, _ in pool.values():
            client.stop.set()


async def sessions(folder, service):
    from v2.desktop import Companion
    from v2.host import Host

    async def upstream(payload):
        return await companion.request(payload)

    async def command(data):
        await ready.wait()
        if data.get("action") == "desktop_status":
            current = interactive_status(folder.parent / "interactive") if BACKGROUND else {}
            if not current:
                return {"available":False}
            return dict(available=True, **{k:current[k] for k in ("width","height","displays")
                       if type(current.get(k)) is int and 0 < current[k] <= 100000})
        return await host.command(data)

    ready = asyncio.Event()
    async def shutdown():
        while not (HOME / "runtime.stop").exists():
            await asyncio.sleep(.5)
        raise Switch

    host = Host(HOME / "sessions", upstream, catalog=discover)
    companion = Companion(folder, host.manager, command)
    try:
        async with asyncio.TaskGroup() as tasks:
            if BACKGROUND:
                tasks.create_task(shutdown())
            if folder.name != "MaestroMachines-MaestroPeer":
                tasks.create_task(presence(folder, host.manager, ready, companion.online, service))
            tasks.create_task(companion.run())
            await companion.online.wait()
            await host.start()
            ready.set()
    finally:
        await companion.close()
        await host.close()


def serve(service):
    import msvcrt

    if service != "MaestroPeer" and not re.fullmatch("MaestroRuntime-[a-f0-9]{12}", service):
        raise ValueError("Select a paired service")
    folder = (install_root(service) / "link" if BACKGROUND else
              Path(os.environ["ProgramData"]) / ("MaestroMachines-" + service))
    if folder.resolve() != folder or not folder.is_dir():
        raise ValueError("Missing exchange folder")
    if sys.stdout is None:
        sys.stdout = sys.stderr = open(os.devnull, "w")
    logging.basicConfig(
        handlers=[
            RotatingFileHandler(HOME / "companion.log", maxBytes=160000, backupCount=1)
        ],
        level=logging.INFO,
    )
    mutex = open(HOME / "instance.lock", "a+b")
    mutex.seek(0)
    msvcrt.locking(mutex.fileno(), msvcrt.LK_NBLCK, 1)
    if desktop_only(service):
        return desktop_helper(service)
    candidates = list(
        (Path(os.environ["APPDATA"]) / "npm/node_modules/@openai/codex").glob(
            "node_modules/@openai/codex-win32-x64/vendor/*/bin/codex.exe"
        )
    )
    if candidates:
        os.environ["PATH"] = str(candidates[0].parent) + os.pathsep + os.environ["PATH"]
    worker.restore_tools(HOME)
    code=0
    try:
        engines.run_background(sessions(folder, service))
    except* Switch:
        code=42
    return code


if __name__ == "__main__":
    if len(sys.argv)==2 and sys.argv[1]!="MaestroPeer":
        sys.exit(supervise(sys.argv[1]))
    sys.exit(serve(sys.argv[1]))
