"""SCM entry point and installer for a single paired Windows workforce node."""

import asyncio
import ctypes as C
import json
import os
import subprocess
import sys
import threading
import time
from argparse import Namespace
from ctypes import wintypes as W
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from network.__main__ import run
from network.transport import load

NAME = "MaestroPeer"
ACCOUNT = "NT SERVICE\\" + NAME
HOME = Path(os.environ["ProgramFiles"]) / NAME
STOP = threading.Event()
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"


def tool(name, *args):
    subprocess.run([str(SYSTEM / (name + ".exe")), *args], check=True)


def sc(*args):
    tool("sc", *args)


def install():
    if not C.windll.shell32.IsUserAnAdmin():
        raise SystemExit("Open an elevated terminal first.")
    programs = Path(os.environ["ProgramFiles"]).resolve()
    if not all(
        Path(f).resolve().is_relative_to(programs)
        for f in (ROOT, sys.executable, sys.base_prefix)
    ):
        raise SystemExit(
            "Install Python, the virtual environment and workforce under Program Files first."
        )
    load()
    HOME.mkdir()
    created = False
    try:
        tool(
            "icacls",
            HOME,
            "/inheritance:r",
            "/grant:r",
            "*S-1-5-18:(OI)(CI)F",
            "*S-1-5-32-544:(OI)(CI)F",
        )
        ice = os.environ.get("MAESTRO_ICE_SERVERS", "[]")
        asyncio.run(run(Namespace(home=HOME, command="join", relay_only=False)))
        if json.loads((HOME / "device.json").read_text())["role"] != "worker":
            raise ValueError("The Windows service needs a worker invitation.")
        options = dict(allow_cli="--allow-cli" in sys.argv, ice=ice)
        (HOME / "settings.json").write_text(json.dumps(options))
        binary = subprocess.list2cmdline(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve())]
        )
        sc(
            "create",
            NAME,
            "binPath=",
            binary,
            "start=",
            "auto",
            "obj=",
            ACCOUNT,
            "DisplayName=",
            "Maestro Network Worker",
        )
        created = True
        sc("sidtype", NAME, "unrestricted")
        if options["allow_cli"]:
            from windows.installer import desktop_folder
            desktop_folder(NAME)
        tool("icacls", HOME, "/grant:r", ACCOUNT + ":(OI)(CI)RX")
        work = HOME / "agents"
        work.mkdir()
        tool("icacls", work, "/grant:r", ACCOUNT + ":(OI)(CI)M")
        sc(
            "failure",
            NAME,
            "reset=",
            "86400",
            "actions=",
            "restart/10000/restart/30000/restart/60000",
        )
        sc("start", NAME)
        print("Start requested. Confirm the worker is online under Machines.")
    except BaseException:
        if created:
            subprocess.run([str(SYSTEM / "sc.exe"), "delete", NAME])
        print(
            "Setup failed. Revoke the invitation, then inspect and move the preserved folder",
            HOME,
        )
        raise


async def serve():
    settings = json.loads((HOME / "settings.json").read_text())
    if json.loads((HOME / "device.json").read_text())["role"] != "worker":
        raise PermissionError
    os.environ["MAESTRO_ICE_SERVERS"] = settings["ice"]
    node = asyncio.create_task(
        run(
            Namespace(
                command="node",
                home=HOME,
                allow_cli=settings["allow_cli"],
                relay_only=False,
            )
        )
    )
    while not STOP.is_set() and not node.done():
        await asyncio.sleep(0.25)
    if node.done():
        await node
    node.cancel()
    await asyncio.gather(node, return_exceptions=True)


API = C.WinDLL("advapi32", use_last_error=True)
MAIN = C.WINFUNCTYPE(None, W.DWORD, C.POINTER(W.LPWSTR))
HANDLER = C.WINFUNCTYPE(None, W.DWORD)


class Entry(C.Structure):
    _fields_ = [("name", W.LPWSTR), ("main", MAIN)]


class Status(C.Structure):
    _fields_ = [
        (k, W.DWORD)
        for k in ("kind", "state", "control", "error", "specific", "progress", "wait")
    ]


def bind(name, args, result):
    f = getattr(API, name)
    f.argtypes = args
    f.restype = result
    return f


dispatcher = bind("StartServiceCtrlDispatcherW", [C.POINTER(Entry)], W.BOOL)
register = bind("RegisterServiceCtrlHandlerW", [W.LPCWSTR, HANDLER], W.HANDLE)
report = bind("SetServiceStatus", [W.HANDLE, C.POINTER(Status)], W.BOOL)


def status(state, error=0):
    global last_status
    last_status = Status(
        16,
        state,
        5 if state == 4 else 0,
        error,
        0,
        1 if state in (2, 3) else 0,
        45000 if state in (2, 3) else 0,
    )
    if not report(handle, C.byref(last_status)):
        raise C.WinError(C.get_last_error())


@HANDLER
def handle_control(code):
    if code in (1, 5):
        STOP.set()
        status(3)
    elif code == 4:
        report(handle, C.byref(last_status))


@MAIN
def service_main(argc, argv):
    global handle
    handle = register(NAME, handle_control)
    if not handle:
        return
    status(2)
    error = 0
    try:
        status(4)
        asyncio.run(serve())
    except Exception as exc:
        error = 1064
        with (HOME / "agents" / "service.log").open("a") as log:
            print(time.time(), type(exc).__name__, file=log)
    finally:
        status(1, error)


if __name__ == "__main__":
    if sys.argv[1:]:
        if sys.argv[1:] not in (["install"], ["install", "--allow-cli"]):
            raise SystemExit("Use install [--allow-cli]")
        install()
    else:
        sys.stdout = sys.stderr = open(os.devnull, "w")
        table = (Entry * 2)(Entry(NAME, service_main), Entry())
        if not dispatcher(table):
            raise C.WinError(C.get_last_error())
