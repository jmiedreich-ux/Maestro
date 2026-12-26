"""Owner-managed machines and child dispatch over the paired runtime channel."""

import time, platform, os, shutil
import model, engines
from model import check
from . import operations


def index(s):
    return s.setdefault("_machines", {})


def register(s, agent, name):
    a = s["agents"][agent]
    check(
        a.get("installed")
        and a["enabled"]
        and not a.get("local")
        and a["service"] == "MaestroRuntime-" + agent
        and a["os"] == "Windows",
        "Select a paired Windows service.",
    )
    current = index(s).setdefault(
        agent, dict(name=name, hostname=a["machine"], service=a["service"])
    )
    check(current["hostname"] == a["machine"], "Host changed.")
    return {"id": agent}


def runtime_state(s,host):
    return operations.book(s).get("runtime",{}).get(host,dict(revision=0,defaults={},agents={}))


def idle_policy(s,host):
    # Shared by all providers. A missing override follows the machine default.
    values=runtime_state(s,host).get("idle_minutes",{})
    return {"default":30,**values}


def idle_minutes(s,host,aid):
    values=idle_policy(s,host)
    return values.get(aid,values["default"])


def resolved(config,aid,runtime):
    options=dict(config["defaults"].get(runtime,{}))
    options.update(config["agents"].get(aid,{}).get(runtime,{}))
    return engines.validate_options(runtime,{k:v for k,v in options.items() if v!="native"})


def settings_for(s,aid,runtime):
    if runtime not in engines.OPTIONS:
        return {}
    agent=s["agents"].get(aid,{})
    host="server" if agent.get("local") or aid in ("dee","librarian","reviewer") else agent.get("host_id")
    return resolved(runtime_state(s,host),aid,runtime) if host else {}


def runtime_save(s,d):
    import copy
    host=d.get("host")
    row=next((h for h in hosts(s) if h["id"]==host),None)
    check(row and row["ready"],"Reconnect the machine before changing its settings.")
    aid=d.get("agent","")
    provider=d.get("provider")
    check(isinstance(aid,str) and (not aid or aid in row["cli_agents"]),"Choose a CLI agent on this machine.")
    cfg=copy.deepcopy(runtime_state(s,host))
    check(d.get("revision")==cfg["revision"],"Settings changed elsewhere. Refresh before saving.")
    if "idle_minutes" in d:
        check("options" not in d and not provider,"Save session timeout separately from tool options.")
        minutes=d["idle_minutes"]
        check(minutes is None or (type(minutes) is int and 0<=minutes<=525600),
              "Choose Always running or a whole number of minutes from 1 to 525600.")
        settings=cfg.setdefault("idle_minutes",{})
        key=aid or "default"
        if minutes is None:
            settings.pop(key,None)
        else:
            settings[key]=minutes
        cfg["revision"]+=1
        operations.book(s).setdefault("runtime",{})[host]=cfg
        operations.log(s,"Session timeout",row["name"]+" · "+(aid or "defaults"))
        return cfg
    check(isinstance(provider,str) and provider in row["tools"] and provider in engines.OPTIONS,
          "CLI unavailable on this machine.")
    values=d.get("options")
    check(isinstance(values,dict) and set(values)<=set(engines.OPTIONS[provider]),"Unknown runtime options.")
    check(aid or "native" not in values.values(),"Remove a machine setting to use the CLI default.")
    target=cfg["agents"].setdefault(aid,{}) if aid else cfg["defaults"]
    if values:
        target[provider]=values
    else:
        target.pop(provider,None)
        if aid and not target:
            cfg["agents"].pop(aid,None)
    for agent in ["",*row["cli_agents"]]:
        try:
            resolved(cfg,agent,provider)
        except ValueError as exc:
            raise ValueError((s["agents"].get(agent,{}).get("name") or agent or "Machine")+ " · "+str(exc)) from exc
    cfg["revision"]+=1
    operations.book(s).setdefault("runtime",{})[host]=cfg
    operations.log(s,"Runtime settings",row["name"]+" · "+provider+" · "+(aid or "defaults"))
    return cfg


