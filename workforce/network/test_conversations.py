"""Exercise real store transitions. No external model accounts are used."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from . import control
from .conversations import Workspace
from .test_network import eventually


class Conversations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_op = Workspace(Path(tmp.name) / "test.db").run
        self.keys = {}

        def member(name, role):
            res = self.run_op("agent", dict(name=name, role=role, runtime="Codex CLI"))
            self.keys[res["id"]] = res["key"]
            return res["id"]

        self.a = member("Lead", "Leader")
        self.b = member("Dev", "Developer")
        self.c = member("Other", "Developer")
        self.p = self.run_op(
            "project",
            dict(name="Release", goal="Try communications", lead=self.a, team=[self.b]),
        )["id"]
        self.channel = "channel." + self.p + ".testing"
        self.room = "plan." + self.p + "." + self.a
        for aid in (self.a, self.b):
            self.sync(aid)
            self.run_op(
                "control", dict(id=aid, action="applyStart", runtime="Codex CLI")
            )

    def sync(self, aid):
        return self.run_op(
            "sync",
            dict(machine="fixture", os="test", tools={"Codex CLI": "/fixture"}),
            self.keys[aid],
        )

    def post(self, room, text, **kwargs):
        return self.run_op("post", dict(room=room, text=text, **kwargs))

    def answer(self, aid, t, text, **kwargs):
        return self.run_op(
            "answer",
            dict(id=t["id"], lease=t["lease"], text=text, **kwargs),
            self.keys[aid],
        )

    def history(self, r):
        return self.run_op("history", dict(room=r))["messages"]

    def state(self):
        return self.run_op("state", {})

    def poll(self, aid):
        return self.run_op(
            "poll",
            dict(
                runtime="Codex CLI",
                machine="fixture",
                os="test",
                projects=[self.p],
                revision=self.sync(aid)["revision"],
            ),
            self.keys[aid],
        )

    def test_privacy_scope_and_no_work(self):
        dm = "dm.all." + self.b
        self.post(dm, "Sensitive discussion")
        self.assertNotIn("conversation", self.sync(self.a))
        t = self.sync(self.b)["conversation"]
        self.assertNotIn("conversation", self.sync(self.b))
        with self.assertRaises(PermissionError):
            self.answer(self.a, t, "Wrong author")
        self.answer(
            self.b, t, "Private answer", assignments=[{"agent": self.a, "task": "No"}]
        )
        with self.assertRaises(PermissionError):
            self.answer(self.b, t, "Repeat")
        self.assertNotIn("Private answer", json.dumps(self.state()))
        self.assertEqual(self.state()["talk"]["rooms"][dm]["unread"], 1)
        self.run_op("seen", dict(room=dm, ids=[self.history(dm)[1]["id"]]))
        self.assertEqual(self.state()["talk"]["rooms"][dm]["unread"], 0)
        self.post(dm, "Follow up")
        more = self.sync(self.b)["conversation"]
        self.assertIn("Private answer", str(more["context"]))
        self.answer(self.b, more, "Thanks")
        self.post("dm." + self.p + "." + self.b, "Project only")
        self.assertNotIn("Sensitive discussion", str(self.sync(self.b)))
        self.assertEqual(self.state()["jobs"], {})
        self.assertEqual(self.state()["projects"][self.p]["budget"], 24)
        with self.assertRaises(ValueError):
            self.post(self.channel, "Question", target=self.c)
        with self.assertRaises(ValueError):
            self.post("plan." + self.p + "." + self.b, "No access")

    def test_roadmap_revision_and_explicit_direction(self):
        self.post(self.room, "Confidential draft")
        t = self.sync(self.a)["conversation"]
        self.answer(
            self.a, t, "We could test this first.", milestone="Check private rooms."
        )
        item = self.state()["talk"]["plans"][self.p][0]
        self.assertEqual(item["status"], "Proposed")

        def edit(action, version, **d):
            return self.run_op(
                "milestone",
                dict(
                    project=self.p, id=item["id"], action=action, version=version, **d
                ),
            )

        edit("Revise", 1, text="Check room isolation.")
        with self.assertRaises(ValueError):
            edit("Approve", 1)
        edit("Approve", 2)
        self.assertFalse(self.state()["jobs"])
        self.run_op("direct", dict(agent=self.b, project=self.p, text="Verify access."))
        bundle = self.poll(self.b)
        self.assertEqual(bundle["briefing"]["milestones"], ["Check room isolation."])
        self.assertNotIn("Confidential draft", str(bundle))
        self.assertNotIn("Check private rooms.", str(bundle))
        edit("Override", 3, reason="Priority changed")
        self.assertEqual(len(self.state()["talk"]["decisions"][self.p]), 2)
        self.assertEqual(len(self.state()["jobs"]), 1)

    def test_channel_filters_threads_and_cancellation(self):
        for text in (
            "Running command git status",
            '{"token":"test"}',
            "One. Two. Three. Four.",
            "x" * 421,
            "DEBUG: preparing",
        ):
            with self.assertRaises(ValueError):
                self.post(self.channel, text)
        msg = self.post(self.channel, "@Dev what needs review?")
        turn = self.sync(self.b)["conversation"]
        self.answer(self.b, turn, "stdout: data")
        self.assertEqual(len(self.history(self.channel)), 1)
        self.assertEqual(self.history(self.channel)[0]["status"], "failed")
        self.run_op("resend", dict(room=self.channel, id=msg["id"]))
        self.answer(
            self.b,
            self.sync(self.b)["conversation"],
            "@Captain please review the changes.",
        )
        self.assertEqual(self.history(self.channel)[1]["parent"], msg["id"])
        self.assertEqual(self.state()["talk"]["rooms"][self.channel]["mentions"], 1)
        with self.assertRaises(ValueError):
            self.post(self.room, "No", parent=msg["id"])
        follow = self.post(self.channel, "@Dev what changed?", parent=msg["id"])
        turn = self.sync(self.b)["conversation"]
        self.run_op("cancelReply", dict(room=self.channel, id=follow["id"]))
        with self.assertRaises(PermissionError):
            self.answer(self.b, turn, "Late")

    def test_leadership_change_preserves_captain_history(self):
        self.post(self.room, "Old private topic")
        self.answer(
            self.a,
            self.sync(self.a)["conversation"],
            "Old reply",
            milestone="Unapproved idea",
        )
        self.post(self.room, "Pending request")
        old = self.sync(self.a)["conversation"]
        self.run_op("profile", dict(id=self.b, role="Leader", runtime="Codex CLI"))
        self.run_op(
            "edit",
            dict(
                id=self.p,
                lead=self.b,
                name="Release",
                goal="Try communications",
                team=[self.a],
            ),
        )
        with self.assertRaises(PermissionError):
            self.answer(self.a, old, "Late answer")
        with self.assertRaises(ValueError):
            self.post(self.room, "Wrong room")
        self.assertEqual(self.history(self.room)[0]["text"], "Old private topic")
        self.post("plan." + self.p + "." + self.b, "New topic")
        turn = self.sync(self.b)["conversation"]
        self.assertEqual(turn["context"]["history"], [])
        self.assertEqual(turn["context"]["project"]["proposals"], [])
        self.assertNotIn("Old private topic", str(turn))

    def test_real_question_allows_one_reply_only(self):
        self.run_op("task", dict(agent=self.b, project=self.p, task="Review status."))
        job = self.poll(self.b)["job"]
        self.run_op(
            "finish",
            dict(
                id=job["id"],
                lease=job["lease"],
                ok=True,
                result="#testing @Lead should we continue?\nRaw test output",
            ),
            self.keys[self.b],
        )
        t = self.sync(self.a)["conversation"]
        self.assertEqual(t["context"]["speaker"], "Dev")
        self.assertNotIn("Raw test output", str(t))
        self.answer(self.a, t, "@Dev please wait. Any blockers?")
        self.assertNotIn("conversation", self.sync(self.b))
        self.assertEqual(len(self.history(self.channel)), 2)
        self.assertEqual(len(self.state()["jobs"]), 1)
        self.assertEqual(self.state()["projects"][self.p]["budget"], 24)

    def test_completion_is_not_automatically_published(self):
        for text in ("raw tool output", "#testing Test passed.\nDEBUG: raw detail"):
            self.run_op("task", dict(agent=self.b, project=self.p, task="Check it."))
            job = self.poll(self.b)["job"]
            result = dict(id=job["id"], lease=job["lease"], ok=True, result=text)
            for _ in range(2):
                self.run_op("finish", result, self.keys[self.b])
        self.assertEqual(
            [m["text"] for m in self.history(self.channel)], ["Test passed."]
        )

    def test_file_and_decision_scope(self):
        d = self.run_op("decision", dict(project=self.p, text="Keep the deadline."))
        self.run_op(
            "decision",
            dict(
                project=self.p,
                prior=d["id"],
                text="Move it back.",
                reason="Test coverage",
            ),
        )
        self.run_op(
            "share", dict(project=self.p, name="Notes.md", body="Captain reference")
        )
        item = self.state()["talk"]["files"][self.p][0]
        self.assertNotIn("body", item)
        self.assertEqual(
            self.run_op("file", dict(project=self.p, id=item["id"]))["body"],
            "Captain reference",
        )
        with self.assertRaises(ValueError):
            self.run_op("share", dict(project=self.p, name="../file.md", body="no"))
        self.post(self.room, "What did we decide?")
        t = self.sync(self.a)["conversation"]
        self.assertNotIn("Keep the deadline.", str(t))
        self.assertIn("Move it back.", str(t))
        self.assertNotIn("Captain reference", str(t))

    def test_page_boundary_and_expiry(self):
        for i in range(63):
            self.post(self.channel, str(i))
        page = self.history(self.channel)
        first = self.run_op("history", dict(room=self.channel, before=page[0]["id"]))
        self.assertEqual([m["text"] for m in first["messages"]], ["0", "1", "2"])
        self.post(self.room, "Check")
        with patch("time.time", return_value=time.time() + 3700):
            self.assertNotIn("conversation", self.sync(self.a))
            self.assertEqual(self.history(self.room)[0]["status"], "failed")


@unittest.skipIf(os.name == "nt", "POSIX executable fixture")
class LocalDialogue(unittest.IsolatedAsyncioTestCase):
    async def test_local_managed_cli(self):
        with tempfile.TemporaryDirectory() as home:
            exe = Path(home) / "test-cli"
            exe.write_text("""#!/usr/bin/env python3
