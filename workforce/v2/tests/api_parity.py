"""Check every registered business operation and replay a real, closed Leader turn.

Run from workforce with python -m v2.tests.api_parity PATH_TO_HUB.
All work is in a temporary copy. No provider, Git or live agent is started.
"""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile

from network import agent_files, control, conversations, governance, parity, topics
from v2 import commands, routing, runtime, sprint_control, team_tools, tool_policy
from v2.base import SessionSpec


def coverage(app):
    routes = {(m, path) for path, methods in app.openapi()["paths"].items() for m in methods
              if path not in ("/api/v1/sessions","/api/v1/mcp")}
    found=set()
    for name,(spec,method,path,action) in app.state.captain_tools.items():
        assert len(name)<=64 and spec["inputSchema"]["type"]=="object"
        assert "$ref" not in json.dumps(spec)
        for verb,template in routes:
            if verb==method.lower() and re.fullmatch(re.sub(r"{[^}]+}",r"[^/]+",template),path):
                found.add((verb,template))
                break
    assert routes==found, routes-found
    assert len(team_tools._SCHEMAS)==len(team_tools.TOOLS)
    assert set(tool_policy.CATALOG)==set(app.state.captain_tools)|set(team_tools._SCHEMAS)
    for family,actions in parity.ACTIONS.items():
        for action in actions.split():
            target=parity.ROOT+re.sub(r"{[^}]+}",action,family)
            assert any(method=="POST" and path==target and (family!="/operations" or key==action)
                       for _,method,path,key in app.state.captain_tools.values())
    print("PASS",len(routes),"authenticated API operations,",len(app.state.captain_tools),
          "shared tools,",len(team_tools.TOOLS),"additional session operations")


def database(path):
    return closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True))


def access_matrix(state, pid):
    """Check each permission in both directions without firing unrelated writes."""
    from copy import deepcopy
    s=deepcopy(state)
    project=s["projects"][pid]
    project.pop("tool_preferences",None)
    project.pop("tool_exclusions",None)
    governance.sprint(s,pid)["state"]="Active"
    entries=tool_policy.API
    members=topics.roster(s,project)
    for aid in members:
        for allowed in (True,False):
            old=tool_policy.settings(s,None,aid)
            saved=tool_policy.settings(s,None,aid,dict(version=old["version"],
                    choices=dict.fromkeys(entries,allowed)))
            assert set(saved["tools"])==set(tool_policy.CATALOG)
            for name in entries:
                workspace=tool_policy.kind(name) in ("Workspace","Console")
                room=f"dm.all.{aid}" if workspace else conversations.project_room(pid)
                if allowed:
                    assert aid in routing.roster(s,room)[1]
                try:
                    commands.check_access(s,None if workspace else project,room,aid,name)
                except ValueError as error:
                    assert not allowed,(name,str(error))
                else:
                    assert allowed,name
    print("PASS grant and revoke",len(entries),"application permissions for",len(members),"participants")


def replay_stop_boundary(state, project):
    """Use a recorded objective and Captain message in memory, with no connected worker."""
    from copy import deepcopy
    s=deepcopy(state)
    pid=project["id"]
    p=s["projects"][pid]
    lead=p["lead"]
    room=conversations.project_room(pid)
    rows=conversations.book(s)["rooms"][room]
    board=governance.sprint(s,pid)
    queued=governance.planned(s,pid)
    if not queued or sprint_control.members(s,pid,board["current"]):
        return
    owner=next(m for m in reversed(rows) if m["author"]=="captain" and not m.get("system")
               and not m.get("informational") and not m.get("catchup"))
    peer=next(i for i in p["team"] if i!=lead and topics.capable(s,i))
    board.update(current="",state="Idle")
    x=queued[0]
    governance.start(s,pid,only=x["id"])
    sid=board["current"]
    kickoff=rows[-1]
    def send(source):
        args=dict(text=x["task"][:1000],to=[peer],expect_reply=True)
        result=routing.tool(s,None,dict(project=pid,room=room,agent=lead,ids=[source["id"]],
                                         tool="send_team",args=args))
        return next(m for m in rows if m["id"]==result["message"])
    linked=send(kickoff)
    separate=send(owner)
    sprint_control.control(s,p,"stop",sid)
    assert linked["cancelled_work"] and linked["status"]=="cancelled"
    assert not sprint_control.blocked_message(s,room,separate) and separate["status"]=="waiting"
    assert not sprint_control.blocked_message(s,room,send(owner))
    assert sprint_control.work_held(s,pid,x["id"])
    for name,args in (("resume_sprint",dict(sprint=sid)),("complete_sprint",dict(sprint=sid)),
                      ("update_work",dict(assignment=x["id"],status="Completed"))):
        try:
            routing.tool(s,None,dict(project=pid,room=room,agent=lead,ids=[owner["id"]],tool=name,args=args))
        except ValueError:
            continue
        raise AssertionError(name)
    assert board["state"]=="Stopped" and board["current"]==sid
    print("PASS same-room team delivery, sprint cancellation and Captain stop ownership")