def hosts(s):
    from . import machine_update
    agents = s["agents"]
    local = [a for a in agents.values() if a.get("local")]
    local.sort(key=lambda a: a.get("seen", 0), reverse=True)
    control = local[0].get("control", {}) if local else {}
    rows = [
        dict(
            id="server",
            name="AI Box",
            hostname=platform.node(),
            os=platform.system(),
            version=operations.VERSION,
            tools=list(control.get("catalog", {})),
            catalog=control.get("catalog", {}),
            online=True,
            ready=bool(control.get("catalog")),
            agents=[a["id"] for a in local],
            cpu=os.cpu_count(),
            git=bool(shutil.which("git")),
            desktop=False,
        )
    ]
    for key, v in index(s).items():
        a = agents.get(key, {})
        online = bool(
            a.get("enabled")
            and time.time() - a.get("seen", 0) < 35
            and a.get("machine") == v["hostname"]
        )
        ready = online and time.time() - v.get("seen", 0) < 30
        rows.append(
            dict(
                id=key,
                name=v["name"],
                hostname=v["hostname"],
                os="Windows",
                version=a.get("installed", {}).get("version", "Unknown"),
                update=machine_update.view(s,key),
                online=online,
                ready=ready and bool(v.get("catalog")) and execution_ready(v),
                execution=v.get("execution","desktop"),
                interactive_version=v.get("interactive_version","") if ready else "",
                execution_ready=ready and execution_ready(v),
                desktop=ready and v.get("desktop", False),
                agents=[key]
                + [i for i, x in agents.items() if i != key and x.get("host_id") == key],
                **{
                    k: v.get(k)
                    for k in (
                        "tools",
                        "cpu",
                        "catalog",
                        "git",
                        "dotnet",
                        "wpf",
                        "memory",
                        "companion",
                    )
                },
            )
        )
    for row in rows:
        row["catalog"] = model.approved_catalog(s, row["catalog"] or {})
        row["tools"] = list(row["catalog"])
        row["ready"] = row["ready"] and bool(row["tools"])
        row["runtime_settings"]=runtime_state(s,row["id"])
        row["cli_agents"]=[aid for aid in row["agents"] if agents[aid].get("runtime") in engines.OPTIONS]
        if row["id"]=="server":
            row["cli_agents"]+=["dee","reviewer","librarian"]
        row["busy"] = sum(
            j["state"] == "running" and j["agent"] in row["agents"]
            for j in s["jobs"].values()
        )
    return rows


def provision(s, d):
    row = next((h for h in hosts(s) if h["id"] == d["host"]), None)
    check(row and row["ready"], "Reconnect this machine before adding a developer.")
    spec = engines.validate(d)
    check(
        spec["runtime"] in row["catalog"], "This runtime is unavailable on the machine."
    )
    control = dict(
        mode="running",
        route=spec,
        revision=model.uid(),
        catalog=row["catalog"],
        tools={k: k for k in row["tools"]},
        seen=time.time(),
    )
    model.require_model(s, spec)
    model.validate_host(control, spec)
    projects = d.get("projects", [])
    check(
        isinstance(projects, list)
        and all(
            i in s["projects"] and s["projects"][i]["status"] != "archived"
            for i in projects
        ),
        "Choose existing projects.",
    )
    aid = model.dispatch(
        s,
        None,
        "agent",
        dict(
            name=d["name"],
            role="Developer",
            runtime=spec["runtime"],
            skills=d.get("skills", ""),
            memory="",
            parallel=1,
        ),
    )["id"]
    a = s["agents"][aid]
    model.controls(s, a, "attach", {})
    if row["id"] != "server":
        a.pop("local", None)
        a["host_id"] = row["id"]
    a.update(**spec, control=control, machine=row["hostname"], os=row["os"])
    for i in set(projects):
        s["projects"][i]["team"].append(aid)
    model.event(s, "Developer provisioned on " + row["name"], agent=aid)
    return {"id": aid}


