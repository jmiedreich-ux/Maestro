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
                waiting_for=board.get("waiting_for", ""), stop_pending=board.get("stop_pending",False),
                stopped_by=board.get("stopped_by",""),cancelled_ids=board.get("cancelled_ids",[]))


def related(s, msg):
    key=msg.get("assignment") or msg.get("job")
    return s["jobs"].get(key,{}).get("assignment",key)


def work_held(s,pid,key):
    work=operations.book(s)
    x=work["plans"].get(key,{})
    board=work["sprints"].get(pid,{})
    return bool(x.get("stopped") or (x.get("sprint") and x["sprint"]==board.get("current")
                                     and board.get("state") in HOLD))


def scope(s,p,msg,source=None):
    """Only a work reference or its originating turn can bind a new delivery."""
    source=source or {}
    key=related(s,msg) or related(s,source)
    if key:
        x=operations.book(s)["plans"].get(key,{})
        check(x.get("project")==p["id"],"Choose this project's work.")
        check(not work_held(s,p["id"],key),"This assignment or its sprint is on hold.")
        return key,x.get("sprint","")
    sid=source.get("work_sprint") or source.get("sprint_signal","")
    if sid:
        board=operations.book(s)["sprints"].get(p["id"],{})
        check(sid==board.get("current") and board.get("state") not in HOLD,"This sprint is not running.")
    return "",sid


def stamp(s,p,msg,source=None):
    key,sid=scope(s,p,msg,source)
    if key:
        msg["assignment"]=key
    msg["work_sprint"]=sid


def cancel(s,p,sid,key=None):
    from .routing import progress
    pid=p["id"]
    book=operations.book(s)
    ids=[]
    hosts=[]
    for room,rows in chat.book(s)["rooms"].items():
        if not room.startswith(("channel."+pid+".","group."+pid+".","dm."+pid+".")):
            continue
        for m in rows:
            if (related(s,m)!=key if key else not sprint_message(s,room,m)):
                continue
            if m.get("status") not in BUSY:
                continue
            ids.append(m["id"])
            m["cancelled_work"]=True
            for target,state in list(m.get("deliveries",{m.get("target"):m["status"]}).items()):
                if state in BUSY:
                    if state!="waiting" and target:
                        hosts.append([room,target,m["id"]])
                    progress(m,target,"cancelled")
                    finished_job(s,m,target,"Stopped")
    for row in book.get("guidance_inbox",{}).values():
        if row["project"]==pid and row["delivery"]=="waiting" and (
                row["assignment"]==key if key else row.get("sprint")==sid or
                book["plans"].get(row["assignment"],{}).get("sprint")==sid):
            row["cancelled"]=True
    for entry in book.get("reminders",{}).values():
        if entry["project"]==pid and entry["state"]=="pending" and (
            entry.get("assignment")==key if key else entry.get("sprint")==sid or
            book["plans"].get(entry.get("assignment"),{}).get("sprint")==sid):
            entry["state"]="cancelled"
    for x in ([book["plans"][key]] if key else members(s,pid,sid)):
        for j in x.get("jobs",[]):
            job=s["jobs"][j]
            if job["state"] in ("running","queued"):
                job.update(state="stopped",ended=time.time())
        if x.get("session_review",{}).get("pending"):
            x["session_review"].update(pending=False,status="stopped",ended=time.time())
    return ids,hosts


def assignment(s,p,key,stop,actor):
    x=operations.book(s)["plans"].get(key)
    check(x and x["project"]==p["id"] and x["state"] in ("Active","Reviewing","Attention"),"Choose current work.")
    if stop and not x.get("stopped"):
        x.update(stopped=True,stopped_by=actor,stop_at=time.time(),stop_pending=True)
        x["cancelled_ids"],x["stop_hosts"]=cancel(s,p,x["sprint"],key)
    if not stop:
        check(not (x.get("sprint") and x["sprint"]==g.sprint(s,p["id"])["current"] and held(s,p["id"]))
              and not x.get("stop_pending"),"Wait for stop confirmation and resume the sprint first.")
        x.update(stopped=False,resumed=time.time())
    return dict(id=x["sprint"],assignment=key,state="Stopped" if stop else "Resumed",
                stop_pending=x.get("stop_pending",False),cancelled_ids=x.get("cancelled_ids",[]))


