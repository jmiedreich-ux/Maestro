"""Exercise the native MCP handoff on two isolated copies of local agent profiles."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from types import SimpleNamespace

import model
from network import conversations,agent_files,operations
from ..codex import Codex
from ..runtime import Runtime
from .standin import Fixture, blocks, function


async def exercise(root,source,box):
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        data=json.loads(db.execute("select data from state").fetchone()[0])
    agents=[a for a in data["agents"].values() if a.get("local") and a["runtime"]=="Codex CLI"]
    leader=next(a["id"] for a in agents if a["role"]=="Leader")
    dev=next(a["id"] for a in agents if a["role"] in ("MCL Engineer","Developer"))
    state=model.initial()
    state["_specialists"]={"allowed":data["_specialists"]["allowed"]}
    for a in agents:
        if a["id"] in (leader,dev):
            state["agents"][a["id"]]=a
    agent_files.ROOT=root/"agents"
    store=conversations.Workspace(root/"office.db")
    with closing(sqlite3.connect(store.path)) as db,db:
        db.execute("update state set data=?",(json.dumps(state),))
    pid=store.run("project",dict(name="Maestro",goal="Check the session tools",lead=leader,team=[dev]))["id"]
    room="channel."+pid+".general"
    calls=[]
    def script(body):
        latest=blocks(body,"user")[-1]
        pos=max(i for i,x in enumerate(body["input"]) if x.get("role")=="user")
        outputs=[x for x in body["input"][pos+1:] if x.get("type")=="function_call_output"]
        if outputs:
            print("MCP",str(outputs[-1]["output"])[:220],flush=True)
            return "Tool returned."
        if "Assignment ID:" in latest:
            op,args="report",dict(assignment=latest.split("Assignment ID: ")[-1],status="done",
                                  summary="Verified the active CLI session.")
        elif " · done" in latest:
            op,args="sign_off",dict(assignment=re.search(r"Assignment (\w+) · done",latest)[1],
                                    disposition="accepted",summary="Verified the returned evidence.",deferred=[])
        else:
            op,args="assign",dict(to=dev,task="Verify the active CLI session.")
        offered=next((x for x in body.get("tools",[]) if "maestro" in x.get("name","") and
                      (x.get("type")=="namespace" or op in x["name"])),None)
        if not offered:
            print("Missing MCP tool",op,[x.get("name") for x in body.get("tools",[])])
            return "Missing tool."
        calls.append(op)
        item=function(op,args)
        if offered["type"]=="namespace":
            item["namespace"]=offered["name"]
        else:
            item["name"]=offered["name"]
        return item
    box.server.script=script

    class Offline(Codex):
        async def configure(self,model=None,effort=None,permission=None,**kw):
            await super().configure("gpt-5.4",effort,"on-request",**kw)

    def factory(spec):
        spec.model="gpt-5.4"
        return Offline(shutil.which("codex"),root/"logs",box.env)
    hub=SimpleNamespace(home=root,store=store,changed=lambda:None)
    runtime=store.sessions=Runtime(hub,factory)
    runtime.test_tools=True
    await runtime.start(SimpleNamespace())
    try:
        msg=store.run("post",dict(room=room,text="Delegate the check and sign off on the result."))
        await runtime.deliver(room,msg["id"])
        async with asyncio.timeout(45):
            while True:
                with closing(sqlite3.connect(store.path)) as db:
                    state=json.loads(db.execute("select data from state").fetchone()[0])
                rows=conversations.book(state)["rooms"][room]
                plans=list(operations.book(state)["plans"].values())
                if any(m.get("status")=="failed" for m in rows):
                    raise AssertionError([m.get("failure") for m in rows if m.get("failure")])
                if plans and plans[0].get("leader_signoff") and all(s.state=="Idle" for s in runtime.manager.rooms.values()):
                    break
                await asyncio.sleep(.2)
        assert calls==["assign","report","sign_off"],calls
        assert len(plans)==1 and {a for a,r in runtime.manager.rooms}=={leader,dev}
        assert any(j.get("session_id") and j.get("turn_id") and j["agent"]==dev for j in state["jobs"].values())
        print("PASS one project, two Codex sessions, delegate, report, Leader sign-off")
    finally:
        for s in list(runtime.manager.rooms.values()):
            if s.state in ("Working","Waiting on owner"):
                await s.stop()
                await asyncio.sleep(.3)
        await runtime.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as root,Fixture() as box:
        asyncio.run(exercise(Path(root),Path(sys.argv[1]),box))
