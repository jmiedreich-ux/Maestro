"""Project discussion is a projection over retained messages and work records."""

import re
from model import check


def conversational(text):
    from .conversations import plain

    return (
        plain(text)
        and "\n" not in text
        and not text.endswith(("…", "..."))
        and not re.search(
            r"(?i)\b(?=[0-9a-f]{12,40}\b)(?=[0-9a-f]*[a-f])[0-9a-f]+\b|^(?:BLOCKED|ACCEPTED|LIMITED|ATTENTION|RESOLVED)\s*$|^(?:Traceback|Result rejected|[{\[])",
            text,
        )
    )


def discussion(m):
    if not m.get("system"):
        return m
    if m.get("legacy_reply") or m.get("followup") or m.get("review"):
        return m
    # An execution record is never a chat message. Specialist reviews have
    # a separate Captain-facing opening line. Only show it in full.
    if (
        m.get("report_id")
        and m["author"] != "captain"
        and (m.get("attention") or m.get("sprint_outcome"))
        and not m.get("feedback", {}).get("dismissed")
    ):
        first = m["text"].partition("\n")[2].partition("\n")[0].strip()
        text = re.sub(r"(?i)^ATTENTION\s*·\s*", "", first)
        if re.match(r"(?i)^@?Captain[, ]", text) and conversational(text):
            return dict(m, system=False, text=text, report_id=None)
    return None


def displayed(rows):
    return [v for m in rows if not m.get("cleared") and (v := discussion(m))]


def tidy(s, r, action, mid=""):
    from . import conversations as c, topics

    data = c.book(s)
    if action in ("trash", "recover"):
        from . import operations
        trash = data.setdefault("trash", {})
        if action == "recover":
            entry = trash.get(r)
            check(entry and (r.startswith("dm.") or not data["rooms"].get(r)), "Conversation changed or already restored.")
            if entry.get("topic"):
                topics.index(s)[r] = entry["topic"]
            if entry.get("group"):
                data["groups"][entry["group"]["id"]] = entry["group"]
            c.scope(s, r)
            data["rooms"][r] = trash.pop(r)["rows"] + data["rooms"].get(r,[])
            return {}
        kind, p, key = c.scope(s, r)
        rows = data["rooms"].get(r, [])
        check(r not in trash and (kind in ("dm","group") or r in topics.index(s)), "General stays available.")
        check((rows[-1]["id"] if rows else "") == mid, "New activity. Open this chat again before deleting.")
        check(not any(m.get("status") in ("waiting","answering") for m in rows), "Wait for pending replies.")
        check(not any(x.get("room")==r and x["state"]!="Completed" for x in operations.book(s)["plans"].values()), "Finish the linked work first.")
        check(not any(j["state"] in ("running","queued") for j in topics.jobs(s,r)), "Work is still running.")
        check(not any(r in (v.get("room"),v.get("dest")) for v in data.get("later",{}).values()), "Resolve deferred messages first.")
        item=topics.index(s).pop(r,None)
        group=data.get("groups",{}).pop(key,None) if kind=="group" else None
        title=topics.display_title(item) if item else group["name"] if group else topics.label(s,key)
        trash[r]=dict(title=title,topic=item,group=group,rows=data["rooms"].pop(r,[]))
        return {}
    kind, p, key = c.scope(s, r, True)
    check(
        kind == "channel" and r == c.project_room(p["id"]),
        "Choose general project chat.",
    )
    rows = c.book(s)["rooms"].get(r, [])
    if action == "resolve":
        m = next((m for m in rows if m["id"] == mid and discussion(m)), None)
        check(
            m
            and (m.get("attention") or m.get("review") or "?" in discussion(m)["text"]),
            "Choose a request.",
        )
        m.update(resolved=True, seen=True)
        return {}
    if action == "restore":
        for m in rows:
            m.pop("cleared", None)
        return {}
    check(action == "clear", "Unknown chat action.")
    visible = displayed(rows)
    answered = {m.get("reply_to") for m in visible if m["author"] == "captain"}
    keep = {
        m["parent"] or m["id"]
        for m in visible
        if not m["seen"]
        or topics.outstanding(m)
        or m.get("status") in ("waiting", "answering")
        or (m.get("review") and not m.get("resolved"))
        or (
            m["author"] != "captain"
            and "?" in m["text"]
            and not m.get("resolved")
            and m["id"] not in answered
        )
    }
    count = 0
    for m in rows:
        if (
            not m.get("completion") and discussion(m)
            and not m.get("cleared")
            and (m["parent"] or m["id"]) not in keep
        ):
            m["cleared"] = True
            count += 1
    return {"count": count}


