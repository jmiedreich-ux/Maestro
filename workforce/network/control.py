"""Owner API. Only a verified console connection can enter the ASGI application."""

import re
import threading
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field

from worker import LocalAgents

from . import leadership, library, talk_api, operations
from .conversations import Workspace
from .identity import Registry


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class Invitation(BaseModel):
    name: str
    role: Literal["console", "worker"]
    hours: int = Field(default=0, ge=0, le=8760)


class Developer(BaseModel):
    host: str
    name: str
    runtime: Literal["Codex CLI", "Claude Code CLI", "Qwen CLI"]
    model: str = ""
    level: str = ""
    skills: str = ""
    projects: list[str] = []


class Agent(BaseModel):
    name: str
    role: Literal[
        "Leader",
        "Developer",
        "System administrator",
        "Librarian",
        "Director of Engineering Excellence",
        "Code & Fidelity Reviewer",
        "MCL Engineer",
    ]
    runtime: str
    skills: str = ""
    memory: str = ""
    parallel: int = Field(default=3, ge=1, le=8)


class Profile(BaseModel):
    expected_guide: str | None = None
    expected: dict | None = None
    role: str
    runtime: str
    skills: str = ""
    memory: str = ""
    parallel: int = Field(default=3, ge=1, le=8)
    clear: bool = False


class Project(BaseModel):
    expected: dict | None = None
    name: str
    goal: str
    lead: str
    team: list[str] = []
    notes: str = ""
    rules: str = ""
    repo: str = ""
    priority: Literal["Low", "Normal", "High"] = "Normal"
    start: bool = False


class Text(BaseModel):
    text: str


class Handbook(Text):
    expected: str | None = None


class Assignment(BaseModel):
    room: str = ""
    message: str = ""
    task: str
    agent: str = ""


class Assignee(BaseModel):
    agent: str


class Route(BaseModel):
    runtime: str
    model: str = ""
    level: str = ""


class RuntimeCommand(BaseModel):
    action: Literal[
        "apply", "start", "stop", "restart", "applyStart", "auth", "test", "original"
    ]
    runtime: str = ""
    model: str = ""
    level: str = ""


class ProjectStatus(BaseModel):
    status: Literal["active", "paused", "archived"]


class Target(BaseModel):
    machine: str


