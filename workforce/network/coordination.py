"""Assignment-scoped Fabric and bounded Leader recovery."""

import time
import model
from model import check
from . import evidence, operations, source_review


def participants(s, x):
    p = s["projects"][x["project"]]
    return ({p["lead"]} | {s["jobs"][i]["agent"] for i in x["jobs"]}) & set(p["team"])


def mailbox(s, x, actor):
    if actor not in participants(s, x):
        return []
    return [m for m in x.get("fabric", []) if actor in (m["sender"], m["to"])][-24:]


def beat(s, actor, j, d, out, returning=False):
    x = operations.book(s)["plans"].get(j.get("assignment"))
    if not x or not (
        s["agents"][actor].get("local") or s["agents"][actor].get("host_id")
    ):
        return
    p = s["projects"][x["project"]]
    check(
        (returning or x["state"] == "Active")
        and p["status"] == "active"
        and not operations.book(s)["paused"],
        "Work paused.",
    )
    if j.get("paths"):
        from . import governance as g

        check(
            g.scoped_writer(s, x, j) and not g.protected(p) and g.project_repo(p) == j["repository"],
            "Project permissions changed.",
        )
    if d.get("crew_progress") and j.get("paths"):
        x["progress"] = time.time()
    items = d.get("crew_mail", [])
    check(isinstance(items, list) and len(items) <= 12, "Invalid Fabric batch.")
    from . import conversations as c, topics

    for msg in items:
        if (
            not isinstance(msg, dict)
            or not isinstance(msg.get("text"), str)
            or not isinstance(msg.get("to"), str)
        ):
            continue
        target = msg.get("to")
        text = msg.get("text", "").strip()
        if (
            actor not in participants(s, x)
            or target not in participants(s, x)
            or target == actor
            or not s["agents"][target]["enabled"]
        ):
            continue
        if not c.plain(text) or source_review.RISK.search(text):
            continue
        key = model.digest(
            "/".join(
                [
                    x["id"],
                    j["id"],
                    str(j["attempt"]),
                    actor,
                    model.field(msg, "key", 128),
                ]
            )
        )
        rows = x.setdefault("fabric", [])
        if any(v["id"] == key for v in rows):
            out.setdefault("crew_sent", []).append(msg["key"])
            continue
        if len(rows) >= 100:
            continue
        rows.append(
            dict(
                id=key, sender=actor, to=target, text=text, at=time.time(), job=j["id"]
            )
        )
        out.setdefault("crew_sent", []).append(msg["key"])
        room = x.get("room") or c.project_room(p["id"])
        if room in topics.index(s):
            topics.index(s)[room]["version"] += 1
        prefix = "@" + topics.label(s, target) + " "
        spoken = text if target in topics.names(s, p, text) else prefix + text
        m = c.append(s, room, actor, spoken)
        m.update(assignment=x["id"], fabric_to=target, mention=False)
        if (
            "?" in text
            and topics.capable(s, target)
            and not any(
                s["jobs"][i]["agent"] == target
                and s["jobs"][i]["state"] in ("running", "queued")
                for i in x["jobs"]
            )
            and sum(v.get("target") == target for _, v in c.pending(s)) < 12
        ):
            m.update(
                target=target, status="waiting", queued=time.time(), asked=[target]
            )
        operations.log(
            s,
            "Fabric",
            topics.label(s, actor) + " → " + topics.label(s, target),
            p["id"],
        )
    out["crew_mail"] = [m for m in mailbox(s, x, actor) if m["to"] == actor]


def order(s, x, job):
    from . import governance as g

    p = s["projects"][x["project"]]
    if (
        not job.get("paths")
        or not x.get("criteria")
        or job.get("artifact")
        or g.protected(p)
    ):
        return False
    if x.get("recovering"):
        return True
    pol = operations.limits(s, p["id"])
    if (
        x["cycles"] >= pol["cycles"] + x["extra"]
        or x["failures"] >= pol["failures"] + x["extra"]
        or len(x["jobs"]) >= pol["tasks"] + x["extra"]
        or job["attempt"] > pol["corrections"] + x["extra"]
    ):
        g.hold(s, x, "Recovery limit reached. Work and previous attempts retained.")
        return True
    if not job.get("ended"):
        job["ended"] = time.time()
    evidence.capture(s, job)
    request = model.new_job(
        s,
        p,
        p["lead"],
        "Resolve the blocked work within its existing scope. Read failure and staffing first. Decide whether to retry with a concrete correction, move it to another qualified team member, or stop for a genuine decision. Return JSON containing result and recovery: {action: retry, reassign or stop, agent: team member ID, instruction: specific next step}. Never repeat an unchanged failure or expand permissions. Return no assignments. The server carries out the selected action.",
    )
    request["recovery_for"] = job["id"]
    g.register(s, x, request, 0, [], {})
    x.update(state="Active", recovering=request["id"], progress=time.time())
    operations.log(s, "Leader recovery", job["id"], p["id"])
    return True


