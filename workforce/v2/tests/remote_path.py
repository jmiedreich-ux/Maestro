"""Offline Linux hub/paired-worker test. Run python -m v2.tests.remote_path /path/to/qa-only.db."""
import asyncio
from contextlib import asynccontextmanager, closing
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch

import model
from network import agent_files, control, machines
from worker import session_request
from .. import link
from ..host import Host


def profiles(path):
    source = path.resolve(strict=True)
    if source.name != "qa-only.db" or not __debug__:
        raise ValueError("Use the disposable qa-only.db and keep assertions enabled.")
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro", uri=True)) as db:
        sample = json.loads(db.execute("SELECT data FROM state").fetchone()[0])
    ada, = [a for a in sample["agents"].values() if a["name"] == "Ada" and a.get("host_id")]
    owner = ada["host_id"]
    aid = ada["id"]
    state = model.initial()
    # No credentials, room contents, pending work, settings files or active sessions.
    for key in (owner, aid):
        a = sample["agents"][key]
        state["agents"][key] = {k: a[k] for k in ("id", "name", "role", "os", "runtime", "machine",
            "service", "enabled", "host_id", "model", "level", "parallel") if k in a}
    state["_specialists"] = {"allowed": sample["_specialists"]["allowed"]}
    machine = machines.index(sample)[owner]
    current = machines.index(state)[owner] = {k: machine[k] for k in ("name","hostname","service")}
    machines.auth(state, owner)
    route = model.engine(ada)
    model.require_model(state, route)
    catalog = machine.get("catalog") or ada["control"]["catalog"]
    catalog = model.worker_catalog(list(catalog), catalog)
    # Refresh presence only. Never invent a model or effort for the captured developer.
    now = time.time()
    current.update(seen=now, desktop=True, tools=list(catalog), catalog=catalog)
    state["agents"][owner]["seen"] = now
    agent = state["agents"][aid]
    agent.update(seen=now, memory="", skills="", control=dict(mode=ada["control"]["mode"],
        seen=now, route=route, catalog=catalog, tools={k:k for k in catalog}))
    assert agent["control"]["mode"] == "running" and agent["enabled"]
    model.validate_host(agent["control"], route)
    return state, owner, aid, catalog


@asynccontextmanager
async def provider(root, agent):
    if agent["runtime"] == "Claude Code CLI":
        from ..claude import Claude
        from .claude_contract import isolated
        binary = shutil.which("claude")
        assert binary, "Set PATH to include the isolated Claude Code executable."
        async with isolated(root) as fixture:
            def factory(spec):
                assert spec.provider == "claude" and spec.model == agent["model"]
                return Claude(binary, root/"logs", dict(os.environ))
            yield factory, fixture.first, "Streaming a reply.", fixture.calls
    else:
        from ..codex import Codex
        from .standin import Fixture
        binary = shutil.which("codex")
        assert binary and agent["runtime"] == "Codex CLI"
        with Fixture() as fixture:
            def factory(spec):
                assert spec.provider == "codex" and spec.model == agent["model"]
                return Codex(binary, root/"logs", fixture.env)
            yield factory, "Verify paired delivery " + model.uid(), "Received your message.", fixture.requests


