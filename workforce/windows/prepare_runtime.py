"""Stage the Windows Runtime under the desktop owner. No elevation or provider credentials."""
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys

SOURCE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SOURCE))
import releases


def relative_copy(source, target):
    if source.is_symlink() or source.is_junction():
        raise ValueError("Remove links from the migration input first.")
    if source.is_dir():
        target.mkdir(parents=True,exist_ok=True)
        for item in source.iterdir():
            relative_copy(item,target/item.name)
    else:
        target.parent.mkdir(parents=True,exist_ok=True)
        try:
            shutil.copy2(source,target)
        except FileNotFoundError as exc:
            raise ValueError(f"Snapshot input missing at {source.name} ({len(str(source))} to {len(str(target))} characters)") from exc


def snapshot(old, target, final, cancelled=()):
    from claude_agent_sdk import get_session_messages
    original=old/"sessions"
    destination=target/"sessions"
    destination.mkdir(parents=True)
    proof=dict(sessions=0,messages=0)
    for child in original.iterdir():
        if child.name not in ("host.db","host.db-wal","host.db-shm"):
            source=Path(chr(92)*2+"?"+chr(92)+str(child.absolute())) if os.name=="nt" else child
            relative_copy(source,destination/child.name)
    src=sqlite3.connect((original/"host.db").as_uri()+"?mode=ro",uri=True)
    dst=sqlite3.connect(destination/"host.db")
    try:
        if src.execute("select 1 from bindings where state in ('Working','Starting','Waiting on owner')").fetchone():
            raise ValueError("Let active turns finish first.")
        src.backup(dst)
        pending={row[0] for row in dst.execute("select id from deliveries where status='queued'")}
        if pending!=set(cancelled) or dst.execute("select 1 from deliveries where status='sending'").fetchone():
            raise ValueError("Check unfinished deliveries before migration.")
        # The operator supplies exact IDs confirmed stopped by the Workforce Server.
        dst.executemany("update deliveries set status='cancelled' where id=? and status='queued'",[(i,) for i in pending])
        proof["cancelled"]=len(pending)
        for sid,folder,provider,thread,closed in dst.execute(
                "select id,folder,provider,thread,closed from bindings").fetchall():
            if not re.fullmatch(r"[a-zA-Z0-9_-]+",sid):
                raise ValueError("Invalid session identifier.")
            path=Path(folder)
            relative=path.resolve().relative_to(original.resolve())
            new=final/"sessions"/relative
            dst.execute("update bindings set folder=? where id=?",(str(new),sid))
            if closed is None:
                proof["sessions"]+=1
            if not thread:
                continue
            if not re.fullmatch(r"[A-Za-z0-9_-]+",thread):
                raise ValueError("Invalid provider session identifier.")
            if provider=="claude":
                key=lambda p:re.sub("[^A-Za-z0-9]","-",str(p))
                folder=Path.home()/".claude/projects"/key(path)
                out=target/".claude/projects"/key(new)
                if closed is None:
                    rows=get_session_messages(thread,directory=str(path))
                    if not rows:
                        raise ValueError("No saved Claude history. Original session retained.")
                    proof["messages"]+=len(rows)
                for part in [thread+".jsonl",thread]:
                    if (folder/part).exists():
                        relative_copy(folder/part,out/part)
            elif provider=="codex":
                directory=Path.home()/".codex/sessions"
                found=list(directory.rglob("rollout-*-"+thread+".jsonl"))
                if len(found)!=1:
                    raise ValueError("Verify the saved Codex session before switching.")
                relative_copy(found[0],target/".codex/sessions"/found[0].relative_to(directory))
            elif closed is None:
                raise ValueError("Check other provider sessions before switching.")
        dst.commit()
        if dst.execute("pragma quick_check").fetchone()[0]!="ok":
            raise ValueError("Snapshot check failed.")
    finally:
        dst.close()
        src.close()
    # Rewrite only Git's link metadata in the copy. Never alter a tracked file.
    for link in [*destination.glob("work/*/*/.git"),*destination.glob("repositories/*/worktrees/*/gitdir")]:
        if not link.is_file():
            continue
        data=link.read_text(encoding="utf8")
        updated=data.replace(original.as_posix(),(final/"sessions").as_posix()).replace(str(original),str(final/"sessions"))
        if updated==data and original!=final/"sessions":
            raise ValueError("Unknown worktree link format.")
        # Git for Windows hides .git files. Reopen the copy without CREATE_ALWAYS.
        with link.open("r+b") as stream:
            stream.write(updated.encode())
            stream.truncate()
    return proof


def build(stage,service,old,cancelled=()):
    if stage.exists() or not re.fullmatch("MaestroRuntime-[a-f0-9]{12}",service):
        raise ValueError("Choose a new staging directory and a paired machine.")
    install=Path(os.environ["ProgramFiles"])/service.replace("MaestroRuntime-","MaestroExec-")
    if install.exists() and (not (install/"result.txt").is_file() or (install/"enabled").exists() or not (install/"result.txt").read_text(encoding="utf-8-sig").startswith("Failed while switching")):
        raise ValueError("Runtime account already provisioned.")
    stage.mkdir()
    # Long nested Git and browser test paths can exceed MAX_PATH in CopyFile2.
    extended=lambda p: Path(chr(92)*2+"?"+chr(92)+str(p.absolute())) if os.name=="nt" else p
    proof=snapshot(old,extended(stage)/"state",install/"state",cancelled)
    for name,content in releases.paired_payload().items():
        dest=stage/"app"/name
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.write_bytes(content.encode())
    relative_copy(SOURCE/"windows/runtime_service.py",stage/"runtime_service.py")
    base=Path(sys.base_prefix)
    for item in base.iterdir():
        if item.name=="DLLs" or item.suffix.lower()==".dll" or item.name=="python.exe":
            relative_copy(item,stage/"python"/item.name)
    for item in (base/"Lib").iterdir():
        if item.name not in ("site-packages","__pycache__","test","tests","idlelib","tkinter"):
            relative_copy(item,stage/"python/Lib"/item.name)
    relative_copy(Path(sys.prefix)/"Lib/site-packages",stage/"python/Lib/site-packages")
    relative_copy(Path(shutil.which("claude.exe")),stage/"bin/claude.exe")
    platform=Path(os.environ["APPDATA"])/"npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc"
    relative_copy(platform/"bin",stage/"bin")
    for item in platform.glob("*/rg.exe"):
        relative_copy(item,stage/"bin/rg.exe")
    proof["version"]=releases.VERSION
    (stage/"proof.json").write_text(json.dumps(proof),encoding="utf8")
    print("Staged",proof)


if __name__=="__main__":
    build(Path(sys.argv[1]),sys.argv[2],Path(sys.argv[3]),sys.argv[4:])
