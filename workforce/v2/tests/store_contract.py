"""Run from workforce with python -m v2.tests.store_contract --codex /path/to/codex.

Exercise hub persistence with the real Codex CLI and the isolated Responses provider.
No live office, provider account, deployment or external network is needed.
"""
import argparse
import asyncio
from dataclasses import asdict, replace
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from ..manager import Manager
from ..store import Store
from ..codex import Codex
from ..base import SessionSpec
from .standin import Fixture
from .scenarios import scenario


async def pagination():
    """Use the real host journal across session resets, without launching a provider."""
    with TemporaryDirectory() as tmp:
        host = Manager(Path(tmp) / "host", None)
        db = Store(Path(tmp) / "hub")
        spec = SessionSpec("", "adapter", "dm.all.adapter", cwd=Path(tmp))
        try:
            for reset in (False, True, True):
                sid = await db.ensure(spec, reset=reset)
                room = host.session(replace(spec, session_id=sid), reset=reset)
                await room.close()
                await db.ingest([asdict(e) for e in host.pending(sid)])
            expected = await db.replay(spec.room_id, {})
            assert len({e["session"] for e in expected if e["seq"] == 1}) == 3
            cursor, found = None, []
            for _ in range(len(expected)):
                row, = await db.page(spec.room_id, cursor, limit=1)
                found.insert(0, row)
                cursor = db.page_cursor(row)
            assert found == expected and not await db.page(spec.room_id, cursor)
            for room_id, key in (("another.room", cursor), (spec.room_id, "1")):
                try:
                    await db.page(room_id, key)
                except ValueError:
                    continue
                raise AssertionError("Invalid history cursor accepted")
        finally:
            await host.close()
            await db.close()


async def check(executable, box):
    await pagination()
    box.server.script = scenario
    host = Manager(box.root / "host", lambda _: Codex(executable, box.root / "log", box.env), 0)
    folder = box.root / "hub"
    spec = SessionSpec("", "adapter", "dm.all.adapter", cwd=box.cwd, host="local",
                       permission="on-request", model="gpt-5.4", effort="medium", project="adapter")
    posts = []

    async def post(event):
        posts.append(event)

    async def disconnected(_):
        raise ConnectionError("Simulate an interrupted room write after the durable commit")

    db = Store(folder, disconnected)
    try:
        spec.session_id = sid = await db.ensure(spec)
        assert await db.ensure(spec) == sid and await db.room_for(sid) == spec.room_id
        room = host.session(spec)
        await room.deliver("Stream a command", "stream")
        batch = []

        async def collect(end):
            async with asyncio.timeout(60):
                while True:
                    event = await host.events.get()
                    batch.append(asdict(event))
                    if event.type == end:
                        return event
                    if event.type in ("turn.failed", "request.opened"):
                        raise AssertionError(event)

        completed = await collect("turn.completed")
        await db.bind(sid, room.spec.provider_session_id, room.adapter.instruction_sources)
        try:
            await db.ingest([*batch, dict(batch[-1], room="another.room")])
        except ValueError:
            pass
        else:
            raise AssertionError("Wrong room was accepted")
        assert not await db.page(spec.room_id)
        try:
            await db.ingest(batch)
        except ConnectionError:
            pass
        else:
            raise AssertionError("No final room post")
        await db.close()
        db = Store(folder, post)
        await db.recover()
        ack = await db.ingest(list(reversed(batch)))
        assert ack == {sid: completed.seq}
        assert len(posts) == 1 and posts[0]["turn"] == completed.turn
        assert posts[0]["text"] == "Command returned." and posts[0]["message_ids"] == ["stream"]
        page = await db.page(spec.room_id, session=sid)
        assert not any(e["type"].endswith(".delta") or e["type"] == "item.started" for e in page)
        assert len([e for e in page if e["type"] == "usage.updated"]) == 1
        assert any(e["data"].get("kind") == "command" and e["data"].get("exit") == 0 for e in page)
        assert await db.page(spec.room_id, db.page_cursor(page[-1]), 2) == page[-3:-1]
        assert not await db.page("another.room")
        assert (await db.lookup(sid))["provider_session"] == room.spec.provider_session_id
        host.acknowledge(sid, ack[sid])
        assert all(e.seq > ack[sid] for e in host.pending(sid))
        assert await db.replay(spec.room_id, {sid:page[-3]["seq"]}) == page[-2:]
        command = next(e for e in page if e["data"].get("kind") == "command")
        assert await db.owns_output(spec.room_id, command["turn"], command["item"])
        assert not await db.owns_output("another.room", command["turn"], command["item"])
        print("PASS real events, rollback, replay, room recovery, sequence, paging and latest state")

        batch.clear()
        await room.deliver("Approve the local check", "approve")
        request = await collect("request.opened")
        await room.decide(request.data["id"], {"decision": "accept"})
        await collect("turn.completed")
        await asyncio.gather(db.ingest(batch), db.ingest(batch))
        assert len(posts) == 2
        batch.clear()
        await room.deliver("Steer this command", "before-steer")
        await collect("output.delta")
        await room.deliver("Changed direction", "after-steer")
        await collect("turn.completed")
        await db.ingest(batch)
        assert posts[-1]["message_ids"] == ["before-steer", "after-steer"]
        with sqlite3.connect((folder / "v2.db").as_uri() + "?mode=ro", uri=True) as read:
            assert read.execute("pragma journal_mode").fetchone()[0] == "wal"
            assert read.execute("select state from requests").fetchall() == [("answered",)]
            assert read.execute("select count(*) from turns").fetchone()[0] == 3
            assert read.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert await db.ensure(replace(spec, session_id=""), reset=True) != sid
        assert (await db.lookup(sid))["closed"]
        assert await db.page(spec.room_id, session=sid)
        await db.delete_project(spec.project)
        assert not await db.page(spec.room_id)
        print("PASS concurrent deduplication, approval lifecycle, steer, retained history and project deletion")
    finally:
        await host.close()
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", default=shutil.which("codex"))
    args = parser.parse_args()
    assert args.codex and __debug__
    with Fixture() as fixture:
        asyncio.run(check(args.codex, fixture))
