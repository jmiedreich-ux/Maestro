"""Replay a recorded project Leader DM backlog request in a disposable, offline hub.

Run from workforce with python -m v2.tests.project_backlog PATH_TO_HUB.
Requires retained messages, a project channel, another team member and another project.
No fixture tasks, provider calls, real issue writes or changes to the source databases.
"""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from network import agent_files, control, conversations
from ..base import SessionSpec


def read_only(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def recorded(source):
    with read_only(source / "v2.db") as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("""
            SELECT s.id, s.agent, s.room, s.project, s.provider, s.host, t.arguments,
                   u.id AS turn, u.messages
            FROM tool_calls t JOIN sessions s ON s.id=t.session
            JOIN turns u ON u.session=t.session AND u.started<=t.at AND u.ended>=t.at
            WHERE t.tool='schedule_many' AND s.room LIKE 'dm.%' AND s.project<>''
            ORDER BY t.at DESC
        """):
            args = json.loads(row["arguments"])
            if args.get("items") and all(i["when"] == "backlog" for i in args["items"]):
                return row, args
    raise ValueError("A recorded direct-chat backlog batch is required.")


async def exercise(source, root):
    record, batch = recorded(source)
    aid, room, pid = record["agent"], record["room"], record["project"]
    ids = json.loads(record["messages"])
    agent_files.ROOT = root / "agents"
    agent_files.ROOT.mkdir()
    settings = source / "agents/_settings/System.md"
    if settings.is_file():
        shutil.copyfile(settings, agent_files.folder("_settings") / "System.md")
    office = root / "office.db"
    with read_only(source / "office.db") as db, closing(sqlite3.connect(office)) as copy:
        db.backup(copy)

    def snapshot():
        with read_only(office) as db:
            return json.loads(db.execute("SELECT data FROM state").fetchone()[0])

    initial = snapshot()
    project = initial["projects"][pid]
    assert project["lead"] == aid and room == f"dm.{pid}.{aid}"
    channel = conversations.project_room(pid)
    messages = initial["_talk"]["rooms"]
    owner = next(m for m in reversed(messages[channel]) if m["author"] == "captain"
                 and not any(m.get(k) for k in ("system", "catchup", "informational"))
                 and (m.get("target") == aid or aid in m.get("deliveries", {})))
    peer = next(k for k in project["team"] if k != aid and initial["agents"][k]["enabled"])
    other = next(k for k, p in initial["projects"].items()
                 if k != pid and p["status"] == "active" and p["lead"] == aid)
    hub = control.Hub(root, "", background=False)
    rt = hub.sessions
    try:
        if hub.store.run("v2_pending", dict(states=["waiting"])):
            raise ValueError("Use a snapshot with no pending deliveries.")
        spec = SessionSpec(record["id"], aid, room, project=pid, provider=record["provider"],
                           host=record["host"], cwd=root)
        sid = await rt.store.ensure(spec)
        binding = await rt.store.lookup(sid)

        async def replay(tool, args, key):
            return await rt.apply_call(sid, binding, record["turn"], tool, args, key, ids)

        def call(tool, args, **changes):
            data = dict(room=room, agent=aid, project=pid, ids=ids, tool=tool, args=args)
            return hub.store.run("v2_tool", {**data, **changes})

        def refused(tool, args, **changes):
            try:
                call(tool, args, **changes)
            except (ValueError, PermissionError):
                return
            raise AssertionError("Unexpected permission for " + tool)

        before = await replay("list_work", {}, "read")
        plans = initial["_operations"]["plans"]
        assert {r["id"] for r in before["assignments"]} == {
            k for k, x in plans.items() if x["project"] == pid}
        for tool, args in [("list_work", {}), ("schedule_many", batch)]:
            refused(tool, args, room="dm.all." + aid, project="")
            refused(tool, args, agent=peer)
            refused(tool, args, agent=peer, room=f"dm.{pid}.{peer}")
            refused(tool, args, project=other)
            refused(tool, args, room=f"dm.{other}.{aid}")
            refused(tool, dict(args, project=other))
        refused("schedule_many", batch, ids=[])
        refused("schedule_many", batch, ids=[owner["id"]])
        refused("schedule_many", batch, project=other, room=f"dm.{other}.{aid}")
        refused("start_sprint", {}, ids=[])
        refused("schedule", dict(batch["items"][0], when="now"), ids=[])
        mixed = batch["items"][:-1] + [dict(batch["items"][-1], when="now")]
        refused("schedule_many", dict(items=mixed), ids=[owner["id"]])
        assert snapshot()["_operations"]["plans"] == plans
        print("PASS project-only listing, unscoped, non-Leader, cross-project, owner and execution checks")

        saved = await replay("schedule_many", batch, "write")
        keys = [item["assignment"] for item in saved["results"]]
        assert len(set(keys)) == len(batch["items"])
        assert saved == await replay("schedule_many", batch, "repeat")
        assert call("schedule", batch["items"][0])["assignment"] == keys[0]
        after = await replay("list_work", {}, "read-back")
        rows = {r["id"]: r for r in after["assignments"]}
        state = snapshot()
        added = set(state["_operations"]["plans"]) - set(plans)
        for key, item in zip(keys, batch["items"]):
            x = state["_operations"]["plans"][key]
            assert x["project"] == pid
            if key in plans:
                # The owner may have moved a previously saved item since the request.
                # Replaying its receipt must preserve that later decision.
                assert x == plans[key] and rows[key]["state"] == plans[key]["state"]
                continue
            assert x["origin_room"] == room and not x["room"]
            assert rows[key]["task"] == item["objective"] and rows[key]["state"] == "Backlog"
            assert not rows[key]["sprint"] and not rows[key]["jobs"]
        assert added <= set(keys)
        print("PASS direct chat batch, read-back and retry", len(keys), "items,", len(added), "new")

        channel_args = dict(room=channel, ids=[owner["id"]])
        receipt = call("schedule", batch["items"][0], **channel_args)
        listed = call("list_work", {}, **channel_args)["assignments"]
        assert any(r["id"] == receipt["assignment"] and r["state"] == "Backlog" for r in listed)
        assert set(keys) <= {r["id"] for r in listed}
        final = snapshot()
        assert final["_operations"]["sprints"] == initial["_operations"]["sprints"]
        assert final["jobs"] == initial["jobs"]
        assert {k: len(v) for k, v in final["_talk"]["rooms"].items()} == {
            k: len(v) for k, v in messages.items()}
        print("PASS project channel list and scheduling, unchanged sprints, jobs and message counts")
        # Replay an actual start request, if retained, using only owner inputs that
        # existed at call time. Later steering messages may share the same turn.
        with read_only(source / "v2.db") as db:
            starts = db.execute("""
                SELECT t.arguments,u.messages,t.at FROM tool_calls t
                JOIN turns u ON u.session=t.session AND u.started<=t.at AND u.ended>=t.at
                WHERE t.session=? AND t.tool='schedule' ORDER BY t.at DESC
            """, (record["id"],))
            for raw, inputs, at in starts:
                args = json.loads(raw)
                if args.get("when") != "now":
                    continue
                inputs = json.loads(inputs)
                prior = [m["id"] for m in messages[room] if m["id"] in inputs and m["at"] <= at]
                if not prior:
                    continue
                result = call("schedule", args, ids=prior)
                key = result["assignment"]
                assert result["execution_room"] == channel
                assert call("schedule", args, ids=prior) == result
                started = snapshot()
                plan = started["_operations"]["plans"][key]
                assert plan["room"] == channel and plan["origin_room"] == room
                assert plan["project"] == pid and plan["task"] == args["objective"]
                posted = started["_talk"]["rooms"][channel][len(messages[channel]):]
                if key not in plans:
                    assert not plan["jobs"]
                    handoffs = [m for m in posted if m.get("sprint_signal")==plan["sprint"]]
                    assert len(handoffs)<=1
                    if handoffs:
                        assert handoffs[0]["target"]==aid and handoffs[0]["system"]
                print("PASS recorded immediate work, project handoff and retry")
                break
    finally:
        await rt.close()
        hub.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(exercise(Path(sys.argv[1]).resolve(), Path(tmp)))
