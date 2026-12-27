"""Project commands shared by the session API and all MCP adapters."""
from model import check, field
from network import governance as g, leader_session, operations, topics
from . import sprint_control as sprint, tool_policy as policy

READ = {"guidance_inbox","change_options","change_status","list_work", "work_details", "list_conversations", "sprint_status", "project_info",
        "read_room", "team_status", "desktop_status", "architecture_lookup", "library_search", "library_read", "api_catalog"}
OWNER = {"propose_change"}
REMINDERS = {"schedule_reminder","list_reminders","reschedule_reminder","cancel_reminder"}
EXTRA = REMINDERS | {"attach_evidence","set_activity","update_work","stop_assignment","resume_assignment","interrupt_developer","guidance_inbox","acknowledge_guidance","change_options","propose_change","change_status","project_info", "api_catalog", "list_conversations", "work_details", "edit_work",
         "close_conversation", "sprint_status", "pause_sprint", "stop_sprint", "resume_sprint", "complete_sprint"}
PRIVATE = {"propose_change","change_status","change_options"}
SHARED = {"assign","sign_off","request_review","report","send_team","defer"}


def check_access(s, p, room, aid, name):
    policy.check_grant(s,p,aid,name)
    if name in policy.SESSION_READ:
        check(p or room=="dm.all."+aid, "Use a project or private workspace conversation.")
        return
    if name == "machine_maintenance":
        from network import maintenance
        check(maintenance.authorized(s,aid), "Only the workspace System Administrator can manage machines.")
        return
    if name in policy.API:
        if policy.kind(name) in ("Workspace","Console"):
            check(not p and room=="dm.all."+aid,"Use a private workspace conversation.")
        elif name not in ("get_session","get_specialists_models","get_specialists_catalog","get_leader_catalog"):
            check(p,"Select a project.")
        if p and sprint.held(s,p["id"]):
            check(name.startswith("get_") or name in {"post_projects_project_sprint","post_operations_action_revise",
                  "post_conversations_topics","post_projects_project_notes","put_projects_project_tools_agent"},
                  "The sprint is on hold.")
        return
    if name in ("library_offer","library_put","library_finish","library_cancel"):
        check(aid in s["agents"] and (p or room.startswith("dm.")),"Choose an agent Library.")
    if name=="send_message":
        check(p or not room.startswith("dm."),"Choose a project or group.")
    if name in PRIVATE:
        check(room.startswith("dm."),"Use a private conversation for proposals.")
    elif name in SHARED:
        check(p,"Use a project conversation.")
    elif name in (EXTRA | policy.LEAD | {"list_work","schedule_many","schedule","start_sprint",
                                        "architecture_lookup"}) - {"api_catalog"}:
        check(p,
              "Use a project conversation.")
    if p and sprint.held(s,p["id"]):
        check(name in READ | REMINDERS | {"attach_evidence","acknowledge_guidance","stop_assignment","pause_sprint","resume_sprint","stop_sprint","report","ask_owner","library_get","library_manifest",
                              "edit_work","close_conversation","schedule","schedule_many"},
              "The sprint is on hold. No new work will start.")


def permissions(s, p, room, aid):
    result = []
    for name,item in policy.CATALOG.items():
        try:
            check_access(s,p,room,aid,name)
        except ValueError:
            continue
        result.append(dict(item,owner_request=name in OWNER|policy.REQUEST or (
            policy.kind(name) in ("Workspace","Console") and not name.startswith("get_"))))
    return result


def invoke(s, p, room, aid, op, args, owner):
    if op == "api_catalog":
        return permissions(s,p,room,aid)
    pid = p["id"] if p else ""
    if op in REMINDERS:
        from . import reminders
        return reminders.change(s,p,room,aid,op,args)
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
        return sprint.control(s,p,op.split("_")[0],args["sprint"], actor="agent:"+aid)
    if op == "complete_sprint":
        board = sprint.match(s,p,args["sprint"])
        cohort = sprint.members(s,pid,board["current"])
        check(aid==p["lead"],"The project Leader closes the sprint.")
        def complete(x):
            prior=s["jobs"].get(x.get("leader_signoff"),{})
            return x["state"]=="Reviewed" and not x.get("stopped") and (
                x.get("completion_by")==aid or prior.get("id") in x["jobs"] and
                prior.get("state")=="done" and prior.get("assignment")==x["id"])
        check(cohort and all(complete(x) for x in cohort),"Complete or defer the remaining work first.")
        g.finish(s,cohort,"Completed by the project Leader.")
        return dict(completed=args["sprint"],current=sprint.status(s,p))
    if op == "list_conversations":
        return [topics.overview(s,r,t) for r,t in topics.index(s).items() if t["project"]==pid]
    if op == "close_conversation":
        from network import settings_files
        check("close" in settings_files.options()["leader_actions"], "Conversation closure is disabled.")
        r = topics.room(pid,args["topic"])
        item = topics.index(s).get(r)
        check(item and item["project"]==pid, "Choose a topic in this project.")
        own_reply = r==room and owner and not any(k!=aid and v in sprint.BUSY for k,v in owner.get("deliveries",{}).items())
        topics.operation(s,dict(action="state",project=pid,id=args["topic"],version=args["version"],state="Completed"),
                         closing_reply=owner["id"] if own_reply else None)
        return dict(topic=item["id"],state=item["state"],version=item["version"])
    x = operations.book(s)["plans"].get(args["assignment"])
    check(x and x["project"]==pid, "Choose work in this project.")
    from .work_actions import accessible
    accessible(s,p,x,aid)
    if op == "edit_work":
        check(bool(args.get("objective")) != bool(args.get("append")), "Supply a replacement or an addition.")
        old=x["task"]
        if x.get("source_issue"):
            old=old.removesuffix(g.issue_objective("",x["source_repo"],x["source_issue"]))
        text = field(args,"objective",6000) if args.get("objective") else old+"\n"+field(args,"append",6000)
        g.action(s,None,dict(action="revise",project=pid,id=x["id"],task=text,plan_version=args["version"]))
        return dict(assignment=x["id"],objective=x["task"],state=x["state"],version=g.plan_version(s,pid))
    check(op=="work_details","Choose work in this project.")
    def visible(record):
        return not record.get("handoff_room") or record["handoff_room"]==room
    review=x.get("session_review",{})
    return dict(assignment=x["id"],objective=x["task"],state=x["state"],sprint=x["sprint"],
                evidence=x.get("evidence_log",[]),stopped=bool(x.get("stopped")),work_status=x.get("work_status"),
                revision=x.get("revision"),review=review if visible(review) else None, limitations=x.get("limitations",[]),
                conflicts=x.get("merge_conflict", []),
                jobs=[dict({k:j.get(k) for k in ("id","agent","state","reports","result","paths")},
                           commit=j.get("revision") or (j.get("artifact") or {}).get("commit"),
                           files=(j.get("artifact") or {}).get("files", []))
                      for j in leader_session.jobs(s,x) if visible(j)])


def settings(s,p,d):
    out=policy.settings(s,p,d["agent"],d.get("save"))
    for item in out["items"]:
        item["request"] |= item["name"] in OWNER
    return out
