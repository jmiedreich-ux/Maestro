"""Project discussion is a projection over retained messages and work records."""

import re
from model import check


def excerpt(text):
    line = text.strip().split("\n", 1)[0]
    line = re.sub(
        r"(?i)^[*# ]*(?:(?:blocked|accepted|limited|attention|resolved)\b[* ]*[-–—:·]\s*)+",
        "",
        line,
    ).strip()
    if len(line) > 390:
        line = line[:387].rsplit(" ", 1)[0] + "…"
    return line


def discussion(m):
    if not m.get("system"):
        return m
    if m.get("legacy_reply") or m.get("followup") or m.get("review"):
        return m
    # Preserve the agent's original words for older Leader findings. Never
    # impersonate an agent using a server-authored status or technical report.
    if not m.get("execution_only") and m["author"] != "captain":
        if m["text"].startswith(("Assignment investigation · ", "Leader review · ")):
            text = excerpt(m["text"].partition(" · ")[2])
        elif (
            m.get("report_id")
            and (m.get("attention") or m.get("sprint_outcome"))
            and not m.get("feedback", {}).get("dismissed")
        ):
            text = excerpt(m["text"].partition("\n")[2]).strip(" *·-")
            if text.upper() in (
                "ATTENTION",
                "ACCEPTED",
                "BLOCKED",
                "LIMITED",
                "CLEAR",
                "PASS",
                "OK",
            ):
                return None
        else:
            return None
        if text:
            return dict(m, system=False, text=text, report_id=None)
    return None


def displayed(rows):
    return [v for m in rows if not m.get("cleared") and (v := discussion(m))]


def tidy(s, r, action, mid=""):
    from . import conversations as c, topics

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
            discussion(m)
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


GUIDE = """Keep the full technical record in your result. For a meaningful handoff, concrete finding, blocker, request for a decision or final outcome, end the result string with a separate line 'Project message: ' followed by one or two short first-person sentences for your teammates. Explain what changed and the next step. Write naturally without headings, status codes, job IDs or logs. Ask @Captain a specific question only when necessary. Omit for routine transitions, planning and repeated information. Keep required verdicts first. Do not include private data."""


def share(s, j):
    result = j["result"].strip()
    if not result or result.startswith(("#general ", "#topic ")):
        return
    explicit = re.search(r"(?im)^Project message:\s*([^\n]+)\s*\Z", result)
    final = j.get("review_of") or j.get("investigation") == "Reconcile"
    if explicit:
        text = explicit[1].strip()
    elif final or j.get("handoff"):
        text = excerpt(result)
    else:
        return
    if not text or text.startswith(("{", "[", "Traceback", "Result rejected.")):
        return
    attention = "@captain" in text.lower() or bool(
        final and re.match(r"(?i)^[*# ]*(BLOCKED|ATTENTION|DECISION)\b", result)
    )
    say(s, j, text, attention)
