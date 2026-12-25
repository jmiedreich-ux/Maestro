"""Route sessions only through the machine selected by the authenticated office."""
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import re
import secrets
import tempfile
import time
from .base import SessionSpec

SIZE=96000


def capture(receipt, grant, branch, summary, checks, job):
    from network import delivery as git
    repo=grant["repo"]
    cache=git.cache(repo)
    if not receipt:
        raise ValueError("Commit the changes before reporting completion.")
    tip,base,ref=receipt["tip"],receipt["base"],receipt["ref"]
    if (not re.fullmatch("[0-9a-f]{40}",tip) or not re.fullmatch("[0-9a-f]{40}",base)
        or not re.fullmatch("refs/maestro/export/[0-9a-f]{32}",ref)):
        raise ValueError("Invalid revision or reference.")
    raw=base64.b64decode(receipt["bundle"],validate=True)
    if hashlib.sha256(raw).hexdigest()!=receipt["sha256"]:
        raise ValueError("Incomplete changes.")
    with tempfile.TemporaryDirectory(dir=git.ROOT) as tmp, git.LOCK:
        path=str(Path(tmp)/"changes.bundle")
        Path(path).write_bytes(raw)
        git.git(cache,"bundle","verify",path)
        if git.git(cache,"bundle","list-heads",path)!=tip+" "+ref:
            raise ValueError("Unexpected changes.")
        git.git(cache,"merge-base","--is-ancestor",base,"refs/remotes/origin/"+branch)
        git.git(cache,"-c","fetch.fsckObjects=true","fetch","--no-tags","--no-write-fetch-head",path,ref)
        git.git(cache,"merge-base","--is-ancestor",base,tip)
        with git.checkout(cache,tip) as root:
            return tip,git.session_artifact(root,repo,branch,summary,list(checks),job)


