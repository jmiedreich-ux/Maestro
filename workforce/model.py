"""The control plane. Every transition is an atomic SQLite transaction."""

import engines
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

LEASE = 75
ROLES = ("Leader", "Developer", "System administrator", "Librarian", "Director of Engineering Excellence", "Code & Fidelity Reviewer", "MCL Engineer")
RUNTIMES = ("Codex CLI", "Claude Code CLI", "Qwen CLI", "Custom CLI", "Host inventory")


def token():
    return secrets.token_urlsafe(32)


def uid():
    return secrets.token_hex(6)


def digest(t):
    return hashlib.sha256(t.encode()).hexdigest()


def check(condition, msg):
    if not condition:
        raise ValueError(msg)


def field(data, key, limit=200, optional=False):
    v = data.get(key, "")
    check(
        isinstance(v, str) and len(v) <= limit and (optional or v.strip()),
        f"Check {key} (up to {limit} characters)",
    )
    return v.strip()


def require_entry(table, key):
    check(isinstance(key, str) and key in table, "Select an existing record")
    return table[key]


def initial():
    return dict(agents={}, projects={}, jobs={}, events=[], handbook="", keys={})


def event(s, what, project="", agent="", kind="activity"):
    s["events"].append(
        dict(
            id=uid(), at=time.time(), text=what, project=project, agent=agent, kind=kind
        )
    )


def assignment_leader(s,p,d):
    a=require_entry(s["agents"],p["lead"])
    check(not d.get("agent") or d["agent"]==a["id"],"Project Leader changed. Reopen the assignment.")
    check(a["enabled"] and a["role"]=="Leader","Enable the project Leader first.")
    return a

def can_execute(agent):
    from network.settings_files import options
    return agent.get("role") not in options()["advisory_roles"]


def new_job(s, p, agent, task, source="", batch=""):
    check(can_execute(s["agents"].get(agent,{})),"This role is advisory in Settings.")
    check(agent in p["team"], "Assign a project member")
    j = dict(
        id=uid(),
        project=p["id"],
        agent=agent,
        task=task,
        state="queued",
        result="",
        created=time.time(),
        attempt=0,
        source=source,
        batch=batch,
    )
    s["jobs"][j["id"]] = j
    event(
        s,
        "Queued for " + s["agents"][agent]["name"] + " · " + task[:140],
        p["id"],
        source,
    )
    return j


def snapshot(s):
    return {
        **{k: v for k, v in s.items() if k not in ("keys", "jobs", "tickets", "mail")},
        "events": s["events"][-500:],
        "jobs": {
            k: {a: b for a, b in v.items() if a not in ("lease", "receipt")}
            for k, v in s["jobs"].items()
        },
        "now": time.time(),
    }


def pending(s, p):
    return [
        j
        for j in s["jobs"].values()
        if j["project"] == p and j["state"] in ("running", "queued", "attention")
    ]


def notify_leader(s, j):
    p = s["projects"][j["project"]]
    if (
        j.get("assignment") or not j["batch"]
        or j["agent"] == p["lead"]
        or j.get("notified")
    ):
        return
    j["notified"] = True
    new_job(
        s,
        p,
        p["lead"],
        "Assignment returned · "+j["id"]+"\\n"+j["result"][:1200],
        j["agent"],
    )


def expire(s):
    for j in list(s["jobs"].values()):
        if not j.get("v2_session") and j["state"] == "running" and j["expires"] < time.time():
            j.update(
                state="attention",
                result="Worker heartbeat lost. Inspect the workspace before retrying.",
            )
            event(s, j["result"], j["project"], j["agent"], "alert")
            notify_leader(s, j)


def agent_info(a):
    return {
        k: a[k]
        for k in ("id", "name", "role", "skills", "runtime", "os", "machine", "seen")
    }


def engine(data):
    runtime = field(data, "runtime")
    check(runtime in RUNTIMES, "Unknown runtime")
    return dict(
        runtime=runtime,
        model=field(data, "model", 120, True),
        level=field(data, "level", 60, True),
    )


def describe(route):
    return " · ".join(x for x in route.values() if x)


