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
    if trigger=="teammate":
        row.setdefault("work_sprint","")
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


def dispatch(s, room, actor, target, text, job="", note=False, return_reply=False, source=None):
    p,members=roster(s,room)
    check(target in members and actor in members and (target!=actor or job),"Choose another participant in this room.")
    row=c.append(s,room,actor,text,(source or {}).get("parent",""))
    if source:
        row["reply_to"]=source["id"]
    row.update(fabric_to=target, reply_requested=return_reply and not note, job=job)
    if not note:
        queue(row,[target],"assignment" if job else "teammate")
    return row


def mark(msg,args,rows):
    if "visibility" not in args:
        return
    msg["visibility"]=args["visibility"]
    if args["visibility"]=="routine":
        root=args.get("exchange")
        prior=next((x for x in rows if x["id"]==root and x.get("visibility")=="routine"),None)
        check(not root or prior,"Choose a routine exchange in this conversation.")
        msg["exchange"]=(prior.get("exchange") or prior["id"]) if prior else msg["id"]
        msg["exchange_summary"]=" ".join(args.get("exchange_summary","").split())[:160]


def inherit_exchange(source,msg):
    if source.get("visibility")=="routine" and msg.get("visibility")=="routine":
        msg.setdefault("exchange", source.get("exchange") or source["id"])


def handoff(s,p,room,actor,targets):
    """Only explicit instructions cross a private audience boundary. Never copy the turn."""
    if not p or room.startswith("channel.") or set(targets)<=set(roster(s,room)[1]):
        return room
    members=[actor]+targets
    groups=c.book(s).get("groups",{})
    for gid,g in groups.items():
        if g.get("handoff") and g["project"]==p["id"] and set(g["members"])==set(members):
            return "group."+p["id"]+"."+gid
    group=c.owner(s,"group",dict(project=p["id"],members=members,
                  name=" · ".join(topics.label(s,k) for k in members)[:70]))
    group["handoff"]=True
    return "group."+p["id"]+"."+group["id"]


def link_return(s,msg,actor,room,source):
    # This index stays outside message payloads. The recipient never sees the private trigger.
    s.setdefault("_handoff_returns",{})[msg["id"]]=dict(
        actor=actor,room=room,source=source["id"] if source else "")


def return_to_origin(s,room,source,msg,actor):
    link=s.get("_handoff_returns",{}).get(source["id"])
    if not link or link["actor"]==actor or link["room"]==room:
        return
    dest=link["room"]
    check(room.split(".")[1]==dest.split(".")[1] and dest.startswith(("dm.","group.")),
          "The return conversation changed.")
    target=link["actor"]
    check(target in roster(s,dest)[1] and target in roster(s,room)[1],"The requester is unavailable.")
    if not dest.startswith("dm."):
        # A different group must never receive the responder's private evidence.
        return
    rows=c.book(s)["rooms"].get(dest,[])
    original=next((x for x in rows if x["id"]==link["source"]),None)
    if any(m.get("handoff_result")==msg["id"] for m in rows):
        return
    result=c.append(s,dest,actor,msg["text"],(original or {}).get("parent",""))
    result.update(handoff_result=msg["id"],reply_to=link["source"],reply_requested=False)
    # Keep the original work scope even when a late reply returns to a private chat.
    for field in ("assignment","work_sprint","cancelled_work","sprint_signal"):
        if field in source:
            result[field]=source[field]
    queue(result,[target],"teammate")
    if msg.get("deliveries",{}).get(target)=="waiting":
        progress(msg,target,"answered")


