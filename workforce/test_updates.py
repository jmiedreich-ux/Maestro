"""End-to-end checks with TLS, a paired service identity and real child processes."""

import json, shutil, tempfile, threading, time, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
import releases, relay, worker
from maestro import Handler, server
import runtime_hub
from windows import supervisor, build


def wait_for(predicate, timeout=18):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.15)
    raise AssertionError("Update failed to settle")


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.root = home / "runtime"
        self.root.mkdir()
        (self.root / "data").mkdir()
        for name in (*releases.FILES, "releases.py", "release.json"):
            shutil.copy(releases.ROOT / name, self.root / name)
        for name in ("supervisor.py", "runner.py"):
            shutil.copy(releases.ROOT / "windows" / name, self.root / name)
        srv = server(home / "workspace.db")
        self.addCleanup(srv.server_close)
        hub = runtime_hub.start(srv, Handler, "127.0.0.1", 0, home)
        self.addCleanup(hub.server_close)
        self.addCleanup(hub.shutdown)
        self.db = srv.store
        self.aid = self.db.run(
            "agent",
            dict(name="Oliver", role="System administrator", runtime="Host inventory"),
        )["id"]
        ticket = self.db.run("ticket", dict(id=self.aid))["ticket"]
        config = relay.pair(
            runtime_hub.invitation(srv, ticket, self.aid), worker.Client
        )
        key = config.pop("key")
        self.client = worker.Client(srv.endpoint, key, srv.certificate)
        config.update(
            service="MaestroRuntime-" + self.aid,
            projects={},
            provision=True,
            workspace_root=str(home / "work"),
        )
        (self.root / "runtime.json").write_text(json.dumps(config))
        (self.root / "binding.key").write_text(key)
        self.before = self.immutable()
        self.base = releases.published()
        self.new = releases.bundle()
        self.new["files"]["worker.py"] += "\n# Sample upgrade\n"
        self.new.update(version="0.3.0", digest=releases.fingerprint(self.new["files"]))
        self.target = {k: self.new[k] for k in ("version", "digest")}

    def immutable(self):
        return [
            (self.root / path).read_bytes() for path in ("runtime.json", "binding.key")
        ]

    def agent(self):
        return self.db.run("state", {})["agents"][self.aid]

    def request(self):
        self.db.run("queue_update", dict(id=self.aid, digest=self.target["digest"]))

    def test_hub_update(self):
        stop = threading.Event()
        t = threading.Thread(
            target=supervisor.supervise,
            args=(self.client, stop, self.root),
            daemon=True,
        )
        t.start()
        try:
            wait_for(lambda: self.agent().get("installed") == self.base)
            with (
                patch.object(releases, "published", return_value=self.target),
                patch.object(releases, "bundle", side_effect=self.server_payload),
            ):
                self.request()
                wait_for(lambda: self.agent()["update"]["status"] == "installed")
            self.assertEqual(self.immutable(), self.before)
            self.assertEqual(self.agent()["installed"], self.target)
            self.assertEqual(
                json.loads((self.root / "data" / "active.json").read_text())[
                    "previous"
                ],
                self.base,
            )
        finally:
            stop.set()
            t.join(6)
        self.assertFalse(t.is_alive())

    original = staticmethod(releases.bundle)

    def server_payload(self, *args):
        return self.original(*args) if args else self.new

    def test_rollback_and_modified_files(self):
        with patch.object(self.client, "call", return_value=self.new):
            req = dict(request="one", target=self.target)
            state = supervisor.activate(
                self.root, self.client, req, dict(current=self.base), lambda meta: False
            )
            self.assertEqual(state["outcome"], "rolled back")
            self.assertEqual(state["current"], self.base)
            self.new["files"]["worker.py"] += "\n# unexpected"
            state = supervisor.activate(
                self.root, self.client, req, state, lambda meta: True
            )
            self.assertEqual(state["outcome"], "failed")
            self.assertEqual(state["current"], self.base)
            self.assertEqual(self.immutable(), self.before)

    def test_owner_approval_busy_and_cancel(self):
        self.client.call("runtime_report", installed=self.base)
        lead = self.db.run(
            "agent", dict(name="Arthur", role="Leader", runtime="Codex CLI")
        )["id"]
        project = self.db.run(
            "project", dict(name="Task", goal="Test", lead=lead, team=[self.aid])
        )["id"]
        for task in ("One", "Two"):
            self.db.run("task", dict(project=project, agent=self.aid, task=task))
        import socket

        registration = dict(
            machine=socket.gethostname(),
            os="Windows",
            runtime="Host inventory",
            projects=[project],
        )
        j = self.client.call("poll", **registration)["job"]
        with patch.object(releases, "published", return_value=self.target):
            self.request()
        self.assertFalse(self.client.call("runtime_report", installed=self.base))
        self.client.call("finish", id=j["id"], lease=j["lease"], ok=True, result="Done")
        self.assertFalse(self.client.call("poll", **registration))
        self.assertIn(
            "request", self.client.call("runtime_report", installed=self.base)
        )
        with self.assertRaises(ValueError):
            self.client.call("cancel_update", id=self.aid)
        self.db.run("cancel_update", dict(id=self.aid))
        self.assertIn("job", self.client.call("poll", **registration))

    def test_real_child_startup_failure_preserves_current(self):
        self.new["files"]["worker.py"] = "raise RuntimeError('Broken preview')"
        self.new["digest"] = releases.fingerprint(self.new["files"])
        self.target["digest"] = self.new["digest"]
        with patch.object(self.client, "call", return_value=self.new):
            result = supervisor.activate(
                self.root,
                self.client,
                dict(request="bad", target=self.target),
                dict(current=self.base),
                lambda meta: (
                    supervisor.child(self.root, meta, threading.Event(), True) == 0
                ),
            )
        self.assertEqual(result["outcome"], "rolled back")
        self.assertEqual(result["current"], self.base)
        self.assertEqual(
            supervisor.child(self.root, self.base, threading.Event(), True), 0
        )

    def test_bootstrap_package(self):
        package = self.root / "upgrade.zip"
        build.upgrade(package)
        with zipfile.ZipFile(package) as z:
            self.assertIsNone(z.testzip())
            for file in z.namelist():
                if file.endswith(".py"):
                    compile(z.read(file), file, "exec")
            z.extractall(self.root)
        supervisor.validate(self.root / "Maestro-Upgrade", self.base)