def relay(s, actor, op, d):
    mail = s.setdefault("mail", {})
    if op == "send":
        p = require_entry(s["projects"], d.get("project"))
        target = field(d, "to")
        check(
            p["status"] != "archived"
            and actor in p["team"]
            and target in p["team"]
            and actor != target,
            "Choose another member of this project",
        )
        check(s["agents"][target]["enabled"], "Recipient disabled")
        key = field(d, "key", 128)
        mid = digest(json.dumps([actor, p["id"], key]))
        data = dict(
            sender=actor, to=target, project=p["id"], text=field(d, "text", 8000)
        )
        if mid in mail:
            check(
                all(mail[mid][k] == v for k, v in data.items()),
                "Message key reused with different content",
            )
        else:
            mail[mid] = dict(id=mid, **data, created=time.time(), delivered=False)
            event(
                s,
                "Runtime message to " + s["agents"][target]["name"],
                p["id"],
                actor,
                "relay",
            )
        return dict(id=mid)

    def eligible(m):
        p = s["projects"][m["project"]]
        return m["to"] == actor and actor in p["team"] and p["status"] != "archived"

    if op == "receive":
        return dict(
            messages=[
                m
                for m in mail.values()
                if not m["delivered"]
                and eligible(m)
                and m["project"] in d.get("projects", [])
            ][:12]
        )
    m = require_entry(mail, d.get("id"))
    check(eligible(m), "Wrong recipient")
    if not m["delivered"]:
        m["delivered"] = time.time()
    return dict(accepted=True)


def worker_catalog(tools, data):
    import re
    result = {}
    if not isinstance(data, dict):
        return result
    for name in tools:
        item = data.get(name)
        if not isinstance(item, dict):
            continue
        version, models = item.get("version"), item.get("models")
        if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+[\w.-]{0,48}", version):
            continue
        if not isinstance(models, dict) or len(models) > 150:
            continue
        valid = {}
        for mid, levels in models.items():
            if not isinstance(levels, list) or not mid:
                continue
            try:
                engines.validate(dict(runtime=name, model=mid))
            except ValueError:
                continue
            valid[mid] = [v for v in engines.LEVELS[name] if v in levels]
        if valid:
            result[name] = dict(version=version, models=valid)
    return result


def model_allowed(s, runtime, mid):
    """Settings uses display names. Compare provider-qualified, exact CLI versions."""
    import re

    if runtime == "Host inventory":
        return True
    if "_specialists" not in s and "_talk" not in s:
        return True  # Standalone Workforce has no Network Settings.
    if not mid or mid == "default":
        return False
    allowed = s.get("_specialists", {}).get("allowed", [])
    if runtime == "Codex CLI":
        return "Codex / " + mid in allowed
    if runtime == "Claude Code CLI":
        match = re.fullmatch(r"claude-(opus|haiku|sonnet|fable)-(\d+(?:-\d{1,3}){0,2})(?:-\d{8})?", mid)
        if not match:
            return False
        label = match[1].title() + " " + match[2].replace("-", ".")
        return "Claude / " + label in allowed
    return runtime == "Qwen CLI" and mid in allowed and " / " not in mid


def approved_catalog(s, catalog):
    result = {}
    for runtime, entry in catalog.items():
        models = {mid: levels for mid, levels in entry["models"].items()
                  if model_allowed(s, runtime, mid)}
        if models:
            result[runtime] = dict(entry, models=models)
    return result


def require_model(s, spec):
    check(model_allowed(s, spec["runtime"], spec.get("model")),
          "Choose an approved model in Workforce before running this agent.")


def agent_choices(s, a):
    """Project available choices without changing the machine report or saved profile."""
    agent = dict(a)
    if a.get("control"):
        c = a["control"]
        agent["control"] = dict(c, catalog=approved_catalog(s, c.get("catalog", {})))
    agent["engines"] = [r for r in a.get("engines", [])
                        if model_allowed(s, r["runtime"], r.get("model"))]
    agent["needsModel"] = not model_allowed(s, a["runtime"], a.get("model"))
    return agent



def validate_host(c, spec):
    check(time.time() - c.get("seen", 0) < 30, "Worker is offline")
    if "catalog" not in c:
        return  # Standalone Workforce v1 workers do not implement Fabric sync.
    runtime = spec["runtime"]
    entry = c["catalog"].get(runtime)
    check(runtime in c["tools"] and entry, "No verified models reported by this machine. Check the runtime and sign-in.")
    mid, level = spec.get("model", ""), spec.get("level", "")
    check(not mid or mid in entry["models"], "This model version is unavailable on this machine.")
    check(not level or level in entry["models"].get(mid, []), "Select a model version that supports this effort on this machine.")


