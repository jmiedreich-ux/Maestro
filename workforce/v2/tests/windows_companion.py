"""Run python -B -m v2.tests.windows_companion /path/to/codex.exe on Windows.

No Windows service, paired office, user profile or cloud account is involved.
Only the Responses endpoint and the read-only room lookup are local fixtures.
"""
import asyncio
from contextlib import chdir
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading

from .. import link
from ..codex import Codex
from ..desktop import Bridge, Companion
from ..host import Host
from ..versions import TESTED
from .desktop_contract import rejected, wait_for
from .standin import Fixture, blocks, function


async def exercise(box, binary):
    version = subprocess.check_output([binary, "--version"], env=box.env, text=True, timeout=10)
    assert version.strip().split()[-1] == TESTED, version
    schema = (Path(__file__).resolve().parents[1] / "schema" / f"codex-{TESTED}.json").read_text()
    assert len(schema.encode()) > link.BATCH
    exchange = box.root / "exchange"
    exchange.mkdir(mode=0o700)
    sid = "s_" + secrets.token_hex(16)
    aid = secrets.token_hex(8)
    room = "dm.all." + aid
    info = dict(agent=aid, name="Windows CLI", provider="codex", project="", repo="", readonly=True,
                options=dict(approval="on-request", sandbox="read-only", shell="off", search="disabled"),
                instructions="", model="gpt-5.4", effort="medium")
    first = "Which Codex version is being checked?"
    lookup = "Read the latest message in this room."
    hold = "Wait for cancellation."
    large = "Return the checked-in Codex schema."
    pause = {hold: threading.Event(), large: threading.Event()}
    entered = {text: threading.Event() for text in pause}
    calls = []
    results = []

    def script(body):
        text = blocks(body, "user")[-1]
        gate = next((key for key in pause if text.endswith(key)), None)
        if gate:
            entered[gate].set()
            pause[gate].wait(30)
            return schema if gate == large else version.strip()
        if text.endswith(lookup):
            items = body["input"]
            last = max(i for i, item in enumerate(items) if item.get("role") == "user")
            outputs = [item["output"] for item in items[last+1:] if item["type"] == "function_call_output"]
            if outputs:
                results.append(str(outputs[-1]))
                return version.strip()
            tool = next((t for t in body["tools"] if "maestro" in t.get("name", "") and
                         (t["type"] == "namespace" or "read_room" in t["name"])), None)
            if not tool:
                return "Missing room tool."
            item = function("read_room", {"count": 1})
            item["namespace" if tool["type"] == "namespace" else "name"] = tool["name"]
            return item
        return version.strip()

    box.server.script = script

    async def upstream(packet):
        assert packet["action"] == "tool" and packet["name"] == "read_room" and packet["args"] == {"count": 1}
        assert packet["session"] == sid and packet["turn"] == host.manager.confirmed[sid]
        calls.append((packet["turn"], packet["key"]))
        latest = host.manager.db.execute("SELECT id,text FROM deliveries WHERE session=? ORDER BY rowid DESC LIMIT 1",
                                         (sid,)).fetchone()
        return {"messages": [dict(latest)]}

    def factory(spec):
        assert spec.cwd.is_relative_to(box.root) and spec.session_id == sid
        return Codex(binary, box.root / "logs", box.env)

    async def request(packet):
        return await companion.request(packet)

    host = Host(box.root / "desktop", request, factory=factory)
    companion = Companion(exchange, host.manager, host.command)
    bridge = Bridge(exchange, upstream)
    runner = None
    thread = ""
    seen = []

    async def deliver(text, mid=None):
        nonlocal thread
        mid = mid or secrets.token_hex(16)
        answer = await bridge.command(dict(action="deliver", session=sid, room=room, info=info,
                                           id=mid, text=text, resume=bool(thread)))
        assert answer["provider_session"] and (not thread or thread == answer["provider_session"])
        thread = answer["provider_session"]
        return mid

    async def until(kind):
        async with asyncio.timeout(25):
            while True:
                event = await bridge.events.get()
                assert event.session == sid and event.room == room
                assert not seen or event.seq > seen[-1].seq
                seen.append(event)
                link.acknowledge(bridge, link.acknowledgements([event]))
                assert event.type != "turn.failed" and event.data.get("state") != "Broken", event.type
                if event.type == kind:
                    return event

    async def receipt(mid, status):
        reply = await bridge.command(dict(action="inspect", session=sid, id=mid))
        assert reply == dict(status=status, provider_session=thread), reply["status"]

    try:
        await host.start()
        await bridge.start()
        old_token = bridge.token
        await rejected(bridge.port, secrets.token_urlsafe(32))
        runner = asyncio.create_task(companion.run())
        await bridge.online.wait()
        await companion.online.wait()
        assert old_token != bridge.token
        mid = await deliver(first)
        started = await until("turn.started")
        assert started.data["message_ids"] == [mid]
        delta = await until("text.delta")
        end = await until("turn.completed")
        assert delta.turn == started.turn == end.turn
        assert "".join(e.data["text"] for e in seen if e.type == "text.delta") == version.strip()
        await receipt(mid, "answered")
        await deliver(first, mid)
        process = host.manager.rooms[aid, room].adapter.process
        print("PASS", version.strip(), "authenticated Windows desktop, streaming and delivery receipt", flush=True)

        for _ in range(2):
            mid = await deliver(lookup)
            turn = (await until("turn.started")).turn
            assert (await until("turn.completed")).turn == turn
            await receipt(mid, "answered")
            assert calls and calls[-1][0] == turn and results and mid in results[-1], "Room lookup failed"
        assert len(set(calls)) == len(calls) == len(results) == 2
        assert blocks(box.requests[-1], "user").count(first) == 1
        print("PASS two independent CLI room reads through the companion and no duplicate message", flush=True)

        mid = await deliver(hold)
        turn = (await until("turn.started")).turn
        await wait_for(entered[hold].is_set)
        await bridge.command(dict(action="control", session=sid, data=dict(action="stop", turn=turn)))
        assert (await until("turn.stopped")).turn == turn
        pause[hold].set()
        await receipt(mid, "cancelled")
        print("PASS active CLI turn stopped and cancellation recorded", flush=True)

        mid = await deliver(large)
        turn = (await until("turn.started")).turn
        await wait_for(entered[large].is_set)
        await wait_for(lambda: host.manager.confirmed.get(sid) == turn)
        await bridge.close()
        await wait_for(lambda: not companion.online.is_set())
        pause[large].set()
        await wait_for(lambda: host.inspect(sid, mid)["status"] == "answered")
        assert any(e.type == "turn.completed" and e.turn == turn for e in host.manager.pending(sid))
        bridge = Bridge(exchange, upstream)
        await bridge.start()
        await bridge.online.wait()
        await companion.online.wait()
        assert (await until("turn.completed")).turn == turn
        answers = [e.data["item"]["text"] for e in seen if e.turn == turn and e.type == "item.completed"
                   and e.data["item"]["type"] == "agentMessage"]
        assert answers == [schema], "Replayed schema was incomplete"
        await until("session.state")
        await wait_for(lambda: not list(host.manager.pending(sid)))
        await receipt(mid, "answered")
        assert process is host.manager.rooms[aid, room].adapter.process and process.returncode is None
        assert sum(blocks(r, "user")[-1].endswith(large) for r in box.requests) == 1
        print("PASS bridge restart, same CLI process, complete replay of", len(schema.encode()), "bytes", flush=True)
    finally:
        for gate in pause.values():
            gate.set()
        await companion.close()
        await bridge.close()
        await host.close()
        if runner:
            await asyncio.gather(runner, return_exceptions=True)


async def main():
    if not __debug__ or os.name != "nt":
        raise RuntimeError("Use Windows with assertions enabled.")
    binary = Path(sys.argv[1]).resolve(strict=True)
    with Fixture() as box, chdir(box.cwd):
        box.env.update(PYTHONDONTWRITEBYTECODE="1", HTTP_PROXY="http://127.0.0.1:1",
                       HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1")
        async with asyncio.timeout(90):
            await exercise(box, binary)


if __name__ == "__main__":
    asyncio.run(main())
