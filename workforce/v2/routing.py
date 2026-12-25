"""Room membership, typed team calls and durable delivery intents."""
import base64
import time
from model import check
from network import conversations as c, topics, specialists, conversation_view


def roster(state,room,write=True):
    kind, project, key = c.scope(state,room,write)
    if project and write:
        check(project["status"]=="active", "Project is not active.")
    if kind=="dm":
        members=[key]
    elif kind=="group":
        members=c.book(state)["groups"][key]["members"]
    else:
        members=topics.roster(state,project)
    if project:
        current=topics.roster(state,project)
        members=[k for k in members if k in current]
    return project,[k for k in members if topics.capable(state,k)]


def participant(state,aid):
    if aid not in specialists.ROLES:
        return state["agents"].get(aid,{})
    cfg=specialists.profile(state,aid)
    provider,_,name=cfg["model"].partition(" / ")
    runtime={"Codex":"Codex CLI","Claude":"Claude Code CLI"}.get(provider,"Qwen CLI")
    if provider=="Claude":
        name="claude-"+name.lower().replace(" ","-").replace(".","-")
    return dict(id=aid,name=specialists.NAMES[aid],role=specialists.ROLES[aid],machine="AI Box",
                enabled=True,local=True,runtime=runtime,model=name or cfg["model"],
                level=cfg.get("reasoning",""),control=dict(mode="running"))


def queue(row, targets, trigger="owner"):
    targets=list(dict.fromkeys(targets))
    if targets:
        row.update(status="waiting",target=targets[0],v2_delivery="initial",trigger=trigger,
                   queued=time.time(),deliveries={aid:"waiting" for aid in targets})
    return row


def progress(msg,aid,status,failure=""):
    states=msg.get("deliveries")
    if not states or not aid:
        msg.update(status=status,failure=failure)
        return
    states[aid]=status
    msg["status"]=next((v for v in ("answering","delivering","waiting","failed","cancelled")
                        if v in states.values()),"answered")
    if failure:
        msg["failure"]=failure


def dispatch(s, room, actor, target, text, job="", note=False, return_reply=False):
    p,members=roster(s,room)
    check(target in members and actor in members and (target!=actor or job),"Choose another participant in this room.")
    row=c.append(s,room,actor,text)
    row.update(fabric_to=target, reply_requested=return_reply and not note, job=job)
    if not note:
        queue(row,[target],"assignment" if job else "teammate")
    if p:
        recent=[]
        for entry in reversed(c.book(s)["rooms"][room]):
            if entry["author"] in ("captain",p["lead"]) or entry.get("system"):
                break
            recent.append(entry["author"])
        if len(recent)==10 and len(set(recent))==2:
            c.append(s,room,"captain","Two agents have exchanged ten messages without the Leader.")["system"]=True
    return row


