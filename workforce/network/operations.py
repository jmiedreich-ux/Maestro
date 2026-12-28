"""Durable workspace control events. Only short state transitions run inside Store."""

from collections import Counter
import logging, threading, time, sqlite3, contextlib, os
from pathlib import Path
from model import check, uid, approved_catalog
from . import specialists as sp, agent_files, settings_files, leader_preferences, writing_context

VERSION = "2.33.0"
DEFAULTS = dict(
    minutes=0,
    projects=2,
    parallel=3,
    assignments=4,
    effort="high",
    routing=True,
    escalate=True,
    prefer_local=True,
    allowed=[],
)
CAPS = {"minutes":None,"projects":None,"parallel":None,"assignments":None}
EFFORT = ["", "minimal", "low", "medium", "high", "xhigh", "max"]


def book(s):
    return s.setdefault(
        "_operations",
        dict(
            version=1,
            policies={},
            events=[],
            history=[],
            sprints={},
            owners={},
            plans={},
            audit={},
            holds={},
            timers={},
            paused=False,
        ),
    )


def limits(s, pid="", aid=""):
    from . import standards
    if not aid and pid:
        aid = s.get("projects",{}).get(pid,{}).get("lead","")
    return {k:v["value"] for k,v in standards.resolve(s,pid,aid).items()}


def enqueue(s, kind, ref="", priority=5, delay=0):
    b = book(s)
    if not any(x["kind"] == kind and x["ref"] == ref for x in b["events"]):
        b["events"].append(
            dict(
                id=uid(),
                kind=kind,
                ref=ref,
                priority=priority,
                due=time.time() + delay,
                attempts=0,
            )
        )


def log(s, kind, detail, pid=""):
    hist = book(s)["history"]
    hist.append(dict(at=time.time(), kind=kind, detail=detail[:350], project=pid))
    del hist[:-250]


def tick(s, lib):
    from . import governance as g

    b = book(s)
    now = time.time()
    from . import handbooks

    if any(a.get("version") != handbooks.VERSION for a in b.get("audit", {}).values()):
        b["audit"] = handbooks.audit(s, lib)
    schedule = {
        "Watchdog": 15,
        "Ownership": 300,
        "Context verification": 86400,
        "Backup": 86400,
    }
    if b.get("review_hours"):
        schedule["Engineering review"] = 3600 * b["review_hours"]
    for name, seconds in schedule.items():
        if now >= b["timers"].setdefault(
            name,
            now
            + (
                3
                if name in ("Ownership", "Watchdog", "Context verification")
                else seconds
            ),
        ):
            enqueue(s, name, priority=3 if name == "Watchdog" else 8)
            b["timers"][name] = now + seconds
    event = next(
        iter(
            sorted(
                (
                    e
                    for e in b["events"]
                    if e["due"] <= now
                    and not (b["paused"] and e["kind"] in ("Integrate", "Publish"))
                ),
                key=lambda e: (e["priority"], e["due"]),
            )
        ),
        None,
    )
    if not event:
        return {}
    name, ref = event["kind"], event["ref"]
    if name in ("Integrate", "Publish"):
        b["events"].remove(event)
        log(s,name,"Retired delivery request preserved in history. Verify the revision with Git.")
        return dict(changed=True,pending=True)
    if name == "Backup":
        event.update(due=now + 600, attempts=event["attempts"] + 1)
        return dict(external=event)
    if name == "Watchdog":
        g.watchdog(s)
    elif name == "Ownership":
        from . import settings_files
        if settings_files.options()["automatic_ownership"]:
            g.ownership(s,lib)
    elif name == "Context verification":
        from . import handbooks

        b["audit"] = handbooks.audit(s, lib)
    elif name == "Engineering review":
        for p in s["projects"].values():
            if p["status"] == "active" and p.get("repo"):
                sp.add(s, "dee", p, "Monitoring", "Scheduled engineering review")
    else:
        g.consume(s, lib, name, ref)
    b["events"].remove(event)
    if name != "Watchdog":
        log(s, name, ref or "Completed")
    return dict(changed=name != "Watchdog", pending=True, launch=name == "Ownership")


