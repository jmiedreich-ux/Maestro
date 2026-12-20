"""Offline reconnect checks. Run python -m v2.tests.reconnect /path/to/office.db."""
import asyncio
from dataclasses import asdict
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
from types import SimpleNamespace

from .standin import Fixture, Handler, reply


class Paused(Handler):
    """Keep the real CLI turn open until the client observes the first delta."""
    def setup(self):
        super().setup()
        original = self.wfile.write
        first = True

        def write(data):
            nonlocal first
            if data.startswith(b"event: response.output_text.delta\n"):
                if not first:
                    if not self.server.release.wait(50):
                        raise TimeoutError("No reconnect before provider timeout")
                first = False
            return original(data)
        self.wfile.write = write


async def until(predicate):
    async with asyncio.timeout(35):
        while not predicate():
            await asyncio.sleep(.04)


async def peer(root, fixture, restart_hub=False):
    from aiohttp import web
    from network import broker, identity, mesh, transport
    from ..base import SessionSpec
    from ..codex import Codex
    from ..manager import Manager
    from ..store import Store

    os.environ["MAESTRO_LOOPBACK_TEST"] = "1"
    runner = web.AppRunner(broker.application(), access_log=None, shutdown_timeout=1)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    url = f"ws://127.0.0.1:{runner.addresses[0][1]}/signal"
    endpoint = mesh.Endpoint(transport.load(), url)
    registry = identity.Registry(root/"hub")
    posts = []

    async def post(event):
        posts.append(event)

    store = Store(root/"hub", post)
    manager = Manager(root/"worker", lambda spec: Codex(
        shutil.which("codex"), root/"logs", fixture.env))
    observed = []

    async def ingest(pid, events):
        assert pid == spec.host and all(e.session == spec.session_id for e in events)
        ack = await store.ingest([asdict(e) for e in events])
        observed.extend(events)
        return ack

    network = mesh.Network(SimpleNamespace(registry=registry, online={}), endpoint, events=ingest)
    tasks = [asyncio.create_task(network.serve())]
    session = None
    try:
        device = root/"worker/device.json"
        invite = identity.decode_invite(registry.invite("Isolated worker", "worker", 0, url))
        await mesh.enroll(endpoint, invite, device)
        pairing = json.loads(device.read_text())
        pid = pairing["peer"]
        spec = SessionSpec("", "codex", "dm.all.codex", cwd=fixture.cwd, host=pid,
                           model="gpt-5.4", effort="medium", permission="on-request")
        spec.session_id = await store.ensure(spec)
        session = manager.session(spec)

        async def command(cmd):
            assert cmd["action"] == "deliver"
            return await session.deliver(cmd["text"], cmd["id"])

        def attach():
            node = mesh.Node(endpoint, pairing, manager=manager, command=command)
            tasks.append(asyncio.create_task(node.serve()))
            return node

        fixture.server.release.clear()
        node = attach()
        await until(lambda: node.online.is_set() and pid in network.senders)
        cmd = dict(action="deliver", text="Continue through a peer reconnect.", id=secrets.token_hex(16))
        assert await network.command(pid, cmd)
        await until(lambda: any(e.type == "text.delta" for e in observed))
        process = session.adapter.process
        turn = session.adapter.turn_id
        assert turn and session.state == "Working"
        await store.bind(session.id, session.spec.provider_session_id)
        if restart_hub:
            worker = tasks[-1]
            tasks[0].cancel()
            await asyncio.gather(tasks[0], return_exceptions=True)
            await store.close()
            await until(lambda: not node.online.is_set())
            assert not worker.done() and session.state == "Working"
            registry = identity.Registry(root/"hub")
            assert registry.get(pid)["role"] == "worker"
            store = Store(root/"hub", post)
            await store.recover()
            binding = await store.lookup(session.id)
            assert binding["provider_session"] == session.spec.provider_session_id
            assert binding["host"] == pid and binding["state"] == "Working"
            network = mesh.Network(SimpleNamespace(registry=registry, online={}),
                                   mesh.Endpoint(transport.load(), url), events=ingest)
            tasks.append(asyncio.create_task(network.serve()))
            await until(lambda: node.online.is_set() and pid in network.senders)
            assert not worker.done() and session.adapter.process is process
            assert session.adapter.turn_id == turn and not posts
            assert not await network.command(pid, cmd)
        else:
            tasks[-1].cancel()
            await asyncio.gather(tasks[-1], return_exceptions=True)
            await until(lambda: pid not in network.senders)
            assert not node.online.is_set() and session.state == "Working"
        fixture.server.release.set()
        await until(lambda: session.state == "Idle")
        assert process.returncode is None and len(fixture.requests) == 1
        if not restart_hub:
            assert any(e.type == "turn.completed" and e.turn == turn
                       for e in manager.pending(session.id))
            assert not any(e.type == "turn.completed" for e in observed)
            node = attach()
        await until(lambda: node.online.is_set() and pid in network.senders
                    and not list(manager.pending(session.id)))
        assert not await network.command(pid, cmd)
        saved = await store.replay(spec.room_id, {})
        assert [e["turn"] for e in saved if e["type"] == "turn.started"] == [turn]
        assert [e["turn"] for e in saved if e["type"] == "turn.completed"] == [turn]
        messages = [e["data"]["item"]["text"] for e in saved if e["turn"] == turn
                    and e["type"] == "item.completed" and e["data"]["kind"] == "text"]
        assert messages == [reply(fixture.requests[0])] and len(fixture.requests) == 1
        await store.recover()
        assert [event["text"] for event in posts] == messages
        if restart_hub:
            print("PASS hub restart during a live turn, same worker, one request and one published reply")
        else:
            print("PASS encrypted worker disconnect during turn, offline completion, replay, ack and retry")
    finally:
        fixture.server.release.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if session and session.state == "Working":
            await until(lambda: session.state != "Working")
        await manager.close()
        await store.close()
        await runner.cleanup()