def tool(s, library, d):
    room,aid,args,op = d["room"],d["agent"],d["args"],d["tool"]
    p,members=roster(s,room)
    from . import commands, team_tools
    team_tools._validate(op,args)
    check(d.get("project",p["id"] if p else "") == (p["id"] if p else ""), "Project binding changed.")
    check(aid in members,"You are not a participant in this room.")
    check(participant(s,aid).get("enabled"),"Agent disabled.")
    if p:
        check(aid in topics.roster(s,p),"Project membership changed.")
    rows=c.book(s)["rooms"].setdefault(room,[])
    source=next((m for m in reversed(rows) if m["id"] in d["ids"]),None)
    owner=next((m for m in reversed(rows) if m["id"] in d["ids"] and m["author"]=="captain"
                and not m.get("system")),None)
    if owner and owner.get("informational"):
        check(op in ("read_room","team_status","list_work","library_search","library_read","architecture_lookup"),
              "This architecture question is informational.")
    commands.check_access(s,p,room,aid,op)
    from . import work_actions, sprint_control
    if p and op not in commands.READ | {"report","attach_evidence","resume_sprint","stop_sprint","stop_assignment","resume_assignment","acknowledge_guidance","cancel_reminder"}:
        check(not any(sprint_control.blocked_message(s,room,m) for m in rows if m["id"] in d["ids"]),
              "This turn belongs to stopped work.")
    if op=="sign_off":
        check(p and aid==p["lead"],"The project Leader accepts completed work.")
    if op in work_actions.TOOLS or op=="report":
        return work_actions.invoke(s,p,room,aid,op,args,d)
    if p and op in ("assign","request_review","sign_off","defer"):
        check(not sprint_control.work_held(s,p["id"],args.get("assignment")),"This assignment or its sprint is on hold.")
    if op=="machine_maintenance":
        from network import maintenance
        return maintenance.request(s,args)
    if op in commands.EXTRA:
        receipt=commands.invoke(s,p,room,aid,op,args,owner if op in commands.OWNER else source)
        if op=="complete_sprint":
            card=next((m for m in reversed(rows) if m.get("completion",{}).get("id")==args["sprint"]),None)
            if card:
                record_response(card,d)
        return receipt
    if op=="read_room":
        end=len(rows)
        if args.get("before"):
            end=next((i for i,m in enumerate(rows) if m["id"]==args["before"]),-1)
            check(end>=0,"Message not found in this room.")
        count=args.get("count",20)
        check(0<count<=100,"Choose 1 to 100 messages per page.")
        return [dict(id=m["id"],author=topics.label(s,m["author"]),text=m["text"],at=m["at"])
                for m in rows[max(0,end-count):end]]
    if op=="desktop_status":
        return dict(available=False)
    if p and op in ("send_message","send_team","team_status"):
        members=[i for i in topics.roster(s,p) if topics.capable(s,i)]
    if op=="team_status":
        return [{k:participant(s,i).get(k) for k in ("id","name","role","machine","runtime","enabled")}
                for i in members]
    if op=="ask_owner":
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
    if op=="send_team":
        check(p,"Use a project conversation.")
        targets=[]
        for name in args["to"]:
            found=[i for i in members if name.casefold() in (i.casefold(),topics.label(s,i).casefold())]
            check(len(found)==1 and found[0]!=aid,"Choose teammates in this conversation.")
            if found[0] not in targets:
                targets.append(found[0])
        check(targets,"Choose teammates.")
        dest=handoff(s,p,room,aid,targets)
        msg=c.append(s,dest,aid,args["text"],(source or {}).get("parent","") if dest==room else "")
        msg.update(recipients=targets,reply_requested=args.get("expect_reply",False))
        mark(msg,args,c.book(s)["rooms"][dest])
        if source and dest==room:
            msg["reply_to"]=source["id"]
        elif dest!=room and msg["reply_requested"]:
            link_return(s,msg,aid,room,source)
        if msg["reply_requested"]:
            queue(msg,targets,"teammate")
        sprint_control.stamp(s,p,msg,source)
        return dict(message=msg["id"], recipients=targets, delivery="queued" if msg["reply_requested"] else "next contact")
    if op=="send_message":
        matches=[i for i in members if args["to"].casefold() in (i.casefold(),topics.label(s,i).casefold())]
        check(len(matches)==1,"Choose one teammate in this conversation.")
        # A return message is an answer, unless it explicitly asks a new question.
        # Keep the existing delivery default for first contact.
        target=matches[0]
        prior=next((m for m in reversed(rows) if m["id"] in d["ids"] and m["author"]==target),None)
        answering=bool(prior)
        expect=args.get("expect_reply",not answering)
        returning=bool(prior and prior.get("reply_requested"))
        dest=handoff(s,p,room,aid,[target])
        msg=dispatch(s,dest,aid,target,args["text"],note=not (expect or returning),
                     return_reply=expect,source=(prior or source) if dest==room else None)
        if p: sprint_control.stamp(s,p,msg,prior or source)
        mark(msg,args,c.book(s)["rooms"][dest])
        if dest!=room and expect:
            link_return(s,msg,aid,room,source)
        if prior:
            return_to_origin(s,room,prior,msg,aid)
        if answering:
            record_response(msg,d)
        return dict(message=msg["id"],reply_requested=expect,delivery="queued" if msg.get("target") else "next contact")
    if op in ("architecture_lookup","component_owner","propose_design"):
        from network import architecture
        return architecture.tool(library,s,p,aid,op,args)
    if op in ("library_offer","library_put","library_finish","library_cancel"):
        check(library is not None and aid in s["agents"] and (p or room.startswith("dm.")),
              "Choose a project or your private Library.")
        scope="project/"+p["id"] if p else "personal/"+aid
        if op=="library_offer":
            return library.call(s,aid,"offer",dict(args,scope=scope))
        with library.tx() as db:
            check(db.execute("SELECT 1 FROM items WHERE id=? AND scope=? AND status='Uploading'",
                             (args["id"],scope)).fetchone(),"Use this conversation's upload.")
        return library.call(s,aid,op[8:],args)
    if op in ("library_search","library_read","library_get","library_manifest"):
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
        if op in ("library_get","library_manifest"):
            return library.call(s,aid,op[8:],args)
        info=library.call(s,aid,"manifest",args)
        return b"".join(base64.b64decode(library.call(s,aid,"get",dict(id=args["id"],index=i))["body"])
                       for i in range(len(info["parts"]))).decode("utf8",errors="replace")
    from . import assignments
    # The roster resolves the room. A session binding can confirm its project, never supply one.
    check(p and d.get("project", p["id"]) == p["id"], "Use this tool in a project conversation.")
    if op in ("schedule","schedule_many","start_sprint","defer"):
        check(source and aid in source.get("deliveries",{source.get("target"):True}),"Choose the current turn.")
    origin=room
    key=args.get("assignment")
    job=s["jobs"].get(key,{})
    plan=s.get("_operations",{}).get("plans",{}).get(job.get("assignment",key))
    if plan and plan["project"]!=p["id"]:
        raise ValueError("Choose work in this project.")
    if op in ("assign","request_review","sign_off","report"):
        origin=assignments._room(plan) if plan else room
        if origin.startswith("dm.") or (not plan and room.startswith(("dm.","group."))):
            origin=c.project_room(p["id"])
        check(aid in roster(s,origin,False)[1],"Choose authorized work.")
    result=assignments.apply(s,p,origin,aid,op,args,source,actual_room=room)
    for item in result.pop("dispatch",[]):
        target=item["agent"]
        dest=item.get("room") or room
        if room.startswith("dm.") and target==aid:
            dest=room
        elif room.startswith(("dm.","group.")):
            dest=handoff(s,p,room,aid,[target])
        msg=dispatch(s,dest,aid,target,item["text"],item.get("job",""),source=source if dest==room else None)
        sprint_control.stamp(s,p,msg,source)
        if (dest!=origin or dest.startswith("group.")) and op in ("assign","request_review"):
            record=s["jobs"][result["job"]] if op=="assign" else plan["session_review"]
            record["handoff_room"]=dest
            record["handoff_message"]=msg["id"]
            if dest!=room:
                link_return(s,msg,aid,room,source)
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