class Hub:
    def __init__(self, home, broker, *, background=True, factory=None):
        self.home = Path(home)
        self.registry = Registry(home)
        self.broker = broker
        self.store = Workspace(self.home / "office.db")
        self.library = library.Library(self.home)
        self.store.library = self.library
        self.agents = LocalAgents(self.store) if background else None
        self.online = {}
        from v2.runtime import Runtime
        self.sessions = self.store.sessions = Runtime(self, factory)
        from .provider_access import Access
        self.access = self.store.access = Access(self)
        self.app = create_api(self)
        self.changed = lambda: None
        self.store.notify = lambda: self.changed()
        self.library.store = self.store
        if background:
            self.library.start(self.store.notify)
        self.monitor_stop = threading.Event()
        from .iphone import Alerts
        self.iphone=Alerts(self.home,self.monitor_stop,background=background,session_alerts=factory is None)
        self.monitor = threading.Thread(
            target=library.enrichment.track_baselines,
            args=(self, self.monitor_stop),
            daemon=True,
            name="Architecture monitor",
        )
        self.library.monitor = self.monitor
        if background:
            self.monitor.start()
            self.library.scheduler = operations.Scheduler(self)

    def close(self):
        self.monitor_stop.set()
        if getattr(self.library, "scheduler", None):
            self.library.scheduler.close()
        self.library.close()
        if self.agents:
            self.agents.close()

    async def handle(self, pid, request):
        peer = self.registry.get(pid)
        if not peer:
            raise PermissionError
        if peer["role"] == "worker":
            return await self.worker(pid, request)
        method, path = request["method"], request["path"]
        if (
            method not in ("GET", "POST", "PUT", "DELETE")
            or not re.fullmatch(r"/api/v1/[A-Za-z0-9_./-]+", path)
            or ".." in path
        ):
            raise PermissionError
        session = request.get("token", "")
        if not isinstance(session, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{0,64}", session
        ):
            raise PermissionError
        transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://internal"
        ) as client:
            response = await client.request(
                method,
                path,
                params=request.get("data", {}) if method=="GET" else None,
                json=request.get("data", {}) if method!="GET" else None,
                headers={"X-Peer": pid, "Authorization": "Bearer " + session},
            )
        if (
            method != "GET"
            and path not in ("/api/v1/mcp","/api/v1/machines/providers","/api/v1/operations/context","/api/v1/operations/document","/api/v1/operations/writing","/api/v1/subscribe")
            and not (
                path.startswith("/api/v1/library/")
                and path.rsplit("/", 1)[-1]
                in {
                    "catalog",
                    "mcl",
                    "map",
                    "profiles",
                    "work",
                    "manifest",
                    "get",
                    "put",
                    "detail",
                }
            )
        ):
            self.registry.record(pid, method + " " + path, str(response.status_code))
            if response.is_success:
                self.changed()
                self.sessions.spawn(self.sessions.wake())
        try:
            body = response.json() if response.content else None
        except ValueError:
            body = {"error": "Server error"}
        return {"status": response.status_code, "body": body}

    async def worker(self, pid, request):
        # This channel never handles an owner method. The device and each agent
        # have distinct credentials. A key is usable only on its assigned peer.
        import asyncio

        op = request.get("op")
        if op == "session":
            if not self.registry.members(pid):
                raise PermissionError
            return await self.sessions.remote.handle(pid,request["data"])
        if op == "offers":
            return dict(
                offers=self.registry.offers(pid), members=self.registry.members(pid)
            )
        if op == "accept":
            agent = request["agent"]
            ticket = request["ticket"]
            if not any(
                x["agent"] == agent and x["ticket"] == ticket
                for x in self.registry.offers(pid)
            ):
                raise PermissionError
            identity = self.registry.get(pid)
            result = self.store.run(
                "pair", dict(machine=identity["name"], os=request["os"]), ticket
            )
            self.registry.finish_offer(pid, agent, ticket, result["key"])
            self.changed()
            return dict(**result, machine=identity["name"])
        if op not in {
            "identity",
            "fabric",
            "sync",
            "checked",
            "poll",
            "beat",
            "finish",
        }:
            raise PermissionError
        key = request.get("key", "")
        if not key or not self.registry.assigned(pid, key):
            raise PermissionError
        if op in {"sync", "poll"}:
            request["data"]["machine"] = self.registry.get(pid)["name"]
        result = await asyncio.to_thread(
            self.store.run, op, request.get("data", {}), key
        )
        if op in {"finish", "checked"} or op == "poll" and result:
            self.changed()
        return result


