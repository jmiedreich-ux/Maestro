"""Owner-managed machines and child dispatch over the paired runtime channel."""

import time, platform, os, shutil, base64, secrets, tempfile
from pathlib import Path
import model, engines
from model import check
from . import delivery, development, governance as g, operations


def blocked_report(text):
    """Recover a single fenced failure after a CLI preface, never a success or actions."""
    import worker
    if text.startswith("Incomplete structured response.\n") and text.count("\x60" * 3) == 2:
        try:
            data = worker.parse_result(text[text.index("\x60" * 3):])
            if data.get("ok") is False:
                return data["result"]
        except (ValueError, TypeError):
            pass
    return text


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
    check(isinstance(provider,str) and provider in row["tools"] and provider in engines.OPTIONS,
          "CLI unavailable on this machine.")
    cfg=copy.deepcopy(runtime_state(s,host))
    check(d.get("revision")==cfg["revision"],"Settings changed elsewhere. Refresh before saving.")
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
                online=online,
                ready=ready and bool(v.get("catalog")),
                desktop=ready and v.get("desktop", False),
                agents=[key]
                + [i for i, x in agents.items() if x.get("host_id") == key],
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
    if op == "presence":
        tools = {
            k: k for k in ("Codex CLI", "Claude Code CLI") if k in d.get("tools", [])
        }
        catalog = model.worker_catalog(tools, d.get("catalog"))
        m.update(
            seen=time.time(),
            tools=list(catalog),
            catalog=catalog,
            **{k: d.get(k) is True for k in ("desktop", "git", "wpf")},
            **{
                k: str(d.get(k, ""))[:40]
                for k in ("dotnet", "companion", "cpu", "memory")
            },
        )
        from . import workspaces
        reported=d.get("workspaces",{})
        m["workspaces"]={}
        specs={}
        for i,a in s["agents"].items():
            if a.get("host_id")!=owner or not a["enabled"] or a["role"]!="Developer":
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
        return dict(
            workspaces=specs,
            members=[
                i
                for i, a in s["agents"].items()
                if a.get("host_id") == owner
                and a["enabled"]
                and a["role"] == "Developer"
            ]
        )
    a = s["agents"].get(aid, {})
    if (
        not a.get("enabled")
        or a.get("host_id") != owner
        or a["role"] != "Developer"
        or a.get("local")
    ):
        raise PermissionError
    if op=="workspace":
        from . import workspaces
        pid=d.get("project")
        p=s["projects"].get(pid)
        check(p and p["status"]=="active" and aid in p["team"] and not operations.book(s)["paused"],
              "Project access unavailable.")
        spec=workspaces.describe(s,aid,pid,d.get("assignment",""),d.get("room",""))
        return dict(repository=spec["repo"],resume_from=spec["revision"],project=pid)
    if op not in {
        "sync",
        "poll",
        "identity",
        "beat",
        "finish",
        "answer",
        "checked",
        "receive",
        "send",
        "ack",
        "source",
    }:
        raise PermissionError
    if op in ("poll", "sync"):
        d.update(
            machine=m["hostname"], os="Windows", service="Maestro Desktop Companion"
        )
        if op == "sync":
            d.update(catalog=m["catalog"], tools={k: k for k in m["catalog"]})
    if op in ("finish", "source"):
        job = s["jobs"].get(d.get("id"))
        check(
            job
            and job["agent"] == aid
            and secrets.compare_digest(job.get("lease") or "-", d.get("lease", ""))
            and job.get("lease"),
            "Invalid task lease.",
        )
        if op == "source":
            p = s["projects"][job["project"]]
            x = operations.book(s)["plans"][job["assignment"]]
            check(
                job["state"] == "running"
                and (g.scoped_writer(s,x,job) or (
                    not job.get("paths") and job.get("pull") and x.get("leader_session")
                    and job["id"] in x["jobs"] and job["project"]==x["project"]
                    and (job["pull"]=="head" or job["pull"] in job.get("pull_revisions",[]))
                ))
                and x["state"] == "Active"
                and p["status"] == "active"
                and aid in p["team"]
                and (not g.protected(p) or not job.get("paths"))
                and g.project_repo(p) == job["repository"]
                and not operations.book(s)["paused"]
                and job["deadline"] > time.time(),
                "Source access unavailable.",
            )
            return {
                k: job.get(k)
                for k in (
                    "repository",
                    "paths",
                    "resume_from",
                    "id",
                    "attempt",
                    "project",
                )
            }
        d = {
            k: v
            for k, v in d.items()
            if k
            in ("id", "lease", "result", "ok", "lesson", "checkpoint", "fabric_return", "recovery")
        }
        if d.get("ok") is False and isinstance(d.get("result"), str):
            d["result"] = blocked_report(d["result"])
        if job.get("paths") and (d.get("ok") or artifact) and job["state"] == "running" and artifact is not False:

            check(
                artifact and artifact["repo"] == job["repository"],
                "No verified source return.",
            )
            result, marker, note = d["result"].rpartition("\nProject message: ")
            if not marker or "\n" in note.strip() or len(note) > 420:
                result, marker, note = d["result"], "", ""
            d.update(artifact=artifact, result=result[:29800] + "\nLocal commit "
                     + artifact["commit"] + marker + note)
    return store.transition(s, aid, op, d)