async def phone(root, source, fixture):
    from playwright.async_api import async_playwright, expect
    from .browser_path import run

    async def check(origin, room, secret):
        shell = Path.home()/".cache/ms-playwright/chromium_headless_shell-1243"
        options = {"executable_path": str(next(shell.rglob("chrome-headless-shell")))} if shell.exists() else {}
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(**options)
            try:
                context = await browser.new_context(viewport=dict(width=390, height=844),
                                                    is_mobile=True, has_touch=True)
                response = await context.request.post(origin+"/api/v1/sessions",
                    headers={"Origin":origin, "X-Maestro":"1"},
                    data={"username":"tester","password":secret})
                assert response.ok
                page = await context.new_page()
                packets = []
                def opened(ws):
                    if ws.url.endswith("/stream"):
                        ws.on("framereceived", lambda payload: packets.extend(json.loads(payload)["stream"]))
                page.on("websocket", opened)
                await page.goto(origin+"/#messages/"+room.split(".")[-1]+"/all")
                area = page.locator("#tc-form textarea")
                await expect(area).to_be_editable(timeout=15000)
                count = len(fixture.requests)
                fixture.server.release.clear()
                await area.fill("Keep replying while this phone reconnects.")
                await page.locator("#tc-form [type=submit]").click()
                await until(lambda: any(e["type"] == "text.delta" for e in packets))
                first = next(e for e in packets if e["type"] == "text.delta")
                text = first["data"]["text"]
                assert text and text != reply(fixture.requests[-1])
                running = page.locator("#tc-log article.v2-running")
                await expect(running).to_contain_text(text)
                packets.clear()
                await page.reload()
                await until(lambda: any(e["type"] == "text.delta" and e["turn"] == first["turn"]
                            and e["item"] == first["item"] and e["data"].get("replace")
                            and e["data"]["text"] == text for e in packets))
                await expect(running).to_contain_text(text)
                key = await running.get_attribute("data-stable")
                assert key
                fixture.server.release.set()
                bubble = page.locator(f'#tc-log article[data-stable="{key}"][data-msg]')
                await expect(bubble).to_have_count(1, timeout=15000)
                await expect(bubble).to_contain_text(reply(fixture.requests[-1]))
                await expect(running).to_have_count(0)
                assert len(fixture.requests) == count+1
                assert sum(e["type"] == "turn.completed" and e["turn"] == first["turn"]
                           for e in packets) == 1
                print("PASS mobile Chromium reconnect mid-sentence, same partial and one completed reply")
            finally:
                fixture.server.release.set()
                await browser.close()

    await run(root, source, fixture, check)


if __name__ == "__main__":
    for case in sys.argv[2:] or ("peer", "hub", "phone"):
        with tempfile.TemporaryDirectory() as tmp, Fixture() as fixture:
            fixture.server.release = threading.Event()
            fixture.server.release.set()
            fixture.server.RequestHandlerClass = Paused
            if case in ("peer", "hub"):
                asyncio.run(peer(Path(tmp), fixture, restart_hub=case == "hub"))
            elif case == "phone":
                asyncio.run(phone(Path(tmp), Path(sys.argv[1]), fixture))
            else:
                raise ValueError(case)
