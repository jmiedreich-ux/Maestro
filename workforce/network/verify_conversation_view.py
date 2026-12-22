"""Replay actual project discussion on a disposable in-memory copy.

Run from workforce with python -m network.verify_conversation_view PATH_TO_OFFICE_DB.
Add --general to check General history using only the recorded exchanges.
No writes to the office, provider calls, messages or agent dispatch.
"""
import json
import sqlite3
import sys
from contextlib import closing
from copy import deepcopy
from pathlib import Path

from . import conversations as chat, conversation_view as inbox, closeout, project_chat


def verify(s):
    workspace = chat.book(s)
    prompts = [(r, m) for r, rows in workspace["rooms"].items()
               if r.startswith("channel.") for m in rows
               if m.get("attention") and not m.get("cleared") and not m.get("system")
               and m["author"] == s["projects"][r.split(".")[1]]["lead"]]
    if not prompts:
        raise ValueError("A real Leader question is required to exercise this path.")
    lookup = {m["id"]:m for rows in workspace["rooms"].values() for m in rows}
    r, original = next(((key, msg) for key, msg in reversed(prompts)
                        if lookup.get(msg.get("reply_to"), {}).get("author")=="captain"), prompts[-1])
    pid = r.split(".")[1]
    records = workspace["rooms"][r]
    baseline = deepcopy((s["jobs"], s["_operations"]))
    flags = {m["id"] for room,m in prompts if not m.get("resolved") and not m.get("request")
             and not m.get("feedback", {}).get("dismissed")
             and s["projects"][room.split(".")[1]]["status"]!="archived"}
    summary = chat.summary(s)
    assert flags <= {q["message"] for q in summary["requests"] if q["state"]=="earlier"}
    assert not flags.intersection(x["id"] for x in summary["alerts"])
    assert [x["id"] for x in inbox.project(s, r, records)] == [x["id"] for x in project_chat.displayed(records)]
    outside = set(inbox.eligible(s, "private"))
    projects = set(inbox.eligible(s, "projects"))
    assert not outside.intersection(projects)
    assert all(k.split(".")[1] == "all" for k in outside)
    assert all(k.split(".")[1] in s["projects"] for k in projects)
    for key in workspace["rooms"]:
        kind, scope, _ = key.split(".")
        if kind not in ("dm", "group"):
            continue
        try:
            chat.scope(s, key)
        except (KeyError, ValueError):
            continue
        if scope == "all":
            assert key in outside
        else:
            assert key in projects and key in inbox.eligible(s, "project", project=scope)
    before = deepcopy(workspace["rooms"])
    # Capture a page boundary before the last actual message arrived.
    tail = records[-2]["id"]
    mark = dict(action="read", scope="room", room=r, project=pid,
                tails={r:tail}, operation=chat.uid())
    a = inbox.operate(s, mark)
    assert inbox.operate(s, mark) == a
    assert records[-1] == before[r][-1]
    assert all(workspace["rooms"][k]==v for k,v in before.items() if k!=r)
    assert summary["requests"] == chat.summary(s)["requests"]
    undo = inbox.operate(s, dict(action="undo", operation=mark["operation"]))
    assert undo["changed"] == a["changed"] and workspace["rooms"] == before
    print("Read boundary, scope, retry, undo and legacy flags passed.")
    # Replay a real question and the same reply arriving as an update.
    item = deepcopy(original)
    item.pop("request", None)
    item.update(id=chat.uid(), seen=False, resolved=False)
    records.append(item)
    inbox.leader_message(s, r, item, {})
    first = chat.summary(s)
    ident = item["id"]
    assert any(q["id"]==ident for q in first["alerts"])
    assert closeout.signals(s)[r]["label"]=="Needs you"
    later = deepcopy(item)
    later.pop("request")
    later["id"] = chat.uid()
    records.append(later)
    inbox.leader_message(s,r,later,dict(decision_id=ident))
    second = chat.summary(s)
    assert first["rooms"][r]["unread"] == second["rooms"][r]["unread"]
    assert later["request"]["alert"] == ident and later["request"]["version"]==2
    assert len([q for q in second["requests"] if q["id"] == ident]) == 1
    close = dict(action="close",scope="room",room=r,project=pid,selected={ident:1},operation=chat.uid())
    assert inbox.operate(s, close)["skipped"]==1
    close.update(selected={ident:2},operation=chat.uid())
    assert inbox.operate(s, close)["changed"]==1
    replay = deepcopy(original)
    replay.pop("request", None)
    replay.update(id=chat.uid(), seen=False, resolved=False)
    records.append(replay)
    inbox.leader_message(s,r,replay,dict(decision_id=ident))
    assert not replay.get("request") and not inbox.pending(later)
    assert inbox.operate(s, dict(action="undo",operation=close["operation"]))["changed"]==1
    assert inbox.pending(later) and not later["request"]["alert"]
    inbox.disposition(s,r,original["author"],dict(decision_id=ident,decision_state="answered"))
    assert not inbox.pending(later)
    assert (s["jobs"],s["_operations"])==baseline
    print("Leader request, single alert, versioned updates, stale closure, undo and answer passed.")
    # Replay an actual Captain reply and the subsequent question in that conversation.
    history = before[r]
    sources = {m["id"]:m for m in history}
    pair = next(((sources[m["reply_to"]], m) for m in reversed(history)
                 if m.get("reply_to") in sources and sources[m["reply_to"]]["author"]=="captain"
                 and m.get("attention") and m["author"] == s["projects"][pid]["lead"]), None)
    if pair is None:
        raise ValueError("A real Captain reply followed by a Leader question is required.")
    for prior in ("open", "answered"):
        later["request"]["state"] = prior
        captain, question = deepcopy(pair)
        captain.update(id=chat.uid(), reply_to=later["id"])
        question.pop("request", None)
        question.update(id=chat.uid(), reply_to=captain["id"], seen=False, resolved=False)
        records.extend([captain, question])
        inbox.leader_message(s,r,question,dict(needs_decision=True))
        assert question["request"]["id"] == question["id"]
        assert question["request"]["alert"] == question["id"]
        assert later["request"]["state"] == prior
        assert any(q["message"]==question["id"] for q in chat.summary(s)["alerts"])
    print("New questions in open and answered threads each received an independent alert.")