def execution_ready(machine):
    """Legacy hosts need the desktop. Service hosts report their own live connection."""
    if machine.get("execution") == "service":
        return machine.get("execution_ready") is True and time.time()-machine.get("seen",0)<30
    return bool(machine.get("desktop"))


def auth(s, owner):
    m = index(s).get(owner)
    a = s["agents"].get(owner, {})
    if (
        not m
        or not a.get("enabled")
        or m["hostname"] != a.get("machine")
        or m["service"] != a.get("service")
        or a.get("local")
    ):
        raise PermissionError
    return m


def route(store, s, owner, request, artifact=None):
    m = auth(s, owner)
    aid = request.get("agent")
    op = request["op"]
    d = request.get("data", {})
    if op == "session":
        return {"owner":owner}
    if op == "presence":
        tools = {
            k: k for k in ("Codex CLI", "Claude Code CLI","Qwen CLI") if k in d.get("tools", [])
        }
        catalog = model.worker_catalog(tools, d.get("catalog"))
        m.update(
            seen=time.time(),
            execution="service" if d.get("execution")=="service" else "desktop",
            execution_ready=d.get("ready") is True,
            interactive_version=str(d.get("interactive_version",""))[:40],
            tools=list(catalog),
            catalog=catalog,
            **{k: d.get(k) is True for k in ("desktop", "git", "wpf")},
            **{
                k: str(d.get(k, ""))[:40]
                for k in ("dotnet", "companion", "cpu", "memory")
            },
        )
        from v2 import worktrees as workspaces
        reported=d.get("workspaces",{})
        m["workspaces"]={}
        specs={}
        for i,a in s["agents"].items():
            if i==owner or a.get("host_id")!=owner or not a["enabled"] or a["role"]!="Developer":
                continue
            specs[i]={}
            m["workspaces"][i]={}
            for pid,p in s["projects"].items():
                if i not in p["team"] or p["status"]!="active":
                    continue
                specs[i][pid]=workspaces.describe(s,i,pid)
                v=reported.get(i,{}).get(pid,{})
                if v and isinstance(v,dict):
                    m["workspaces"][i][pid]=dict(ready=v.get("ready") is True,
                        revision=str(v.get("revision",""))[:40],path=str(v.get("path",""))[:350],
                        files=v.get("files") if type(v.get("files")) is int else None,
                        error=str(v.get("error",""))[:140])
        from . import machine_update, maintenance
        command = maintenance.presence(s, owner, d)
        return dict(
            maintenance=command,
            update=machine_update.presence(s,owner,d),
            workspaces=specs,
            idle_minutes=idle_policy(s,owner),
            members=[
                i
                for i, a in s["agents"].items()
                if i != owner and a.get("host_id") == owner
                and a["enabled"]
                and a["role"] == "Developer"
            ]
        )
    a = s["agents"].get(aid, {})
    if (
        aid == owner
        or not a.get("enabled")
        or a.get("host_id") != owner
        or a["role"] != "Developer"
        or a.get("local")
    ):
        raise PermissionError
    if op not in ("sync","identity","checked"):
        raise PermissionError
    if op=="sync":
        d.update(machine=m["hostname"],os="Windows",
                 service="Maestro Runtime" if m.get("execution")=="service" else "Maestro Desktop Companion",
                 catalog=m["catalog"],tools={k:k for k in m["catalog"]})
    return store.transition(s, aid, op, d)


def exchange(store, run, key, payload):
    # Resolve membership and the requested revision inside the office transaction.
    op = payload.get("op")
    payload = dict(payload)
    data = payload.get("data", {})
    def call():
        return run("machine_call", dict(request=payload), key)

    job = call()
    if op == "session":
        import asyncio
        runtime=store.sessions
        future=asyncio.run_coroutine_threadsafe(runtime.remote.handle("win:"+job["owner"], data),runtime.loop)
        try:
            return future.result(120)
        except TimeoutError:
            future.cancel()
            raise ValueError("Machine request timed out.")
    return job
