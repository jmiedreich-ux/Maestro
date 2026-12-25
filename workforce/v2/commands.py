"""Project commands shared by the session API and all MCP adapters."""
from model import check, field
from network import authority, governance as g, leader_session, operations, topics
from . import sprint_control as sprint, team_tools

READ = {"change_options","change_status","list_work", "work_details", "list_conversations", "sprint_status", "project_info",
        "read_room", "team_status", "architecture_lookup", "library_search", "library_read", "api_catalog"}
OWNER = {"propose_change","pause_sprint", "stop_sprint", "resume_sprint", "close_conversation", "edit_work",
         "schedule", "schedule_many", "start_sprint", "defer"}
LEAD = OWNER | {"sign_off", "assign", "request_review", "deliver", "complete_sprint",
                "component_owner", "propose_design"}
EXTRA = {"change_options","propose_change","change_status","project_info", "api_catalog", "list_conversations", "work_details", "edit_work",
         "close_conversation", "sprint_status", "pause_sprint", "stop_sprint", "resume_sprint", "complete_sprint"}


def check_access(s, p, room, aid, name):
    if name in ("library_offer","library_put","library_finish","library_cancel"):
        check(aid in s["agents"] and (p or room.startswith("dm.")),"Choose an agent Library.")
    if name in ("list_work","start_sprint"):
        check(p and (room.startswith("channel.") or authority.leader_direct(s,p,room,aid)),
              "Choose a project conversation.")
    if name=="ask_owner":
        check(room.startswith("dm.") or p and aid==p["lead"],"Only the Leader can request a project decision.")
    if name=="send_message":
        check(not room.startswith("dm."),"Use a shared conversation.")
    if name in ("propose_change","change_status","change_options"):
        check(room.startswith("dm.") and s["agents"].get(aid,{}).get("role")=="Leader"
              and (not p or p["lead"]==aid), "Use a private Leader conversation.")
        if not p:
            return
    if name in ("report","assign","sign_off","request_review","deliver","send_team","defer"):
        check(p and room.startswith("channel."),"Use a shared project conversation.")
    if p:
        check(name not in p.get("tool_exclusions", {}).get(aid, []), "The Captain disabled this tool for this project.")
    if name in LEAD:
        check(p and p["lead"] == aid and aid in p["team"] and s["agents"][aid]["role"] == "Leader"
              and (room.startswith("channel.") or authority.leader_direct(s,p,room,aid)),
              "Only this project's Leader can use this tool.")
    if name in EXTRA - {"api_catalog"}:
        check(p and (room.startswith("channel.") or authority.leader_direct(s,p,room,aid)),
              "Use a project conversation.")
    if p and sprint.held(s,p["id"]):
        check(name in READ | {"pause_sprint","resume_sprint","stop_sprint","report","ask_owner","library_get","library_manifest",
                              "edit_work","close_conversation","schedule","schedule_many"},
              "The sprint is on hold. No new work will start.")


def permissions(s, p, room, aid):
    result = []
    for item in team_tools.TOOLS:
        name = item["name"]
        try:
            check_access(s,p,room,aid,name)
        except ValueError:
            continue
        result.append(dict(item, owner_request=name in OWNER))
    return result


