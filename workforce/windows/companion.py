"""Windows user-session companion for one service. No pairing secrets or listener."""

import asyncio, os, sys, json, time, tempfile, threading, subprocess, shutil, uuid, re, ctypes, logging
from pathlib import Path
from logging.handlers import RotatingFileHandler

HOME = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME))
import worker, relay, engines, releases

VERSION = releases.VERSION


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


async def presence(folder, manager):
    """Keep machine discovery and agent health independent of chat traffic."""
    pool = {}
    due = 0
    try:
        while True:
            try:
                if time.monotonic() >= due:
                    info = await asyncio.to_thread(discover)
                    due = time.monotonic() + 300
                reported = await asyncio.to_thread(workspace_status, [
                    (s.spec.agent_id, s.spec.project, s.spec.cwd) for s in manager.rooms.values()])
                data = dict(info, desktop=desktop(), workspaces=reported)
                reply = await asyncio.to_thread(exchange, folder, dict(op="presence", data=data))
                members = {aid for aid in reply["members"] if relay.valid_id(aid)}
                for aid, (client, thread) in list(pool.items()):
                    if aid not in members:
                        client.stop.set()
                    if not thread.is_alive():
                        pool.pop(aid)
                for aid in members - pool.keys():
                    client = Child(folder, aid)
                    cfg = dict(service="Maestro Desktop Companion", _sessions=True)
                    thread = threading.Thread(target=worker.serve,
                                              args=(client, cfg, client.stop), daemon=True)
                    pool[aid] = (client, thread)
                    thread.start()
            except Exception as exc:
                logging.warning("Presence unavailable (%s)", type(exc).__name__)
            await asyncio.sleep(6)
    finally:
        for client, _ in pool.values():
            client.stop.set()


async def sessions(folder):
    from v2.desktop import Companion
    from v2.host import Host

    async def upstream(payload):
        return await companion.request(payload)

    async def command(data):
        await ready.wait()
        return await host.command(data)

    ready = asyncio.Event()
    host = Host(HOME / "sessions", upstream, catalog=discover)
    companion = Companion(folder, host.manager, command)
    try:
        async with asyncio.TaskGroup() as tasks:
            if folder.name != "MaestroMachines-MaestroPeer":
                tasks.create_task(presence(folder, host.manager))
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
    folder = Path(os.environ["ProgramData"]) / ("MaestroMachines-" + service)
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
    candidates = list(
        (Path(os.environ["APPDATA"]) / "npm/node_modules/@openai/codex").glob(
            "node_modules/@openai/codex-win32-x64/vendor/*/bin/codex.exe"
        )
    )
    if candidates:
        os.environ["PATH"] = str(candidates[0].parent) + os.pathsep + os.environ["PATH"]
    asyncio.run(sessions(folder))


if __name__ == "__main__":
    serve(sys.argv[1])