def controls(s, a, op, d):
    aid = a["id"]
    paired_admin = a.get("host_id") == aid and aid in s.get("_machines", {})
    if op == "attach":
        check(not paired_admin, "Keep the administrator on the paired machine.")
        a.pop("host_id",None)
        check(a["enabled"], "Enable the agent first")
        check(
            not any(
                j["agent"] == aid and j["state"] == "running"
                for j in s["jobs"].values()
            ),
            "Wait for current work to finish",
        )
        s["keys"] = {k: v for k, v in s["keys"].items() if v != aid}
        s.get("tickets", {}).pop(aid, None)
        for name in ("installed", "update", "update_seen"):
            a.pop(name, None)
        a.update(
            local=uid(),
            control=dict(mode="stopped", revision=uid()),
            machine="",
            service="",
            seen=0,
            engines=[],
            matched=False,
            ready=[],
        )
        event(s, "Attached to the Maestro server in stopped mode", agent=aid)
        return {}
    if op == "sync":
        check(
            not a.get("machine") or a["machine"] == field(d, "machine"),
            "Rotate the key before moving machines",
        )
        c = a.setdefault("control", dict(mode="original", revision=uid()))
        tools = d.get("tools", {})
        check(isinstance(tools, dict), "Invalid CLI list")
        c["tools"] = {
            k: v
            for k, v in tools.items()
            if k in engines.TOOLS and isinstance(v, str) and len(v) < 600
        }
        c["seen"] = time.time()
        c["actual"] = field(d, "actual", 80, True)
        a["machine"] = field(d, "machine")
        a["os"] = field(d, "os")
        a["service"] = field(d, "service", 100, True)
        if c["mode"] != "original":
            a["seen"] = c["seen"]
        check_req = c.get("check")
        if check_req and check_req["state"] == "waiting":
            if time.time() - check_req["created"] > 30 or (
                check_req["live"] and not model_allowed(
                    s, check_req["route"]["runtime"], check_req["route"]["model"]
                )
            ):
                check_req["state"] = "expired"
            else:
                check_req["state"] = "testing"
                return dict(check=check_req)
        if (
            check_req
            and check_req["state"] == "testing"
            and time.time() - check_req["created"] > 120
        ):
            check_req["state"] = "expired"
        return dict(mode=c["mode"], revision=c["revision"], route=c.get("route"))
    c = a.get("control")
    check(c is not None, "Attach this agent or update its worker first")
    if op == "checked":
        req = c.get("check")
        check(
            req and req["id"] == d.get("request") and req["state"] == "testing",
            "Stale test",
        )
        req.update(state="complete", result=field(d, "result", 250))
        return {}
    action = field(d, "action")
    if paired_admin:
        check(action not in ("auth","test","original"), "Use the session host for provider checks.")
        if action in ("apply","applyStart"):
            check(d.get("runtime") == "Codex CLI", "The workspace administrator uses Codex.")
    if action == "applyStart":
        controls(s, a, "control", {**d, "action": "apply"})
        return controls(s, a, "control", {**d, "action": "start"})
    check(
        action in ("auth", "test", "apply", "start", "stop", "restart", "original"),
        "Unknown control",
    )
    if action in ("auth", "test", "apply"):
        spec = engines.validate(d)
        if action != "auth":
            require_model(s, spec)
            validate_host(c, spec)
        check(
            spec["runtime"] in c.get("tools", {}),
            "This CLI is unavailable on the selected host",
        )
        if action != "apply":
            check(time.time() - c.get("seen", 0) < 30, "Worker is offline")
            check(
                c.get("check", {}).get("state") not in ("testing", "waiting"),
                "Another check is running",
            )
            req = dict(
                id=uid(),
                created=time.time(),
                state="waiting",
                live=action == "test",
                route=spec,
            )
            c["check"] = req
            return dict(request=req["id"])
        if c.get("mode") == "original":
            c["previous"] = engine(a)
            c["mode"] = "stopped"
        a.update(**spec, matched=False)
        c.update(route=spec)
        c.pop("check", None)
    elif action == "original":
        check(not a.get("local"), "Only paired workers have an original configuration")
        require_model(s, c.get("previous", engine(a)))
        a.update(**c.get("previous", engine(a)))
        c.update(mode="original")
        c.pop("route", None)
    elif action == "stop":
        if c["mode"] == "original":
            c["previous"] = engine(a)
        c.update(mode="stopped")
    else:
        check(c.get("route"), "Apply settings before starting the agent")
        check(c["route"]["runtime"] in c.get("tools", {}), "Selected CLI unavailable")
        require_model(s, c["route"])
        validate_host(c, c["route"])
        c.update(mode="running")
    c["revision"] = uid()
    event(s, "Runtime · " + action, agent=aid)
    return {}


