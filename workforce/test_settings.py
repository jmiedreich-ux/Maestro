import os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import engines, worker
from maestro import server

SCRIPT = """#!/usr/bin/env python3
import sys
if '--version' in sys.argv or sys.argv[1:]==['login','status']:
    print('Test CLI')
else:
    assert '--sandbox' in sys.argv and 'read-only' in sys.argv
    text=sys.stdin.read()
    print('MAESTRO_OK' if 'MAESTRO_OK' in text else 'Project checked')
"""


def wait_for(f, timeout=9):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if result := f():
            return result
        time.sleep(0.08)
    raise AssertionError("Runtime failed to reach expected state")


class RuntimeSettings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.server = server(self.root / "store.db")
        self.addCleanup(self.server.server_close)
        self.db = self.server.store
        self.pair = self.db.run(
            "agent",
            dict(
                name="Arthur",
                role="Leader",
                runtime="Codex CLI",
                memory="Saved guidance",
            ),
        )
        self.aid = self.pair["id"]
        self.addCleanup(self.server.agents.close)

    def agent(self):
        return self.db.run("state", {})["agents"][self.aid]

    def control(self, action):
        return self.db.run(
            "control",
            dict(
                id=self.aid,
                action=action,
                runtime="Codex CLI",
                model="sample",
                level="high",
            ),
        )

    def test_binding_access(self):
        with self.assertRaises(ValueError):
            self.db.run("attach", dict(id=self.aid), self.pair["key"])
        self.db.run("attach", dict(id=self.aid))
        with self.assertRaises(PermissionError):
            self.db.run("identity", {}, self.pair["key"])
        self.assertEqual(self.agent()["memory"], "Saved guidance")
        with self.assertRaises(ValueError):
            self.control("apply")
        self.assertEqual(self.agent()["control"]["mode"], "stopped")

    def test_fixed_commands(self):
        for name in engines.TOOLS:
            with self.assertRaises(ValueError):
                engines.command(
                    dict(runtime=name, model="--dangerous"), {name: "fixture"}
                )
            if name == "Claude Code CLI":
                with self.assertRaisesRegex(ValueError, "live session"):
                    engines.command(dict(runtime=name), {name: "fixture"})
            else:
                self.assertEqual(engines.command(dict(runtime=name), {name: "fixture"})[0], "fixture")
        with self.assertRaises(ValueError):
            engines.validate(dict(runtime="Custom CLI"))

    def test_remote_control_no_shell(self):
        key = self.pair["key"]
        cmd = dict(tools={"Codex CLI": "test"}, machine="host", os="Windows")
        sync = lambda: self.db.run("sync", cmd, key)
        self.assertEqual(sync()["mode"], "original")
        self.control("applyStart")
        response = sync()
        self.assertEqual(response["mode"], "running")
        self.assertEqual(response["route"]["level"], "high")
        self.control("restart")
        self.assertNotEqual(sync()["revision"], response["revision"])
        self.control("stop")
        self.assertEqual(sync()["mode"], "stopped")
        self.control("original")
        self.assertEqual(sync()["mode"], "original")

    @unittest.skipIf(os.name == "nt", "POSIX fixture executable")
    def test_local_assignment_without_manual_config(self):
        fake = self.root / "fake"
        fake.write_text(SCRIPT)
        fake.chmod(0o700)
        with patch.object(engines, "discover", return_value={"Codex CLI": str(fake)}):
            self.db.run("attach", dict(id=self.aid))
            self.server.agents.launch()
            wait_for(lambda: self.agent()["control"].get("tools"))
            for op, expected in [("auth", "Signed in"), ("test", "Test passed")]:
                self.control(op)
                self.assertIn(
                    expected,
                    wait_for(lambda: self.agent()["control"]["check"].get("result")),
                )
            pid = self.db.run(
                "project", dict(name="Trial", lead=self.aid, goal="Review", start=True)
            )["id"]
            self.control("applyStart")
            wait_for(
                lambda: (
                    self.db.run("state", {})["jobs"][
                        next(iter(self.db.run("state", {})["jobs"]))
                    ]["state"]
                    == "done"
                )
            )
            self.assertEqual(
                self.db.run("state", {})["sessions"][self.aid + ":" + pid][
                    "checkpoint"
                ],
                "Project checked",
            )
            self.control("stop")
            wait_for(lambda: self.agent()["control"]["actual"] == "Stopped")
            self.server.agents.close()
            self.server.agents = worker.LocalAgents(self.db)
            self.addCleanup(self.server.agents.close)
            self.server.agents.launch()
            self.control("start")
            wait_for(lambda: self.agent()["control"]["actual"] == "Running")
            self.assertEqual(self.agent()["model"], "sample")