def finalize(s, d):

    b = book(s)
    e = next((e for e in b["events"] if e["id"] == d["id"]), None)
    if not e:
        return {}
    b["events"].remove(e)
    log(s, e["kind"], d["result"].get("message", "Finished"))
    return {}


def backup(hub):
    home = hub.home
    dest = (
        home.parent.parent / "operations-backups" / time.strftime("%Y%m%d-%H%M%S")
    )
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for file in ("office.db", "library/catalog.db", "v2.db"):
        if file == "v2.db" and not (home / file).is_file():
            continue
        target = dest / Path(file).name
        with (
            contextlib.closing(
                sqlite3.connect((home / file).as_uri() + "?mode=ro", uri=True)
            ) as src,
            contextlib.closing(sqlite3.connect(target)) as out,
        ):
            os.chmod(target, 0o600)
            src.backup(out, pages=256)
            check(
                out.execute("PRAGMA quick_check").fetchone()[0] == "ok",
                "Backup integrity check failed.",
            )
    if agent_files.ROOT.exists():
        import shutil
        shutil.copytree(agent_files.ROOT, dest/"agents", symlinks=True)
    return dict(message="Workspace, agent files and Library backed up")


class Scheduler:
    def __init__(self, hub):
        self.hub = hub
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(
            target=self.loop, name="Maestro orchestration", daemon=True
        )
        self.last = 0
        self.error = ""
        self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join(3)

    def backup(self):
        return backup(self.hub)

    def loop(self):
        from . import maintenance

        while not self.stop.is_set():
            self.wake.clear()
            try:
                maintenance.process_local(self.hub.store)
                result = self.hub.store.run("ops_tick", {})
                self.last = time.time()
                self.error = ""
                if result.get("external"):
                    e = result["external"]
                    try:
                        receipt = self.backup()
                    except Exception as exc:
                        receipt = dict(
                            error=True,
                            message=str(exc)[:600] if isinstance(exc,ValueError) else "Stopped for inspection · " + type(exc).__name__,
                        )
                    self.hub.store.run("ops_final", dict(id=e["id"], result=receipt))
                    self.hub.store.notify()
                    continue
                if result.get("launch"):
                    self.hub.agents.launch()
                if result.get("changed"):
                    self.hub.store.notify()
                    if self.hub.library.team:
                        self.hub.library.team.wake.set()
                if result.get("pending"):
                    continue
            except Exception as exc:
                self.error = type(exc).__name__
                logging.exception("Orchestration tick failed")
            self.wake.wait(3)


