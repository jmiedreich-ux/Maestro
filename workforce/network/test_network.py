"""Real native loopback test plus checks that run without a native build."""

import asyncio
import os
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import aiohttp
from aiohttp import web

from . import broker, control, identity, mesh, transport


class Permissions(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.hub = control.Hub(home.name, "ws://127.0.0.1:8790/signal")
        self.addCleanup(self.hub.close)
        self.r = self.hub.registry
        await asyncio.to_thread(self.r.set_owner, "tester", "Temporary test value")

    def peer(self, role):
        i = identity.decode_invite(self.r.invite(role, role, 1, self.hub.broker))
        self.r.enroll(i["peer"], i["secret"], identity.secret())
        with self.assertRaises(PermissionError):
            self.r.enroll(i["peer"], i["secret"], identity.secret())
        return i["peer"]

    async def test_scopes(self):
        a, b, w = self.peer("console"), self.peer("console"), self.peer("worker")
        token = await asyncio.to_thread(
            self.r.login, a, "tester", "Temporary test value"
        )
        get = dict(method="GET", path="/api/v1/workspace", token=token)
        with self.assertRaises(PermissionError):
            await self.hub.handle(w, get)
        self.assertEqual((await self.hub.handle(b, get))["status"], 401)
        self.assertEqual((await self.hub.handle(a, get))["status"], 200)
        with patch("time.time", return_value=time.time() + 3601):
            self.assertIsNone(self.r.get(a))
            self.assertIsNone(self.r.authenticated(a, token))
        self.r.logout(a, token)
        self.assertIsNone(self.r.authenticated(a, token))
        self.r.revoke(a)
        with self.assertRaises(PermissionError):
            await self.hub.handle(a, get)

    async def test_agent_binding(self):
        a, b = self.peer("worker"), self.peer("worker")
        aid = self.hub.store.run(
            "agent",
            dict(name="A", runtime="Host inventory", role="System administrator"),
        )["id"]
        ticket = self.hub.store.run("ticket", dict(id=aid))["ticket"]
        self.r.pending_agent(aid, a, ticket)
        accept = dict(op="accept", agent=aid, ticket=ticket, os="test")
        with self.assertRaises(PermissionError):
            await self.hub.handle(b, accept)
        key = (await self.hub.handle(a, accept))["key"]
        with self.assertRaises(PermissionError):
            await self.hub.handle(a, accept)
        with self.assertRaises(PermissionError):
            await self.hub.handle(b, dict(op="identity", key=key))
        self.assertEqual(self.r.members(a), [aid])

    async def test_owner_reset_and_limit(self):
        pid = self.peer("console")
        token = await asyncio.to_thread(
            self.r.login, pid, "tester", "Temporary test value"
        )
        await asyncio.to_thread(self.r.set_owner, "tester", "Second temporary password")
        self.assertIsNone(self.r.authenticated(pid, token))
        for _ in range(6):
            with self.assertRaises(PermissionError):
                await asyncio.to_thread(self.r.login, pid, "tester", "wrong")
        with self.assertRaises(TimeoutError):
            self.r.login(pid, "tester", "Second temporary password")

    def test_signaling(self):
        for url in (
            "ws://example.com/signal",
            "wss://user@example.com",
            "wss://example.com?secret=1",
        ):
            with self.assertRaises(ValueError):
                transport.check_url(url)
        code = self.r.invite("a", "console", 0, self.hub.broker)
        with patch("time.time", return_value=time.time() + 601):
            with self.assertRaises(ValueError):
                identity.decode_invite(code)
            self.assertEqual(self.r.peers()[0]["status"], "expired")


async def eventually(check, seconds=20):
    async with asyncio.timeout(seconds):
        while not await check():
            await asyncio.sleep(0.25)


class Live(unittest.IsolatedAsyncioTestCase):
    async def start(self, *args):
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "network", *args
        )

        async def stop():
            if proc.returncode is None:
                proc.terminate()
            await asyncio.wait_for(proc.wait(), 10)

        self.addAsyncCleanup(stop)
        return proc

    async def asyncSetUp(self):
        try:
            lib = transport.load()
        except OSError:
            if os.environ.get("MAESTRO_PEER_LIBRARY"):
                raise
            self.skipTest("Build network/native for the data channel test")
        env = patch.dict(os.environ, MAESTRO_LOOPBACK_TEST="1")
        env.start()
        self.addCleanup(env.stop)
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        root = Path(home.name)
        runner = web.AppRunner(
            broker.application(), access_log=None, shutdown_timeout=1
        )
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        url = f"ws://127.0.0.1:{runner.addresses[0][1]}/signal"
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        self.r = identity.Registry(root / "hub")
        await asyncio.to_thread(self.r.set_owner, "tester", "Temporary test value")
        self.hub_args = ("hub", "--home", root / "hub", "--broker", url)
        self.hub = await self.start(*self.hub_args)
        self.end = mesh.Endpoint(lib, url)
        code = self.r.invite("Local test", "console", 0, url)
        await mesh.enroll(
            self.end, identity.decode_invite(code), root / "console" / "device.json"
        )
        await self.start(
            "node", "--home", root / "console", "--no-browser", "--port", str(port)
        )
        self.client = aiohttp.ClientSession(
            cookie_jar=aiohttp.CookieJar(unsafe=True),
            headers={"Origin": self.base, "X-Maestro": "1"},
        )
        self.addAsyncCleanup(self.client.close)
        self.root = root
        await eventually(self.ready)

    async def ready(self):
        try:
            async with self.client.get(self.base) as r:
                return r.status == 200
        except aiohttp.ClientError:
            return False

    async def api(self, method, path, status=200, **data):
        async with self.client.request(
            method, self.base + "/api/v1/" + path, json=data or None
        ) as r:
            body = await r.json()
            self.assertEqual(
                r.status,
                status,
                (path, body.get("error") if isinstance(body, dict) else r.status),
            )
            return body

    @unittest.skipIf(os.name == "nt", "POSIX CLI fixture")
    async def test_conversation_through_managed_peer(self):
        await self.api(
            "POST", "sessions", username="tester", password="Temporary test value"
        )
        auth = await self.api(
            "POST", "machines/invitations", 201, role="worker", name="Chat worker"
        )
        invitation = identity.decode_invite(auth["code"])
        home = self.root / "chat-worker"
        await mesh.enroll(self.end, invitation, home / "device.json")
        # Restrict discovery to a test-only executable. Never use an installed provider.
        exe = home / "codex"
        exe.write_text(
            "#!"
            + sys.executable
            + """
import sys,json
assert "read-only" in sys.argv
context=json.loads(sys.stdin.read().splitlines()[-1])
assert context["room"]=="dm"
print("Review the configuration first.")
"""
        )
        exe.chmod(0o700)
        with patch.dict(os.environ, HOME=str(home), PATH=str(home)):
            await self.start("node", "--home", home, "--allow-cli")
        agent = (
            await self.api(
                "POST", "agents", 201, name="Pilot", role="Leader", runtime="Codex CLI"
            )
        )["id"]
        await self.api("POST", f"agents/{agent}/pair", machine=invitation["peer"])

        async def online():
            a = (await self.api("GET", "workspace"))["agents"][agent]
            return a.get("control", {}).get("tools", {}).get("Codex CLI") == str(exe)

        await eventually(online)
        await self.api(
            "POST",
            f"agents/{agent}/runtime",
            202,
            action="applyStart",
            runtime="Codex CLI",
        )
        room = "conversations/dm.all." + agent
        question = await self.api(
            "POST",
            room + "/messages",
            201,
            text="What should I check?",
            intent="Discuss",
        )
        self.assertEqual(question["author"], "captain")

        async def answered():
            return len((await self.api("GET", room + "/messages"))["messages"]) == 2

        await eventually(answered)
        messages = (await self.api("GET", room + "/messages"))["messages"]
        self.assertNotIn("lease", messages[0])
        self.assertEqual(messages[1]["author"], agent)
        self.assertEqual(messages[1]["text"], "Review the configuration first.")
        self.assertEqual(await self.api("GET", "assignments"), [])
        await self.api("PUT", room + "/seen", ids=[messages[1]["id"]])
        self.assertEqual(
            (await self.api("GET", "workspace"))["talk"]["rooms"]["dm.all." + agent][
                "unread"
            ],
            0,
        )

    async def test_workforce(self):
        await self.api("GET", "workspace", 401)
        async with self.client.post(
            self.base + "/api/v1/sessions", headers={"Origin": "https://example.com"}
        ) as r:
            self.assertEqual(r.status, 403)
        login = await self.api(
            "POST", "sessions", username="tester", password="Temporary test value"
        )
        self.assertEqual(login, {"authenticated": True})
        schema = await self.api("GET", "openapi.json")
        self.assertIn("/api/v1/machines", schema["paths"])
        async with self.client.ws_connect(self.base + "/api/v1/live") as ws:
            result = await self.api(
                "POST",
                "machines/invitations",
                201,
                role="worker",
                name="Worker",
                hours=2,
            )
            self.assertEqual(await ws.receive_str(timeout=5), "changed")
        invite = identity.decode_invite(result["code"])
        await mesh.enroll(self.end, invite, self.root / "worker" / "device.json")
        await self.start("node", "--home", self.root / "worker")
        leader = (
            await self.api(
                "POST", "agents", 201, name="Lead", role="Leader", runtime="Codex CLI"
            )
        )["id"]
        team = []
        for name in ("One", "Two"):
            aid = (
                await self.api(
                    "POST",
                    "agents",
                    201,
                    name=name,
                    role="System administrator",
                    runtime="Host inventory",
                )
            )["id"]
            team.append(aid)
            await self.api("POST", f"agents/{aid}/pair", machine=invite["peer"])
        project = (
            await self.api(
                "POST",
                "projects",
                201,
                name="Inventory",
                lead=leader,
                team=team,
                goal="Assess tools",
            )
        )["id"]
        for aid in team:
            await self.api(
                "POST",
                f"projects/{project}/assignments",
                202,
                agent=aid,
                task="Inventory",
            )

        async def complete():
            jobs = await self.api("GET", "assignments")
            return (
                len(
                    [
                        j
                        for j in jobs
                        if j["state"] == "done" and "platform" in j["result"]
                    ]
                )
                == 2
            )

        await eventually(complete)
        self.assertCountEqual(self.r.members(invite["peer"]), team)
        self.hub.terminate()
        await self.hub.wait()
        self.hub = await self.start(*self.hub_args)
        await eventually(self.ready, 45)
        restored = await self.api("GET", "workspace")
        self.assertIn(project, restored["projects"])
        await self.api("DELETE", "machines/" + invite["peer"])
        self.assertEqual(self.r.members(invite["peer"]), [])
        await self.api("DELETE", "sessions/current")
        await self.api("GET", "workspace", 401)

        await self.api(
            "POST", "sessions", username="tester", password="Temporary test value"
        )
        self.r.revoke(restored["console"])

        async def denied():
            async with self.client.get(self.base + "/api/v1/workspace") as r:
                return r.status in (401, 503)

        await eventually(denied, 40)


