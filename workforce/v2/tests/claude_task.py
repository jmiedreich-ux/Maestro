"""Explicit opt-in. Run one historical private task through the Claude session host."""
import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace

from .benchmark import private_copy, TASKS, run, checkout, score
from ..runtime import Runtime
from network import providers


async def check(args, home):
    name, fix, question = TASKS[0]
    room, store = private_copy(args, home)
    aid = room.split(".")[-1]
    runtime = "Claude Code CLI"
    catalog = providers.host_catalog([runtime])
    with closing(sqlite3.connect(store.path)) as db, db:
        state = json.loads(db.execute("SELECT data FROM state").fetchone()[0])
        member = state["agents"][aid]
        member.update(runtime=runtime, model=args.model, level="high")
        member["control"].update(catalog=catalog, tools=[runtime])
        db.execute("UPDATE state SET data=?", (json.dumps(state),))
    host = Runtime(SimpleNamespace(home=home, store=store, changed=lambda: None))
    store.sessions = host
    await host.start(SimpleNamespace())
    try:
        msg = store.run("post", dict(room=room, text=question))
        info = store.run("v2_input", dict(room=room, id=msg["id"]))
        assert not info["history"] and info["provider"] == "claude"
        cwd = host.spec(room, info).cwd
        checkout(args.git, run("git", "--git-dir", str(args.git), "rev-parse", fix+"^").strip(), cwd)
        await host.status(room, [msg["id"]], "waiting")
        await host.deliver(room, msg["id"])
        while True:
            rows = store.run("history", dict(room=room))["messages"]
            if rows[-1].get("reply_to") == msg["id"]:
                passed = score(name, cwd, rows[-1]["text"])
                print("Historical check", passed, "Claude", args.model, "reply", rows[-1]["text"][:500])
                assert passed
                break
            if rows[0].get("status") in ("failed","cancelled"):
                raise RuntimeError(rows[0].get("failure","")[:200])
            if await host.store.requests():
                await host.manager.rooms[aid,room].stop()
                raise RuntimeError("Owner input required")
            await asyncio.sleep(.25)
    finally:
        await host.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--office", required=True, type=Path)
    parser.add_argument("--git", required=True, type=Path)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--run", required=True, action="store_true")
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(check(parser.parse_args(), Path(temp).resolve()))