def overview(s, lib):
    from . import standards, mission, maintenance
    from . import governance as g

    b = book(s)
    admin = b.get("administrator", "")
    from . import reliability, capacity

    team = getattr(lib, "team", None)
    monitor = getattr(lib, "scheduler", None)
    services = getattr(lib, "services", None)
    status = services.status() if services else {}
    system = settings_files.options()
    try:
        source = settings_files.source_options()
    except (ValueError, OSError, IndexError):
        source = None  # A malformed optional file must not take down the workspace.
    return dict(
        version=VERSION,
        administrator=admin if maintenance.authorized(s, admin) else "",
        show_tools=b.get("show_tools", False),
        services=status,
        system=system,
        source=source,
        advisory_roles=system["advisory_roles"],
        leader_rules={pid:agent_files.rules(s,pid) for pid in s["projects"]},
        leadership=leader_preferences.snapshot(s),
        standards=standards.overview(s), mission=mission.status(),
        writing=writing_context.preference(s),
        revision=b["version"],
        timers={} if services else b["timers"],
        last=max(status["last_audit"], status["last_backup"]) if services else getattr(monitor, "last", 0),
        error=getattr(monitor, "error", ""),
        paused=False if services else b["paused"],
        review_hours=b.get("review_hours", 0),
        health=status["health"] if services else dict(
            scheduler=bool(monitor and monitor.thread.is_alive()),
            specialists=bool(team and team.thread.is_alive()),
            architecture=bool(getattr(lib, "monitor", None) and lib.monitor.is_alive()),
        ),
        pools=team.metrics() if team and hasattr(team, "metrics") else {},
        queue={} if services else dict(Counter(x["kind"] for x in b["events"])),
        events=b["history"][-20:][::-1],
        policies=b["policies"],
        defaults=DEFAULTS,
        caps=CAPS,
        audit=b["audit"],
        owners=b["owners"],
        sprints=reliability.board(s, lib, b),
        plan_versions={pid: g.plan_version(s, pid) for pid in s["projects"]},
        plans=g.visible(s),
        agent_activity={a:True for room,rows in s.get("_talk",{}).get("rooms",{}).items()
                        if room.startswith("channel.") for m in rows if m.get("status")=="answering"
                        for a,state in m.get("deliveries",{}).items() if state=="answering"},
        reviews=[
            dict(
                id=r["id"],
                project=r["project"],
                kind=r["kind"],
                at=r["at"],
                status=r["status"],
            )
            for r in sp.records(s)
            if r["kind"]
            in (
                "Sprint review",
                "Code review",
                "Monitoring",
                "Knowledge audit",
                "Consultation",
            )
            and not r.get("managed_scope")
            and not r.get("parent_review")
            and not r.get("assignment")
            and not r.get("job")
        ],
        staffing={
            pid: capacity.overview(
                s, dict(project=pid, paths=[], created=0, id="", room="")
            )["team"]
            for pid, p in s["projects"].items()
            if p["status"] == "active"
        },
        holds=b["holds"],
    )


def transition(s, lib, op, d):
    from . import governance as g, handbooks

    if op.startswith("ops_maintenance"):
        from . import maintenance
        return maintenance.transition(s, op, d)
    if op in ("ops_issue_next", "ops_issue_current", "ops_issue_receipt"):
        from . import issue_sync
        return issue_sync.transition(s, op, d)
    if op.startswith("ops_issue_"):
        from . import issue_work

        if op == "ops_issue_check":
            return issue_work.validate(s, d)
        if op == "ops_issue_move":
            return issue_work.schedule(s, d["request"], d["issues"])
        if op == "ops_issue_undo":
            return issue_work.undo(s, d)
        raise ValueError("Unknown issue action.")
    if op == "ops_audit":
        book(s)["audit"] = handbooks.audit(s, lib)
        return {}
    if op == "ops_tick":
        return tick(s, lib)
    if op == "ops_final":
        return finalize(s, d)
    if op == "ops_context":
        if d.get("view") in ("inventory","passages","standards"):
            from . import guidance, standards
            if d["view"]=="standards":
                return standards.preview(s, d.get("project",""),d.get("agent",""))
            return guidance.inspect(s,lib,d)
        if d.get("view") == "session":
            from v2.base import settings_preview

            return settings_preview(s, d.get("agent"), d.get("project", ""), d.get("preferences"), lib)
        if d.get("view") == "role":
            from model import ROLES

            check(d.get("role") in ROLES, "Choose a role.")
            return {"text": handbooks.ROLES.get(d["role"], d["role"])}
        return handbooks.inspect(s, lib, d)
    if op == "ops_snapshot":
        return overview(s, lib)
    if op == "ops_writing_context":
        return writing_context.snapshot(s, lib, d.get("scope"))
    if op == "ops_writing_model":
        return writing_context.save(s, d)
    if op == "ops_action":
        b = book(s)
        act = d.get("action")
        pid = d.get("project", "")
        check(not pid or pid in s["projects"], "Unknown project.")
        if act == "chat_display":
            check(not pid and type(d.get("show_tools")) is bool, "Choose a workspace display setting.")
            b["show_tools"] = d["show_tools"]
            return {}
        if act in ("document","save_document"):
            return settings_files.document(s,d)
        if act=="machine_update":
            from . import machine_update
            return machine_update.request(s,d)
        if act=="runtime_settings":
            from . import machines
            return machines.runtime_save(s,d)
        if act in ("inheritance","agent_override"):
            from . import standards
            return standards.save(s,d)
        if act == "classify":
            from . import guidance
            return guidance.save(s,lib,d)
        if act == "leadership":
            leader_preferences.save(s, pid, d)
            log(s, "Leadership preferences", "Captain updated leadership preferences", pid)
            return {}
        if act == "leader_rules":
            check(pid in s["projects"], "Choose a project.")
            return agent_files.save(s,pid,d)
        if act == "verify":
            b["audit"] = handbooks.audit(s, lib)
            return b["audit"]
        if act == "backup":
            enqueue(s, "Backup", priority=2)
        elif act == "policy":
            check(d.get("version") == b["version"], "Refresh settings.")
            cfg = d["settings"]
            check(
                isinstance(cfg, dict) and set(cfg) <= set(DEFAULTS), "Unknown setting."
            )
            for k, v in cfg.items():
                if k in CAPS:
                    check(
                        type(v) == int
                        and v>=0,
                        "Check " + k,
                    )
                elif k == "effort":
                    check(v in EFFORT, "Choose maximum effort.")
                elif k == "allowed":
                    check(
                        isinstance(v, list)
                        and all(isinstance(i, str) and len(i) < 130 for i in v),
                        "Choose available models.",
                    )
                    available = {
                        mid
                        for agent in s["agents"].values()
                        for entry in approved_catalog(
                            s, agent.get("control", {}).get("catalog", {})
                        ).values()
                        for mid in entry["models"]
                    }
                    check(
                        set(v) - set(limits(s, pid)["allowed"]) <= available,
                        "Only add approved models reported by a machine.",
                    )
                else:
                    check(type(v) == bool, "Invalid policy value.")
            from . import standards
            standards.validate_change(s,pid,cfg)
            b["policies"][pid] = cfg
            b["version"] += 1
            settings_files.sync_execution(s,pid)
        elif act == "schedule":
            hours = d["hours"]
            check(type(hours) == int and 0 <= hours <= 720, "Choose 0–720 hours.")
            b["review_hours"] = hours
            b["timers"].pop("Engineering review", None)
        elif act == "pause":
            b["paused"] = bool(d["paused"])
        elif act == "engineer":
            return g.engineer(s)
        else:
            return g.action(s, lib, d)
        log(s, act, "Captain updated server operations", pid)
        return {}
    raise ValueError("Unknown operation")


