"""Authorize a bound session, then execute its named application route in process."""
import asyncio
import httpx
from model import check, field
from v2 import tool_policy as policy
from . import parity, governance, github_link, topics

# A console request cannot supply this ASGI extension.
PRINCIPAL = "maestro.delegated"
REDACT = {"token","access_token","refresh_token","password","ticket","secret","cookie",
          "authorization","code","device_code","user_code","api_key","private_key","key","credentials"}


def clean(value):
    if isinstance(value,dict):
        return {k:clean(v) for k,v in value.items() if k.lower() not in REDACT}
    if isinstance(value,list):
        return [clean(v) for v in value]
    return value


def authorize(s, d):
    from v2 import routing, commands, sprint_control
    from . import conversations
    aid, room, name, args = d["agent"], d["room"], d["tool"], d["args"]
    p, members=routing.roster(s,room)
    pid=p["id"] if p else ""
    check(aid in members and d["project"]==pid and routing.participant(s,aid).get("enabled"),
          "Project membership or session changed.")
    commands.check_access(s,p,room,aid,name)
    rows=conversations.book(s)["rooms"].get(room,[])
    sources=[m for m in rows if m["id"] in d["ids"]]
    if p and not name.startswith("get_") and name!="post_projects_project_sprint":
        check(not any(sprint_control.blocked_message(s,room,m) for m in sources),
              "This turn belongs to stopped work.")
    owner=any(m["author"]=="captain" and not any(m.get(k) for k in ("system","catchup","informational"))
              and (m.get("target")==aid or aid in m.get("deliveries",{})) for m in sources)
    body=args.get("body",{})
    check(isinstance(body,dict),"Use a JSON object for the body.")
    check(not any(m.get("informational") for m in sources) or name in policy.READ | policy.SESSION_READ,
          "This turn is informational.")
    if name in policy.SESSION_READ:
        check(not args, "This status check takes no arguments.")
        return {}
    if name in policy.REQUEST or policy.kind(name) in ("Workspace","Console") and not name.startswith("get_"):
        check(owner,"This action requires a current Captain request.")
    if policy.kind(name) in ("Workspace","Console"):
        # Administrative access belongs to a separate, explicitly authorized workspace conversation.
        check(not pid and room=="dm.all."+aid,"Use a private workspace conversation.")
        return {}
    if name in policy.READ and not p:
        check(name in ("get_session","get_leader_catalog","get_specialists_models","get_specialists_catalog"),
              "Select a project first.")
        return {}
    check(p,"Choose a project.")
    check(args.get("project",pid)==pid and body.get("project",pid)==pid,"Choose this project.")
    if "job" in args:
        check(s["jobs"].get(args["job"],{}).get("project")==pid,"Choose a job in this project.")
    custom=body.get("custom") or {}
    check(isinstance(custom,dict),"Check the assignment fields.")
    if "repo" in args:
        check(p.get("repo") and github_link.repository(args["repo"]).casefold()==governance.project_repo(p),
              "Choose this project's repository.")
    if "leader" in args:
        check(args["leader"]==p["lead"],"The project Leader changed.")
    for target in (args.get("room"),body.get("room"),custom.get("room")):
        if target and target!=room:
            check(isinstance(target,str) and target.startswith("channel."+pid+".") and
                  aid in routing.roster(s,target)[1],"Choose a shared conversation in this project.")
    if name.startswith("post_operations_action_") or name in (
            "post_conversations_topics","post_conversations_groups","post_operations_issues","post_operations_issues_undo"):
        check(body.get("project")==pid,"Include this project in the request.")
    if name=="post_projects_project_sprint":
        check(body.get("command") in ("pause","resume","stop"),"Choose a sprint command.")
        policy.check_link(s,p,aid,body["command"]+"_sprint")
    if name=="post_conversations_topics":
        action=body.get("action")
        if action=="create":
            from .talk_api import Topic
            post=Topic.model_validate(body)
            targets=list(dict.fromkeys(post.members or [p["lead"]]))
            check(all(t in topics.roster(s,p) and topics.capable(s,t) for t in targets),
                  "Choose participants from this project.")
            text=field(body,"text",3000)
            dest=topics.create(s,p,text,list(dict.fromkeys([aid]+targets)),author=aid)
            row=conversations.append(s,dest,aid,text)
            others=[t for t in targets if t!=aid]
            if others:
                policy.check_grant(s,p,aid,"send_team" if len(others)>1 else "send_message")
                row.update(recipients=others,reply_requested=True)
                routing.queue(row,others,"teammate")
                sprint_control.stamp(s,p,row,sources[-1] if sources else None)
            return dict(posted=dict(room=dest))
        if action in ("work","close_many") or action=="state" and body.get("state")=="Completed":
            policy.check_link(s,p,aid,"schedule" if action=="work" else "close_conversation")
    if name=="put_projects_project_tools_agent":
        target=args["agent"]
        check(target!=aid and "choices" in body,"Use a different participant and explicit choices.")
        # A delegate cannot grant absent privileges, including by dropping a denial.
        from copy import deepcopy
        candidate=deepcopy(p)
        policy.settings(dict(s,_tool_policy=deepcopy(s.get("_tool_policy",{})),_operations=deepcopy(s["_operations"])),
                        candidate,target,body)
        for key in policy.CATALOG:
            if policy.decision(s,candidate,target,key)[0] and not policy.decision(s,p,target,key)[0]:
                check(key!=name,"Tool administration cannot be delegated again.")
                policy.check_grant(s,p,aid,key)
    if name=="post_conversations_room_messages":
        from .talk_api import Post
        post=Post.model_validate(body)
        dest=args["room"]
        check(topics.index(s).get(dest,{}).get("state")!="Completed","Reopen this conversation first.")
        check(dest.startswith("channel.") or dest==room,"Choose a shared conversation.")
        previous=conversations.book(s)["rooms"].get(dest,[])
        for ref in (post.parent,post.reply_to):
            check(not ref or any(m["id"]==ref for m in previous),"Choose a message in this conversation.")
        targets=list(dict.fromkeys(post.targets+([post.target] if post.target else [])))
        if targets:
            check(all(t!=aid and t in topics.roster(s,p) and topics.capable(s,t) for t in targets),
                  "Choose participants in this conversation.")
            policy.check_grant(s,p,aid,"send_team" if len(targets)>1 else "send_message")
        actual=routing.handoff(s,p,dest,aid,targets) if targets else dest
        check(actual==dest or not (post.parent or post.reply_to),"A private reference cannot be forwarded.")
        row=conversations.append(s,actual,aid,field(body,"text",32000),post.parent)
        if actual!=dest:
            routing.link_return(s,row,aid,dest,sources[-1] if sources else None)
        row.update(reply_to=post.reply_to,recipients=targets,reply_requested=bool(targets))
        if targets:
            routing.queue(row,targets,"teammate")
            sprint_control.stamp(s,p,row,sources[-1] if sources else None)
        return dict(posted=dict(id=row["id"]))
    return dict(project=pid,team=topics.roster(s,p),
                private_jobs=[j["id"] for j in s["jobs"].values() if j.get("handoff_room") and j["handoff_room"]!=room])


