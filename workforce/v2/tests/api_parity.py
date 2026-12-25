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

from network import agent_files, control, conversations, governance, parity
from v2 import routing, runtime, sprint_control, team_tools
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
    for family,actions in parity.ACTIONS.items():
        for action in actions.split():
            target=parity.ROOT+re.sub(r"{[^}]+}",action,family)
            assert any(method=="POST" and path==target and (family!="/operations" or key==action)
                       for _,method,path,key in app.state.captain_tools.values())
    print("PASS",len(routes),"authenticated API operations,",len(app.state.captain_tools),
          "Captain tools,",len(team_tools.TOOLS),"session operations")


def database(path):
    return closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True))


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
        copy.execute("update state set data=?",(json.dumps(state),))
        copy.commit()
    hub=control.Hub(root,"",background=False)
    rt=hub.sessions
    try:
        coverage(hub.app)
        await rt.tools.start()
        spec=SessionSpec(record["id"],record["agent"],record["room"],project=record["project"],
                         provider=record["provider"],host=record["host"],cwd=root)
        await rt.store.ensure(spec)
        session=rt.manager.session(spec)
        rt.tools.attach(session.spec)
        session.adapter=rt.manager.factory(spec)
        session.adapter.turn_id=record["provider_turn"]
        session.active=json.loads(record["messages"])
        async def read(key, api):
            conn=(session.spec.tools_socket,session.spec.team_token)
            if api:
                data=await team_tools.request(*conn,key,{})
            else:
                data=(await team_tools._rpc(dict(jsonrpc="2.0",method="tools/call",id=key,
                       params=dict(name=key,arguments={})),*conn))["result"]
            assert not data["isError"],key
            return json.loads(data["content"][0]["text"])
        for key in ("list_work","team_status","api_catalog","project_info","sprint_status"):
            assert await read(key,True)==await read(key,False),key
        assert not any(t["name"] in hub.app.state.captain_tools for t in await read("api_catalog",True))
        print("PASS paired session API and MCP reads through the local socket, no Captain credentials")
    finally:
        await rt.tools.close()
        await rt.store.close()
        hub.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(sys.argv[1]),Path(folder)))