import sys,json
assert 'read-only' in sys.argv
question=json.loads(sys.stdin.read().splitlines()[-1])
assert question["message"]=="Any risks?"
print(json.dumps({"reply":"Review the permissions.","milestone":"Check access.","assignments":[{"task":"Invalid"}]}))
""")
            exe.chmod(0o700)
            hub = control.Hub(home, "ws://127.0.0.1/signal")
            run = hub.store.run
            aid = run("agent", dict(name="Pilot", role="Leader", runtime="Codex CLI"))[
                "id"
            ]
            pid = run("project", dict(lead=aid, name="Test", goal="Account access"))[
                "id"
            ]
            room = "plan." + pid + "." + aid
            run("attach", dict(id=aid))

            async def known():
                return run("state", {})["agents"][aid]["control"].get("tools")

            async def replied():
                return len(run("history", dict(room=room))["messages"]) == 2

            with patch("engines.discover", return_value={"Codex CLI": str(exe)}):
                try:
                    hub.agents.launch()
                    await eventually(known)
                    run(
                        "control",
                        dict(id=aid, action="applyStart", runtime="Codex CLI"),
                    )
                    run("post", dict(text="Any risks?", room=room))
                    await eventually(replied, 9)
                    state = run("state", {})
                    self.assertEqual(
                        state["talk"]["plans"][pid][0]["text"], "Check access."
                    )
                    self.assertFalse(state["jobs"])
                finally:
                    hub.close()
