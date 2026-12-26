"""Sprint transport. The Leader chooses work, recipients, outcomes and the next step."""
import time
from model import check
from network import conversations as chat, governance as g, operations

HOLD = ("Paused", "Stopped")
BUSY = ("waiting", "answering", "delivering")


def members(s, pid, sid):
    return [x for x in operations.book(s)["plans"].values()
            if sid and x["project"] == pid and x.get("sprint") == sid]


def room_of(x):
    return x.get("room") or chat.project_room(x["project"])


def held(s, pid):
    return operations.book(s)["sprints"].get(pid, {}).get("state") in HOLD


def match(s, p, sid):
    board = g.sprint(s, p["id"])
    check(sid and sid == board.get("current"), "Refresh the current sprint.")
    return board


def status(s, p):
    board = g.sprint(s, p["id"])
    sid = board["current"]
    return dict(id=sid, number=board["number"], state=board["state"],
                project=p["status"], assignments=[x["id"] for x in members(s, p["id"], sid)],
                waiting_for=board.get("waiting_for", ""))


def control(s, p, action, sid):
    board = match(s, p, sid)
    check(p["status"] == "active", "Resume this project first.")
    states = {"pause": "Paused", "stop": "Stopped", "resume": "Active"}
    check(isinstance(action,str) and action in states, "Choose pause, stop or resume.")
    if board["state"] == states[action]:
        return status(s, p)
    check(board["state"] in (*HOLD, "Active", "Attention"), "This sprint is finishing.")
    if action == "resume":
        check(board["state"] in HOLD, "Only paused or stopped work can resume.")
        check(not operations.book(s)["paused"], "Resume the workspace first.")
        board.update(state="Active", resumed=time.time(), leader_owned=True, pending_signal="resumed")
    else:
        check(board["state"]!="Stopped","Resume before changing a stopped sprint.")
        board.update(state=states[action], held_at=time.time())
        board.pop("pending_signal", None)
        from .routing import progress
        for row in chat.book(s)["rooms"].get(chat.project_room(p["id"]), []):
            if row.get("sprint_signal")==sid and row.get("status")=="waiting":
                progress(row,row["target"],"cancelled")
        if action == "stop":
            board["continuation"] = 0
    board.pop("waiting_for", None)
    operations.log(s, "Sprint " + board["state"].lower(), str(board["number"]), p["id"])
    return status(s, p)


def sprint_message(s, room, msg):
    if not room.startswith(("channel.", "group.", "dm.")):
        return False
    pid = room.split(".")[1]
    sid = operations.book(s)["sprints"].get(pid,{}).get("current")
    if not sid:
        return False
    if msg.get("sprint_signal"):
        return msg["sprint_signal"] == sid
    if msg.get("job") or msg.get("assignment"):
        key = msg.get("job") or msg["assignment"]
        job = s["jobs"].get(key, {})
        plan = operations.book(s)["plans"].get(job.get("assignment",key),{})
        return plan.get("sprint")==sid and plan.get("project")==pid
    return msg.get("trigger") in ("assignment","teammate") and (
        room==chat.project_room(pid) or any(room_of(x)==room for x in members(s,pid,sid)))


def blocked_message(s, room, msg):
    return room.startswith(("channel.", "group.", "dm.")) and held(s,room.split(".")[1]) and sprint_message(s,room,msg)


def finished_job(s, row, aid, reason):
    """A finished CLI turn cannot still occupy a worker slot. Keep its evidence."""
    plan = operations.book(s)["plans"].get(row.get("job"))
    if plan:
        review = plan.get("session_review", {})
        if (not review.get("pending") or aid != review.get("reviewer", "reviewer")
                or row.get("at",0) < review["at"] or plan["state"] != "Reviewing"):
            return False
        review.update(pending=False, status="unreported", summary=reason, ended=time.time())
        plan.update(state="Active", progress=review["ended"])
        return True
    j = s["jobs"].get(row.get("job"))
    if not j or j["agent"] != aid or not j.get("v2_session") or j["state"] != "running":
        return False
    x = operations.book(s)["plans"].get(j.get("assignment"))
    if not x or j["id"] not in x["jobs"] or x["project"] != j["project"]:
        return False
    j.update(state="attention", ended=time.time(), returned_to_leader=True)
    if not j.get("result"):
        j["result"] = reason
    x["progress"] = j["ended"]
    return True


def repair(s, pid, finished):
    """Reconcile only matching completed host turns. Never infer acceptance."""
    for x in members(s, pid, g.sprint(s, pid)["current"]):
        review=x.get("session_review",{})
        reviewer = review.get("reviewer", "reviewer")
        review_room = review.get("handoff_room") or room_of(x)
        if review.get("pending") and (review.get("session"),review.get("turn"),reviewer,review_room) in finished:
            finished_job(s,dict(job=x["id"],at=review["at"]),reviewer,"Review ended without a final report.")
        for key in x["jobs"]:
            j = s["jobs"][key]
            if not j.get("v2_session") or j["project"] != pid:
                continue
            room = room_of(x)
            if not j.get("room"):
                j["room"] = room
            proof = (j.get("session_id"), j.get("turn_id"), j["agent"], j.get("handoff_room") or room)
            if proof in finished and j["room"] == room:
                finished_job(s, dict(job=key), j["agent"], "Turn ended without an accepted report.")


def notify(s, p, *, kickoff=False):
    """Deliver one explicit start or resume. Unrelated chats cannot hold it up."""
    from .routing import queue
    pid = p["id"]
    board = g.sprint(s, pid)
    sid = board.get("current")
    if kickoff and sid:
        board["pending_signal"] = "started"
    signal = board.get("pending_signal")
    if not signal:
        return False
    if not sid or board["state"] != "Active" or p["status"] != "active" or operations.book(s)["paused"]:
        return False
    lead = p["lead"]
    if lead not in p["team"] or not s["agents"].get(lead, {}).get("enabled"):
        return False
    work = members(s, pid, sid)
    if not work:
        return False
    room = chat.project_room(pid)
    text = f"Sprint {board['number']} {signal}."
    row = chat.append(s, room, "captain", text)
    row.update(system=True, followup=True, sprint_signal=sid, seen=True, routine=True)
    queue(row, [lead], "sprint_resume" if signal == "resumed" else "system")
    board.pop("pending_signal")
    return True


def due(s):
    return sum(notify(s, s["projects"][pid]) for pid, board in list(operations.book(s)["sprints"].items())
               if pid in s["projects"] and board.get("current") and board.get("pending_signal"))
