"""Use a real Codex process and loopback provider to exercise host lifecycle."""
import asyncio
from dataclasses import replace
import shutil

from ..base import SessionSpec
from ..manager import Manager
from ..codex import Codex
from .standin import Fixture, blocks
from .scenarios import scenario


async def check(box):
    box.server.script = scenario
    def adapter(_):
        return Codex(shutil.which("codex"), box.root/"logs", box.env)
    spec = SessionSpec("", "test", "dm.all.test", cwd=box.cwd, permission="on-request",
                       model="gpt-5.4", effort="medium")
    manager = Manager(box.root/"test-host", adapter, 0)
    room = manager.session(spec)
    async def until(kind, condition=lambda event: True):
        async with asyncio.timeout(45):
            while True:
                e = await manager.events.get()
                if e.type == kind and condition(e):
                    return e
                if e.type == "turn.failed" or (e.data.get("state") == "Broken" and kind != "notice"):
                    raise AssertionError(e)

    original = "Preserve this request exactly.\n    Second line."
    await room.deliver(original, "m1")
    await until("turn.completed")
    sid = room.spec.provider_session_id
    assert not await room.deliver(original, "m1")
    await room.deliver("Approve this command", "m2")
    approval = await until("request.opened")
    assert room.state == "Waiting on owner"
    saved = dict(room.spec.options)
    await room.options(dict(saved, sandbox="read-only"))
    assert room.next_options["sandbox"] == "read-only"
    await room.options(saved)
    assert room.next_options is None
    await room.deliver("Team reply", "m3", "teammate")
    await room.decide(approval.data["id"], {"decision":"decline"})
    await until("turn.completed")
    assert (await until("turn.started")).data["message_ids"] == ["m3"]
    await until("turn.completed")
    await room.sleep()
    assert room.state == "Asleep"
    await room.configure(instructions="Current project rule for this test.")
    await room.deliver("After sleep", "m4")
    await until("turn.completed")
    assert room.spec.provider_session_id == sid
    assert original in blocks(box.requests[-1], "user")
    assert room.spec.instructions in str(blocks(box.requests[-1], "developer"))
    print("PASS exact delivery, retry, approval, queued teammate, sleep and rule update")
    await room.deliver("Stream a command", "m5")
    await until("output.delta")
    room.adapter.process.kill()
    await until("turn.stopped")
    await until("notice", lambda e: e.data.get("text") == "Session restarted")
    assert room.spec.provider_session_id == sid
    await room.deliver("After crash", "m6")
    await until("turn.completed")
    assert blocks(box.requests[-1], "user").count("Stream a command") <= 1
    latest = room.seq
    await manager.close()
    manager = Manager(box.root/"test-host", adapter, 0)
    room = manager.session(replace(spec, instructions="Current project rule for this test."))
    await room.deliver("After restart", "m7")
    await until("turn.completed")
    assert room.seq > latest and room.spec.provider_session_id == sid
    assert original in blocks(box.requests[-1], "user")
    records = list(manager.pending(room.id))
    assert [e.seq for e in records] == sorted(set(e.seq for e in records))
    assert not any(e.type.endswith("delta") for e in records)
    manager.acknowledge(room.id, records[-1].seq)
    assert not list(manager.pending(room.id))
    await manager.close()
    print("PASS crash, host restart, thread continuity and ordered journal")


if __name__ == "__main__":
    with Fixture() as fixture:
        asyncio.run(check(fixture))
