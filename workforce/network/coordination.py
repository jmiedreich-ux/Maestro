"""Assignment-scoped Fabric and addressed message delivery."""

import time
import model
from model import check
from . import operations, source_review


def participants(s, x):
    p = s["projects"][x["project"]]
    if x.get("leader_session"):
        from . import topics

        return set(topics.roster(s, p))
    return ({p["lead"]} | {s["jobs"][i]["agent"] for i in x["jobs"]}) & set(p["team"])


def mailbox(s, x, actor):
    if actor not in participants(s, x):
        return []
    return [m for m in x.get("fabric", []) if actor in (m["sender"], m["to"])][-24:]


def route_note(s, x, room, note, msg, requested):
    from . import topics

    p = s["projects"][x["project"]]
    check(
        room == (x.get("room") or "channel." + p["id"] + ".general")
        and note["sender"] == msg["author"]
        and note["to"] == msg["fabric_to"]
        and note["job"] in x["jobs"]
        and msg["assignment"] == x["id"],
        "Wrong conversation or assignment.",
    )
    if "reply_requested" in msg or msg.get("status"):
        return
    note.update(reply_requested=requested, message=msg["id"])
    msg.update(reply_requested=requested, fabric_id=note["id"])
    if requested:
        topics.dispatch_reply(s, room, p, msg, note["to"])


def return_reply(s, room, p, original, msg):
    from . import leader_session

    plan = operations.book(s)["plans"].get(original["assignment"])
    if (
        not plan
        or plan["project"] != p["id"]
        or room != (plan.get("room") or "channel." + p["id"] + ".general")
    ):
        return
    actor = msg["author"]
    sender = original["author"]
    if sender not in participants(s, plan) or actor not in participants(s, plan):
        return
    original["resolved"] = True
    msg.update(assignment=plan["id"], fabric_to=sender, reply_requested=False)
    plan.setdefault("fabric", []).append(
        dict(
            id=msg["id"],
            sender=actor,
            to=sender,
            text=msg["text"],
            at=msg["at"],
            job=None,
            reply_requested=False,
            reply_to=original["id"],
        )
    )
    if sender == p["lead"]:
        msg["target"] = sender
        leader_session.signal(s, p, room, msg)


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
            g.scoped_writer(s, x, j)
            and not g.protected(p)
            and g.project_repo(p) == j["repository"],
            "Project permissions changed.",
        )
    if d.get("crew_progress") and j.get("paths"):
        x["progress"] = time.time()
    items = d.get("crew_mail", [])
    check(isinstance(items, list), "Invalid Fabric batch.")
    from . import conversations as c, topics

    for msg in items:
        if (
            not isinstance(msg, dict)
            or not isinstance(msg.get("text"), str)
            or not isinstance(msg.get("to"), str)
        ):
            continue
        target = msg.get("to")
        text = msg["text"]
        if (
            actor not in participants(s, x)
            or target not in participants(s, x)
            or target == actor
            or not topics.capable(s, target)
        ):
            continue
        if not text.strip() or len(text) > 3000 or source_review.RISK.search(text):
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
        rows.append(
            dict(
                id=key, sender=actor, to=target, text=text, at=time.time(), job=j["id"]
            )
        )
        out.setdefault("crew_sent", []).append(msg["key"])
        room = x.get("room") or c.project_room(p["id"])
        if room in topics.index(s):
            topics.index(s)[room]["version"] += 1
        m = c.append(s, room, actor, text)
        m.update(assignment=x["id"], fabric_to=target, mention=False)
        route_note(s, x, room, rows[-1], m, msg.get("reply_requested", True) is True)
        operations.log(
            s,
            "Fabric",
            topics.label(s, actor) + " → " + topics.label(s, target),
            p["id"],
        )
    out["crew_mail"] = [m for m in mailbox(s, x, actor) if m["to"] == actor]
