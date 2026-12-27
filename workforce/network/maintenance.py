"""Authorized workspace maintenance over the existing machine check-in channel."""

import re
import time
from fastapi import Request
import model
import worker
from model import check, uid
from . import machines, machine_update, operations

ACTIVE = ("waiting", "running")
ACTIONS = ("inventory", "diagnostics", "maintain", "update", "status")


def authorized(s, aid):
    a = s["agents"].get(aid, {})
    m = s.get("_machines", {}).get(aid, {})
    return bool(aid and operations.book(s).get("administrator") == aid
                and a.get("enabled") and a.get("role") == "System administrator"
                and a.get("runtime") == "Codex CLI" and a.get("host_id") == aid
                and m and m.get("service")==a.get("service") and m.get("hostname")==a.get("machine")
                and not a.get("local"))


def activate(s, d):
    """Captain-only conversion of a paired inventory identity, preserving its binding."""
    aid = d.get("host")
    check(set(d) <= {"action","host","model","level"} and
          all(isinstance(v, str) for v in d.values()), "Choose a machine and Codex model.")
    check(isinstance(aid, str) and aid in machines.index(s), "Choose a registered machine.")
    m = machines.auth(s, aid)
    a = s["agents"][aid]
    check(a["role"] == "System administrator" and a.get("runtime") in ("Host inventory", "Codex CLI")
          and operations.book(s).get("administrator", aid) == aid,
          "Select the paired workspace administrator.")
    check(not machine_update.busy(s, aid) and not machine_update.held(s, aid),
          "Wait for this machine to be idle.")
    check(machines.execution_ready(m), "Connect the Runtime session host.")
    catalog = model.approved_catalog(s, m.get("catalog", {}))
    models = catalog.get("Codex CLI", {}).get("models", {})
    check(models, "The machine needs an approved Codex model.")
    spec = dict(runtime="Codex CLI", model=d.get("model") or next(iter(models)), level=d.get("level", ""))
    model.require_model(s, spec)
    model.validate_host(m, spec)
    if not authorized(s, aid) or model.engine(a) != spec or a.get("control",{}).get("mode") != "running":
        a.update(**spec, host_id=aid, control=dict(mode="running", route=spec,
                 revision=uid(), catalog=m["catalog"], tools={k:k for k in m["catalog"]}, seen=m["seen"]))
        operations.book(s)["administrator"] = aid
        # Replace only the obsolete factory paragraph, preserving custom additions.
        from . import agent_files, handbooks
        path=agent_files.folder(aid) / "Role.md"
        old=("Verify actual host inventory and service status. Respect read-only host scope. "
             "Distinguish available tools from configured identities. Never infer permission to "
             "install software, change services or inspect authentication material. Report evidence and uncertainty.")
        role=agent_files.read(path, handbooks.ROLES[a["role"]])
        if role.startswith(old):
            agent_files.put(path,handbooks.ROLES[a["role"]]+role[len(old):])
        operations.log(s, "System administrator", a["name"] + " · Codex on " + m["name"])
    return dict(agent=aid, host=aid, **spec)


def records(s):
    return operations.book(s).setdefault("maintenance", {})


def current(s, host):
    job = records(s).get(host, {})
    if job.get("status") in ACTIVE and time.time() > job["expires"]:
        job.update(status="unverified", detail="No matching receipt. Request fresh inventory before retrying.")
    return job


def changing_tools(s, host):
    job = current(s, host)
    return job.get("action") == "maintain" and job.get("status") == "running"


def summary(s, row):
    key = row["id"]
    m = machines.index(s).get(key, {})
    result = {name: row.get(name) for name in (
        "id", "name", "os", "hostname", "version", "online", "ready", "execution",
        "companion", "interactive_version", "desktop", "busy", "tools", "memory")}
    result["maintenance"] = key == "server" or m.get("maintenance_version") == 1
    result["update"] = row.get("update", dict(status="server-managed",
        detail="The embedded Runtime is deployed with the Workforce Server."))
    result["receipt"] = current(s, key)
    result["service_seen"] = m.get("service_seen")
    result["session_host_seen"] = m.get("seen")
    return result