@unittest.skipUnless(
    os.environ.get("MAESTRO_TEST_RELAY"), "Build test_relay to test forced TURN"
)
class Relay(unittest.IsolatedAsyncioTestCase):
    async def test_relay(self):
        import secrets

        proc = await asyncio.create_subprocess_exec(
            os.environ["MAESTRO_TEST_RELAY"], stdin=-1, stdout=-1
        )

        async def stop():
            proc.stdin.close()
            await asyncio.wait_for(proc.wait(), 5)

        self.addAsyncCleanup(stop)
        password = secrets.token_hex(24)
        proc.stdin.write((password + "\n").encode())
        port = int(await asyncio.wait_for(proc.stdout.readline(), 5))
        runner = web.AppRunner(
            broker.application(), access_log=None, shutdown_timeout=1
        )
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        broker_url = f"ws://127.0.0.1:{runner.addresses[0][1]}/signal"
        with patch.dict(os.environ, MAESTRO_LOOPBACK_TEST="1"):
            end = mesh.Endpoint(
                transport.load(),
                broker_url,
                [f"turn:test:{password}@127.0.0.1:{port}"],
                True,
            )
            key = identity.secret()
            async with asyncio.timeout(25):
                a, b = await asyncio.gather(
                    end.connect(key, "hub"), end.connect(key, "node")
                )
                self.addCleanup(a.close)
                self.addCleanup(b.close)
                self.assertEqual((a.state, b.state), ("relayed", "relayed"))
                message = {"text": "abc" * 50000}
                await a.send(message)
                self.assertEqual(await b.receive(), message)
