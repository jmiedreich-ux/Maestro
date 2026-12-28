"""Explicit actions. Evidence, execution and the team's work status are independent."""
import time
from model import check, field, uid
from network import conversations as chat, operations, topics
from . import sprint_control as sc

TOOLS = {"attach_evidence","set_activity","update_work","stop_assignment","resume_assignment",
         "guidance_inbox","acknowledge_guidance","interrupt_developer"}


def accessible(s,p,x,aid):
    from .routing import roster
    check(x and x["project"]==p["id"] and aid in topics.roster(s,p),"Choose work in this project.")
    dest=x.get("room") or x.get("origin_room") or chat.project_room(p["id"])
    if dest.startswith(("dm.","group.")):
        check(aid in roster(s,dest)[1],"Choose an assignment you can access.")


def attach(s,p,x,aid,room,args):
    files=args.get("files",[])
    check(len(files)<=80 and all(0<len(f)<=450 and not f.startswith(("/","\\"))
          and ":" not in f and ".." not in f.replace("\\","/").split("/") for f in files),
          "Use project-relative file references.")
    message=field(args,"message",100,True)
    if message:
        check(room.startswith("channel."+p["id"]+".") and any(
            m["id"]==message for m in chat.book(s)["rooms"].get(room,[])),
            "Link only messages in this shared project conversation.")
    log=x.setdefault("evidence_log",[])
    parent=field(args,"corrects",100,True)
    check(not parent or any(v["id"]==parent for v in log),"Choose earlier evidence on this assignment.")
    data=dict(author=aid,note=field(args,"note",12000),files=files,
              revision=field(args,"revision",150,True),corrects=parent,
              message=message,room=room if message else "",key=field(args,"key",120,True))
    for v in log:
        if all(v.get(k)==val for k,val in data.items()):
            return dict(assignment=x["id"],evidence=v)
        check(not data["key"] or v["author"]!=aid or data["key"]!=v["key"],
              "That key already identifies different evidence.")
    entry=dict(data,id=uid(),at=time.time())
    log.append(entry)
    return dict(assignment=x["id"],evidence=entry)


def inbox(s,p,aid):
    return [v for v in operations.book(s).get("guidance_inbox",{}).values()
            if v["project"]==p["id"] and aid in (v["sender"],v["agent"])]


def invoke(s,p,room,aid,op,args,d):
    b=operations.book(s)
    if op=="guidance_inbox":
        return inbox(s,p,aid)
    if op=="acknowledge_guidance":
        v=next((v for v in inbox(s,p,aid) if v["id"]==args["id"] and v["agent"]==aid),None)
        check(v and v["delivery"]!="waiting","Choose a delivered correction.")
        v.update(delivery="acknowledged")
        v.setdefault("acknowledged",time.time())
        return v
    if op=="interrupt_developer":
        target=args["agent"]
        check(aid==p["lead"] and target in p["team"] and target!=aid and
              s["agents"][target]["role"] in ("Developer","MCL Engineer"),"Choose a developer on your project.")
        check(d.get("live_target")==[target,args["session"],args["turn"]],"Refresh team_status. This turn has changed.")
        source=next((m for m in reversed(chat.book(s)["rooms"][d["target_room"]]) if m["id"] in d["target_ids"]),None)
        check(source and not sc.blocked_message(s,d["target_room"],source),"Work is stopped or the turn has changed.")
        row=dict(room=d["target_room"],source=source["id"],id=uid(),sender=aid,agent=target,project=p["id"],session=args["session"],
                 turn=args["turn"],guidance=field(args,"guidance",2000),at=time.time(),
                 interrupt="pending",delivery="waiting",assignment=sc.related(s,source) or "",
                 sprint=source.get("work_sprint") or source.get("sprint_signal",""))
        b.setdefault("guidance_inbox",{})[row["id"]]=row
        return row
    key=args["assignment"]
    if op=="report":
        key=s["jobs"].get(key,{}).get("assignment",key)
        args=dict(note=args["summary"],revision=args.get("revision",""))
        op="attach_evidence"
    x=b["plans"].get(key)
    accessible(s,p,x,aid)
    if op=="attach_evidence":
        return attach(s,p,x,aid,room,args)
    if op in ("stop_assignment","resume_assignment"):
        check(aid==p["lead"],"Only the project Leader can control another assignment.")
        return sc.assignment(s,p,key,op=="stop_assignment","agent:"+aid)
    check(not sc.work_held(s,p["id"],key) and x["state"] in ("Active","Reviewing","Attention"),
          "Choose active work.")
    if op=="set_activity":
        check(room.startswith("channel."+p["id"]+"."),"Update project activity from a shared project conversation.")
        for plan in b["plans"].values():
            old=plan.get("activity",{}).get(aid)
            if old and not old.get("ended") and plan["project"]==p["id"]:
                old["ended"]=time.time()
        row=dict(description=field(args,"description",180),at=time.time(),waiting=args.get("waiting",False),
                 session=d["session"],turn=d["turn"],agent=aid)
        x.setdefault("activity",{})[aid]=row
        return row
    state=args["status"]
    if state=="Completed":
        from network import governance
        check(aid==p["lead"],"The Leader closes work.")
        check(not x.get("source_issue"),"Use sign_off with verification for linked GitHub issues.")
        x.update(completion_by=aid,progress=time.time(),reason="",state="Reviewed",
                 outcome=field(args,"note",1000,True) or "Completed by the project Leader.")
        if not x.get("sprint"):
            governance.finish(s,[x],"Completed by the project Leader.")
        answer=dict(assignment=key,state=x["state"])
    else:
        x.update(state={"In progress":"Active","In review":"Reviewing","Blocked":"Attention"}[state],
                 reason=field(args,"note",1000,True),progress=time.time())
        answer=dict(assignment=key,state=x["state"])
    x.update(work_status=state,updated_by=aid)
    return dict(answer,work_status=state)


def release(s,row):
    from .routing import dispatch
    if row.get("message") or row.get("cancelled"):
        return
    p=s["projects"][row["project"]]
    if (sc.work_held(s,p["id"],row["assignment"]) or row["agent"] not in p["team"] or p["lead"]!=row["sender"] or
            (row.get("sprint") and (row["sprint"]!=sc.status(s,p)["id"] or sc.held(s,p["id"])))):
        row["cancelled"]=True
        return
    msg=dispatch(s,row["room"],row["sender"],row["agent"],row["guidance"],return_reply=True)
    msg.update(guidance_id=row["id"],reply_to=row["source"],assignment=row["assignment"])
    sc.stamp(s,p,msg,{"work_sprint":row.get("sprint","")})
    row["message"]=msg["id"]


def end_turn(s,aid,session,turn,status):
    for x in operations.book(s)["plans"].values():
        row=x.get("activity",{}).get(aid)
        if row and (not row.get("waiting") or status!="answered") and (row["session"],row["turn"])==(session,turn):
            row["ended"]=time.time()
    for row in operations.book(s).get("guidance_inbox",{}).values():
        if row["interrupt"]=="pending" and (row["session"],row["turn"])==(session,turn):
            row["interrupt"]="confirmed" if status=="cancelled" else "failed"
            if status=="cancelled":
                release(s,row)