def resolve(s, x, j, d):
    from . import governance as g

    p = s["projects"][x["project"]]
    check(
        j["agent"] == p["lead"] and x.get("recovering") == j["id"],
        "Recovery belongs to the current Leader.",
    )
    prev = s["jobs"][j["recovery_for"]]
    check(
        prev["state"] == "attention" and prev["assignment"] == x["id"],
        "Stale recovery.",
    )
    x.pop("recovering")
    choice = d.get("recovery")
    if not isinstance(choice, dict):
        choice = {}
    action = choice.get("action")
    who = choice.get("agent") if action == "reassign" else prev["agent"]
    note = str(choice.get("instruction") or "").strip()
    pol = operations.limits(s, p["id"])
    if (
        (j["state"] != "done" and not (
            j["state"] == "attention" and action == "retry"
            and choice.get("agent") == who and g.receipts.accepted(j)
        ))
        or action not in ("retry", "reassign")
        or not note or len(note) > 8000
        or note == prev.get("correction")
        or g.protected(p)
    ):
        g.hold(s, x, j["result"][:500])
        return
    a = s["agents"].get(who) if isinstance(who, str) else None
    if not (
        who in p["team"]
        and a
        and (a.get("local") or a.get("host_id"))
        and a["enabled"]
        and a["role"] in ("Leader", "Developer", "MCL Engineer")
        and a["runtime"] in ("Codex CLI", "Claude Code CLI")
    ):
        g.hold(
            s, x, "Recovery needs a qualified project developer on a supported host."
        )
        return
    if who != prev["agent"]:
        if x["moves"] >= pol["reassignments"] + x["extra"] or (
            prev.get("batch") and who == p["lead"]
        ):
            g.hold(s, x, "No authorized reassignment remaining.")
            return
        x["moves"] += 1
        prev["temporary"] = {}
        if not prev.get("batch") and who != p["lead"]:
            if p["budget"] < 2:
                g.hold(s, x, "No delegation allowance remaining.")
                return
            p["budget"] -= 2
            prev.update(batch=model.uid(), source=p["lead"])
    # The Leader can report blocked work and still supply a valid retry.
    # Only the recovery decision is complete. The work goes back to its owner.
    if j["state"] == "attention":
        j.update(state="done", reported_state="attention")
    x["cycles"] += 1
    x["progress"] = time.time()
    prev.update(state="queued", agent=who, correction=note, receipt=None, result="")
    for key in (
        "ended",
        "started",
        "lease",
        "review_ids",
        "required_reviews",
        "expires",
        "deadline",
        "offered_links",
    ):
        prev.pop(key, None)
    operations.log(s, "Leader " + action, note[:180], p["id"])


def packet(s, x, j, out):
    out["fabric_notes"] = mailbox(s, x, j["agent"])
    if j.get("correction"):
        out["leader_correction"] = j["correction"]
    if j.get("recovery_for"):
        prev = s["jobs"][j["recovery_for"]]
        out["verification_tools"] = {
            aid: "Windows project build and check runner via Bash. Narrator speech requires separate observation."
            for aid in s["projects"][x["project"]]["team"]
            if s.get("_machines", {}).get(s["agents"][aid].get("host_id"), {}).get("companion") == "0.6.2"
            and any("checks/Checks.csproj" == path or "checks/Checks.csproj".startswith(path + "/") for path in prev.get("paths", []))
        }
        out["failure"] = {
            k: prev.get(k)
            for k in ("agent", "task", "paths", "attempt", "result", "correction")
        }
        out["leader_instructions"] = j["task"] + (
            " A qualified team member may take temporary responsibility for the original paths. "
            "Consider actual host tools and skills, regardless of permanent ownership."
        )
    if j.get("paths") or j.get("recovery_for"):
        out["development_team"] = [
            dict(id=a, role=s["agents"][a]["role"], name=s["agents"][a]["name"],
                 host=s["agents"][a].get("machine"), os=s["agents"][a].get("os"),
                 skills=s["agents"][a].get("skills", ""),
                 runtime=s["agents"][a].get("runtime"))
            for a in s["projects"][x["project"]]["team"]
            if (s["agents"][a].get("local") or s["agents"][a].get("host_id"))
            and s["agents"][a]["enabled"]
            and s["agents"][a]["role"] in ("Developer", "MCL Engineer")
        ]