def runtime_command(s, a, op, d):
    import releases

    aid = a["id"]
    if aid in s.get("_machines",{}):
        from network import machine_update
        result=machine_update.runtime(s,a,op,d)
        if result is not None:
            return result
        check(op!="queue_update","Use Update when idle under Machines for a paired Windows host.")
    state = a.get("update", {})
    active = any(
        j["agent"] == aid and j["state"] == "running" for j in s["jobs"].values()
    )
    if op == "runtime_report":
        installed = d.get("installed")
        check(releases.valid(installed), "Invalid installed version")
        a["installed"] = installed
        a["update_seen"] = time.time()
        req = state.get("request")
        if req and d.get("request") == req:
            outcome = d.get("outcome")
            if outcome in ("failed", "rolled back", "installed") and state.get(
                "status"
            ) in (
                ("applying", "waiting", "installed")
                if outcome == "rolled back"
                else ("applying", "waiting")
            ):
                if outcome == "installed":
                    check(installed == state["target"], "Wrong runtime")
                state.update(status=outcome, finished=time.time())
                event(s, "Runtime update " + outcome, agent=aid)
        if state.get("status") in ("waiting", "applying"):
            if installed == state["target"]:
                state.update(status="installed", finished=time.time())
                event(s, "Runtime update installed", agent=aid)
                return {}
            if not active:
                return dict(request=req, target=state["target"])
        return {}
    if op == "fetch_release":
        check(
            state.get("status") in ("waiting", "applying")
            and d.get("request") == state["request"]
            and not active,
            "No matching idle update",
        )
        check(state["target"] == releases.published(), "Server release changed")
        package = releases.bundle()
        releases.verify(package, state["target"])
        state["status"] = "applying"
        return package
    if op == "cancel_update":
        check(state.get("status") == "waiting", "Installation already started")
        state["status"] = "cancelled"
        event(s, "Runtime update cancelled", agent=aid)
        return {}
    check(
        a.get("enabled") and not a.get("local") and a.get("installed"),
        "Install update support first",
    )
    check(
        state.get("status") not in ("waiting", "applying"), "An update is in progress"
    )
    target = releases.published()
    check(
        d.get("digest") == target["digest"], "Release changed. Refresh the dashboard."
    )
    check(a["installed"] != target, "Already current")
    check(
        tuple(map(int, target["version"].split(".")))
        > tuple(map(int, a["installed"]["version"].split("."))),
        "Publish a newer version first",
    )
    a["update"] = dict(
        request=uid(), target=target, status="waiting", requested=time.time()
    )
    event(s, "Runtime update requested · " + target["version"], agent=aid)
    return {}


