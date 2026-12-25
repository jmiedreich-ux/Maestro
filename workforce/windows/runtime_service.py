"""Windows Runtime session service. Runs under its own unprivileged virtual account."""
import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
NAME = ROOT.name
PAIR = NAME.replace("MaestroExec-", "MaestroRuntime-")
HOME = ROOT / "state"
STOP = threading.Event()


def environment():
    for name in ("tmp", "local", "roaming", ".claude", ".codex"):
        (HOME / name).mkdir(exist_ok=True)
    os.environ.update(
        MAESTRO_SESSION_SERVICE="1", MAESTRO_COMPANION_HOME=str(HOME),
        MAESTRO_BASE_PYTHON=sys.executable, MAESTRO_CLI_BIN=str(ROOT/"bin"),
        USERPROFILE=str(HOME), HOME=str(HOME), TEMP=str(HOME/"tmp"), TMP=str(HOME/"tmp"),
        APPDATA=str(HOME/"roaming"), LOCALAPPDATA=str(HOME/"local"),
        CODEX_HOME=str(HOME/".codex"), CLAUDE_CONFIG_DIR=str(HOME/".claude"),
        PATH=os.pathsep.join([str(ROOT/"bin"), str(ROOT/"python"),
             str(Path(os.environ["ProgramFiles"])/"Git"/"cmd"), os.environ["PATH"]]),
    )
    os.chdir(HOME)
    sys.path.insert(0, str(ROOT/"app"))


def verify():
    import sqlite3
    import claude_agent_sdk as sdk
    import engines
    from v2.worktrees import git
    import releases
    releases.verify_host()
    releases.published()
    tools = engines.discover()
    result = {"version":releases.VERSION, "sessions":0, "messages":0}
    for name in ("Claude Code CLI", "Codex CLI"):
        path = Path(tools[name])
        if path.parent != ROOT/"bin":
            raise RuntimeError("Unexpected provider installation.")
        subprocess.run([str(path), "--version"], check=True, timeout=25,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    db = sqlite3.connect((HOME/"sessions/host.db").as_uri()+"?mode=ro",uri=True)
    try:
        if db.execute("pragma quick_check").fetchone()[0] != "ok":
            raise ValueError("Session database integrity check failed.")
        for folder,provider,thread in db.execute("SELECT folder,provider,thread FROM bindings WHERE closed IS NULL"):
            tree=Path(folder)
            if not tree.resolve().is_relative_to(HOME/"sessions/work") or not tree.is_dir():
                raise ValueError("Missing workspace.")
            if (tree/".git").is_file():
                # Setup copied this checkout as an administrator. Trust just this verified folder.
                git(HOME,"config","--global","--add","safe.directory",tree.as_posix())
                cache=HOME/"sessions/repositories"/tree.name
                if cache.is_dir() and cache.resolve()==cache:
                    git(HOME,"config","--global","--add","safe.directory",cache.as_posix())
                if Path(git(tree,"rev-parse","--show-toplevel")).resolve()!=tree:
                    raise ValueError("Git checkout mismatch.")
                git(tree,"status","--porcelain")
            if provider=="claude" and thread:
                records=sdk.get_session_messages(thread,directory=str(tree))
                if not records or any(m.session_id!=thread for m in records):
                    raise ValueError("Claude transcript mismatch.")
                result["messages"]+=len(records)
            result["sessions"]+=1
    finally:
        db.close()
    return result


def serve():
    environment()
    import companion
    marker=HOME/"runtime.stop"
    marker.unlink(missing_ok=True)
    (HOME/"connected.json").unlink(missing_ok=True)
    # Test the copy in the actual Windows service account before taking the live link.
    if not (ROOT/"enabled").is_file():
        proof=verify()
        (HOME/"checked.json").write_text(json.dumps(proof),encoding="utf8")
        while not (ROOT/"enabled").is_file():
            if STOP.wait(.3):
                return
    while not STOP.is_set():
        state=companion.read_update()
        pair=state.get("active")
        exe,src=companion.executable(pair)
        with subprocess.Popen([str(exe),"-I","-B",str(src/"companion.py"),PAIR,"--child"],
                cwd=src,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW) as child:
            while child.poll() is None:
                if STOP.wait(.4):
                    marker.touch()
                    try:
                        child.wait(20)
                    except subprocess.TimeoutExpired:
                        child.terminate()
                    return
            if child.returncode==42:
                continue
            if child.returncode and pair and "previous" in state:
                companion.restore_previous(state)
                continue
            raise RuntimeError("Runtime session host stopped.")


def main():
    api=C.WinDLL("advapi32",use_last_error=True)
    callback=C.WINFUNCTYPE(None,W.DWORD,C.POINTER(W.LPWSTR))
    control=C.WINFUNCTYPE(None,W.DWORD)
    class Entry(C.Structure):
        _fields_=[("name",W.LPWSTR),("main",callback)]
    register=api.RegisterServiceCtrlHandlerW
    register.argtypes=[W.LPCWSTR,control]
    register.restype=W.HANDLE
    report=api.SetServiceStatus
    report.argtypes=[W.HANDLE,C.POINTER(W.DWORD)]
    handle=None
    def status(code,error=0):
        report(handle,(W.DWORD*7)(16,code,5 if code==4 else 0,error,0,0,30000))
    @control
    def handler(code):
        if code in (1,5):
            status(3)
            STOP.set()
    @callback
    def start(argc,argv):
        nonlocal handle
        handle=register(NAME,handler)
        if not handle:
            return
        status(4)
        try:
            serve()
        except Exception as error:
            import traceback
            frame=traceback.extract_tb(error.__traceback__)[-1]
            (HOME/"failed.txt").write_text(f"{type(error).__name__} in {Path(frame.filename).name} line {frame.lineno}",encoding="utf8")
            status(1,1064)
            return
        status(1)
    if not api.StartServiceCtrlDispatcherW((Entry*2)(Entry(NAME,start),Entry())):
        raise C.WinError(C.get_last_error())


if __name__=="__main__":
    main()