def create_api(hub):
    app = FastAPI(
        title="Maestro Network",
        version=operations.VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    bearer = HTTPBearer(auto_error=False)

    def auth(req: Request, cred=Depends(bearer)):
        from .delegation import PRINCIPAL
        if PRINCIPAL in req.scope:
            return "agent-"+req.scope[PRINCIPAL]
        if cred:
            name = hub.registry.authenticated(req.headers["X-Peer"], cred.credentials)
            if name:
                return name
        raise HTTPException(401, "Sign in to continue.")

    @app.exception_handler(RequestValidationError)
    async def invalid(req, exc):
        return JSONResponse({"error": "Check the required fields."}, status_code=422)

    @app.exception_handler(ValueError)
    async def error(req, exc):
        return JSONResponse({"error": str(exc)[:220]}, status_code=400)

    @app.exception_handler(PermissionError)
    async def denied(req, exc):
        return JSONResponse({"error": "Access denied."}, status_code=403)

    @app.post("/api/v1/sessions")
    def login(req: Request, d: Login):
        try:
            return {
                "token": hub.registry.login(
                    req.headers["X-Peer"], d.username, d.password
                )
            }
        except PermissionError:
            raise HTTPException(401, "Check your username and password.")
        except TimeoutError as exc:
            raise HTTPException(429, str(exc))

    from fastapi import APIRouter

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(auth)])

    @api.post("/machines/providers")
    async def provider_access(req: Request, data: dict, cred=Depends(bearer)):
        import hashlib
        owner = hashlib.sha256((req.headers["X-Peer"] + ":" + cred.credentials).encode()).hexdigest()
        result = await hub.access.handle(data, owner)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @api.post("/subscribe")
    async def subscribe(req: Request, data: dict, cred=Depends(bearer)):
        return await hub.sessions.subscribe(req.headers["X-Peer"], cred.credentials, data)

    @api.get("/runtime/host")
    async def host_details():
        import asyncio
        from v2 import worktrees
        rows = await hub.sessions.store.worktrees()
        def inspect():
            result = worktrees.details()
            result["worktrees"] = [data for row in rows
                if (data := worktrees.inventory(hub.sessions.manager.home,row))]
            return result
        return await asyncio.to_thread(inspect)

    @api.post("/runtime/worktrees/{session}/remove")
    async def remove_checkout(session:str, data:dict):
        import asyncio
        from v2 import worktrees
        rows = await hub.sessions.store.worktrees()
        target = next((r for r in rows if r["id"]==session), None)
        if not target or data.get("confirm") != session:
            raise ValueError("Confirm the retained worktree to remove.")
        await asyncio.to_thread(worktrees.remove,hub.sessions.manager.home,target)
        return {"removed":session}

    @api.get("/requests")
    async def requests():
        return {"requests": await hub.sessions.store.requests()}

    @api.post("/rooms/{room}/model")
    def chat_model(room: str, data: dict):
        result = hub.store.run("v2_chat_model", dict(data, room=room))
        hub.changed()
        return result

    @api.post("/rooms/{room}/control")
    async def session_control(room: str, req: Request, data: dict):
        try:
            return await hub.sessions.control(room, data, req.headers["X-Peer"])
        except (KeyError, RuntimeError) as exc:
            raise HTTPException(409, str(exc) if isinstance(exc, RuntimeError)
                                else "This session is no longer active.") from exc

    @api.get("/rooms/{room}/items")
    async def items(room: str, before: str | None = None, session: str | None = None):
        store = hub.sessions.store
        try:
            rows = await store.page(room, before, limit=51, session=session)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"items": rows[-50:], "before": store.page_cursor(rows[-50]) if len(rows) > 50 else None}

    @api.get("/rooms/{room}/output/{turn}/{item}")
    async def output(room: str, turn: str, item: str):
        row=await hub.sessions.store.output_session(room,turn,item)
        if not row:
            raise HTTPException(404, "Unknown output")
        if row["host"]!="local":
            return await hub.sessions.remote.command(row["host"],dict(action="output",session=row["id"],turn=turn,item=item))
        return {"text": hub.sessions.manager.files.read(turn, item)}

    @api.get("/iphone")
    def iphone_key():
        return dict(key=hub.iphone.public())

    @api.post("/iphone")
    def iphone_settings(req:Request,data:dict):
        return hub.iphone.device(req.headers["X-Peer"],data)

    @api.post("/conversations/{room}/close/{message}")
    def close_chat(room:str,message:str):
        return hub.store.run("close_sprint_chat",dict(room=room,id=message))

    @api.get("/session")
    def session(name=Depends(auth)):
        return dict(owner=name)

    @api.delete("/sessions/current")
    def logout(req: Request, cred=Depends(bearer)):
        hub.registry.logout(req.headers["X-Peer"], cred.credentials)
        for k,v in list(app.state.console_grants.items()):
            if v==(req.headers["X-Peer"],cred.credentials):
                app.state.console_grants.pop(k,None)
        return {}

    @api.get("/openapi.json")
    def schema():
        return app.openapi()

    def state():
        snapshot = hub.store.run("state", {})
        from v2.runtime import available
        from .providers import host_catalog
        local = host_catalog(["Qwen CLI"]).get("Qwen CLI",{}).get("models",{}) if hub.sessions.native else {}
        for item in snapshot.get("specialists",[]):
            item["session_available"]=item["runtime"] in ("Codex","Claude") or item.get("model") in local
        for agent in snapshot["agents"].values():
            agent["session_available"] = available(agent)
            if agent.get("local"):
                agent["local"] = True
        hub.access.decorate(snapshot)
        return snapshot

    @api.get("/workspace")
    def workspace(req: Request, name=Depends(auth)):
        snapshot = state()
        with hub.library.tx() as db:
            pending = db.execute("SELECT count(*) FROM items WHERE status='Pending'").fetchone()[0]
        return dict(
            **snapshot,
            pendingFiles=pending,
            skillBook=library.agent_skills.dashboard(hub.library, snapshot),
            owner=name,
            network=True,
            peers=peers(),
            console=req.headers["X-Peer"],
            demo=False,
        )

    @api.get("/machines")
    def peers():
        rows = hub.registry.peers()
        for r in rows:
            if r["status"] == "active":
                r["connection"] = hub.online.get(r["id"], "offline")
            if r["role"] == "worker":
                r["agents"] = hub.registry.members(r["id"])
        return rows

    @api.post("/machines/invitations", status_code=201)
    def invite(d: Invitation):
        return dict(code=hub.registry.invite(d.name, d.role, d.hours, hub.broker))

    @api.delete("/machines/{machine}")
    def revoke(machine: str, req: Request):
        if machine == req.headers["X-Peer"]:
            raise ValueError(
                "Use another console or the local admin command to revoke this device."
            )
        hub.registry.revoke(machine)
        return {}

    @api.get("/agents")
    def agents():
        return list(state()["agents"].values())

    @api.get("/projects")
    def projects():
        return list(state()["projects"].values())

    @api.get("/assignments")
    def assignments():
        return list(state()["jobs"].values())

    @api.get("/events")
    def events():
        return state()["events"]

    @api.get("/audit")
    def audit():
        with hub.registry.tx() as c:
            return [
                dict(r)
                for r in c.execute("SELECT * FROM audit ORDER BY rowid DESC LIMIT 200")
            ]

    def run(op, **d):
        return hub.store.run(op, d)

    def catalog(refresh=False):
        from . import providers
        from .specialists import installed

        return hub.store.run(
            "special_catalog", dict(catalog=providers.options(installed(), refresh))
        )

    @api.get("/specialists/catalog")
    def provider_catalog():
        return catalog(True)

    @api.get("/specialists/models")
    def models():
        return catalog()["enabled"]

    @api.post("/specialists/{action}")
    def specialist(action: str, d: dict):
        from . import providers

        if action in ("settings", "test", "availability"):
            info = catalog(True)
            if action == "availability":
                enabled = d.get("enabled")
                if (
                    not isinstance(enabled, list)
                    or not enabled
                    or not all(
                        isinstance(m, str) and m in info["models"] for m in enabled
                    )
                    or not isinstance(d.get("version"), int)
                ):
                    raise ValueError("Select available models and refresh settings.")
                # An offline provider must not erase previously approved versions.
                selected = list(dict.fromkeys([*enabled, *info.get("savedUnavailable", [])]))
                d = dict(enabled=selected, version=d["version"])
            else:
                selected = [d.get("model")] if action == "settings" else d.get("models")
                if (
                    not isinstance(selected, list)
                    or not 1 <= len(selected) <= 4
                    or not all(isinstance(m, str) for m in selected)
                    or len(set(selected)) != len(selected)
                ):
                    raise ValueError("Select one to four different models.")
                if action == "settings" and (
                    not isinstance(d.get("version"), int)
                    or not isinstance(d.get("effort"), str)
                ):
                    raise ValueError("Select review depth.")
                efforts = (
                    {selected[0]: d.get("reasoning", "")}
                    if action == "settings"
                    else d.get("efforts", {})
                )
                providers.validate(info, selected, efforts, d.get("consent"))
                if action == "settings" and "sprint_model" in d:
                    m = d["sprint_model"]
                    if d.get("agent") != "dee" or not isinstance(m, str):
                        raise ValueError("Choose a DEE sprint model.")
                    if m:
                        providers.validate(
                            info,
                            [m],
                            {m: d.get("sprint_reasoning", "")},
                            d.get("consent"),
                        )
                if action == "settings" and d.get("agent") == "librarian":
                    from . import knowledge

                    d["_knowledge"] = knowledge.policy(d, info)
                d["_validated"] = info["version"]
        elif action not in ("ask", "prefer"):
            raise ValueError("Unknown specialist action.")
        result = hub.store.run("special_" + action, d)
        if hub.library.team:
            hub.library.team.wake.set()
        return result

    @api.post("/machines/developers", status_code=201)
    def add_developer(d: Developer):
        result = run("machine_developer", **d.model_dump())
        if d.host == "server" and hub.agents:
            hub.agents.launch()
        return result

    @api.post("/agents", status_code=201)
    def create_agent(d: Agent):
        return {"id": run("agent", **d.model_dump())["id"]}

    @api.put("/agents/{agent}")
    def profile(agent: str, d: Profile):
        return run("profile", id=agent, **d.model_dump(exclude_none=True))

    @api.post("/agents/{agent}/attach")
    def attach(agent: str):
        run("attach", id=agent)
        hub.registry.unassign(agent)
        if hub.agents:
            hub.agents.launch()
        return {}

    @api.post("/agents/{agent}/runtime", status_code=202)
    def control(agent: str, d: RuntimeCommand):
        return run("control", id=agent, **d.model_dump())

    @api.put("/agents/{agent}/profile")
    def switch(agent: str, d: Route):
        return run("switch", id=agent, **d.model_dump())

    @api.post("/agents/{agent}/disable")
    def disable(agent: str):
        run("disable", id=agent)
        hub.registry.unassign(agent)
        return {}

    @api.post("/agents/{agent}/enable")
    def enable(agent: str):
        if state()["agents"].get(agent, {}).get("enabled"):
            raise ValueError("Already enabled")
        run("key", id=agent)
        return {}

    @api.post("/agents/{agent}/pair")
    def pair(agent: str, d: Target):
        machine = hub.registry.get(d.machine)
        if not machine or machine["role"] != "worker":
            raise ValueError("Select an enrolled worker machine")
        result = run("ticket", id=agent)
        hub.registry.pending_agent(agent, d.machine, result["ticket"])
        return {"agent": agent, "machine": d.machine}

    @api.post("/projects", status_code=201)
    def create_project(d: Project):
        return run("project", **d.model_dump(exclude={"expected"}))

    @api.put("/projects/{project}")
    def edit(project: str, d: Project):
        return run("edit", id=project, **d.model_dump(exclude_none=True))

    @api.put("/projects/{project}/status")
    def status(project: str, d: ProjectStatus):
        return run("status", project=project, **d.model_dump())

    @api.post("/projects/{project}/notes", status_code=201)
    def note(project: str, d: Text):
        return run("message", project=project, text=d.text)

    @api.post("/projects/{project}/assignments", status_code=202)
    def task(project: str, d: Assignment):
        return run("task", project=project, **d.model_dump())

    @api.put("/handbook")
    def handbook(d: Handbook):
        return run("handbook", **d.model_dump(exclude_none=True))

    @api.put("/assignments/{job}/agent")
    def move(job: str, d: Assignee):
        return run("reassign", id=job, agent=d.agent)

    @api.post("/assignments/{job}/retry", status_code=202)
    def retry(job: str):
        return run("retry", id=job)

    @api.post("/assignments/{job}/close")
    def close(job: str):
        return run("close", id=job)

    leadership.mount(api, hub.store, auth)
    talk_api.mount(api, hub.store)
    operations.mount(api, hub)
    library.mount(api, hub)
    @api.get("/projects/{project}/sprint")
    def sprint_read(project: str):
        return hub.store.run("v2_sprint_read",dict(project=project))

    @api.post("/projects/{project}/sprint")
    async def sprint_control(project: str, data: dict, req: Request, name=Depends(auth)):
        from .delegation import PRINCIPAL
        actor="agent:"+req.scope[PRINCIPAL] if PRINCIPAL in req.scope else "captain:"+name
        result = hub.store.run("v2_sprint_control", dict(project=project,
                                                  command=data.get("command"),sprint=data.get("sprint"),actor=actor,assignment=data.get("assignment")))
        return await hub.sessions.sprint_changed(project,result,req.scope.get("maestro.caller"))

    @api.get("/projects/{project}/tools/{agent}")
    def permissions(project: str, agent: str):
        return hub.store.run("v2_permissions",dict(project=project,agent=agent))

    @api.put("/projects/{project}/tools/{agent}")
    def update_permissions(project: str, agent: str, data: dict, req: Request, cred=Depends(bearer)):
        from v2.tool_policy import BOUND
        from .delegation import PRINCIPAL
        if project=="_workspace" and PRINCIPAL in req.scope:
            raise PermissionError
        result=hub.store.run("v2_permissions",dict(project=project,agent=agent,save=data))
        if project=="_workspace" and agent!="_all":
            for name in BOUND:
                if data.get("choices",{}).get(name):
                    app.state.console_grants[agent,name]=(req.headers["X-Peer"],cred.credentials)
                else:
                    app.state.console_grants.pop((agent,name),None)
        return result

    app.include_router(api)
    from . import parity
    parity.mount(app,hub,auth,bearer)
    return app