def replay_scope(state, project):
    """Reuse the recorded scope in memory. Never start an actual delivery."""
    from copy import deepcopy
    s=deepcopy(state)
    pid=project["id"]
    board=governance.sprint(s,pid)
    work=sprint_control.members(s,pid,board["current"])
    if not work:
        print("SKIP kickoff replay, no recorded current scope")
        return
    room=conversations.project_room(pid)
    rows=s["_talk"]["rooms"][room]
    for x in work:
        for key in x["jobs"]:
            s["jobs"].pop(key)
        x.update(state="Next sprint",sprint="",jobs=[])
        for key in ("session_review","leader_signoff","disposition","outcome","receipt","signed_commits","started"):
            x.pop(key,None)
    board.update(current="",number=board["number"]-1,state="Idle")
    before=len(rows)
    governance.start(s,pid)
    sid=board["current"]
    assert all(x["sprint"]==sid and not x["jobs"] for x in work)
    assert len(rows)==before+1 and rows[-1]["deliveries"]=={project["lead"]:"waiting"}
    signal=rows[-1]
    sprint_control.control(s,project,"stop",sid)
    assert signal["status"]=="cancelled" and not sprint_control.notify(s,project)
    owner=next(m for m in reversed(rows) if m["author"]=="captain" and not m.get("system"))
    targets=runtime.transition(s,"v2_stop_targets",dict(project=pid,sprint=sid,ids={signal["id"],owner["id"]}))
    assert targets==[signal["id"]]
    sprint_control.control(s,project,"resume",sid)
    assert sprint_control.notify(s,project)
    routing.progress(rows[-1],project["lead"],"answered")
    assert not sprint_control.notify(s,project)
    print("PASS kickoff, stop isolation, cancellation, resume and no repeated handoff")