def exchange(store, run, key, payload):
    # The authenticated service can request only its own child operations.
    op = payload.get("op")
    payload=dict(payload)
    payload.pop("verified_unchanged",None)
    data = payload.get("data", {})

    def call(req, artifact=None):
        return run("machine_call", dict(request=req, artifact=artifact), key)

    if op not in ("workspace","source") and not (
        op == "finish" and (data.get("changes") or data.get("unchanged"))
    ):
        return call(payload)
    job = call(dict(payload,op="workspace" if op=="workspace" else "source"))
    repo = job["repository"]
    if op=="workspace" and not repo:
        return dict(base="",files={})
    if op in ("workspace","source") and job.get("resume_from"):
        base=delivery.cache(repo)
        revision=job["resume_from"]
    else:
        base, head, branch = delivery.setup(repo)
        revision = job["resume_from"] or head
    with (
        delivery.checkout(base, revision) as tree,
        tempfile.TemporaryDirectory(dir=delivery.ROOT) as tmp,
    ):
        work, original = development.prepare(tree, Path(tmp), revision)
        if op in ("source","workspace"):
            check(
                len(original) <= 6000
                and sum((work / f).stat().st_size for f in original) <= 24000000,
                "Repository exceeds current Windows transfer limit.",
            )
            return dict(
                base=revision,
                files={
                    f: base64.b64encode((work / f).read_bytes()).decode("ascii")
                    for f in original
                },
            )
        check(data["base"] == revision, "Source moved. Reconcile before delivery.")
        if data.get("unchanged") and not data.get("changes"):
            import hashlib,json
            expected=hashlib.sha256(json.dumps(original,sort_keys=True).encode()).hexdigest()
            check(expected==data["unchanged"],"Unchanged source does not match the saved Git revision.")
            result, marker, note=data["result"].rpartition("\nProject message: ")
            if not marker:
                result=data["result"]
                note=""
            confirmed=dict(data,result=result[:29500]+"\nVerified unchanged source "+revision+marker+note[:1200])
            return call(dict(payload,data=confirmed),False)
        for f, encoded in data["changes"].items():
            target = delivery.file_path(work, f, job["paths"])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(base64.b64decode(encoded, validate=True))
        files = development.stage(work, tree, original, job["paths"])
        checks = development.verify(
            tree,
            files,
            lambda: call(
                dict(
                    agent=payload["agent"],
                    op="beat",
                    data=dict(id=job["id"], lease=data["lease"]),
                )
            ),
        )
        delivery.git(tree, "commit", "-m", "Windows task " + job["id"])
        commit = delivery.git(tree, "rev-parse", "HEAD")
        delivery.git(
            base,
            "update-ref",
            "refs/maestro/tasks/" + job["id"] + "/" + str(job["attempt"]),
            commit,
        )
        art = dict(
            repo=repo,
            base=revision,
            commit=commit,
            branch=branch,
            files=files,
            checks=checks,
        )
    call(dict(payload, op="source"))
    return call(payload, art)