def history(s, pid, kind, key):
    from . import operations as ops, specialists

    check(pid in s["projects"], "Unknown project.")
    b = ops.book(s)
    plans = [x for x in b["plans"].values() if x["project"] == pid]
    reports = [r for r in specialists.records(s) if r["project"] == pid]
    if kind == "assignment":
        plans = [x for x in plans if x["id"] == key]
        check(plans, "Unknown assignment.")
    elif kind == "sprint":
        plans = [x for x in plans if key and x.get("sprint") == key]
        check(plans, "Unknown sprint.")
    else:
        check(
            kind == "review" and any(r["id"] == key for r in reports), "Unknown review."
        )
        plans = []
    ids = {x["id"] for x in plans}
    jobs = {i for x in plans for i in x["jobs"]}
    references = {
        m["report_id"]: dict(
            room=room, message=m["id"], version=m.get("feedback", {}).get("version", 0)
        )
        for room, items in s.get("_talk", {}).get("rooms", {}).items()
        if room.startswith("channel." + pid + ".")
        for m in items
        if m.get("report_id") and m.get("system")
    }
    rows = []
    for x in plans:
        rows.append(dict(at=x["created"], label="Assignment", text=x["task"]))
        if x.get("reason"):
            rows.append(
                dict(
                    at=x.get("progress", x["created"]),
                    label=x["state"],
                    text=x["reason"],
                )
            )
        if x.get("receipt"):
            rows.append(
                dict(
                    at=x.get("ended", x["created"]), label="Delivery", text=x["receipt"]
                )
            )
    for i in jobs:
        t = s["jobs"].get(i)
        if not t or t["project"] != pid:
            continue
        from . import evidence

        for n, v in evidence.attempts(s, t):
            label = v.get("name") or s["agents"].get(v["agent"], {}).get(
                "name", "Agent"
            )
            rows.append(
                dict(
                    at=v.get("started") or t["created"],
                    label=label + " · attempt " + n + " · " + i,
                    text=v["task"],
                )
            )
            if v.get("ended"):
                rows.append(
                    dict(
                        at=v["ended"],
                        label=label + " · " + v["state"],
                        text=v["result"],
                        commit=v.get("commit"),
                    )
                )
        if not t.get("attempt"):
            rows.append(dict(at=t["created"], label=t["state"], text=t["task"]))
    for r in reports:
        if not (
            r.get("job") in jobs
            or r.get("case_id") in ids
            or r.get("assignment") in ids
            or kind == "sprint"
            and r.get("managed_scope") == key
            or kind == "review"
            and (r["id"] == key or r.get("parent_review") == key)
        ):
            continue
        rows.append(
            dict(
                at=r.get("ended") or r["at"],
                label=specialists.NAMES.get(r["agent"], r["agent"])
                + " · "
                + r["kind"]
                + " · "
                + r["status"],
                text=r.get("answer") or r.get("failure", ""),
                report=r["id"],
                reference=references.get(r["id"]) if r.get("answer") else None,
                model=r.get("model"),
                feedback=r.get("feedback"),
            )
        )
    return dict(rows=sorted(rows, key=lambda x: x["at"], reverse=True))


