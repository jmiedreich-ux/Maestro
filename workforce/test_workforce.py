import json, tempfile, threading, time, unittest, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from maestro import server
from model import Store, LEASE
from worker import Client, execute


class Workforce(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.file = self.path / "office.db"
        self.db = Store(self.file)
        self.lead = self.agent("Leader")
        self.dev = self.agent("Developer")
        self.admin = self.agent("System administrator", "Host inventory")
        self.p = self.project("One")

    def agent(self, role, runtime="Custom CLI"):
        return self.db.run(
            "agent",
            dict(name=role, role=role, runtime=runtime, memory="Experience " + role),
        )

    def project(self, name):
        return self.db.run(
            "project",
            dict(
                name=name,
                lead=self.lead["id"],
                team=[self.dev["id"], self.admin["id"]],
                goal="Check " + name,
                start=True,
            ),
        )["id"]

    def poll(self, actor, paths=None):
        return self.db.run(
            "poll",
            dict(
                machine="node",
                os="Linux",
                runtime="Custom CLI",
                projects=paths or [self.p],
            ),
            actor["key"],
        )

    def finish(self, actor, job, **extra):
        return self.db.run(
            "finish",
            dict(id=job["id"], lease=job["lease"], ok=True, result="complete", **extra),
            actor["key"],
        )

    def state(self):
        return self.db.run("state", {})

    def serve(self):
        srv = server(self.file)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.base = "http://127.0.0.1:" + str(srv.server_port)

    def test_race_and_restart(self):
        with ThreadPoolExecutor(8) as ex:
            answers = list(ex.map(self.poll, [self.lead] * 8))
        self.assertEqual(sum(bool(r) for r in answers), 1)
        job = next(r["job"] for r in answers if r)
        self.db = Store(self.file)
        self.finish(
            self.lead, job, assignments=[dict(agent=self.dev["id"], task="Implement")]
        )
        self.finish(
            self.lead, job, assignments=[dict(agent=self.dev["id"], task="Implement")]
        )
        self.assertEqual(len(self.state()["jobs"]), 2)
        self.assertNotIn(job["lease"], str(self.state()))

    def test_expired_lease_requires_owner(self):
        old = self.poll(self.lead)["job"]
        with patch("model.time.time", return_value=time.time() + LEASE + 5):
            self.assertFalse(self.poll(self.lead))
            self.assertEqual(self.state()["jobs"][old["id"]]["state"], "attention")
        self.db.run("retry", dict(id=old["id"]))
        new = self.poll(self.lead)["job"]
        with self.assertRaises(ValueError):
            self.finish(self.lead, old)
        self.finish(self.lead, new)

    def test_isolation_rotation_and_pause(self):
        other = self.project("Other")
        self.db.run("message", dict(project=other, text="different scope"))
        self.db.run("status", dict(project=self.p, status="paused"))
        self.assertFalse(self.poll(self.lead))
        self.db.run("status", dict(project=self.p, status="active"))
        b = self.poll(self.lead)
        self.assertNotIn("different scope", str(b))
        self.assertNotIn("Experience Developer", str(b))
        with self.assertRaises(ValueError):
            self.finish(self.dev, b["job"])
        with self.assertRaises(ValueError):
            self.finish(
                self.lead,
                b["job"],
                assignments=[
                    dict(agent=self.dev["id"], task="x"),
                    dict(agent="missing", task="y"),
                ],
            )
        self.assertEqual(len(self.state()["jobs"]), 2)
        self.db.run("key", dict(id=self.lead["id"]))
        with self.assertRaises(PermissionError):
            self.poll(self.lead)

    def test_concurrent_projects(self):
        other = self.project("Two")
        self.db.run(
            "task", dict(project=other, agent=self.dev["id"], task="independent")
        )
        with ThreadPoolExecutor(2) as ex:
            a = ex.submit(self.poll, self.lead)
            b = ex.submit(self.poll, self.dev, [other])
            self.assertEqual(
                {a.result()["project"]["id"], b.result()["project"]["id"]},
                {self.p, other},
            )
        self.assertEqual(
            sum(j["state"] == "running" for j in self.state()["jobs"].values()), 2
        )

    def test_files_round_trip(self):
        self.serve()
        cli = Client(self.base, self.lead["key"])
        with ThreadPoolExecutor(1) as ex:
            future = ex.submit(
                execute,
                cli,
                dict(
                    runtime="Custom CLI",
                    transport="files",
                    timeout=6,
                    projects={
                        self.p: dict(workspace=str(self.path), shared=str(self.path))
                    },
                ),
            )
            for _ in range(100):
                req = list(self.path.rglob("*.request.json"))
                if req:
                    break
                time.sleep(0.03)
            self.assertNotIn("lease", json.loads(req[0].read_text())["job"])
            tmp = self.path / "return.tmp"
            tmp.write_text(
                json.dumps(
                    dict(result="Read on shared drive", rules="Work in common folder")
                )
            )
            tmp.replace(str(req[0]).replace(".request.json", ".result.json"))
            self.assertTrue(future.result())
        self.assertEqual(
            self.state()["projects"][self.p]["rules"], "Work in common folder"
        )

    def test_delegation_and_real_processes(self):
        self.serve()
        cfg = dict(
            machine="node",
            projects={self.p: dict(workspace=str(self.path))},
            runtime="Custom CLI",
        )

        def client(a):
            return Client(self.base, a["key"])

        with self.assertRaises(ValueError):
            client(self.dev).call("state")
        with self.assertRaises(ValueError):
            Client(self.base, "wrong").call("poll")
        command = [
            sys.executable,
            "-c",
            """import json,sys,os
prompt=sys.stdin.read()
assert 'MAESTRO_KEY' not in os.environ
assert 'Experience Leader' in prompt
open(os.environ['MAESTRO_RESULT'],'w').write(json.dumps(dict(result='Plan', assignments=%r)))
"""
            % [dict(agent=x["id"], task="Inspect") for x in [self.dev, self.admin]],
        ]
        execute(client(self.lead), dict(cfg, command=command))
        command = [
            sys.executable,
            "-c",
            "from pathlib import Path;Path('proof.txt').write_text('ok');print('Developer complete')",
        ]
        execute(client(self.dev), dict(cfg, command=command))
        self.assertEqual((self.path / "proof.txt").read_text(), "ok")
        self.assertFalse(self.poll(self.lead))
        execute(client(self.admin), dict(cfg, runtime="Host inventory"))
        review = self.poll(self.lead)["job"]
        self.assertIn("Developer complete", review["task"])
        self.assertIn("free_GiB", review["task"])
        self.finish(self.lead, review)
        self.assertEqual(
            [j["state"] for j in self.state()["jobs"].values()], ["done"] * 4
        )

    def test_setup_and_dynamic_workspace(self):
        import subprocess, os

        self.serve()
        config = self.path / "runner.json"
        root = self.path / "approved"
        env = dict(os.environ, MAESTRO_KEY=self.admin["key"])
        cmd = [sys.executable, str(Path(__file__).with_name("worker.py")), str(config)]
        subprocess.run(
            cmd + ["--setup"],
            input=f"{self.base}\n{root}\ny\n",
            env=env,
            text=True,
            check=True,
            capture_output=True,
        )
        self.assertNotIn(self.admin["key"], config.read_text())
        self.assertTrue((root / self.p).is_dir())
        other = self.project("Fresh")
        j = self.db.run(
            "task", dict(project=other, agent=self.admin["id"], task="Check host")
        )["id"]
        subprocess.run(cmd + ["--check"], env=env, check=True, capture_output=True)
        subprocess.run(cmd + ["--once"], env=env, check=True, capture_output=True)
        self.assertEqual(self.state()["jobs"][j]["state"], "queued")
        (root / other).mkdir()
        subprocess.run(cmd + ["--once"], env=env, check=True, capture_output=True)
        self.assertIn("free_GiB", self.state()["jobs"][j]["result"])

    def test_handbook_memory_and_assignment_boundaries(self):
        self.db.run("handbook", dict(text="Use a separate branch"))
        b = self.poll(self.lead)
        self.assertEqual(b["handbook"], "Use a separate branch")
        self.finish(
            self.lead,
            b["job"],
            lesson="Check runtime first",
            rules="Use the shared brief",
            assignments=[dict(agent=self.dev["id"], task="Inspect")],
        )
        self.assertEqual(
            self.state()["agents"][self.lead["id"]]["suggestion"], "Check runtime first"
        )
        dev = self.poll(self.dev)
        self.assertEqual(dev["project"]["rules"], "Use the shared brief")
        self.assertNotIn("Check runtime first", str(dev))
        with self.assertRaises(ValueError):
            self.finish(
                self.dev,
                dev["job"],
                assignments=[dict(agent=self.admin["id"], task="Unauthorized")],
            )
        self.finish(self.dev, dev["job"])
        self.assertEqual(self.state()["projects"][self.p]["budget"], 22)

    def test_nonzero_exit_is_held(self):
        self.serve()
        execute(
            Client(self.base, self.lead["key"]),
            dict(
                projects={self.p: dict(workspace=str(self.path))},
                runtime="Custom CLI",
                command=[sys.executable, "-c", "raise SystemExit(7)"],
            ),
        )
        j = next(iter(self.state()["jobs"].values()))
        self.assertEqual(j["state"], "attention")
        self.assertIn("7", j["result"])

    def test_parallel_worker_and_model_handoff(self):
        self.serve()
        other = self.project("Parallel")
        for pid in (self.p, other):
            (self.path / pid).mkdir()
        client = Client(self.base, self.lead["key"])
        script = """import json,sys,time,os,pathlib
root=pathlib.Path.cwd()
ctx=json.loads(sys.stdin.read().splitlines()[-1])
assert os.environ['MAESTRO_PROJECT']==root.name
assert ctx['session']['id']==os.environ['MAESTRO_SESSION']
assert not ctx['session']['recent']
(root/'started').touch()
for _ in range(150):
 if (root/'release').exists():break
 time.sleep(.05)
else:raise RuntimeError()
print(json.dumps(dict(result='stage one',checkpoint=root.name+' checkpoint')))
"""
        follow = """import sys,os,json,pathlib
ctx=json.loads(sys.stdin.read().splitlines()[-1])
assert ctx['session']['checkpoint']==pathlib.Path.cwd().name+' checkpoint'
assert os.environ['MAESTRO_LEVEL']=='deep'
assert os.environ['MAESTRO_MODEL']=='test-model'
assert os.environ['MAESTRO_RUNTIME']=='Codex CLI'
print('second adapter')
"""
        option = dict(runtime="Codex CLI", model="test-model", level="deep")
        cfg = dict(
            workspace_root=str(self.path),
            runtime="Custom CLI",
            command=[sys.executable, "-c", script],
            profiles=[dict(**option, command=[sys.executable, "-c", follow])],
        )
        with ThreadPoolExecutor(3) as pool:
            jobs = [execute(client, cfg, pool) for _ in range(2)]
            for _ in range(100):
                if all(
                    (self.path / pid / "started").exists() for pid in (self.p, other)
                ):
                    break
                time.sleep(0.04)
            self.assertEqual(len(list(self.path.glob("*/started"))), 2)
            self.db.run(
                "task", dict(project=self.p, agent=self.lead["id"], task="continue")
            )
            self.assertFalse(execute(client, cfg, pool))
            self.db.run("switch", dict(**option, id=self.lead["id"]))
            state = self.state()
            self.assertEqual(
                [
                    j["engine"]["runtime"]
                    for j in state["jobs"].values()
                    if j["state"] == "running"
                ],
                ["Custom CLI"] * 2,
            )
            for pid in (self.p, other):
                (self.path / pid / "release").touch()
            for job in jobs:
                self.assertTrue(job.result())
        sessions = Store(self.file).run("state", {})["sessions"]
        before = sessions[self.lead["id"] + ":" + self.p]
        self.assertNotEqual(before["id"], sessions[self.lead["id"] + ":" + other]["id"])
        self.assertFalse(execute(client, {**cfg, "profiles": []}))
        self.assertTrue(execute(client, cfg))
        after = self.state()["sessions"][self.lead["id"] + ":" + self.p]
        self.assertEqual(after["turns"], 2)
        self.assertEqual(after["checkpoint"], "second adapter")
        self.assertEqual(before["id"], after["id"])
        self.assertNotEqual(before["thread"], after["thread"])
        self.assertNotIn(other, str(after))
        with self.assertRaises(ValueError):
            self.db.run(
                "switch",
                dict(id=self.lead["id"], runtime="Qwen CLI", model="not-installed"),
            )

    def test_leader_capacity_priority_and_reassignment(self):
        second = self.project("Later")
        p = self.state()["projects"][second]
        self.db.run("edit", {**p, "priority": "High"})
        self.db.run(
            "profile", dict(id=self.lead["id"], parallel="1", runtime="Custom CLI")
        )
        first = self.poll(self.lead, [self.p, second])["job"]
        self.assertEqual(first["project"], second)
        self.assertFalse(self.poll(self.lead))
        self.finish(self.lead, first)
        held = self.db.run(
            "task", dict(project=self.p, agent=self.dev["id"], task="Check host")
        )
        self.db.run("reassign", dict(id=held["id"], agent=self.admin["id"]))
        self.assertEqual(self.state()["jobs"][held["id"]]["agent"], self.admin["id"])
        with self.assertRaises(ValueError):
            self.db.run(
                "profile",
                dict(id=self.lead["id"], runtime="Custom CLI", role="Developer"),
            )

    def test_reject_overlapping_workspace(self):
        cfg = dict(
            runtime="Custom CLI",
            projects={
                "one": dict(workspace=str(self.path)),
                "two": dict(workspace=str(self.path / "child")),
            },
        )
        with self.assertRaisesRegex(ValueError, "overlapping"):
            execute(None, cfg)

    def test_leader_can_move_queued_work_and_get_one_blocker(self):
        j = self.poll(self.lead)["job"]
        self.finish(
            self.lead, j, assignments=[dict(agent=self.admin["id"], task="Inspect")]
        )
        self.db.run(
            "task", dict(project=self.p, agent=self.lead["id"], task="Check in")
        )
        check = self.poll(self.lead)
        item = check["queued"][0]
        self.finish(
            self.lead,
            check["job"],
            reassign=[dict(id=item["id"], agent=self.dev["id"])],
        )
        job = self.poll(self.dev)["job"]
        for _ in range(2):
            self.db.run(
                "finish",
                dict(id=job["id"], lease=job["lease"], ok=False, result="Blocked"),
                self.dev["key"],
            )
        follow = self.poll(self.lead)["job"]
        self.assertIn(job["id"], follow["task"])
        self.assertFalse(self.poll(self.lead))
        self.assertEqual(self.state()["jobs"][job["id"]]["state"], "attention")


if __name__ == "__main__":
    unittest.main()