def dispatch(s, actor, op, d, eligible=None):
    sessions = s.setdefault("sessions", {})
    A, P, J = s["agents"], s["projects"], s["jobs"]
    if actor:
        a = A[actor]
        if op in ("runtime_report", "fetch_release"):
            check(not a.get("local"), "Windows runtimes only")
            return runtime_command(s, a, op, d)
        if op in ("sync", "checked"):
            return controls(s, a, op, d)
        if op in ("send", "receive", "ack"):
            return relay(s, actor, op, d)
        if op == "identity":
            return dict(
                identity=agent_info(a),
                projects=[
                    dict(id=p["id"], name=p["name"])
                    for p in P.values()
                    if actor in p["team"] and p["status"] != "archived"
                ],
            )
        if op == "poll":
            if s.get("_machines"):
                from network.machine_update import held
                if held(s,actor):
                    return {}
            if a.get("update", {}).get("status") in ("waiting", "applying"):
                return {}
            control = a.get("control", {})
            if control.get("mode") == "stopped" or (
                control.get("mode") == "running"
                and d.get("revision") != control["revision"]
            ):
                return {}

            machine = field(d, "machine")
            options = d.get("engines", [d])
            check(
                isinstance(options, list)
                and 1 <= len(options) <= 30
                and all(isinstance(x, dict) for x in options),
                "Invalid worker profiles",
            )
            a["engines"] = [engine(x) for x in options]
            a["matched"] = engine(a) in a["engines"]
            check(
                not a["machine"] or a["machine"] == machine,
                "Rotate the key before moving machines",
            )
            a.update(
                seen=time.time(),
                machine=machine,
                os=field(d, "os"),
                service=field(d, "service", 100, True),
            )
            paths = d.get("projects", [])
            check(isinstance(paths, list), "Expected project list")
            a["ready"] = [
                pid for pid, p in P.items() if actor in p["team"] and pid in paths
            ]
            if not model_allowed(s, a["runtime"], a.get("model")):
                a["matched"] = False
                return {}
            if not a["matched"]:
                return {}
            running = {
                j["project"]
                for j in J.values()
                if j["agent"] == actor and j["state"] == "running"
            }
            limit = a.get("parallel", 3) if eligible or a["role"] == "Leader" else 1
            if len(running) >= limit:
                return {}
            for j in sorted(
                J.values(),
                key=lambda j: {"High": 0, "Normal": 1, "Low": 2}[
                    P[j["project"]].get("priority", "Normal")
                ],
            ):
                p = P[j["project"]]
                if p["id"] in running:
                    continue
                if (
                    j["agent"] != actor
                    or j.get("v2_session") or j["state"] != "queued"
                    or p["status"] != "active"
                    or p["id"] not in paths
                ):
                    continue
                if eligible and not eligible(j):continue
                session = sessions.setdefault(
                    actor + ":" + p["id"] + (":"+j["room"] if j.get("room") else ""),
                    dict(
                        id=uid(),
                        project=p["id"],
                        agent=actor,
                        turns=0,
                        checkpoint="",
                        recent=[],
                    ),
                )
                if session.get("engine") != engine(a):
                    session.update(engine=engine(a), thread=uid())
                j.update(
                    engine=engine(a),
                    session=session["id"],
                    state="running",
                    lease=token(),
                    receipt=None,
                    expires=time.time() + LEASE,
                    attempt=j["attempt"] + 1,
                    started=time.time(),
                    result="",
                )
                event(s, "Started · " + j["task"][:140], p["id"], actor)
                return dict(
                    job=j,
                    session=session,
                    queued=[
                        dict(id=x["id"], agent=x["agent"], task=x["task"][:400])
                        for x in J.values()
                        if x["state"] == "queued"
                        and x["source"] == actor
                        and x["project"] == p["id"]
                        and x["batch"]
                    ][:50]
                    if p["lead"] == actor
                    else [],
                    identity=agent_info(a),
                    memory=a["memory"],
                    handbook=s["handbook"],
                    project=p,
                    team=[agent_info(A[x]) for x in p["team"]],
                    messages=[
                        x
                        for x in s["events"]
                        if x["project"] == p["id"]
                        and x["kind"] in ("message", "result", "alert")
                    ][-25:],
                )
            return {}
        check(op in ("beat", "finish"), "Action unavailable")
        j = require_entry(J, d.get("id"))
        check(
            j["agent"] == actor
            and secrets.compare_digest(
                field(d, "lease").encode(), j.get("lease", "").encode()
            ),
            "Invalid lease",
        )
        if (
            op == "finish"
            and j["state"] in ("done", "attention")
            and j.get("receipt") == j["lease"]
        ):
            return {"accepted": True}
        check(j["state"] == "running", "Assignment is no longer active")
        a["seen"] = time.time()
        if op == "beat":
            if j.get("deadline") and time.time()>j["deadline"]:
                raise ValueError("Execution limit reached")
            j["expires"] = time.time() + LEASE
            return {"active": True}
        p = P[j["project"]]
        result = field(d, "result", 32000)
        assignments = d.get("assignments", [])
        check(
            isinstance(assignments, list),
            "Expected assignments.",
        )
        ok = d.get("ok") is True
        if ok and assignments:
            check(p["lead"] == actor, "Only the project leader can delegate")
            batch = uid()
            for item in assignments:
                check(
                    isinstance(item, dict) and item.get("agent") != actor,
                    "Select another member",
                )
                check(A.get(item.get("agent"),{}).get("enabled"),"Choose an enabled agent.")
                new_job(
                    s, p, field(item, "agent"), field(item, "task", 6000), actor, batch
                )
        if ok and d.get("reassign"):
            check(
                actor == p["lead"]
                and isinstance(d["reassign"], list),
                "Only leaders can reassign queued work",
            )
            for assignment in d["reassign"]:
                check(isinstance(assignment, dict), "Expected assignment")
                target = require_entry(J, assignment.get("id"))
                check(
                    target["project"] == p["id"]
                    and target["source"] == actor
                    and target["batch"],
                    "Only your own delegated project work can move",
                )
                dispatch(s, None, "reassign", assignment)
        if ok and actor == p["lead"] and "rules" in d:
            p["rules"] = field(d, "rules", 4000, True)
        if ok and j.get("session"):
            session = sessions[actor + ":" + p["id"] + (":"+j["room"] if j.get("room") else "")]
            session["turns"] += 1
            session["recent"] = (
                session["recent"] + [dict(task=j["task"][:1000], result=result[:2000])]
            )[-5:]
            session["checkpoint"] = field(d, "checkpoint", 4000, True) or result[:4000]
            session["updated"] = time.time()
        if ok and d.get("lesson"):
            a["suggestion"] = field(d, "lesson", 2000)
        j.update(
            state="done" if ok else "attention",
            result=result,
            ended=time.time(),
            receipt=j["lease"],
        )
        event(s, result[:3000], p["id"], actor, "result" if ok else "alert")
        if not ok:
            notify_leader(s, j)
        if ok and j["batch"] and not j.get("leader_task"):
            group = [x for x in J.values() if x["batch"] == j["batch"]]
            if all(x["state"] == "done" for x in group):
                new_job(
                    s,
                    p,
                    p["lead"],
                    "Assignment returns\n"
                    + "\n".join(
                        A[x["agent"]]["name"] + " · " + x["result"][:1200]
                        for x in group
                    ),
                    actor,
                )
        return {"accepted": True}
    if op in ("queue_update", "cancel_update"):
        return runtime_command(s, require_entry(A, d.get("id")), op, d)
    if op in ("attach", "control"):
        return controls(s, require_entry(A, d.get("id")), op, d)
    if op == "ticket":
        a = require_entry(A, d.get("id"))
        check(a["enabled"], "Enable this identity first")
        check(
            not any(
                j["state"] == "running" and j["agent"] == a["id"] for j in J.values()
            ),
            "Let active assignments finish before pairing",
        )
        secret = token()
        s.setdefault("tickets", {})[a["id"]] = dict(
            hash=digest(secret), expires=time.time() + 600
        )
        return dict(ticket=secret)
    if op == "state":
        return snapshot(s)
    if op == "switch":
        a = require_entry(A, d.get("id"))
        check(
            not a.get("local")
            and a.get("control", {}).get("mode", "original") == "original",
            "Use Runtime settings for managed agents",
        )
        selected = engine(d)
        require_model(s, selected)
        check(time.time() - a.get("seen", 0) < 30, "Worker is offline")
        check(
            selected in a.get("engines", []),
            "Profile unavailable. Refresh your worker.",
        )
        check(
            selected["runtime"] != "Host inventory" or a["role"] == ROLES[2],
            "Inventory requires an administrator",
        )
        a.update(**selected, matched=True)
        event(s, "Next assignments use " + describe(selected), agent=a["id"])
        return {}
    if op == "reassign":
        j = require_entry(J, d.get("id"))
        check(j["state"] == "queued", "Only queued work can move")
        p = P[j["project"]]
        agent = field(d, "agent")
        check(
            agent in p["team"] and A[agent]["enabled"] and can_execute(A[agent]), "Select an enabled working team member"
        )
        check(
            not j.get("leader_turn") or agent == p["lead"], "Choose the current project Leader for a Leader session"
        )
        j["agent"] = agent
        event(s, "Work reassigned to " + A[agent]["name"], p["id"], agent)
        return {}
    if op == "handbook":
        if "expected" in d:
            check(d["expected"] == s["handbook"], "The handbook changed. Compare it with your draft before saving.")
        s["handbook"] = field(d, "text", 8000, True)
        event(s, "Shared handbook updated")
        return {}
    if op in ("agent", "key", "disable", "profile"):
        if op == "agent":
            name = field(d, "name", 60)
            check(
                not any(a["name"].casefold() == name.casefold() for a in A.values()),
                "That name is in use",
            )
            role = field(d, "role")
            check(role in ROLES, "Select a role")
            a = dict(
                id=uid(),
                name=name,
                role=role,
                memory="",
                suggestion="",
                machine="",
                os="",
                seen=0,
            )
            A[a["id"]] = a
        else:
            a = require_entry(A, d.get("id"))
        if op == "profile" and "expected" in d:
            check(d["expected"] == {k: a.get(k) for k in ("role", "parallel", "runtime", "skills", "memory")},
                  "This agent changed. Compare the latest profile with your draft.")
        if op in ("agent", "profile"):
            role = field(d, "role") if "role" in d else a["role"]
            check(role in ROLES, "Choose a role")
            if role != a["role"]:
                check(
                    not any(p["lead"] == a["id"] for p in P.values()),
                    "Change project leadership first",
                )
                check(
                    not any(
                        j["agent"] == a["id"]
                        and j["state"] in ("queued", "running", "attention")
                        for j in J.values()
                    ),
                    "Resolve open assignments first",
                )
            a["role"] = role
            parallel = str(d.get("parallel", a.get("parallel", 3)))
            check(parallel in list("12345678"), "Choose one to eight projects")
            a["parallel"] = int(parallel)
            runtime = field(d, "runtime")
            check(
                runtime in RUNTIMES
                and (runtime != "Host inventory" or a["role"] == ROLES[2]),
                "Choose a compatible runtime",
            )
            check(
                not any(
                    x["agent"] == a["id"]
                    and x["state"] == "running"
                    and runtime != a["runtime"]
                    for x in J.values()
                ),
                "Wait for the running assignment",
            )
            if runtime != a.get("runtime"):
                check(
                    not a.get("local") and not a.get("control", {}).get("route"),
                    "Use Runtime settings to switch a managed CLI",
                )
                check(
                    not a.get("engines"), "Use Switch model to select a paired runtime"
                )
                a.update(model="", level="")
            a.update(
                runtime=runtime,
                skills=field(d, "skills", 600, True),
                memory=field(d, "memory", 8000, True),
            )
            if d.get("clear"):
                a["suggestion"] = ""
            if op == "profile":
                event(s, "Profile updated", agent=a["id"])
                return {}
        for name in ("installed", "update", "update_seen"):
            a.pop(name, None)
        a.pop("local", None)
        if op!="disable":a.pop("host_id",None)
        a.pop("control", None)
        s.get("tickets", {}).pop(a["id"], None)
        s["keys"] = {k: v for k, v in s["keys"].items() if v != a["id"]}
        a.update(
            seen=0,
            ready=[],
            engines=[],
            matched=False,
            machine="",
            os="",
            enabled=op != "disable",
        )
        if not a["enabled"]:
            event(s, "Access revoked", agent=a["id"])
            return {}
        key = token()
        s["keys"][digest(key)] = a["id"]
        event(
            s,
            "Joined the workforce" if op == "agent" else "Pairing key rotated",
            agent=a["id"],
        )
        return dict(id=a["id"], key=key)
    if op in ("project", "edit"):
        lead = field(d, "lead")
        check(require_entry(A, lead)["role"] == "Leader", "Choose a leader")
        team = d.get("team", [])
        check(
            isinstance(team, list) and all(isinstance(a, str) and a in A for a in team),
            "Check membership",
        )
        team = list(dict.fromkeys([lead] + team))
        p = (
            dict(id=uid(), status="active", created=time.time())
            if op == "project"
            else require_entry(P, d.get("id"))
        )
        if op == "edit" and "expected" in d:
            check(d["expected"] == {k: p.get(k) for k in ("name", "lead", "priority", "team", "goal", "repo", "rules", "notes", "status")},
                  "This project changed. Compare the latest version with your draft.")
            check(p.get("status") != "archived", "This project was archived. Your draft has been kept.")
        if op == "edit" and pending(s, p["id"]):
            check(
                p["lead"] == lead and set(p["team"]) <= set(team),
                "Finish open work before removing members or changing leaders",
            )
        priority = d.get("priority", p.get("priority", "Normal"))
        check(priority in ("High", "Normal", "Low"), "Unknown priority")
        p.update(
            priority=priority,
            name=field(d, "name", 80),
            goal=field(d, "goal", 4000),
            repo=field(d, "repo", 300, True),
            lead=lead,
            team=team,
            rules=field(d, "rules", 4000, True),
            notes=field(d, "notes", 8000, True),
        )
        P[p["id"]] = p
        event(s, "Project created" if op == "project" else "Project updated", p["id"])
        if op == "project" and d.get("start"):
            new_job(s, p, lead, p["goal"])
        return dict(id=p["id"])
    if op in ("task", "message", "status"):
        p = require_entry(P, d.get("project"))
        if op == "task":
            check(p["status"] == "active", "Resume the project first.")
        if op == "status":
            status = field(d, "status")
            check(status in ("paused", "active", "archived"), "Invalid status")
            check(
                status != "archived" or not pending(s, p["id"]),
                "Close open assignments first",
            )
            p["status"] = status
            event(s, "Project " + status, p["id"])
        elif op == "message":
            event(s, field(d, "text", 3000), p["id"], kind="message")
        else:
            return {
                "id": new_job(s,p,assignment_leader(s,p,d)["id"],field(d,"task",6000))["id"]
            }
        return {}
    if op in ("retry", "close"):
        j = require_entry(J, d.get("id"))
        check(
            j["state"] == "attention" or (j["state"] == "queued" and op == "close"),
            "Check assignment status",
        )
        j.update(
            state="queued" if op == "retry" else "closed",
            lease="",
            result="" if op == "retry" else j["result"],
        )
        event(
            s,
            "Assignment " + j["state"] + " · " + j["task"][:120],
            j["project"],
            j["agent"],
        )
        return {}
    raise ValueError("Unknown action")