def request(s, d):
    """Called only after the caller's workspace authority has been checked."""
    check(isinstance(d, dict) and set(d) <= {"action","host","tool","request"},
          "Choose an action, machine and, for tool maintenance, a supported tool.")
    action, host = d.get("action"), d.get("host")
    check(action in ACTIONS, "Unknown machine action.")
    rows = machines.hosts(s)
    if action == "status" and not host:
        return dict(machines=[summary(s, row) for row in rows], actions=ACTIONS, tools=worker.MANAGED_TOOLS)
    row = next((r for r in rows if r["id"] == host), None)
    check(row, "Choose a registered machine.")
    if host != "server":
        machines.auth(s, host)
    state = summary(s, row)
    job, update = state["receipt"], state["update"]
    if action == "status":
        check(not d.get("request") or d["request"] in (job.get("id"), update.get("request")),
              "No matching maintenance request on this machine.")
        return state
    check(not d.get("request") and (action == "maintain" or not d.get("tool")), "Unexpected maintenance field.")
    if action == "update":
        if host == "server" or update.get("active") or update.get("status") in ("Current","verified"):
            return state
        check(update.get("can_update"), update.get("detail") or "No verified newer release is available.")
        result = machine_update.request(s, dict(host=host, digest=update["digest"]))
        operations.log(s, "Runtime and companion update", row["name"] + " · " + result["id"])
        return dict(result, host=host, status="waiting", version=update["version"])
    check(state["maintenance"], "Update Runtime and companion to enable maintenance.")
    check(job.get("status") not in ACTIVE, "Wait for the current maintenance receipt.")
    check(not update.get("active"), "Wait for the Runtime update to finish.")
    tool = d.get("tool", "")
    check(action != "maintain" or tool in worker.MANAGED_TOOLS, "Choose a supported tool.")
    now = time.time()
    job = dict(id=uid(), host=host, action=action, tool=tool, status="waiting", at=now, expires=now+1800)
    records(s)[host] = job
    operations.log(s, "Machine " + action, row["name"] + " · " + tool + " · " + job["id"])
    return job


def version(raw):
    return raw if isinstance(raw,str) and len(raw) <= 60 and re.fullmatch(worker.VERSION_PATTERN,raw) else ""


def inventory(raw):
    check(isinstance(raw,dict) and isinstance(raw.get("tools"), dict), "Missing machine inventory.")
    names = (*worker.MANAGED_TOOLS, "python", "pip", "claude-agent-sdk")
    result = dict(tools={k:version(raw["tools"].get(k)) for k in names})
    for name in ("cpu", "free_mib"):
        value = raw.get(name)
        if type(value) is int and 0 <= value < 2**53:
            result[name] = value
    result["sdks"] = [v for v in raw.get("sdks", [])[:64] if version(v)]
    result["runtimes"] = [v for v in raw.get("runtimes", [])[:64] if isinstance(v,list) and len(v)==2
                         and v[0] in ("Microsoft.NETCore.App","Microsoft.AspNetCore.App","Microsoft.WindowsDesktop.App")
                         and version(v[1])]
    result["configured"] = [k for k in worker.MANAGED_TOOLS if k in raw.get("configured", [])]
    checks = raw.get("checks", {})
    if isinstance(checks,dict):
        result["checks"] = {k:checks[k] is True for k in result["configured"] if k in checks}
    return result


def finish(s, host, job, receipt):
    if job.get("status") != "running" or receipt.get("id") != job["id"]:
        return
    try:
        check(receipt.get("status") == "verified", "Host checks failed.")
        info = inventory(receipt["inventory"])
        if job["action"] == "maintain":
            before, after = version(receipt.get("before")), version(receipt.get("after"))
            check(after and info["tools"][job["tool"]] == after, "Unconfirmed version.")
            job.update(before=before, after=after)
        job.update(status="verified", inventory=info, verified=time.time())
    except (KeyError, ValueError, TypeError):
        reason=receipt.get("failure","")
        reason=reason if reason in ("PermissionError","TimeoutError","URLError","HTTPError","FileNotFoundError","ValueError") else "Verification failed"
        job.update(status="failed", detail=reason+". Check diagnostics and the tool source before retrying.")
    operations.log(s, "Machine " + job["action"], host + " · " + job["id"] + " · " + job["status"])


def offer(s, host, ready=True, busy=False):
    job = current(s, host)
    if not ready or job.get("status") != "waiting":
        return {}
    if machines.index(s).get(host, {}).get("rollout", {}).get("status") in machine_update.ACTIVE:
        return {}
    if job["action"] == "maintain" and (busy or machine_update.busy(s, host)):
        return {}
    job.update(status="running", expires=time.time()+300)
    return {k:job[k] for k in ("id","action","tool")}


def presence(s, host, d):
    m = machines.index(s)[host]
    m["maintenance_version"] = int(d.get("maintenance_version") == 1)
    if not m["maintenance_version"]:
        return {}
    receipt = d.get("maintenance")
    if isinstance(receipt,dict) and receipt:
        finish(s, host, current(s, host), receipt)
    return offer(s, host, d.get("ready") is True, d.get("busy") is not False)


def transition(s, op, d):
    if op == "ops_maintenance":
        return activate(s,d) if d.get("action") == "activate" else request(s,d)
    if op == "ops_maintenance_next":
        return offer(s, "server")
    if op == "ops_maintenance_receipt":
        finish(s, "server", current(s, "server"), d)
        return {}
    raise ValueError("Unknown maintenance operation.")


def process_local(store):
    command = store.run("ops_maintenance_next", {})
    if command:
        receipt = worker.perform_maintenance(store.path.parent, command)
        store.run("ops_maintenance_receipt", receipt)
        store.notify()


def mount(api, hub):
    from .delegation import PRINCIPAL
    worker.restore_tools(hub.store.path.parent)

    @api.post("/operations/maintenance")
    def maintenance(req: Request, d: dict):
        if PRINCIPAL in req.scope:
            raise PermissionError("Use the System Administrator's machine tool.")
        result = hub.store.run("ops_maintenance", d)
        hub.changed()
        return result
