"""Authenticate a temporary console through the real encrypted local peer connection."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import sys
import tempfile

import aiohttp
from aiohttp import web

from network import agent_files, broker, console, control, identity, mesh, transport
from ..codex import Codex
from .standin import Fixture, blocks


async def run(root, source, fixture, browser_check=None):
    agent_files.ROOT = root / "hub/agents"
    agent_files.ROOT.mkdir(parents=True)
    office = root / "hub/office.db"
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True)) as src, closing(sqlite3.connect(office)) as dst:
        src.backup(dst)
        s = json.loads(dst.execute("select data from state").fetchone()[0])
    actor = next(a["id"] for a in s["agents"].values()
                 if a.get("local") and a["runtime"]=="Codex CLI" and a["role"]=="Leader")
    room = "dm.all." + actor
    os.environ["MAESTRO_LOOPBACK_TEST"] = "1"
    runners, tasks = [], []

    async def listen(app, port=0):
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        runners.append(runner)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        return runner.addresses[0][1]

    signal = await listen(broker.application())
    url = f"ws://127.0.0.1:{signal}/signal"
    def factory(spec):
        # The offline CLI ships a tool schema for the fixture model. It has
        # no signed-in model catalog for the live agent's configured version.
        class OfflineCodex(Codex):
            async def configure(self, model=None, effort=None, permission=None, **kwargs):
                await super().configure("gpt-5.4", effort, "on-request", **kwargs)
        spec.model = "gpt-5.4"
        spec.options = dict(spec.options, approval="on-request")
        return OfflineCodex(shutil.which("codex"), root / "logs", fixture.env)
    hub = control.Hub(root/"hub", url, background=False, factory=factory)
    secret = secrets.token_urlsafe(25)
    hub.registry.set_owner("tester", secret)
    endpoint = mesh.Endpoint(transport.load(), url)
    network = mesh.Network(hub, endpoint, events=hub.sessions.events)
    await hub.sessions.start(network)
    tasks.append(asyncio.create_task(network.serve()))
    try:
        path = root / "console/device.json"
        await mesh.enroll(endpoint, identity.decode_invite(hub.registry.invite("Browser", "console", 0, url)), path)
        node = mesh.Node(endpoint, json.loads(path.read_text()))
        tasks.append(asyncio.create_task(node.serve()))
        await asyncio.wait_for(node.online.wait(), 20)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        await listen(console.application(node, port), port)
        origin = f"http://127.0.0.1:{port}"
        base = origin+"/api/v1"
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True),
            headers={"X-Maestro":"1","Origin":origin}) as client:
            async def call(method, path, **data):
                async with client.request(method, base+path, json=data if data else None) as response:
                    assert response.status < 400, (path, response.status, (await response.text())[:160])
                    return await response.json()
            try:
                await client.ws_connect(base+"/stream")
            except aiohttp.WSServerHandshakeError as e:
                assert e.status == 401
            else:
                raise AssertionError("Anonymous browser subscribed")
            await call("POST", "/sessions", username="tester", password=secret)
            assert (await call("GET","/workspace"))["agents"][actor]["session_available"]
            print("PASS authenticated peer, anonymous socket refused")
            async with client.ws_connect(base+"/stream") as ws:
                await ws.send_json(dict(open=[room], after={}))
                async def ask(text):
                    payload = dict(client_id=secrets.token_hex(16), text=text)
                    path = "/conversations/"+room+"/messages"
                    posted = await call("POST", path, **payload)
                    duplicate = await call("POST", path, **payload)
                    assert posted["id"] == duplicate["id"]
                    events = []
                    async with asyncio.timeout(35):
                        while not any(e["type"]=="turn.completed" for e in events):
                            poll = await ws.receive_json()
                            events.extend(poll["stream"])
                    assert all(e["room"]==room for e in events)
                    assert any(e["type"]=="text.delta" for e in events)
                    current = (await call("GET",path))["messages"]
                    assert current[-1]["author"]==actor and current[-1]["turn_id"]
                    assert current[-1]["reply_to"] == posted["id"]
                    return current[-1]["turn_id"]
                first = await ask("Remember this line in the private room.")
                exact = "  second message\n    keep spacing ✓  "
                second = await ask(exact)
                assert first != second and blocks(fixture.requests[-1],"user")[-1] == exact
                assert len(fixture.requests) == 2
                saved = (await call("GET","/rooms/"+room+"/items"))["items"]
                assert any(e["turn"]==second and e["type"]=="turn.completed" for e in saved)
                print("PASS browser delivery, exact text, retry deduplication, live deltas, room history and saved items")
            if browser_check:
                await browser_check(origin, room, secret)
            # Recreate a stop between the room commit and the first host write.
            from ..runtime import Runtime
            await hub.sessions.close()
            text = "Resume this accepted owner message exactly once."
            posted = hub.store.run("post", dict(room=room, text=text))
            hub.store.run("v2_input", dict(room=room, id=posted["id"]))
            count = len(fixture.requests)
            hub.sessions = hub.store.sessions = Runtime(hub, factory)
            await hub.sessions.start(network)
            async with asyncio.timeout(20):
                while True:
                    rows = hub.store.run("history", dict(room=room))["messages"]
                    if rows[-1].get("reply_to") == posted["id"]:
                        break
                    await asyncio.sleep(.15)
            assert len(fixture.requests) == count+1
            assert blocks(fixture.requests[-1],"user")[-1] == text
            print("PASS accepted message recovered once after a host restart")
            # Interrupt delivery after the provider has received the command.
            # A disabled participant must not rerun the command on recovery.
            interrupted = hub.store.run("post", dict(room=room, text="Check delivery after restart."))
            mid = interrupted["id"]
            hub.store.run("v2_input", dict(room=room, id=mid))
            session = hub.sessions.manager.rooms[actor, room]
            # Suspend the link and stop the provider after dispatch but before
            # a reply enters the hub. Keep the actual host delivery receipt.
            for task in tuple(hub.sessions.tasks):
                task.cancel()
            await asyncio.gather(*hub.sessions.tasks, return_exceptions=True)
            await session.deliver(interrupted["text"], mid)
            await session.detach()
            session.transition("Asleep")
            await hub.sessions.close()
            with closing(sqlite3.connect(office)) as db:
                state = json.loads(db.execute("select data from state").fetchone()[0])
                state["agents"][actor]["enabled"] = False
                db.execute("update state set data=?", (json.dumps(state),))
                db.commit()
            hub.sessions = hub.store.sessions = Runtime(hub, factory)
            count = len(fixture.requests)
            await hub.sessions.start(network)
            assert hub.store.run("history", dict(room=room))["messages"][-1]["status"] == "failed"
            assert len(fixture.requests) == count
            with closing(sqlite3.connect(office)) as db:
                state = json.loads(db.execute("select data from state").fetchone()[0])
                state["agents"][actor]["enabled"] = True
                db.execute("update state set data=?", (json.dumps(state),))
                db.commit()
            await call("POST", "/conversations/"+room+"/messages/"+mid+"/retry")
            async with asyncio.timeout(20):
                while hub.store.run("history", dict(room=room))["messages"][-1].get("reply_to") != mid:
                    await asyncio.sleep(.15)
            assert len(fixture.requests) == count+1
            print("PASS unavailable session stays stopped until explicit owner retry")
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for runner in reversed(runners):
            await runner.cleanup()
        await hub.sessions.close()
        hub.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, Fixture() as fixture:
        from .controls import check
        from .scenarios import scenario
        fixture.server.script = scenario
        asyncio.run(run(Path(tmp), Path(sys.argv[1]), fixture, check))