def verify_general(s):
    """Check both sides of every recorded deadline and the older-message exceptions."""
    from . import discussions
    workspace = chat.book(s)
    baseline = deepcopy((workspace["rooms"], s["jobs"], s["_operations"]))
    checked = 0
    for room, raw in workspace["rooms"].items():
        if not discussions.general(room) or not raw:
            continue
        visible = project_chat.displayed(raw)
        roots = inbox.classify(raw, s["projects"][room.split(".")[1]]["lead"])
        follows = set(workspace.get("following", {}).get(room, []))

        def project(now, watching):
            return {m["id"]: m for m in discussions.project(s, room, visible, roots, watching, now)}

        rows = inbox.project(s, room, raw)
        page = chat.owner(s, "history", dict(room=room, view="discussion"))
        loaded = {m["id"] for m in page["messages"] + page["kept"]}
        assert len(loaded) == len(page["messages"]) + len(page["kept"])
        checked_roots = set()
        for m in rows:
            if m.get("following") or m.get("discussion_protected") or inbox.pending(m):
                assert m["id"] in loaded and m.get("discussion_state", "active") == "active"
            if not m.get("history_at") or m["discussion_id"] in checked_roots:
                continue
            root, mid, when = m["discussion_id"], m["id"], m["history_at"]
            checked_roots.add(root)
            assert when >= max(x["at"] for x in rows if x.get("discussion_id") == root) + 48 * 3600
            assert project(when - 1, follows - {root})[mid]["discussion_state"] == "resolved"
            assert project(when, follows - {root})[mid]["discussion_state"] == "history"
            assert project(when, follows | {root})[mid]["discussion_state"] == "active"
            checked += 1
    assert baseline == (workspace["rooms"], s["jobs"], s["_operations"])
    if not checked:
        raise ValueError("No resolved General discussions available to verify.")
    print("Verified 48-hour history and follow exceptions on", checked, "discussions.")


if __name__ == "__main__":
    uri = Path(sys.argv[1]).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        state = json.loads(db.execute("SELECT data FROM state").fetchone()[0])
    if "--general" in sys.argv:
        verify_general(state)
    else:
        verify(state)
