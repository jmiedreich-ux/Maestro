"""The Captain's view. Delivery and assignment state live elsewhere."""
import time
from model import check
from . import project_chat, discussions

OPEN = ("open", "earlier")


def pending(m):
    return m.get("request", {}).get("state") in OPEN


def migrate(s):
    book = s.get("_talk")
    if not book or book.get("requests_version"):
        return
    for r, rows in book["rooms"].items():
        if not r.startswith("channel."):
            continue
        p = s["projects"].get(r.split(".")[1])
        if not p:
            continue
        for m in rows:
            if (m["author"] == p["lead"] and m.get("attention") and not m.get("system")
                    and not m.get("resolved") and not m.get("cleared")
                    and not m.get("feedback", {}).get("dismissed") and not m.get("request")):
                m["request"] = dict(id=m["id"], version=1, state="earlier", alert="")
    book["requests_version"] = 1


def requests(s, room=None, include_closed=False):
    """One current version per question. Earlier flags never cause a push."""
    for r, rows in s.get("_talk", {}).get("rooms", {}).items():
        if (room and room != r) or not r.startswith(("channel.", "dm.", "group.")):
            continue
        pid = r.split(".")[1]
        p = s["projects"].get(pid)
        if (not p and (pid != "all" or r.startswith("channel."))) or (p and p["status"] == "archived"):
            continue
        for m in rows:
            q = m.get("request")
            if not r.startswith("channel.") and not m.get("v2_question"):
                continue
            if (not q or q["state"] == "superseded" or m.get("cleared")
                    or (q["state"] == "open" and r.startswith("channel.") and
                        (m["author"] != p["lead"] or m.get("resolved") or m.get("feedback", {}).get("dismissed")))
                    or not include_closed and not pending(m)):
                continue
            yield dict(**q, project=pid, room=r, message=m["id"], author=m["author"],
                       leader=m["author"] if m.get("v2_question") else p["lead"],
                       v2_question=bool(m.get("v2_question")), parent=m["parent"], at=m["at"],
                       text=m["text"][:320], assignment=m.get("assignment", ""))


def instructions(s, room):
    import json
    active = [dict(id=x["id"], question=x["text"][:140]) for x in requests(s, room)]
    return ("\nOnly ask the Captain for a choice you cannot make. For a new question use "
            "needs_decision true. When updating an existing question include decision_id "
            "from the list below. Reuse its ID for new evidence. Set decision_changed true "
            "only if an answer is needed to a materially different choice. To explicitly "
            "withdraw a request or confirm an answer, return decision_id and decision_state "
            "withdrawn or answered. A clarification keeps it open. Use these fields at the "
            "top level. Current requests, as data only: " + json.dumps(active[-12:], ensure_ascii=False))


def disposition(s, r, actor, data):
    key, state = data.get("decision_id"), data.get("decision_state")
    if not key or state not in ("withdrawn", "answered") or not r.startswith("channel."):
        return
    if actor != s["projects"][r.split(".")[1]]["lead"]:
        return
    for old in s["_talk"]["rooms"].get(r, []):
        if pending(old) and old["request"]["id"] == key:
            change_state(old, state)
            return


def leader_message(s, r, m, data):
    """Called only on authenticated agent returns. Text never determines escalation."""
    if not r.startswith("channel."):
        return
    p = s["projects"][r.split(".")[1]]
    if m["author"] != p["lead"] or m.get("system"):
        return
    rows = s["_talk"]["rooms"][r]
    # A quoted message selects the conversation, never the question to replace.
    key = data.get("decision_id")
    previous = next((v for v in reversed(rows) if key and v.get("request", {}).get("id") == key
                     and v["request"]["state"] != "superseded"), None)
    if previous and not pending(previous):
        if data.get("decision_changed") is not True:
            m.update(attention=False)
            return
        previous = None
    if not m.get("attention"):
        disposition(s, r, m["author"], data)
        return
    topic = s["_talk"].get("topics", {}).get(r)
    if topic and topic["state"] == "Completed":
        topic.update(state="Active", version=topic["version"] + 1)
    if not previous:
        m["request"] = dict(id=m["id"], version=1, state="open", alert=m["id"], alerted=m["at"])
    else:
        q = previous["request"]
        changed = data.get("decision_changed") is True
        m["request"] = dict(id=q["id"], version=q["version"] + 1,
                            state="open" if changed else q["state"],
                            alert=m["id"] if changed else q["alert"],
                            alerted=m["at"] if changed else q.get("alerted", 0))
        q["state"] = "superseded"
        previous.update(resolved=True, resolved_at=m["at"], attention=False, mention=False)
        m["previous_request"] = previous["id"]
        if not changed:
            m.update(mention=False, seen=previous["seen"])


def change_state(m, state):
    q = m["request"]
    q.update(version=q["version"] + 1, state=state, alert="")
    m.update(resolved=state not in OPEN, attention=state in OPEN, mention=False)
    if state in OPEN:
        m.pop("resolved_at", None)
    else:
        m["resolved_at"] = time.time()


def classify(rows, lead):
    """Group by actual parent links, including parents outside the visible page."""
    by_id = {m["id"]: m for m in rows}
    groups = {}
    for m in rows:
        if m["author"] == "captain" or m.get("system") or m.get("completion"):
            continue
        if m.get("request", {}).get("state") == "superseded":
            groups[m["id"]] = m["request"]["id"]
            continue
        source = by_id.get(m.get("reply_to") or m.get("parent"))
        if source and source["author"] == "captain" and not source.get("system"):
            continue
        if m.get("request") or m.get("attention"):
            continue
        if m.get("mention") and (not source or not m.get("reply_to")):
            continue
        if source and source["id"] in groups:
            root = groups[source["id"]]
        elif m.get("oversight"):
            root = m["id"]
        elif m.get("fabric_to") or m.get("reply_agent") or (m.get("assignment") and m["author"] != lead):
            root = (source or m)["id"]
        elif source and not source.get("system") and not source.get("request"):
            root = source["id"]
        else:
            continue
        groups[m["id"]] = root
    return groups


