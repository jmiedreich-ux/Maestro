"""Windows Service Control Manager entry point for one paired machine.

The paired service owns transport and updates. A separate Runtime service
account hosts CLI sessions without access to this service's pairing key.
"""

import ctypes as C
from ctypes import wintypes as W
import json, logging, logging.handlers, os, sys, threading
from pathlib import Path
from worker import Client
from supervisor import supervise

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STOP = threading.Event()
NAME = ROOT.name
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
        os.chdir(DATA)
        logging.basicConfig(
            level=logging.INFO,
            handlers=[
                logging.handlers.RotatingFileHandler(
                    DATA / "service.log", maxBytes=512000, backupCount=2
                )
            ],
            format="%(asctime)s %(levelname)s %(message)s",
        )
        cfg = json.loads((ROOT / "runtime.json").read_text(encoding="utf-8-sig"))
        key = (ROOT / "binding.key").read_text(encoding="ascii").strip()
        client = Client(cfg["server"], key, cfg["certificate"])
        status(4)
        logging.info("Service online")
        supervise(client, STOP)
    except Exception as exc:
        logging.error(
            "Runtime stopped (%s). Check configuration and pairing.", type(exc).__name__
        )
        error = 1064
    finally:
        logging.info("Service stopped")
        status(1, error)


if __name__ == "__main__":
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = sys.stdout
    table = (Entry * 2)(Entry(NAME, service_main), Entry())
    if not dispatcher(table):
        raise C.WinError(C.get_last_error())