def mount(api, hub):
    from . import writing, issue_work, maintenance

    maintenance.mount(api, hub)
    writing.mount(api, hub)
    issue_work.mount(api, hub)

    @api.get("/system/health", summary="Read Workforce Server service checks and last backup and context check times")
    def system_health():
        # Project conversations must never receive the workspace operations snapshot.
        services = getattr(hub.library, "services", None)
        status = services.status() if services else {}
        checks = status.get("health", {})
        return dict(version=VERSION, checked_at=time.time(),
                    status=("unknown" if not checks else "healthy" if all(checks.values()) else "degraded"),
                    services=checks, library_enabled=status.get("library_enabled"),
                    last_backup=status.get("last_backup") or None,
                    last_context_check=status.get("last_audit") or None)

    @api.get("/operations")
    def status():
        return hub.store.run("ops_snapshot", {})

    @api.post("/operations/document")
    def document(d: dict):
        return hub.store.run("ops_action",dict(action="document",key=d.get("key","System")))

    @api.post("/operations/context")
    def context(d: dict):
        return hub.store.run("ops_context", d)

    @api.post("/operations")
    def action(d: dict):
        services = getattr(hub.library, "services", None)
        if services and d.get("action") == "backup":
            return services.backup()
        if services and d.get("action") in ("pause", "schedule"):
            raise ValueError("Refresh Maestro. The Leader manages work in conversation.")
        try:
            result = hub.store.run("ops_action", d)
        except (TypeError, KeyError, IndexError):
            raise ValueError("Check the operation fields.")
        if d.get("action") == "engineer" and hub.agents:
            hub.agents.launch()
        if getattr(hub.library, "scheduler", None):
            hub.library.scheduler.wake.set()
        hub.changed()
        return result