def invoke(s, p, room, aid, op, args, owner):
    if op == "api_catalog":
        return permissions(s,p,room,aid)
    pid = p["id"] if p else ""
    if op in OWNER:
        check(owner and not owner.get("catchup") and not owner.get("informational")
              and (owner.get("target") == aid or aid in owner.get("deliveries", {})),
              "This action requires a current Captain request.")
    if op in ("change_options","propose_change","change_status"):
        from network import leadership
        import json
        if op=="change_options":
            return leadership.catalog()
        if op=="propose_change":
            try:
                proposal=leadership.Proposal.model_validate(dict(summary=args["summary"],actions=json.loads(args["actions"])))
            except ValueError:
                raise ValueError("Check the proposal against change_options.") from None
            key=leadership.submit(s,aid,pid,"Chat",proposal)
        else:
            key=args["review"]
        review=leadership.book(s)["reviews"].get(key)
        check(review and review["scope"]==pid and review["leader"]==aid,"Unknown proposal.")
        return leadership.short(review)
    if op == "project_info":
        from .routing import participant
        def describe(key):
            a = participant(s,key)
            return dict(id=key, **{k:a.get(k) for k in ("name","role","runtime","model","level","machine","enabled")})
        return dict(project={k:p.get(k) for k in ("id","name","goal","lead","status","repo")},
                    team=[describe(key) for key in topics.roster(s,p)],
                    tools=[x["name"] for x in permissions(s,p,room,aid)])
    if op == "sprint_status":
        return sprint.status(s,p)
    if op in ("pause_sprint","stop_sprint","resume_sprint"):
        return sprint.control(s,p,op.split("_")[0],args["sprint"])
    if op == "complete_sprint":
        board = sprint.match(s,p,args["sprint"])
        cohort = sprint.members(s,pid,board["current"])
        check(cohort and all(x["state"]=="Reviewed" and x.get("leader_signoff") in x["jobs"]
                             and s["jobs"][x["leader_signoff"]]["state"]=="done"
                             and s["jobs"][x["leader_signoff"]]["agent"]==aid for x in cohort),
              "Sign off the remaining work or defer it first.")
        check(not any(leader_session.artifacts(s,x) for x in cohort), "Use deliver for signed source changes.")
        g.complete(s,cohort[0])
        return dict(completed=args["sprint"],current=sprint.status(s,p))
    if op == "list_conversations":
        return [topics.overview(s,r,t) for r,t in topics.index(s).items() if t["project"]==pid]
    if op == "close_conversation":
        from network import settings_files
        check("close" in settings_files.options()["leader_actions"], "Conversation closure is disabled.")
        r = topics.room(pid,args["topic"])
        item = topics.index(s).get(r)
        check(item and item["project"]==pid, "Choose a topic in this project.")
        own_reply = r==room and not any(k!=aid and v in sprint.BUSY for k,v in owner.get("deliveries",{}).items())
        topics.operation(s,dict(action="state",project=pid,id=args["topic"],version=args["version"],state="Completed"),
                         closing_reply=owner["id"] if own_reply else None)
        return dict(topic=item["id"],state=item["state"],version=item["version"])
    x = operations.book(s)["plans"].get(args["assignment"])
    check(x and x["project"]==pid, "Choose work in this project.")
    if op == "edit_work":
        check(bool(args.get("objective")) != bool(args.get("append")), "Supply a replacement or an addition.")
        old=x["task"]
        if x.get("source_issue"):
            old=old.removesuffix(g.issue_objective("",x["source_repo"],x["source_issue"]))
        text = field(args,"objective",6000) if args.get("objective") else old+"\n"+field(args,"append",6000)
        g.action(s,None,dict(action="revise",project=pid,id=x["id"],task=text,plan_version=args["version"]))
        return dict(assignment=x["id"],objective=x["task"],state=x["state"],version=g.plan_version(s,pid))
    check(op=="work_details" and (aid==p["lead"] or room==sprint.room_of(x)), "Choose work in this conversation.")
    return dict(assignment=x["id"],objective=x["task"],state=x["state"],sprint=x["sprint"],
                review=x.get("session_review"), limitations=x.get("limitations",[]),
                jobs=[{k:j.get(k) for k in ("id","agent","state","reports","result","paths")}
                      for j in leader_session.jobs(s,x)])


def settings(s,p,d):
    aid=d["agent"]
    check(aid in topics.roster(s,p),"Choose a current participant.")
    room=topics.room(p["id"],"general")
    revision=p.get("tool_revision",0)
    if "save" in d:
        data=d["save"]
        disabled=data.get("disabled")
        check(data.get("version")==revision,"Tool access changed. Refresh first.")
        check(type(disabled) is list and all(isinstance(k,str) and k in team_tools._SCHEMAS
              and k!="api_catalog" for k in disabled),"Choose supported tools.")
        p.setdefault("tool_exclusions",{})[aid]=sorted(set(disabled))
        revision=p["tool_revision"]=revision+1
        operations.log(s,"Tool access updated",topics.label(s,aid),p["id"])
    return dict(version=revision,disabled=p.get("tool_exclusions",{}).get(aid,[]),
                tools=[t["name"] for t in team_tools.TOOLS],
                effective=[t["name"] for t in permissions(s,p,room,aid)],
                private=[t["name"] for t in permissions(s,p,"dm."+p["id"]+"."+aid,aid)])
