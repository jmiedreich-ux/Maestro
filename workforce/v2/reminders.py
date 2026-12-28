"""Durable, agent-requested follow-ups. Enqueue and mark sent in the same office transaction."""
from datetime import datetime
import time
from model import check, field, uid
from network import conversations, operations
from . import routing, sprint_control


def change(s,p,room,aid,op,args,*,source=None):
    entries = operations.book(s).setdefault("reminders",{})
    own = {k:v for k,v in entries.items()
           if (v["project"],v["agent"],v["room"]) == (p["id"],aid,room)}
    if op == "list_reminders":
        return sorted(own.values(),key=lambda v:v["due"])
    if op == "schedule_reminder":
        work = args.get("assignment","")
        work,sid = sprint_control.scope(s,p,{"assignment":work},source)
        row = dict(sprint=sid,id=uid(),agent=aid,room=room,project=p["id"],assignment=work,
                   text=field(args,"text",2000),state="pending")
    else:
        row = own.get(args["id"])
        check(row and row["state"]=="pending","Choose your pending reminder in this conversation.")
    if op=="cancel_reminder":
        row["state"]="cancelled"
    else:
        at = datetime.fromisoformat(args["at"].replace("Z","+00:00"))
        check(at.tzinfo is not None,"Use a date with time zone.")
        row["due"]=at.timestamp()
    entries[row["id"]]=row
    return row


def due(s):
    sent=0
    book=operations.book(s)
    if book.get("paused"):
        return 0
    for row in book.get("reminders",{}).values():
        if row["state"]!="pending" or row["due"]>time.time():
            continue
        board=book["sprints"].get(row["project"],{})
        if (sprint_control.work_held(s,row["project"],row["assignment"]) or
                (row.get("sprint") and row["sprint"]==board.get("current") and board["state"] in sprint_control.HOLD)):
            continue
        room,aid=row["room"],row["agent"]
        try:
            p,members=routing.roster(s,room)
        except (ValueError,KeyError):
            continue
        if not p or p["id"]!=row["project"] or aid not in members:
            continue
        text=row["text"]
        if row["assignment"]:
            text+="\nAssignment ID: "+row["assignment"]
        msg=conversations.append(s,room,aid,text)
        msg.update(system=True,reminder=row["id"],assignment=row["assignment"],work_sprint=row.get("sprint",""))
        routing.queue(msg,[aid],"reminder")
        row.update(state="sent",message=msg["id"])
        sent+=1
    return sent
