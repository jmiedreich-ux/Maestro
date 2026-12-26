"""Project discussion is a projection over retained messages and work records."""

from model import check


def discussion(m):
    if not m.get("system"):
        return m
    if m.get("legacy_reply") or m.get("followup") or m.get("review"):
        return m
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
        from . import conversation_view as inbox
        check(not any(inbox.pending(m) for m in rows), "Review open requests first.")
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
            and not m.get("request") and (m.get("attention") or m.get("review")),
            "Choose a request.",
        )
        import time
        m.update(resolved=True, resolved_at=time.time(), seen=True)
        return {}
    if action == "restore":
        for m in rows:
            m.pop("cleared", None)
        return {}
    check(action == "clear", "Unknown chat action.")
    from . import conversation_view
    visible = conversation_view.project(s, r, rows)
    keep = {
        m["parent"] or m["id"]
        for m in visible
        if not m["seen"]
        or m.get("following") or m.get("discussion_protected") or m.get("discussion_state") == "history"
        or topics.outstanding(m)
        or m.get("status") in ("waiting", "answering")
        or (m.get("review") and not m.get("resolved"))
        or m.get("request", {}).get("state") in ("open", "earlier")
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
    from . import operations as ops, specialists, topics

    check(pid in s["projects"], "Unknown project.")
    b = ops.book(s)
    plans = [x for x in b["plans"].values() if x["project"] == pid]
    reports = [r for r in specialists.records(s) if r["project"] == pid]
    if kind == "assignment":
        plans = [x for x in plans if x["id"] == key]
        check(plans, "Unknown assignment.")
    elif kind == "sprint":
        plans = [x for x in plans if key and (x.get("sprint")==key or x.get("completed_sprint")==key or
                 any(d["sprint"]==key for d in x.get("deferrals",[])))]
        check(plans, "Unknown sprint.")
    else:
        check(
            kind == "review" and any(r["id"] == key for r in reports), "Unknown review."
        )
        plans = []
    ids = {x["id"] for x in plans}
    jobs = {i for x in plans for i in
        (next(d["jobs"] for d in x["deferrals"] if d["sprint"]==key)
         if kind=="sprint" and key not in (x.get("sprint"), x.get("completed_sprint")) else x["jobs"])}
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
        for saved in x.get("receipts",[]):
            rows.append(dict(at=saved["at"],label="Leader action",text=saved["result"]))
        for earlier in x.get("deferrals",[]):
            rows.append(dict(at=earlier["at"],label=earlier["state"],text=earlier["reason"]))
        if kind=="sprint" and key not in (x.get("sprint"), x.get("completed_sprint")):
            continue
        for review in [*x.get("past_reviews", []), x.get("session_review") or {}]:
            if review.get("summary"):
                name = topics.label(s, review.get("reviewer", "reviewer"))
                text = ("See the private review conversation."
                        if review.get("handoff_room", "").startswith(("dm.", "group.")) else review["summary"])
                rows.append(dict(at=review["at"], label="Independent review · " + name, text=text))
        for note in x.get("limitations", []):
            rows.append(dict(at=x.get("ended") or x["created"], label="Limitation", text=note))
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
                    at=x.get("ended", x["created"]), label="Delivery", text=x["receipt"],
                    commit=x.get("revision")
                )
            )
    for i in jobs:
        t = s["jobs"].get(i)
        if not t or t["project"] != pid:
            continue
        if t.get("handoff_room", "").startswith(("dm.", "group.")):
            rows.append(dict(at=t.get("ended") or t["created"], label=topics.label(s, t["agent"]),
                             text="See the private assignment conversation."))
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


def say(s, j, text, attention=False, decision=None):
    from . import conversations as c, topics

    x = s.get("_operations", {}).get("plans", {}).get(j.get("assignment"))
    p = s["projects"][j["project"]]
    r = j.get("room") or (x or {}).get("room") or c.project_room(p["id"])
    if not r.startswith("channel." + p["id"] + ".") or not text:
        return
    rows = c.book(s)["rooms"].setdefault(r, [])
    if any(m.get("spoken_for") == [j["id"], j["attempt"]] for m in rows):
        return
    if r in topics.index(s) and topics.index(s)[r]["state"]=="Completed":
        topics.index(s)[r]["state"]="Active"
    msg = c.append(s, r, j["agent"], text)
    msg.update(
        spoken_for=[j["id"], j["attempt"]],
        assignment=j.get("assignment"),
        attention=attention,
        mention=attention,
    )
    from . import conversation_view
    conversation_view.leader_message(s, r, msg, decision or {})
    topics.after_reply(s, r, {}, msg, p, work_update=True)
