import json, tempfile, unittest, ssl
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
from maestro import Handler, server
from worker import Client, execute
import runtime_hub, relay


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.s = server(self.path / "run.db")
        self.addCleanup(self.s.server_close)
        self.hub = runtime_hub.start(self.s, Handler, "127.0.0.1", 0, self.path)
        self.addCleanup(self.hub.server_close)
        self.addCleanup(self.hub.shutdown)
        self.db = self.s.store
        self.leader = self.db.run(
            "agent", dict(name="lead", role="Leader", runtime="Custom CLI")
        )
        self.admin = self.db.run(
            "agent",
            dict(name="support", role="System administrator", runtime="Host inventory"),
        )
        self.pid = self.db.run(
            "project",
            dict(
                name="team",
                lead=self.leader["id"],
                team=[self.admin["id"]],
                goal="check",
            ),
        )["id"]

    def code(self, a):
        return runtime_hub.invitation(
            self.s, self.db.run("ticket", dict(id=a["id"]))["ticket"]
        )

    def pair(self, a):
        response = relay.pair(self.code(a), Client)
        return Client(
            response["server"], response.pop("key"), response["certificate"]
        ), dict(
            **response,
            workspace_root=str(self.path / a["id"] / "work"),
            relay_root=str(self.path / a["id"] / "relay"),
            projects={},
            provision=True,
        )

    def test_private_listener(self):
        code = self.code(self.admin)
        info = relay.pair(code, Client)
        with self.assertRaises(ValueError):
            relay.pair(code, Client)
        with self.assertRaises(PermissionError):
            self.db.run("identity", {}, self.admin["key"])
        with self.assertRaises(URLError):
            Client(self.s.endpoint, info["key"]).call("identity")
        with self.assertRaises(ValueError):
            Client(self.s.endpoint, info["key"], self.s.certificate).call("state")
        ctx = ssl.create_default_context(cadata=self.s.certificate)
        with self.assertRaises(HTTPError) as err:
            urlopen(self.s.endpoint, context=ctx)
        self.assertEqual(err.exception.code, 404)
        self.assertNotIn(info["key"], str(self.db.run("state", {})))
        with patch("model.time.time", return_value=0):
            expired = self.code(self.leader)
        with self.assertRaises(ValueError):
            relay.pair(expired, Client)

    def test_offline_delivery_and_duplicate_ack(self):
        leader, lcfg = self.pair(self.leader)
        admin, acfg = self.pair(self.admin)
        execute(leader, lcfg)
        out = Path(lcfg["relay_root"]) / self.pid / "outbox"
        message = dict(to=self.admin["id"], text="please check")
        relay.put(out / "first.json", message)
        execute(leader, lcfg)
        relay.put(out / "first.json", message)
        execute(leader, lcfg)
        pending = admin.call("receive", projects=[self.pid])["messages"]
        self.assertEqual(len(pending), 1)
        with self.assertRaises(ValueError):
            leader.call("ack", id=pending[0]["id"])
        self.hub.shutdown()
        self.hub.server_close()
        h = runtime_hub.start(
            self.s, Handler, "127.0.0.1", self.hub.server_port, self.path
        )
        self.addCleanup(h.server_close)
        self.addCleanup(h.shutdown)
        self.db.run(
            "task", dict(project=self.pid, agent=self.admin["id"], task="Inspect")
        )
        self.assertTrue(execute(admin, acfg))
        received = list((Path(acfg["relay_root"]) / self.pid / "inbox").glob("*.json"))
        self.assertEqual(len(received), 1)
        self.assertEqual(json.loads(received[0].read_text())["text"], "please check")
        self.assertFalse(admin.call("receive", projects=[self.pid])["messages"])
        self.assertEqual(
            next(iter(self.db.run("state", {})["jobs"].values()))["state"], "done"
        )
        with self.assertRaises(ValueError):
            leader.call("send", project=self.pid, to="other", text="x", key="no")
        with self.assertRaises(ValueError):
            leader.call(
                "send",
                project=self.pid,
                to=self.admin["id"],
                text="different",
                key="first.json",
            )