def control(s, p, action, sid, *, actor="captain"):
    board = match(s, p, sid)
    check(p["status"] == "active", "Resume this project first.")
    states = {"pause": "Paused", "stop": "Stopped", "resume": "Active"}
    check(isinstance(action,str) and action in states, "Choose pause, stop or resume.")
    if board["state"]=="Stopped" and action=="resume":
        by=board.get("stopped_by","captain")
        check(not board.get("stop_pending"),"Waiting for the execution host to confirm the stop.")
        check(by.startswith("agent:") or (not actor.startswith("agent:") and by in ("captain",actor)),
              "Only the Captain who stopped this sprint can resume it.")
    if board["state"] == states[action]:
        return status(s, p)
    check(board["state"] in (*HOLD, "Active", "Attention"), "This sprint is finishing.")
    if action == "resume":
        check(board["state"] in HOLD, "Only paused or stopped work can resume.")
        check(not operations.book(s)["paused"], "Resume the workspace first.")
        if board["state"]=="Stopped" and "cancelled_ids" not in board:
            # Legacy stops predate the host cancellation journal. Never replay their old queue.
            for room,rows in chat.book(s)["rooms"].items():
                if room.split(".")[1:2]==[p["id"]]:
                    for msg in rows:
                        if msg.get("status") in BUSY and sprint_message(s,room,msg):
                            msg["cancelled_work"]=True
        board.update(state="Active", resumed=time.time(), leader_owned=True, pending_signal="resumed")
    else:
        check(board["state"]!="Stopped","Resume before changing a stopped sprint.")
        board.update(state=states[action], held_at=time.time())
        board.pop("pending_signal", None)
        if action=="stop":
            board.update(stopped_by=actor,stop_pending=True)
            board["cancelled_ids"],board["stop_hosts"]=cancel(s,p,sid)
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
    if msg.get("work_sprint"):
        return msg["work_sprint"]==sid
    if msg.get("sprint_signal"):
        return msg["sprint_signal"] == sid
    if msg.get("job") or msg.get("assignment"):
        key = msg.get("job") or msg["assignment"]
        job = s["jobs"].get(key, {})
        plan = operations.book(s)["plans"].get(job.get("assignment",key),{})
        return plan.get("sprint")==sid and plan.get("project")==pid
    # Only legacy, unlabelled deliveries need the old room-based fallback.
    return "work_sprint" not in msg and msg.get("trigger") in ("assignment","teammate") and (
        room==chat.project_room(pid) or any(room_of(x)==room for x in members(s,pid,sid)))


def blocked_message(s, room, msg):
    if msg.get("cancelled_work") or operations.book(s)["plans"].get(related(s,msg),{}).get("stopped"):
        return True
    return room.startswith(("channel.", "group.", "dm.")) and held(s,room.split(".")[1]) and sprint_message(s,room,msg)


def finished_job(s, row, aid, reason):
    """A finished CLI turn cannot still occupy a worker slot. Keep its evidence."""
    plan = operations.book(s)["plans"].get(row.get("job"))
    if plan:
        review = plan.get("session_review", {})
        if (not review.get("pending") or aid != review.get("reviewer", "reviewer")
                or row.get("at",0) < review["at"] or plan["state"] != "Reviewing"):
            return False
        review.update(pending=False, status="ended", ended=time.time())
        return True
    j = s["jobs"].get(row.get("job"))
    if not j or j["agent"] != aid or not j.get("v2_session") or j["state"] != "running":
        return False
    x = operations.book(s)["plans"].get(j.get("assignment"))
    if not x or j["id"] not in x["jobs"] or x["project"] != j["project"]:
        return False
    j.update(state="ended", ended=time.time(), returned_to_leader=True)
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
            finished_job(s,dict(job=x["id"],at=review["at"]),reviewer,"Review turn ended.")
        for key in x["jobs"]:
            j = s["jobs"][key]
            if not j.get("v2_session") or j["project"] != pid:
                continue
            room = room_of(x)
            if not j.get("room"):
                j["room"] = room
            proof = (j.get("session_id"), j.get("turn_id"), j["agent"], j.get("handoff_room") or room)
            if proof in finished and j["room"] == room:
                finished_job(s, dict(job=key), j["agent"], "Turn ended.")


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