def tool(s, library, d):
    room,aid,args,op = d["room"],d["agent"],d["args"],d["tool"]
    p,members=roster(s,room)
    check(aid in members,"You are not a participant in this room.")
    check(participant(s,aid).get("enabled"),"Agent disabled.")
    if p:
        check(aid in topics.roster(s,p),"Project membership changed.")
    rows=c.book(s)["rooms"].setdefault(room,[])
    owner=next((m for m in reversed(rows) if m["id"] in d["ids"] and m["author"]=="captain"
                and not m.get("system")),None)
    if owner and owner.get("informational"):
        check(op in ("read_room","team_status","list_work","library_search","library_read","architecture_lookup"),
              "This architecture question is informational.")
    if op=="read_room":
        end=len(rows)
        if args.get("before"):
            end=next((i for i,m in enumerate(rows) if m["id"]==args["before"]),-1)
            check(end>=0,"Message not found in this room.")
        count=args.get("count",20)
        check(0<count<=100,"Choose 1 to 100 messages per page.")
        return [dict(id=m["id"],author=topics.label(s,m["author"]),text=m["text"],at=m["at"])
                for m in rows[max(0,end-count):end]]
    if op=="team_status":
        return [{k:participant(s,i).get(k) for k in ("id","name","role","machine","runtime","enabled")}
                for i in members]
    if op=="ask_owner":
        check(room.startswith("dm.") or (p and aid==p["lead"]), "Only the project Leader can request an owner decision here.")
        existing=args.get("decision_id")
        previous=next((m for m in reversed(rows) if m.get("request",{}).get("id")==existing
                       and m["author"]==aid),None) if existing else None
        check(not existing or previous,"Choose a decision from this conversation.")
        msg=previous or c.append(s,room,aid,args["question"])
        for field in ("resolved", "resolved_at", "cleared"):
            msg.pop(field, None)
        msg.update(text=args["question"],options=args.get("options",[]),mention=True,seen=False,attention=True,v2_question=True)
        msg["request"]=dict(id=msg["id"],version=msg.get("request",{}).get("version",0)+1,
                            state="open",alert=msg["id"],alerted=time.time())
        return dict(decision_id=msg["id"],status="Posted. End your turn. The answer will arrive as your next message.")
    if op=="send_message":
        matches=[i for i in members if args["to"].casefold() in (i.casefold(),topics.label(s,i).casefold())]
        check(len(matches)==1,"Choose one teammate in this conversation.")
        # A return message is an answer, unless it explicitly asks a new question.
        # Keep the existing delivery default for first contact.
        target=matches[0]
        answering=any(m["id"] in d["ids"] and m["author"]==target for m in rows)
        expect=args.get("expect_reply",not answering)
        msg=dispatch(s,room,aid,target,args["text"],note=not expect,return_reply=True)
        if answering and not expect:
            record_response(msg,d)
        return dict(message=msg["id"],reply_requested=expect)
    if op in ("architecture_lookup","component_owner","propose_design"):
        from network import architecture
        return architecture.tool(library,s,p,aid,op,args)
    if op in ("library_search","library_read"):
        check(library is not None,"No library access for this account.")
        if aid in specialists.ROLES:
            # The specialist's room membership was verified above. Limit this read
            # view to the current project without changing the saved team.
            check(p is not None,"Select a project for the specialist.")
            s=dict(s,agents={aid:participant(s,aid)},
                   projects={p["id"]:dict(p,team=[aid])})
        scopes={"workspace"}
        if p:
            scopes.add("project/"+p["id"])
        elif room.startswith("dm."):
            scopes.add("personal/"+aid)
        available=[v for v in library.call(s,aid,"catalog",{})["items"] if v["scope"] in scopes
                   and (aid not in specialists.ROLES or v["status"]=="Published")]
        if op=="library_search":
            return [v for v in available if args["query"].casefold() in v["name"].casefold()]
        check(any(v["id"]==args["id"] for v in available),"Library item unavailable.")
        info=library.call(s,aid,"manifest",args)
        return b"".join(base64.b64decode(library.call(s,aid,"get",dict(id=args["id"],index=i))["body"])
                       for i in range(len(info["parts"]))).decode("utf8",errors="replace")
    from . import assignments
    # The roster resolves the room. A session binding can confirm its project, never supply one.
    check(p and d.get("project", p["id"]) == p["id"], "Use this tool in a project conversation.")
    if d.get("prepare_report"):
        return assignments.reporting_job(s,p,room,aid,args)
    if op in ("schedule","schedule_many","start_sprint","defer"):
        check(owner, "Scheduling requires an owner message in this turn.")
    result=assignments.apply(s,p,room,aid,op,args,owner)
    for item in result.pop("dispatch",[]):
        msg=dispatch(s,item.get("room") or room,aid,item["agent"],item["text"],item.get("job",""))
        if op=="report":
            msg.update(assignment=result["assignment"],report_status=args["status"])
            record_response(msg,d)
    if op=="sign_off" and result["state"]=="Completed":
        plan=s["_operations"]["plans"][result["assignment"]]
        card=next((m for m in reversed(rows) if m.get("completion",{}).get("id")==plan["sprint"]
                   and m["author"]==aid),None)
        if card:
            record_response(card,d)
    return result


def record_response(msg,d):
    """Correlate a published handoff with its own CLI turn, including after reconnect."""
    if d.get("turn") and d.get("session"):
        msg["response_turn"]=[d["session"],d["turn"]]
        msg["response_to"]=list(d["ids"])