class Store:
    transition = staticmethod(dispatch)

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
            )
            c.execute(
                "INSERT OR IGNORE INTO state VALUES(1,?)", (json.dumps(initial()),)
            )
            c.commit()

    def run(self, op, d, key=None, *, local=None):
        with closing(sqlite3.connect(self.path, timeout=10)) as c, c:
            c.execute("BEGIN IMMEDIATE")
            raw = c.execute("SELECT data FROM state").fetchone()[0]
            s = json.loads(raw)
            actor = None
            if local:
                actor, binding = local
                if not binding or s["agents"].get(actor, {}).get("local") != binding:
                    raise PermissionError("Agent moved")
            elif key is not None:
                actor = s["keys"].get(digest(key))
                if not actor and op == "pair":
                    actor = next(
                        (
                            aid
                            for aid, t in s.get("tickets", {}).items()
                            if t["hash"] == digest(key) and t["expires"] > time.time()
                        ),
                        None,
                    )
                    if actor:
                        a = s["agents"][actor]
                        check(
                            not any(
                                j["state"] == "running" and j["agent"] == actor
                                for j in s["jobs"].values()
                            ),
                            "Active assignments must finish first",
                        )
                        for name in ("installed", "update", "update_seen"):
                            a.pop(name, None)
                        a.pop("control", None)
                        a.pop("local", None)
                        s["tickets"].pop(actor)
                        s["keys"] = {k: v for k, v in s["keys"].items() if v != actor}
                        new_key = token()
                        s["keys"][digest(new_key)] = actor
                        a.update(
                            machine=field(d, "machine"),
                            os=field(d, "os"),
                            seen=0,
                            ready=[],
                            engines=[],
                            matched=False,
                        )
                        event(s, "Runtime paired on " + a["machine"], agent=actor)
                        c.execute("UPDATE state SET data=?", (json.dumps(s),))
                        return dict(key=new_key, agent=actor, **engine(a))
                if not actor:
                    raise PermissionError("Invalid pairing key")
            expire(s)
            answer = self.transition(s, actor, op, d)
            value = json.dumps(s)
            if value != raw:
                c.execute("UPDATE state SET data=?", (value,))
            return answer
