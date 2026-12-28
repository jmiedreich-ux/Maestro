"""Explicit project operations. Free text is opaque. The caller holds the Store transaction."""

import copy
import hashlib
import json
import time

from model import check, field
from . import operations as ops, topics


def snapshot(s, p, room):
    from . import governance as g

    work = ops.book(s)
    rows = [
        dict(
            id=x["id"],
            state=x["state"],
            task=x["task"],
            reason=x.get("reason", ""),
            sprint=x["sprint"],
            paths=x["paths"],
            jobs=len(x["jobs"]),
        )
        for x in work["plans"].values()
        if x["project"] == p["id"]
        and (x.get("room") or x.get("origin_room") or "channel." + p["id"] + ".general")
        == room
        and x["state"] != "Completed"
    ]
    ss = work["sprints"].get(p["id"], {})
    return dict(
        linked=rows,
        sprint=ss.get("current", ""),
        phase=ss.get("state", "Idle"),
        leader=p["lead"],
        source_access=not g.protected(p),
        project=p["id"],
        status=p["status"],
        room=room,
    )


def digest(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def _delegated(s,p,actor,grant):
    from v2.tool_policy import check_grant
    if grant is None:
        return actor==p["lead"]
    check(grant in {"schedule","schedule_many","defer","start_sprint"},"Unknown scheduling action.")
    check_grant(s,p,actor,grant)
    return actor in p["team"] and s["agents"][actor].get("enabled")


def _source(s, room, message, actor, grant):
    if message.get("catchup") or message.get("informational"):
        return False
    if message.get("target") != actor and actor not in message.get("deliveries", {}):
        return False
    if grant is None:
        return message["author"] == "captain" and not message.get("system")
    return message in s["_talk"]["rooms"].get(room, [])


def offer(s, p, r, m, actor, ctx, *, grant=None):
    from . import settings_files as settings

    if not _delegated(s,p,actor,grant) or not _source(s, r, m, actor, grant):
        return
    record = snapshot(s, p, r)
    record["operations"] = settings.options()["leader_actions"]
    record["can_close"] = r in topics.index(s)
    m["work_offer"] = digest(record)
    ctx["project_work"] = record


def defer_work(trial, p, x, when, r, source):
    from . import leader_session as session

    check(when in ("Next sprint", "Backlog"), "Choose a planned stage.")
    check(
        x["state"] in ("Active", "Reviewing", "Attention", "Next sprint", "Backlog")
        and not x.get("report_pending")
        and not x.get("session_review", {}).get("pending")
        and not any(
            j["state"] in ("running", "queued") for j in session.jobs(trial, x)
        ),
        "Work is still running. Its history has been preserved.",
    )
    previous = x["sprint"]
    x.setdefault("deferrals", []).append(
        dict(
            at=time.time(),
            state=x["state"],
            reason=x["reason"],
            sprint=previous,
            room=r,
            source=source,
            jobs=list(x["jobs"]),
        )
    )
    x.update(
        state=when,
        sprint="",
        reason="",
        origin_room=r,
        room="",
        progress=time.time(),
    )
    for key_to_clear in (
        "leader_signoff",
        "merge",
        "publication",
        "needs_decision",
    ):
        x.pop(key_to_clear, None)
    if previous:
        settle_sprint(trial, p, x, previous)


def settle_sprint(trial, p, x, previous):
    from . import governance as g
    work = ops.book(trial)
    ss = g.sprint(trial, p["id"])
    remaining = [w for w in work["plans"].values() if w["sprint"] == previous]
    manual = [w for w in work["plans"].values() if w.get("completed_sprint") == previous]
    if ss["current"] == previous and not remaining:
        ss["history"].append(
            dict(
                id=previous,
                number=ss["number"],
                state="Completed" if manual else "Deferred",
                count=len(manual) or 1,
                disposition="Manual" if manual else "Deferred",
                limitations=[],
                at=time.time(),
                message="Marked complete by the Captain." if manual else "Work deferred",
                assignments=[v["id"] for v in manual] or [x["id"]],
            )
        )
        ss.update(current="", state="Idle", continuation=0)
    # Removing work cannot authorize signing off the remainder.


def leader_direct(s, p, room, actor):
    """Only the current project Leader's own scoped DM can schedule project work."""
    agent = s["agents"].get(actor, {})
    return bool(
        p and p["id"] != "all" and room == f"dm.{p['id']}.{actor}"
        and actor == p["lead"] and actor in p["team"]
        and agent.get("enabled") and agent.get("role") == "Leader"
    )


def apply(s, p, r, m, actor, request, *, grant=None):
    """Validate capability, sender, scope and revision before committing any side effect."""
    from . import governance as g, leader_session as session, settings_files as settings

    check(
        isinstance(request, dict)
        and set(request) <= {"op", "assignment", "objective", "when", "close"},
        "Invalid project operation.",
    )
    group = s["_talk"].get("groups", {}).get(r.split(".")[-1], {}) if r.startswith("group.") else {}
    private = r == f"dm.{p['id']}.{actor}" or (
        r.startswith("group." + p["id"] + ".") and group.get("project") == p["id"]
        and actor in group.get("members", []))
    direct_schedule = (
        (leader_direct(s, p, r, actor) or grant and private)
        and (request.get("op") in ("begin","start_sprint") or
             (request.get("op") == "defer" and grant == "defer") or
             (request.get("op") == "schedule" and request.get("when") in ("Next sprint", "Backlog")))
        and not request.get("close") and not m.get("informational") and not m.get("catchup")
        and m in s["_talk"]["rooms"].get(r, [])
    )
    check(
        p
        and (direct_schedule or r.startswith("channel." + p["id"] + "."))
        and _delegated(s,p,actor,grant)
        and _source(s, r, m, actor, grant)
        and p["status"] == "active"
        and actor in p["team"],
        "Project access changed.",
    )
    record = snapshot(s, p, r)
    record["operations"] = settings.options()["leader_actions"]
    record["can_close"] = r in topics.index(s)
    check(
        m.get("work_offer") == digest(record), "Linked work changed. Please try again."
    )
    op = field(request, "op")
    if grant:
        allowed = ("begin", "schedule") if grant in ("schedule", "schedule_many") else (grant,)
        check(op in allowed and not request.get("close"), "Choose a permitted scheduling action.")
    check(op in record["operations"], "This action is disabled in Settings.")
    check(
        not request.get("close") or "close" in record["operations"],
        "Closing is disabled in Settings.",
    )
    check(
        (op in ("begin", "schedule", "relay", "resume") or "objective" not in request)
        and (op in ("schedule", "defer") or "when" not in request),
        "Unexpected action fields.",
    )
    # Scope retries to this turn's message, agent, room and exact authorized action.
    key_hash = digest([actor, r, m["id"], request])
    if op in ("schedule", "begin") and key_hash in m.get("work_receipts", {}):
        return dict(m["work_receipts"][key_hash])
    # Only publish the changes to Store after the entire request validates.
    trial = {**s, **{k: copy.deepcopy(s[k]) for k in ("_operations", "jobs", "events")}}
    work = ops.book(trial)
    key = request.get("assignment", "")
    x = work["plans"].get(key)
    close = request.get("close", False)
    check(
        type(close) == bool and (not close or op in ("close", "schedule", "defer")),
        "Invalid close request.",
    )
    if close or op == "close":
        item = topics.index(s).get(r)
        check(
            item and item["project"] == p["id"] and item["state"] != "Completed",
            "Only an open project conversation can be closed.",
        )
        check(
            not m.get("remaining")
            and not any(
                v["id"] != m["id"] and v.get("status") in ("waiting", "answering")
                for v in s["_talk"]["rooms"][r]
            ),
            "Another reply is pending.",
        )
    if op in ("defer", "resume", "relay"):
        from v2.sprint_control import work_held
        check(not work_held(trial,p["id"],key),"This assignment or its sprint is on hold.")
        check(
            x and x["project"] == p["id"] and (direct_schedule or any(v["id"] == key for v in record["linked"])),
            "Select linked work in this conversation.",
        )
    else:
        check(not key, "Unexpected assignment reference.")
    when = request.get("when", "Next sprint")
    check(when in ("Next sprint", "Backlog"), "Unknown work queue.")
    if op == "defer":
        origin = x.get("room") or x.get("origin_room") or "channel." + p["id"] + ".general"
        defer_work(trial, p, x, when, origin, m["id"])
        result = "Moved to " + when + "."
    elif op in ("schedule", "begin"):
        task = field(request, "objective", 6000)
        if op == "schedule":
            x = g.plan(trial, p, task, when)
            x["origin_room"] = r
            result = "Saved to " + when + "."
        else:
            from . import conversations
            # Team tools require a project channel. Only the work objective crosses over.
            target = conversations.project_room(p["id"]) if direct_schedule else r
            x = g.chat_plan(trial, p, target, task, "Now")
            if direct_schedule:
                x["origin_room"] = r
            result = "Started."
    elif op in ("resume", "relay"):
        check(
            x["state"] in ("Active", "Attention", "Reviewing"), "Select current work."
        )
        x.setdefault("observations", []).append(
            dict(id=m["id"], text=m["text"], at=m["at"])
        )
        x["leader_session"] = True
        j = session.send(trial, x, field(request, "objective", 6000, True) or m["text"])
        j.setdefault("reply_ids", []).append(m["id"])
        result = "Sent to the Leader session."
    elif op == "start_sprint":
        g.start(trial, p["id"])
        result = "Sprint started."
    else:
        check(op == "close", "Unknown project action.")
        result = "Conversation closed."
    if close or op == "close":
        from . import conversation_view
        check(not any(conversation_view.pending(v) for v in s["_talk"]["rooms"][r]),
              "This conversation still has a Captain request.")
        check(
            not any(j["state"] in ("running", "queued") for j in topics.jobs(s, r)),
            "Active work still uses this conversation.",
        )
        result = (
            "Conversation closed."
            if op == "close"
            else result + " Conversation closed."
        )
    receipt = dict(
        op=op,
        at=time.time(),
        source=m["id"],
        by=actor,
        assignment=x["id"] if x else "",
        room=r,
        result=result,
    )
    if x:
        x.setdefault("receipts", []).append(receipt)
    ops.log(trial, op, result, p["id"])
    for k in ("_operations", "jobs", "events"):
        s[k] = trial[k]
    if close or op == "close":
        item.update(state="Completed", version=item["version"] + 1)
        for row in s["_talk"]["rooms"][r]:
            if row.get("completion"):
                row["completion"]["closed"] = True
    if op in ("schedule", "begin"):
        m.setdefault("work_receipts", {})[key_hash] = receipt
    m["work_receipt"] = receipt
    return receipt
