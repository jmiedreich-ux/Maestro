"""Offline owner grant and Git integration. python -m v2.tests.grant_path /path/to/office.db"""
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
from .worktree_delivery import PACKAGE, commit, copy_source, git


def state_of(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return json.loads(db.execute("SELECT data FROM state").fetchone()[0])


async def exercise(root, source):
    original = state_of(source)
    agents = [a for a in original["agents"].values()
              if available(a) and model.model_allowed(original, a["runtime"], a.get("model"))]
    leader = next(a for a in agents if a["role"] == "Leader")
    worker = next(a for a in agents if a["role"] in ("Developer", "MCL Engineer"))
    state = model.initial()
    state["_specialists"] = {"allowed": original["_specialists"]["allowed"]}
    state["agents"] = {a["id"]: a for a in (leader, worker)}
    store = conversations.Workspace(root / "office.db")
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE state SET data=?", (json.dumps(state),))
    upstream = sprints.CACHE
    upstream.mkdir()
    git(upstream, "init", "--initial-branch=" + sprints.BRANCH)
    baseline = commit(upstream, copy_source(upstream, "base.py"))
    pid = store.run("project", dict(name="Maestro", goal="Integrate the session modules",
                    repo=sprints.REPO, lead=leader["id"], team=[worker["id"]]))["id"]
    room = conversations.project_room(pid)
    sid = model.uid()
    paired = "--paired" in sys.argv
    if paired:
        from ..host import _artifact, _checkout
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

        assignment = dict(to=worker["name"].swapcase(), task="Add the session modules",
                          paths=[PACKAGE])
        refused(leader, "assign", assignment)
        grant = store.run("topic", dict(action="work", project=pid, id="general",
                          state="Now", text=assignment["task"], paths=[PACKAGE]))
        plan = grant["assignment"]
        assignment.update(assignment=plan)
        refused(leader, "assign", dict(assignment, paths=["workforce/network"]))
        refused(worker, "assign", assignment)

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
        print("PASS owner-only path grant, membership, cancellation and one-way Leader alert")

        receipts = []
        for name in ("host_files.py", "manager.py"):
            job, message = dispatch()
            store.run("v2_status", dict(message, status="answering", session=sid, turn=model.uid()))
            path = copy_source(tree, name)
            tip = commit(tree, path)
            args = dict(assignment=job, status="done", summary="Added " + path)
            prepared = tool(worker, "report", args, prepare_report=True)
            assert prepared["id"] == job and prepared["paths"] == [PACKAGE]
            refused(worker, "report", args)
            receipt = await runtime.capture(sid, job, args["summary"],receipt=_artifact(tree) if paired else None)
            assert receipt["session_tip"] == tip and receipt["base"] == baseline
            receipts.append(receipt)
            assert tool(worker, "report", args)["status"] == "done"
            store.run("v2_status", dict(message, status="answered"))

        request = dict(assignments=[plan], target="local")
        refused(leader, "deliver", request)
        tool(leader, "sign_off", dict(assignment=plan, summary="Session modules checked",
                                       disposition="ACCEPTED"))
        refused(leader, "deliver", dict(request, target="sprint"))
        envelope = tool(leader, "deliver", request)["delivery"]
        assert envelope["data"]["artifacts"] == receipts[-1:]
        assert not envelope["data"]["publish"]
        result = delivery.execute(envelope["event"], envelope["data"])
        assert not result.get("error") and not result["publication"]["published"]
        store.run("v2_delivery_result", dict(event=envelope["event"], result=result))
        current = operations.book(state_of(store.path))["plans"][plan]
        assert current["state"] == "Completed"
        assert current["publication"]["revision"] == result["revision"]
        assert git(tree, "rev-parse", "HEAD") == tip
        assert git(delivery.cache(sprints.REPO), "rev-parse", result["revision"] + "^{tree}") == git(tree, "rev-parse", "HEAD^{tree}")
        assert git(upstream, "rev-parse", sprints.REF) == baseline
        print("PASS two committed reports, exact Leader sign-off, latest squash only and local integration")
    finally:
        await runtime.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    source = Path(sys.argv[1]).resolve()
    with TemporaryDirectory(prefix="maestro-grant-") as folder:
        root = Path(folder).resolve()
        with (patch.dict(os.environ, {"PATH": os.defpath, "HOME": str(root),
                                      "GIT_ALLOW_PROTOCOL": "file"}, clear=True),
              patch.object(github_link, "enabled", False),
              patch.object(sprints, "CACHE", root / "upstream"),
              patch.object(delivery, "ROOT", root / "delivery"),
              patch.object(agent_files, "ROOT", root / "agents")):
            asyncio.run(exercise(root, source))