async def exercise(root, source):
    state, owner, aid, catalog = profiles(source)
    peer, room = "win:"+owner, "dm.all."+aid
    def no_local_adapter(spec):
        raise AssertionError("A paired developer must run on its own host.")
    (root/"hub").mkdir(mode=0o700)
    hub = control.Hub(root/"hub", "ws://127.0.0.1:1/signal", background=False, factory=no_local_adapter)
    with closing(sqlite3.connect(hub.store.path)) as db, db:
        db.execute("UPDATE state SET data=?", (json.dumps(state),))
    runtime = hub.sessions
    loop = asyncio.get_running_loop()
    seen = []
    delivered = []
    online = asyncio.Event()
    tasks = []

    class Loopback:
        def call(self, operation, *, action, payload):
            assert operation == "fabric" and action == "machine" and payload["op"] == "session"
            return asyncio.run_coroutine_threadsafe(runtime.remote.handle(peer, payload["data"]), loop).result(30)

    async def upstream(packet):
        return await asyncio.to_thread(session_request, Loopback(), packet)

    async def publish(sender, batch):
        assert sender == peer
        rows = [asdict(e) for e in batch]
        assert all(e["room"] == room for e in rows)
        if not seen:
            # Try to submit the same authentic batch from another machine first.
            try:
                await runtime.remote.handle("win:"+model.uid(), dict(action="events", events=rows))
            except PermissionError:
                pass
            else:
                raise AssertionError("A different peer submitted Ada's events.")
            assert not await runtime.store.replay(room, {})
        result = await upstream(dict(action="events", events=rows))
        seen.extend(rows)
        return result["ack"]

    async def poll():
        while True:
            packet = await upstream(dict(action="poll", online=True))
            online.set()
            if not packet or "command" not in packet:
                await asyncio.sleep(.03)
                continue
            command = packet["command"]
            if command["action"] == "deliver":
                delivered.append(command["id"])
                assert command["room"] == room and command["info"]["agent"] == aid
                assert command["info"]["model"] == state["agents"][aid]["model"]
            result = await host.command(command)
            await upstream(dict(action="result", id=packet["id"], result=result))

    async def verify():
        await online.wait()
        message = hub.store.run("post", dict(room=room, text=text, client_id=secrets.token_hex(16)))
        # Stop between committing the dispatch and the first desktop poll.
        info=hub.store.run("v2_input",dict(room=room,id=message["id"],agent=aid))
        bound,sid,resuming=await runtime.remote.bind(room,info)
        assert bound==peer and not resuming
        await runtime.store.authorize(sid,message["id"])
        assert await runtime.store.was_sent(sid,message["id"])
        await runtime.remote.reconcile(await runtime.store.lookup(sid),message["id"],False)
        while True:
            rows = hub.store.run("history", dict(room=room))["messages"]
            assert rows[0]["status"] != "failed", rows[0].get("failure")
            if len(rows) > 1 and any(e["type"] == "turn.completed" for e in seen):
                break
            await asyncio.sleep(.05)
        original, response = rows
        assert original["status"] == "answered" and response["reply_to"] == message["id"]
        assert response["author"] == aid and response["text"] == expected
        sid, turn = response["session_id"], response["turn_id"]
        session = host.manager.rooms[aid,room]
        assert session.id == sid and not runtime.manager.rooms
        while list(host.manager.pending(sid)):
            await asyncio.sleep(.02)
        binding = await runtime.store.lookup(sid)
        assert binding["agent"] == aid and binding["room"] == room and binding["host"] == peer
        assert binding["provider_session"] == session.spec.provider_session_id
        events = await runtime.store.replay(room, {})
        assert events and all(e["agent"] == aid and e["room"] == room and e["session"] == sid for e in events)
        assert [e["turn"] for e in events if e["type"] == "turn.completed"] == [turn]
        assert any(e["type"] == "text.delta" and e["turn"] == turn for e in seen)
        receipt=await host.command(dict(action="inspect",session=sid,id=message["id"]))
        assert receipt["status"]=="answered"
        assert delivered == [message["id"]],len(delivered)
        assert len(calls) == 1,len(calls)
        print("PASS paired delivery, rejected foreign peer, attributed events, one reply and durable acknowledgement")

    async with provider(root, state["agents"][aid]) as (factory, text, expected, calls):
        host = Host(root/"worker", upstream, factory=factory, catalog=lambda: catalog)
        try:
            await runtime.start(SimpleNamespace())
            await host.start()
            tasks = [asyncio.create_task(coro) for coro in (poll(), link.local(host.manager, publish, peer), verify())]
            async with asyncio.timeout(70):
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
                assert tasks[-1] in done
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await host.close()
            await runtime.close()
            hub.close()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        with patch.object(agent_files, "ROOT", root/"hub/agents"):
            asyncio.run(exercise(root, Path(sys.argv[1])))
