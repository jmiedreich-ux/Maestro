"""Exercise real store transitions. No external model accounts are used."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model import uid
from . import agent_files
from .conversations import Workspace


class Conversations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.enterContext(patch.object(agent_files, "ROOT", root / "agents"))
        self.run_op = Workspace(root / "test.db").run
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
        self.room = "dm." + self.p + "." + self.a

    def post(self, room, text, **kwargs):
        return self.run_op("post", dict(room=room, text=text, **kwargs))

    def history(self, r):
        return self.run_op("history", dict(room=r))["messages"]

    def state(self):
        return self.run_op("state", {})

    def test_roadmap_revision_and_explicit_direction(self):
        self.post(self.room, "Confidential draft")
        self.run_op("proposal", dict(project=self.p, text="Check private rooms."))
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
        approved = self.state()["talk"]["plans"][self.p][0]
        self.assertEqual((approved["status"], approved["text"]), ("Approved", "Check room isolation."))
        with self.assertRaises(ValueError):
            self.run_op("direct", dict(agent=self.b, project=self.p, text="Verify access."))
        job = self.run_op("direct", dict(agent=self.a, project=self.p, text="Verify access."))
        self.assertEqual(self.state()["jobs"][job["id"]]["agent"], self.a)
        self.assertNotIn("Confidential draft", str(self.history(self.channel)))
        edit("Override", 3, reason="Priority changed")
        self.assertEqual(len(self.state()["talk"]["decisions"][self.p]), 2)
        self.assertEqual(len(self.state()["jobs"]), 1)

    def test_private_reply_published_once_in_original_room(self):
        question = self.post(self.room, "Check private room access.")
        reply = dict(room=self.room, agent_id=self.a, session=uid(), turn=uid(),
                     message_ids=[question["id"]], text="#testing Keep this answer private.")
        with self.assertRaises(PermissionError):
            self.run_op("v2_post", reply, self.keys[self.b])
        for _ in range(2):
            self.run_op("v2_post", reply)
        rows = self.history(self.room)
        self.assertEqual([m["text"] for m in rows], [question["text"], reply["text"]])
        self.assertEqual(rows[-1]["reply_to"], question["id"])
        self.assertEqual(self.history("plan." + self.p + "." + self.a), rows)
        self.assertEqual(self.history(self.channel), [])
        self.assertEqual(self.history("dm." + self.p + "." + self.b), [])
        with self.assertRaises(ValueError):
            self.post("dm." + self.p + "." + self.c, "Outside project membership")
        with self.assertRaises(ValueError):
            self.post(self.channel, "Quote a private message", reply_to=question["id"])

    def test_file_and_decision_scope(self):
        d = self.run_op("decision", dict(project=self.p, text="Keep the deadline."))
        replacement = self.run_op(
            "decision",
            dict(
                project=self.p,
                prior=d["id"],
                text="Move it back.",
                reason="Test coverage",
            ),
        )
        decisions = self.state()["talk"]["decisions"][self.p]
        self.assertEqual(decisions[0]["superseded"], replacement["id"])
        with self.assertRaises(ValueError):
            self.run_op("decision", dict(project=self.p, prior=d["id"], text="Again", reason="Stale"))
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
        other = self.run_op("project", dict(name="Other project", goal="Separate files", lead=self.a))
        with self.assertRaises(ValueError):
            self.run_op("file", dict(project=other["id"], id=item["id"]))

    def test_page_boundary(self):
        for i in range(63):
            self.post(self.channel, str(i))
        page = self.history(self.channel)
        self.assertEqual([m["text"] for m in page], [str(i) for i in range(3, 63)])
        first = self.run_op("history", dict(room=self.channel, before=page[0]["id"]))
        self.assertEqual([m["text"] for m in first["messages"]], ["0", "1", "2"])
        self.assertFalse(first["more"])
