"""Check the phone boundary without a real tailnet or provider account."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from . import console, control, phone


class PhoneConsole(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        with patch(
            "subprocess.check_output",
            return_value=b'{"BackendState":"Running","Self":{"DNSName":"test.example.ts.net."}}',
        ):
            self.access = phone.configure(self.home, "test@example.org")
        self.hub = control.Hub(self.home, "ws://127.0.0.1:8790/signal")
        self.addCleanup(self.hub.close)
        r = self.hub.registry
        await asyncio.to_thread(r.set_owner, "owner", "Temporary password for testing")
        from .identity import decode_invite, secret

        invite = decode_invite(r.invite("Desktop", "console", 0, self.hub.broker))
        r.enroll(invite["peer"], invite["secret"], secret())
        self.node = SimpleNamespace(
            device=invite,
            online=asyncio.Event(),
            change=lambda: None,
            request=lambda data: self.hub.handle(invite["peer"], data),
        )
        self.node.online.set()
        self.headers = {
            "Host": self.access.host,
            "Tailscale-User-Login": self.access.login,
            "Origin": "https://" + self.access.host,
            "X-Maestro": "1",
        }
        self.client = TestClient(
            TestServer(console.application(self.node, phone.PORT, self.access))
        )
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_access(self):
        for header in (
            {"Host": "elsewhere"},
            {"Tailscale-User-Login": "other@example.org"},
            {"Tailscale-User-Login": ""},
            {"Origin": "http://" + self.access.host},
        ):
            res = await self.client.post(
                "/api/v1/sessions", headers=self.headers | header, json={}
            )
            self.assertEqual(res.status, 403)
        self.assertEqual(
            (await self.client.get("/", headers={"Host": self.access.host})).status, 403
        )
        res = await self.client.get("/", headers=self.headers)
        self.assertIn("Sign in", await res.text())
        self.assertIn(
            "wss://" + self.access.host, res.headers["Content-Security-Policy"]
        )
        self.assertEqual(
            (await self.client.get("/api/v1/workspace", headers=self.headers)).status,
            401,
        )
        res = await self.client.post(
            "/api/v1/sessions",
            headers=self.headers,
            json=dict(username="owner", password="Temporary password for testing"),
        )
        self.assertEqual(await res.json(), {"authenticated": True})
        cookie = res.headers["Set-Cookie"]
        for word in ["__Host-", "Secure", "HttpOnly", "SameSite=Strict"]:
            self.assertIn(word, cookie)
        auth = self.headers | {"Cookie": cookie.split(";")[0]}
        self.assertEqual(
            (await self.client.get("/api/v1/workspace", headers=auth)).status, 200
        )
        async with self.client.ws_connect("/api/v1/live", headers=auth) as ws:
            self.node.change()
            self.assertEqual(await ws.receive_str(timeout=3), "changed")
        await self.client.delete("/api/v1/sessions/current", headers=auth)
        self.assertEqual(
            (await self.client.get("/api/v1/workspace", headers=auth)).status, 401
        )
        self.access.path.unlink()
        self.assertEqual((await self.client.get("/", headers=auth)).status, 403)

    async def test_fail_closed(self):
        self.node.online.clear()
        self.assertEqual((await self.client.get("/", headers=self.headers)).status, 503)
        self.node.device["role"] = "worker"
        with self.assertRaises(PermissionError):
            console.application(self.node, phone.PORT, self.access)
        with self.assertRaises(ValueError):
            phone.Phone("unrelated.example.org", "owner", self.access.path)