class Remote:
    def __init__(self,runtime):
        self.runtime=runtime
        self.commands={}
        self.parts={}
        self.online={}

    def peer(self,owner):
        reg=self.runtime.hub.registry
        for peer in reg.peers():
            if peer["role"]=="worker" and reg.get(peer["id"]) and owner in reg.members(peer["id"]):
                return peer["id"]
        return "win:"+owner

    async def command(self,peer,command):
        if not peer.startswith("win:"):
            return await asyncio.wait_for(self.runtime.network.command(peer,command),120)
        future=asyncio.get_running_loop().create_future()
        key=peer,secrets.token_hex(16)
        self.commands[key]=[command,future,False]
        try:
            return await asyncio.wait_for(future,270 if self.online.get(peer,0)>time.monotonic()-10 else 12)
        finally:
            self.commands.pop(key,None)

    async def handle(self,peer,data):
        now=time.monotonic()
        self.parts={k:v for k,v in self.parts.items() if now-v[0]<180}
        action=data["action"]
        if action in ("part","read"):
            if not re.fullmatch("[a-f0-9]{32}",data["id"]):
                raise ValueError("Invalid transfer.")
            key=peer,action,data["id"]
            i=data["index"]
            if type(i)!=int or i<0:
                raise ValueError("Invalid fragment.")
            if action=="read":
                _,n,parts=self.parts[key]
                if i>=n:
                    raise ValueError("Unknown fragment.")
                body=parts[i]
                if i==n-1:
                    del self.parts[key]
                return {"body":body}
            n=data["total"]
            if type(n)!=int or not 1<=n<=2048 or not 0<len(data["body"])<=SIZE:
                raise ValueError("Invalid fragment size.")
            if not i and sum(k[0]==peer for k in self.parts)>=8:
                raise ValueError("Finish a transfer first.")
            _,total,parts=self.parts.setdefault(key,(now,n,[]))
            if n!=total or i!=len(parts):
                raise ValueError("Missing fragment.")
            parts.append(data["body"])
            if len(parts)<n:
                return {}
            del self.parts[key]
            data=json.loads(base64.b64decode("".join(parts),validate=True))
        reply=await self.route(peer,data)
        raw=json.dumps(reply,separators=(",",":")).encode()
        if len(raw)<=SIZE or not peer.startswith("win:"):
            return reply
        body=base64.b64encode(raw).decode()
        if len(body)>SIZE*2048 or sum(k[0]==peer for k in self.parts)>=8:
            raise ValueError("Transfer too large or too many concurrent transfers.")
        rid=secrets.token_hex(16)
        parts=[body[i:i+SIZE] for i in range(0,len(body),SIZE)]
        self.parts[peer,"read",rid]=(now,len(parts),parts)
        return dict(chunked=rid,total=len(parts))

    async def info(self,peer,sid):
        rt=self.runtime
        row=await rt.store.lookup(sid)
        if row["closed"] or row["host"]!=peer:
            raise PermissionError
        info=await asyncio.to_thread(rt.hub.store.run,"v2_input",
                                     dict(room=row["room"],restore=row["agent"],remote_restore=True, bound_provider=row["provider"]))
        if (not info or not info.get("host_id") or self.peer(info["host_id"])!=peer
            or info["provider"]!=row["provider"] or info["project"]!=row["project"]):
            raise PermissionError("Machine or agent changed.")
        return row,info

    async def route(self,peer,d):
        op=d["action"]
        rt=self.runtime
        if op=="poll":
            if d.get("online"):
                self.online[peer]=time.monotonic()
                for (host,rid),entry in self.commands.items():
                    if host==peer and not entry[2]:
                        entry[2]=True
                        return dict(id=rid,command=entry[0])
            return {}
        if op=="result":
            entry=self.commands.get((peer,d["id"]))
            if entry and entry[2] and not entry[1].done():
                if d.get("error"):
                    entry[1].set_exception(ValueError(d["error"]))
                else:
                    entry[1].set_result(d["result"])
            return {}
        if op=="events":
            return dict(ack=await rt.events(peer,d["events"]))
        sid=d["session"]
        row,info=await self.info(peer,sid)
        if op=="restore":
            return dict(room=row["room"],info=info)
        if op=="source" and info["repo"]:
            from network import delivery
            _,base,branch=await asyncio.to_thread(delivery.setup,info["repo"])
            if d.get("known")==base and d.get("ref")=="refs/remotes/origin/"+branch:
                return dict(current=True,branch=branch,base=base)
            source=await asyncio.to_thread(delivery.export_bundle,info["repo"],base)
            if (await self.info(peer,sid))[1]["repo"]!=info["repo"]:
                raise PermissionError
            return dict(source,branch=branch)
        if op=="tool":
            turn=d["turn"]
            ids=rt.by_turn.get((sid,turn))
            if not ids or not turn:
                raise PermissionError("No active turn.")
            return await rt.apply_call(sid,row,turn,d["name"],d["args"],d["key"],ids,d.get("artifact"))
        raise ValueError("Unknown session request.")

    async def bind(self,room,info,reset=False):
        rt=self.runtime
        old=await rt.store.current(info["agent"],room)
        peer=self.peer(info["host_id"])
        if old and not reset and (old["host"]!=peer or old["provider"]!=info["provider"]):
            if old["state"] in ("Working","Waiting on owner","Starting"):
                raise ValueError("Finish the current turn before changing machines.")
            if old["host"]!="local":
                await self.command(old["host"],dict(action="control",session=old["id"],data=dict(action="new")))
            reset=True
        sid=old["id"] if old and not reset else "s_"+secrets.token_hex(16)
        opts=info["options"]
        spec=SessionSpec(sid,info["agent"],room,host=peer,cwd=Path("paired")/sid,author=info["name"],
                         project=info["project"],provider=info["provider"],options=opts,
                         permission=opts.get("approval") or opts["permission"],model=info["model"],
                         effort=info["effort"],instructions=info["instructions"])
        sid=await rt.store.ensure(spec,reset=reset)
        return peer,sid,bool(old and not reset and old["provider_session"])

    async def deliver(self,room,mid,info,retry):
        from .runtime import labelled
        rt=self.runtime
        peer,sid,resume=await self.bind(room,info)
        text=info.pop("text")
        previous=info.pop("history")
        context=info.pop("context")
        if not resume and previous and await rt.store.fresh_room(sid):
            context=[labelled(a,t,b) for _,a,t,b in previous[-20:]]
        if context:
            text="\n\n".join(context+[labelled("the owner",time.time(),text) if info["trigger"]=="owner" else text])
        await rt.store.authorize(sid,mid)
        answer=await self.command(peer,dict(action="deliver",session=sid,info=info,room=room,id=mid,
                                           text=text,resume=resume,retry=retry))
        if answer.get("provider_session"):
            await rt.store.bind(sid,answer["provider_session"],answer.get("sources",[]))

    async def reconcile(self,row,mid,retry):
        rt=self.runtime
        sid,room,aid=row["id"],row["room"],row["agent"]
        async def pending():
            return any((r,m,a)==(room,mid,aid) for r,m,a,_ in
                       await asyncio.to_thread(rt.hub.store.run,"v2_pending",{}))
        while await pending():
            try:
                result=await self.command(row["host"],dict(action="inspect",session=sid,id=mid))
            except (TimeoutError,ConnectionError,ValueError,RuntimeError,OSError):
                await asyncio.sleep(10)
                continue
            status=result["status"]
            if result.get("provider_session") and not row.get("provider_session"):
                await rt.store.bind(sid,result["provider_session"])
            if status=="restoring":
                await asyncio.sleep(5)
                continue
            if status=="missing":
                if not any(mid in ids for (session,_),ids in rt.by_turn.items() if session==sid):
                    await rt.status(room,[mid],"waiting",agent=aid)
                    await rt.deliver(room,mid,retry,aid)
                    return
            elif status in ("queued","sent"):
                return
            elif status=="answered":
                # The host can finish before the final journal batch reaches us.
                await asyncio.sleep(5)
                if not await pending():
                    return
            await rt.status(room,[mid],"failed","The Runtime could not confirm delivery. Check the session before retrying.",agent=aid)
            await rt.wake()
            return

    async def control(self,row,data,device):
        peer,sid=row["host"],row["id"]
        _,info=await self.info(peer,sid)
        if data["action"]=="decide":
            from .decisions import validate
            pending=next((r for r in await self.runtime.store.requests() if r["session"]==sid
                          and str(r["data"]["id"])==str(data["request"]) and r["turn"]==data.get("turn",r["turn"])),None)
            if not pending:
                raise ValueError("This request has closed.")
            validate(pending["data"],data["decision"])
        if data["action"]=="new" and row["state"] in ("Working","Waiting on owner","Starting"):
            raise ValueError("Finish the current turn first.")
        result=await self.command(peer,dict(action="control",session=sid,data=data,device=device))
        if data["action"]=="new":
            return dict(session=(await self.bind(row["room"],info,True))[1])
        return result