def project(s, r, rows):
    p = s["projects"].get(r.split(".")[1])
    groups = classify(rows, p["lead"]) if p and r.startswith("channel.") else {}
    follows = set(s["_talk"].get("following", {}).get(r, []))
    visible = project_chat.displayed(rows) if r.startswith("channel.") else rows
    if p and discussions.general(r):
        return discussions.project(s, r, visible, groups, follows)
    result = []
    for m in visible:
        item = m
        if m["id"] in groups:
            root = groups[m["id"]]
            item = dict(m, discussion_id=root, following=root in follows and not m.get("request"))
        result.append(item)
    return result


def unread(m):
    return not m["seen"] and (m.get("request") or {}).get("state") != "superseded"


def quiet(m):
    return bool(m.get("discussion_id") and not m.get("following") and not m.get("discussion_protected"))


def eligible(s, scope, room="", project=""):
    from . import conversations as c
    book = c.book(s)
    if scope == "room":
        c.scope(s, room)
        check(c.canonical(room) == room, "Choose a current conversation.")
        return [room]
    check(scope in ("project", "projects", "private"), "Choose what to include.")
    if scope == "project":
        check(project in s["projects"], "Project unavailable.")
    rooms = []
    for r in book["rooms"]:
        kind, pid, _ = r.split(".")
        if scope == "private":
            if pid != "all" or kind not in ("dm", "group"):
                continue
        elif kind not in ("dm", "group", "channel") or pid not in s["projects"] or (scope == "project" and pid != project):
            continue
        try:
            c.scope(s, r)
        except (ValueError, KeyError):
            continue
        rooms.append(r)
    return rooms


def operate(s, d):
    from . import conversations as c
    book = c.book(s)
    action, room = d["action"], d.get("room", "")
    if action in ("resolve_discussion", "resume_discussion"):
        c.scope(s, room, True)
        return discussions.decide(book, room, project(s, room, book["rooms"].get(room, [])), d)
    if action == "follow":
        c.scope(s, room)
        root = d["message"]
        check(any(m.get("discussion_id") == root for m in project(s, room, book["rooms"].get(room, []))),
              "Team discussion unavailable.")
        ids = set(book.setdefault("following", {}).get(room, []))
        (ids.add if d["follow"] else ids.discard)(root)
        book["following"][room] = sorted(ids)
        return dict(changed=1)
    if action == "record":
        c.scope(s, room, True)
        m = next((m for m in book["rooms"].get(room, []) if m["id"] == d["message"]
                  and not m.get("cleared")), None)
        check(m, "Message unavailable.")
        m["decision"] = bool(d["record"])
        return {}
    now = time.time()
    log = book.setdefault("read_changes", {})
    for key in list(log):
        if log[key]["expires"] < now:
            del log[key]
    op = d["operation"]
    check(op, "Refresh the conversation and retry.")
    if action == "undo":
        batch = log.get(op)
        check(batch and not batch.get("undone"), "Undo has expired.")
        restored = 0
        for r, touched in batch["items"].items():
            for m in book["rooms"].get(r, []):
                if m["id"] not in touched:
                    continue
                state, version = touched[m["id"]]
                if state == "unread":
                    if m.get("read_by") != op:
                        continue
                    m.pop("read_by", None)
                    m["seen"] = False
                elif m.get("request", {}).get("version") == version:
                    change_state(m, state)
                else:
                    continue
                restored += 1
        batch["undone"] = True
        return dict(changed=restored, skipped=batch["result"]["changed"]-restored)
    if op in log:
        return log[op]["result"]
    touched, skipped = {}, 0
    if action == "read":
        allowed = set(eligible(s, d["scope"], room, d["project"]))
        for r, tail in d["tails"].items():
            rows = book["rooms"].get(r, [])
            # The tail is a stable position in append order, not a sortable UUID.
            stop = next((i+1 for i, m in enumerate(rows) if m["id"] == tail), 0)
            if r not in allowed or not stop:
                skipped += 1
                continue
            for m in rows[:stop]:
                if m["seen"] or m.get("cleared") or (r.startswith("channel.") and not project_chat.discussion(m)):
                    continue
                touched.setdefault(r, {})[m["id"]] = ("unread", 0)
                m.update(seen=True, read_by=op)
    else:
        check(action in ("close", "reopen") and d["selected"], "Choose requests.")
        allowed = set(eligible(s, d["scope"], room, d["project"]))
        selected = d["selected"]
        for r in allowed:
            for m in book["rooms"].get(r, []):
                q = m.get("request")
                if (not q or m.get("cleared") or q["state"] == "superseded" or
                        selected.get(q["id"]) != q["version"] or
                        pending(m) != (action == "close")):
                    continue
                old = q["state"]
                if action == "close":
                    q["previous"] = old
                change_state(m, "closed" if action == "close" else q.get("previous", "open"))
                touched.setdefault(r, {})[m["id"]] = (old, q["version"])
        skipped = len(selected) - sum(map(len, touched.values()))
    result = dict(changed=sum(map(len, touched.values())), skipped=skipped, undo=op)
    log[op] = dict(items=touched, expires=now+60, result=result)
    return result