def project_result(name,body,context):
    if isinstance(body,list) and context.get("project"):
        pid=context["project"]
        if name=="get_projects":
            return [x for x in body if x["id"]==pid]
        if name=="get_agents":
            return [{k:v for k,v in x.items() if k in ("id","name","role","runtime","model","level","enabled","machine")}
                    for x in body if x["id"] in context["team"]]
        if name=="get_assignments":
            return [x for x in body if x["project"]==pid and x["id"] not in context["private_jobs"]]
    return body


async def invoke(hub,d):
    name,args,aid=d["tool"],d["args"],d["agent"]
    request=parity.resolve(hub.app.state.captain_tools,name,args)
    context=await asyncio.to_thread(hub.store.run,"v2_api_authorize",d)
    if "posted" in context:
        return dict(status=201,body=context["posted"])
    headers={"X-Peer":"agent-"+aid}
    if name in policy.BOUND:
        peer,token=hub.app.state.console_grants.get((aid,name),("",""))
        check(peer and hub.registry.authenticated(peer,token),"Reconnect this tool in Agent settings.")
        headers={"X-Peer":peer,"Authorization":"Bearer "+token}
    async def bound(scope,receive,send):
        scope[PRINCIPAL]=aid
        scope["maestro.caller"]=d["session"]
        await hub.app(scope,receive,send)
    transport=httpx.ASGITransport(app=bound,raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport,base_url="http://internal") as client:
        param="params" if request["method"]=="GET" else "json"
        response=await client.request(request["method"],request["path"],headers=headers,
                                      **{param:request["data"]})
    check(response.status_code<500,"The operation failed. Check the recorded result before retrying.")
    result=response.json() if response.content else None
    if response.is_error:
        detail=result.get("error") if isinstance(result,dict) else None
        raise ValueError(detail or "Check this operation's arguments and access.")
    return dict(status=response.status_code,body=clean(project_result(name,result,context)))