def say(s, j, text, attention=False):
    from . import conversations as c, topics

    x = s.get("_operations", {}).get("plans", {}).get(j.get("assignment"))
    p = s["projects"][j["project"]]
    r = j.get("room") or (x or {}).get("room") or c.project_room(p["id"])
    if not r.startswith("channel." + p["id"] + ".") or not text or not c.plain(text):
        return
    rows = c.book(s)["rooms"].setdefault(r, [])
    if any(m.get("spoken_for") == [j["id"], j["attempt"]] for m in rows):
        return
    if r in topics.index(s) and topics.index(s)[r]["state"] == "Completed":
        if not attention:
            return
        topics.index(s)[r]["state"] = "Active"
    msg = c.append(s, r, j["agent"], text)
    msg.update(
        spoken_for=[j["id"], j["attempt"]],
        assignment=j.get("assignment"),
        attention=attention,
        mention=attention,
    )
    topics.after_reply(s, r, {}, msg, p, work_update=True)


GUIDE = """Keep the full technical record in your result. For a meaningful handoff, concrete finding, blocker, request for a decision or final outcome, end the result string with a separate line 'Project message: ' followed by one or two short first-person sentences for your teammates. Use at most 420 characters. Say what you did, what is missing and what you recommend next. Never refer to yourself by name or paste the review. Write naturally without headings, status codes, job IDs or logs. Ask @Captain a specific question only when necessary. Omit for routine transitions, planning and repeated information. Keep required verdicts first. Do not include private data."""


PLAN_CHAT = """Before Purpose, include two short metadata lines separate from the three plan sections:
Topic: <a specific plain-language title in 2 to 6 words, at most 44 characters>
Acknowledgment: <one or two first-person sentences accepting responsibility and explaining your first concrete step in the approved scope, up to 280 characters>
Write to the team. Do not include IDs, verdicts, mentions, logs or claims of completed work. Plan for the actual objective, not just writing a plan. These lines authorize no actions."""


def acknowledge(s, j):
    from . import topics

    x = s["_operations"]["plans"][j["assignment"]]
    p = s["projects"][x["project"]]
    if (
        j["agent"] != p["lead"]
        or x.get("planning_job") != j["id"]
        or x.get("acknowledged")
        or not x.get("criteria")
    ):
        return
    preamble = re.split(
        r"(?im)^[ \t#>*-]*Purpose\s*:", j["result"].replace("**", ""), 1
    )[0]
    subject = re.search(r"(?im)^Topic:[ \t]*(.+)$", preamble)
    item = topics.index(s).get(x.get("room"))
    if (
        item
        and item.get("creator") != "captain"
        and not item.get("custom_title")
        and not item.get("leader_title")
        and subject
    ):
        value = subject[1].strip()
        if (
            not any(
                t.get("room") == x.get("room")
                and t.get("criteria")
                and t["id"] != x["id"]
                for t in s["_operations"]["plans"].values()
            )
            and 2 <= len(value.split()) <= 6
            and len(value) <= 44
            and conversational(value)
            and "@" not in value
        ):
            item.update(title=value, leader_title=True)
    line = re.search(r"(?im)^Acknowledg(?:e)?ment:[ \t]*(.+)$", preamble)
    text = line[1].strip() if line else ""
    if (
        not conversational(text)
        or len(text) > 280
        or "@" in text
        or "?" in text
        or not re.match(r"(?i)^I\b", text)
    ):
        text = "I’ve set the acceptance criteria for this assignment. I’ll coordinate the work and review the results."
    say(s, j, text)
    x["acknowledged"] = j["id"]


def share(s, j):
    result = j["result"].strip()
    if not result or result.startswith(("#general ", "#topic ")):
        return
    explicit = re.search(r"(?im)^Project message:[ \t]*([^\n]+)\s*\Z", result)
    final = j.get("review_of") or j.get("investigation") == "Reconcile"
    if not explicit:
        return
    text = explicit[1].strip()
    if not conversational(text):
        return
    attention = (
        "@captain" in text.lower()
        or bool(re.match(r"(?i)^(blocked|attention)\b", text))
        or bool(
            final and re.match(r"(?i)^[*# ]*(BLOCKED|ATTENTION|DECISION)\b", result)
        )
    )
    say(s, j, text, attention)