async def run(source, root):
    agent_files.ROOT=root/"agents"
    shutil.copytree(source/"agents"/"_settings",agent_files.ROOT/"_settings")
    with database(source/"office.db") as orig, closing(sqlite3.connect(root/"office.db")) as copy:
        orig.backup(copy)
        state=json.loads(copy.execute("select data from state").fetchone()[0])
        assert not any(m.get("status") in ("waiting","answering","delivering")
                       for msgs in state["_talk"]["rooms"].values() for m in msgs)
        with database(source/"v2.db") as turns:
            turns.row_factory=sqlite3.Row
            record=next(r for r in turns.execute(
                """SELECT t.provider_turn,t.messages,s.id,s.provider,s.room,s.project,s.agent,s.host
                   FROM turns t JOIN sessions s ON t.session=s.id WHERE s.provider='codex'
                   AND t.state='completed' AND s.host='local' AND s.room LIKE 'channel.%'
                   ORDER BY t.ended DESC""") if state["projects"].get(r["project"],{}).get("lead")==r["agent"])
        project=state["projects"][record["project"]]
        project["status"]="active"
        replay_scope(state,project)
        replay_stop_boundary(state,project)
        copy.execute("update state set data=?",(json.dumps(state),))
        copy.commit()
    hub=control.Hub(root,"",background=False)
    rt=hub.sessions
    try:
        coverage(hub.app)
        access_matrix(state,project["id"])
        await rt.tools.start()
        spec=SessionSpec(record["id"],record["agent"],record["room"],project=record["project"],
                         provider=record["provider"],host=record["host"],cwd=root,api_tools=list(tool_policy.API.values()))
        await rt.store.ensure(spec)
        session=rt.manager.session(spec)
        rt.tools.attach(session.spec)
        session.adapter=rt.manager.factory(spec)
        session.adapter.turn_id=record["provider_turn"]
        session.active=json.loads(record["messages"])
        conn=(session.spec.tools_socket,session.spec.team_token)
        listing=await team_tools._rpc(dict(jsonrpc="2.0",method="tools/list",id=1),*conn)
        tools=listing["result"]["tools"]
        assert len(tools)==len(tool_policy.CATALOG)
        assert {t["name"]:t for t in tools}==tool_policy.CATALOG
        assert all(row[0] in tools for row in hub.app.state.captain_tools.values())
        print("PASS identical application schemas in authenticated MCP discovery")
        async def read(key, api, args=None):
            import uuid
            conn=(session.spec.tools_socket,session.spec.team_token)
            if api:
                data=await team_tools.request(*conn,key,args or {})
            else:
                data=(await team_tools._rpc(dict(jsonrpc="2.0",method="tools/call",id=uuid.uuid4().hex,
                       params=dict(name=key,arguments=args or {})),*conn))["result"]
            assert not data["isError"],key
            return json.loads(data["content"][0]["text"])
        for key in ("list_work","team_status","api_catalog","project_info","sprint_status"):
            assert await read(key,True)==await read(key,False),key
        key="get_projects_project_sprint"
        pid=project["id"]
        args=dict(project=pid)
        assert key in {t["name"] for t in await read("api_catalog",True)}
        result=await read(key,True,args)
        assert result==await read(key,False,args)
        assert result["body"]==await read("sprint_status",True)
        assert [x["id"] for x in (await read("get_projects",True))["body"]]==[pid]
        def setting(target,agent,choices=None):
            data=dict(project=target,agent=agent)
            if choices is not None:
                current=setting(target,agent)
                data["save"]=dict(version=current["version"],base=current["base"],choices=choices)
            return hub.store.run("v2_permissions",data)
        aid=record["agent"]
        # Exercise the real status route with background checks off. It must not
        # claim a healthy server or expose the broader operations snapshot.
        health="get_system_health"
        setting("_workspace",aid,{health:True})
        for api in (True,False):
            snapshot=(await read(health,api))["body"]
            assert set(snapshot)=={"version","checked_at","status","services","library_enabled",
                                   "last_backup","last_context_check"}
            assert snapshot["status"]=="unknown" and snapshot["services"]=={}
        assert (await team_tools.request(*conn,"get_operations",{}))["isError"]
        assert (await team_tools.request(*conn,health,dict(action="backup")))["isError"]
        setting("_workspace",aid,{health:False})
        assert (await team_tools.request(*conn,health,{}))["isError"]
        print("PASS read-only health via session API and MCP, minimal fields and revocation")
        for target,who,allowed in [("_workspace","_all",False),("_workspace",aid,True),
                                  (pid,aid,False),(pid,aid,True)]:
            setting(target,who,{key:allowed})
            reply=await team_tools.request(*conn,key,args)
            assert reply["isError"]!=allowed,reply
            assert (key in {t["name"] for t in await read("api_catalog",True)})==allowed
        other=next(k for k in state["projects"] if k!=pid)
        assert (await team_tools.request(*conn,key,dict(project=other)))["isError"]
        assert (await team_tools.request(*conn,"get_workspace",{}))["isError"]
        print("PASS delegated API and MCP, workspace, agent, project, live revocation, project isolation")
        # Replay a real authored message through the application handler. No recipients are woken.
        original=next(m for m in reversed(state["_talk"]["rooms"][record["room"]])
                      if m["author"]==aid and m.get("text") and len(m["text"])<=32000)
        payload=dict(room=record["room"],body=dict(text=original["text"]))
        board=governance.sprint(state,pid)
        sent=await read("post_conversations_room_messages",False,payload)
        with database(root/"office.db") as db:
            local=json.loads(db.execute("select data from state").fetchone()[0])
        msg=local["_talk"]["rooms"][record["room"]][-1]
        assert governance.sprint(local,pid)==board
        assert msg["id"]==sent["body"]["id"] and msg["author"]==aid and msg["text"]==original["text"]
        print("PASS agent-authored MCP write read back without Captain attribution")
        peer=next(i for i in project["team"] if i!=aid and topics.capable(state,i))
        setting(pid,peer,{"list_work":True,"get_projects_project_sprint":True})
        assert hub.store.run("v2_tool",dict(room=f"dm.{pid}.{peer}",agent=peer,project=pid,
                                      ids=[],tool="list_work",args={}))["sprint"]["id"]==board["current"]
        print("PASS explicitly authorized team member in a project direct chat")
        print("PASS paired session API and MCP reads through the local socket, no Captain credentials")
    finally:
        await rt.tools.close()
        await rt.store.close()
        hub.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(sys.argv[1]),Path(folder)))
