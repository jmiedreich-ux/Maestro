"""Offline delegation, chosen review and direct Git. python -m v2.tests.grant_path /path/to/office.db"""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import model
from network import agent_files, conversations, delivery, github_link, operations, sprints
from ..base import SessionSpec
from ..runtime import Runtime, available
from ..worktrees import prepare
from .worktree_delivery import commit, copy_source, git


def state_of(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return json.loads(db.execute("SELECT data FROM state").fetchone()[0])


async def exercise(root, source):
    original = state_of(source)
    agents = [a for a in original["agents"].values()
              if a.get("local") and available(a) and model.model_allowed(original, a["runtime"], a.get("model"))]
    leader = next(a for a in agents if a["role"] == "Leader")
    worker = next(a for a in agents if a["role"] in ("Developer", "MCL Engineer"))
    reviewer = next(a for a in agents if a["id"] not in (leader["id"], worker["id"]))
    state = model.initial()
    state["_specialists"] = {"allowed": original["_specialists"]["allowed"]}
    state["agents"] = {a["id"]: a for a in (leader, worker, reviewer)}
    store = conversations.Workspace(root / "office.db")
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE state SET data=?", (json.dumps(state),))
    upstream = sprints.CACHE
    upstream.mkdir()
    git(upstream, "init", "--initial-branch=" + sprints.BRANCH)
    baseline = commit(upstream, copy_source(upstream, "base.py"))
    pid = store.run("project", dict(name="Maestro", goal="Integrate the session modules",
                    repo=sprints.REPO, lead=leader["id"], team=[worker["id"],reviewer["id"]]))["id"]
    room = conversations.project_room(pid)
    sid = model.uid()
    paired = "--paired" in sys.argv
    if paired:
        from ..host import _checkout
        source = delivery.export_bundle(sprints.REPO,None)
        tree=_checkout(root,sid,dict(agent=worker["id"],project=pid,repo=sprints.REPO,readonly=False),
                       dict(source,branch=sprints.BRANCH))
    else:
        tree = prepare(root, pid, worker["id"], sid, sprints.REPO)
    runtime = Runtime(SimpleNamespace(home=root, store=store, changed=lambda: None))
    try:
        spec = SessionSpec(sid, worker["id"], room, cwd=tree, host="paired" if paired else "local", project=pid,
                           provider="claude" if worker["runtime"] == "Claude Code CLI" else "codex")
        assert await runtime.store.ensure(spec) == sid

        def tool(agent, op, args, **extra):
            return store.run("v2_tool", dict(room=room, agent=agent["id"], tool=op,
                                             args=args, ids=[], **extra))

        def refused(agent, op, args):
            try:
                tool(agent, op, args)
            except (ValueError, PermissionError):
                return
            raise AssertionError("Unexpected authorization for " + op)

        assignment = dict(to=worker["name"].swapcase(), task="Add the session modules")
        plan = store.run("topic", dict(action="work", project=pid, id="general",
                         state="Now", text=assignment["task"]))["assignment"]
        assignment.update(assignment=plan, paths=["workforce/network"])
        from ..commands import check_access
        data=state_of(store.path)
        check_access(data,data["projects"][pid],room,worker["id"],"assign")
        refused(worker, "machine_maintenance", {"action":"inventory","host":"server"})

        def dispatch():
            result = tool(leader, "assign", assignment)
            assert result["assignment"] == plan
            job = result["job"]
            row = next(m for m in conversations.book(state_of(store.path))["rooms"][room]
                       if m.get("job") == job)
            return job, dict(room=room, ids=[row["id"]], agent=worker["id"])

        cancelled, message = dispatch()
        store.run("v2_status", dict(message, status="cancelled"))
        data = state_of(store.path)
        assert data["jobs"][cancelled]["state"] == "attention"
        note = conversations.book(data)["rooms"][room][-1]
        assert note.get("reply_to") == message["ids"][0] and note["fabric_to"] == leader["id"]
        assert note.get("deliveries")=={leader["id"]:"waiting"} and not note.get("reply_requested")
        print("PASS delegation with advisory file notes, membership, cancellation and one-way Leader alert")

        git(tree, "remote", "set-url", "--push", "origin", str(upstream))
        for name in ("host_files.py", "manager.py"):
            job, message = dispatch()
            store.run("v2_status", dict(message, status="answering", session=sid, turn=model.uid()))
            path = copy_source(tree, name)
            tip = commit(tree, path)
            git(tree, "push", "origin", "HEAD:refs/heads/changes")
            assert git(upstream, "rev-parse", "changes") == tip
            args = dict(assignment=job, status="done", revision=tip, summary="Added " + path + " in " + tip)
            assert tool(worker, "report", args)["status"] == "done"
            store.run("v2_status", dict(message, status="answered"))

        def ask_review(recipient):
            reply = tool(leader, "request_review", dict(assignment=plan, reviewer=recipient))
            assert reply["reviewer"] == reviewer["id"]
            row = conversations.book(state_of(store.path))["rooms"][room][-1]
            assert tip in row["text"]
            assert row["job"] == plan and row["fabric_to"] == reviewer["id"]
            return dict(room=room, ids=[row["id"]], agent=reviewer["id"])

        refused(leader, "request_review", dict(assignment=plan, reviewer=worker["id"]))
        first = ask_review(reviewer["name"].swapcase())
        store.run("v2_status", dict(first, status="failed", failure="Review interrupted"))
        second = ask_review(reviewer["id"])
        review = dict(assignment=plan, status="done", summary="Checked both published commits")
        refused(worker, "report", review)
        assert tool(reviewer, "report", review)["status"] == "done"
        store.run("v2_status", dict(second, status="answered"))
        current = operations.book(state_of(store.path))["plans"][plan]
        assert current["past_reviews"][-1]["status"] == "failed"
        assert current["session_review"]["summary"] == review["summary"]
        print("PASS named reviewer, retry by ID, own-work review refused and report returned")

        refused(leader, "deliver", dict(assignments=[plan], target="local"))
        signed = tool(leader, "sign_off", dict(assignment=plan, summary="Session modules checked",
                                              revision=tip, disposition="ACCEPTED"))
        assert signed["ready_for"] == "complete_sprint"
        tool(leader, "complete_sprint", dict(sprint=signed["sprint"]))
        data = state_of(store.path)
        work = operations.book(data)
        current = work["plans"][plan]
        assert current["state"] == "Completed" and current["revision"] == tip
        assert not any(data["jobs"][key].get("artifact") for key in current["jobs"])
        assert not any(event["kind"] in ("Integrate", "Publish") for event in work["events"])
        assert git(tree, "rev-parse", "HEAD") == tip
        assert git(upstream, "rev-parse", sprints.REF) == baseline
        print("PASS two native Git reports and signed sprint completion without integration")
    finally:
        await runtime.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    source = Path(sys.argv[1]).resolve()
    with TemporaryDirectory(prefix="maestro-grant-") as folder:
        root = Path(folder).resolve()
        with (patch.dict(os.environ, {"PATH": os.defpath, "HOME": str(root),
                                      "GIT_ALLOW_PROTOCOL": "file", "GIT_CONFIG_NOSYSTEM": "1",
                                      "GIT_AUTHOR_NAME": "Maestro", "GIT_COMMITTER_NAME": "Maestro",
                                      "GIT_AUTHOR_EMAIL": "test@maestro.invalid",
                                      "GIT_COMMITTER_EMAIL": "test@maestro.invalid"}, clear=True),
              patch.object(github_link, "enabled", False),
              patch.object(sprints, "CACHE", root / "upstream"),
              patch.object(delivery, "ROOT", root / "delivery"),
              patch.object(agent_files, "ROOT", root / "agents")):
            asyncio.run(exercise(root, source))
