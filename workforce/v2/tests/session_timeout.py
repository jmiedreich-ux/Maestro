"""Run with python -m v2.tests.session_timeout /path/to/sessions/host.db.

Use two saved agent bindings on a disposable copy. No model calls or messages.
"""
import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

from v2.base import SessionSpec
from v2.manager import Manager


async def check(source):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as live, \
                closing(sqlite3.connect(root / "host.db")) as copy:
            live.backup(copy)
        manager = Manager(root, None)
        try:
            rows = manager.db.execute("SELECT * FROM bindings WHERE closed IS NULL AND thread != ''")
            saved = {row["agent"]: row for row in rows}
            if len(saved) < 2:
                raise ValueError("Select a session database with two different agents.")
            timed, kept = [manager.session(SessionSpec(
                r["id"], r["agent"], r["room"], host=r["host"], cwd=Path(r["folder"]),
                provider=r["provider"])) for r in list(saved.values())[:2]]
            timed.transition("Idle")
            kept.transition("Idle")
            old = kept.timer
            manager.apply_idle({"default": 30, kept.spec.agent_id: 0})
            assert kept.timer is None and old.cancelled()
            await kept.sleep(old)
            assert kept.state == "Idle"
            assert timed.timer.when() - timed.idle_since == 1800
            clock = timed.idle_since
            policy = {"default": 1, kept.spec.agent_id: 0}
            manager.apply_idle(policy)
            assert timed.timer.when() == clock + 60
            stale = timed.timer
            timed.transition("Working")
            await timed.sleep(stale)
            assert timed.state == "Working" and timed.timer is None
            timed.transition("Waiting on owner")
            assert timed.timer is None
            timed.transition("Idle")
            start = time.monotonic()
            while time.monotonic() - start < 65 and timed.state == "Idle":
                manager.apply_idle(policy)
                await asyncio.sleep(1)
            assert timed.state == "Asleep" and kept.state == "Idle" and not kept.timer
            manager.apply_idle({"default": 30})
            assert kept.timer.when() == kept.idle_since + 1800
            print("PASS idle deadlines, overrides, active work, decisions and inheritance")
        finally:
            await manager.close()


if __name__ == "__main__":
    asyncio.run(check(Path(sys.argv[1])))
