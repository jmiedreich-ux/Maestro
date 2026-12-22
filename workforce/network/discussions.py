"""General's reading view. A resolution never modifies work or the original messages."""
from collections import defaultdict
import hashlib
import time

from model import check


DELAY = 48 * 60 * 60
IN_FLIGHT = ("waiting", "delivering", "answering")
CLOSED = ("answered", "closed", "withdrawn", "superseded")


def general(room):
    return room.startswith("channel.") and room.endswith(".general")


def _work(s, m, pid):
    job = s.get("jobs", {}).get(m.get("job"), {})
    key = m.get("assignment") or m.get("linked_job") or job.get("assignment") or m.get("job")
    plans = s.get("_operations", {}).get("plans", {})
    ref = s.get("jobs", {}).get(key, {}).get("assignment") or key
    plan = plans.get(ref, {})
    return plan if plan.get("project") == pid else {}


def _protect(m):
    state = m.get("request", {}).get("state")
    return (state in ("open", "earlier") or m.get("status") in IN_FLIGHT
            or m.get("status") == "failed" and not m.get("resolved")
            or not m.get("resolved") and not m.get("feedback", {}).get("dismissed")
            and (m.get("attention") or m.get("review")))


def project(s, room, visible, classified, follows, now=None):
    """Resolve across the whole room before paging. Never infer resolution from a read or delivery."""
    now = time.time() if now is None else now
    pid = room.split(".")[1]
    book = s["_talk"]
    choices = book.get("discussion_choices", {}).get(room, {})
    reminders = {v["message"] for v in book.get("later", {}).values() if v.get("room") == room}
    by_id = {m["id"]: m for m in visible}
    roots, batches, links = {}, defaultdict(list), {}
    for m in visible:
        mid = m["id"]
        ref = m.get("reply_to") or m.get("parent")
        source = by_id.get(ref, {})
        if m.get("completion") or m.get("system") or m["author"] == "captain":
            if ref in roots:
                links[mid] = roots[ref]
            continue
        q = m.get("request")
        # A new Leader question gets its own life cycle, even if it quotes another one.
        if q:
            root = q["id"]
        elif source.get("author") == "captain" and not source.get("system"):
            if ref in links:
                links[mid] = links[ref]
            if not (m.get("resolved") or m.get("attention")):
                continue
            root = mid
        elif ref in roots:
            root = roots[ref]
        else:
            root = classified.get(mid, mid)
        roots[mid] = root
        batches[root].append(m)
        if ref in roots and roots[ref] != root:
            links[mid] = roots[ref]

    # Replies and decision updates reset the clock even when they render separately.
    related = defaultdict(list)
    for mid, root in links.items():
        related[root].append(by_id[mid])
    result = {}
    for root, messages in batches.items():
        family = messages + related[root]
        latest = max(max(m["at"], m.get("feedback", {}).get("at", 0),
                         m.get("resolved_at", 0), m.get("request", {}).get("alerted", 0)) for m in family)
        watch = root in follows
        protected = any(_protect(m) or m["id"] in reminders for m in family)
        resolved = any(m.get("resolved") or m.get("request", {}).get("state") in CLOSED
                       or m.get("feedback", {}).get("dismissed") for m in messages)
        plans = [plan for m in messages if (plan := _work(s, m, pid))]
        if plans:
            if all(plan["state"] == "Completed" for plan in plans):
                resolved = True
                latest = max(latest, max(plan.get("ended", 0) for plan in plans))
            else:
                protected = True
        choice = choices.get(root)
        if choice:
            # A new reply reactivates a manually completed discussion. New explicit
            # decisions or completed work take priority over an earlier manual reopen.
            if choice["at"] >= latest:
                resolved = choice["resolved"]
                latest = choice["at"]
            elif choice["resolved"] and not plans and not any(
                    m.get("resolved_at", 0) > choice["at"] for m in messages):
                resolved = False
        deadline = latest + DELAY if resolved and not protected else 0
        state = "active"
        if deadline and not watch:
            state = "history" if now >= deadline else "resolved"
        for m in messages:
            result[m["id"]] = dict(m, discussion_id=root, following=watch,
                                   discussion_state=state, history_at=deadline,
                                   discussion_protected=protected, discussion_tail=messages[-1]["id"])
    for m in visible:
        if m["id"] not in result and (_protect(m) or m["id"] in reminders):
            result[m["id"]] = dict(m, discussion_protected=True)
    return [result.get(m["id"], m) for m in visible]


def current(rows):
    return [m for m in rows if m.get("discussion_state") != "history"]


def counts(rows):
    groups = {m["discussion_id"]: (m["discussion_state"], m["discussion_tail"], m["history_at"],
                                    m["following"], m["discussion_protected"])
              for m in rows if "discussion_state" in m}
    return dict(past=sum(v[0] == "history" for v in groups.values()),
                discussions=hashlib.sha256(repr(groups).encode()).hexdigest()[:20])


def decide(book, room, rows, d):
    root = d["message"]
    row = next((m for m in rows if m.get("discussion_id") == root), None)
    check(general(room) and row and row["discussion_tail"] == d.get("tails", {}).get(room),
          "The discussion changed. Open it again.")
    resolve = d["action"] == "resolve_discussion"
    check(not row["discussion_protected"] and not row["following"],
          "Followed discussions, open work and requests stay visible.")
    check((row["discussion_state"] == "active") == resolve, "The discussion has already changed.")
    choices = book.setdefault("discussion_choices", {}).setdefault(room, {})
    choices[root] = dict(at=time.time(), resolved=resolve)
    return dict(changed=1)
