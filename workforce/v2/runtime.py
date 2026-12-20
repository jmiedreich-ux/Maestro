"""Owner chat delivery, durable session records and subscription fan-out."""
import asyncio
from dataclasses import asdict
import hashlib
import tempfile
import logging
from pathlib import Path
import re
import time

from .base import SessionSpec, instructions
from .manager import Manager
from .codex import Codex
from .store import Store
from . import worktrees
import uuid

LOG = logging.getLogger("maestro.sessions")


async def maintain(hub):
    from network.operations import backup
    while True:
        try:
            await asyncio.to_thread(backup, hub)
            hub.sessions.manager.files.expire()
        except Exception:
            LOG.exception("Workspace backup or cleanup failed")
            await asyncio.sleep(3600)
        else:
            await asyncio.sleep(86400)


def available(a):
    return bool(a.get("local") and a.get("enabled") and a.get("runtime") in ("Codex CLI", "Claude Code CLI")
                and a.get("control", {}).get("mode") == "running")


def transition(s, op, d):
    from network import conversations as c, machines, agent_files, topics
    import model
    if op == "v2_artifact":
        from network import governance, operations
        job = s["jobs"][d["job"]]
        project = s["projects"][job["project"]]
        plan = operations.book(s)["plans"][job["assignment"]]
        if (job["agent"] != d["agent"] or job.get("session_id") != d["session"] or
                project["status"] != "active" or governance.protected(project) or
                not governance.scoped_writer(s,plan,job)):
            raise PermissionError("This session has no write grant for that assignment.")
        spec = dict(repo=governance.project_repo(project), paths=job["paths"])
        if "artifact" in d:
            if d["grant"] != spec:
                raise PermissionError("Grant changed before delivery.")
            job["artifact"] = d["artifact"]
            plan.pop("merge",None)
        return spec
    if op == "v2_pending":
        return [(room, m["id"], m["target"], m["v2_delivery"] == "retry")
                for room, messages in c.book(s)["rooms"].items() for m in messages
                if m.get("v2_delivery") and m.get("status") in ("waiting", "delivering", "answering")]
    room = d["room"]
    kind, p, _ = c.scope(s, room)
    rows = c.book(s)["rooms"].setdefault(room, [])
    if op == "v2_post":
        if any(v.get("turn_id") == d["turn"] and v.get("session_id") == d["session"] for v in rows):
            return
        row = c.append(s, room, d["agent_id"], d["text"])
        row.update(turn_id=d["turn"], session_id=d["session"], mention=True)
        for msg in rows:
            if msg["id"] in d["message_ids"]:
                msg["status"] = "answered"
                row.update(reply_to=msg["id"], parent=msg["parent"])
        return
    if op == "v2_status":
        for msg in rows:
            if msg["id"] in d["ids"] and msg.get("status") in ("waiting", "answering", "delivering"):
                msg.update(status=d["status"], failure=d.get("failure", ""))
        return
    if op != "v2_input":
        raise ValueError("Unknown session operation")
    c.scope(s, room, True)
    restoring = d.get("restore")
    msg = None if restoring else next(v for v in rows if v["id"] == d["id"])
    aid = restoring or msg.get("target")
    a = s["agents"].get(aid, {})
    if not aid or (not restoring and msg.get("status") != "waiting"):
        return
    if kind != "dm" or not available(a):
        if msg:
            msg.update(status="failed", failure="This participant is unavailable in live chat.")
        return
    route = model.engine(a)
    model.require_model(s, route)
    # The local session host runs in this process, independent of the V1 worker heartbeat.
    model.validate_host(dict(a["control"], seen=time.time(), **d.get("capabilities", {})), route)
    options = machines.settings_for(s, aid, route["runtime"])
    provider = "claude" if route["runtime"] == "Claude Code CLI" else "codex"
    if provider == "claude":
        options.setdefault("permission", "auto")
    else:
        options.setdefault("approval", "on-request" if options.get("sandbox") == "read-only" else "review")
    from network import governance
    repo = governance.project_repo(p) if p and p.get("repo") else ""
    readonly = bool(p and governance.protected(p))
    grants = sorted({path for j in s["jobs"].values()
                     if p and j["project"] == p["id"] and j["agent"] == aid
                     and j.get("state") in ("queued","running") for path in j.get("paths",[])})
    if readonly:
        if provider == "claude":
            options["permission"] = "plan"
        else:
            options.update(sandbox="read-only", approval="on-request", network="off")
    docs = agent_files.context(s, aid, p["id"] if p else "")
    team = [s["agents"][k] for k in p["team"]] if p else [a]
    intro = instructions(a["name"], a["role"], p["name"] if p else "private workspace",
                         p["goal"] if p else "", team, docs["Role.md"], (p or {}).get("rules", ""),
                         docs["Memory.md"], docs.get("Leader Rules.md", ""))
    if repo:
        intro += "\nApproved delivery paths: " + (", ".join(grants) if grants and not readonly else "none")
    info = dict(agent=aid, name=a["name"], repo=repo, readonly=readonly, provider=provider, model=route["model"], effort=route["level"], instructions=intro,
                options=options, project=(p or {}).get("id", ""))
    if restoring:
        return info
    msg["status"] = "delivering"
    history = [(x["id"], "the owner" if x["author"] == "captain" else topics.label(s, x["author"]),
                x["at"], x["text"]) for x in rows[:rows.index(msg)] if not x.get("system")]
    return dict(info, text=msg["text"], history=history)


def labelled(author, at, text):
    safe = re.sub(r"(?m)^(?=\[From )", "    ", text)
    return f"[From {author}, {time.strftime('%I:%M %p', time.localtime(at))}]\n{safe}"


class Runtime:
    def __init__(self, hub, factory=None):
        self.hub = hub
        self.native = factory is None
        self.store = Store(hub.home, self.post)
        home = hub.home / "sessions"
        def adapter(spec):
            env = worktrees.environment(spec.author or spec.agent_id, spec.agent_id)
            if spec.provider == "claude":
                from .claude import Claude
                import engines
                return Claude(executable=engines.discover()["Claude Code CLI"], log_dir=home / "logs", env=env)
            import engines
            return Codex(executable=engines.discover()["Codex CLI"],log_dir=home / "logs",env=env)
        self.manager = Manager(home, factory or adapter)
        self.subscribers = {}
        self.partials = {}
        self.steps = {}
        self.by_turn = {}
        self.active = {}
        self.states = {}
        self.tasks = set()
        self.lock = asyncio.Lock()
        self.rooms = {}
        self.network = None

    async def start(self, network):
        self.network = network
        network.events = self.events
        await self.store.recover()
        for sid, in self.manager.db.execute("SELECT id FROM bindings").fetchall():
            pending = list(self.manager.pending(sid))
            if pending:
                ack = await self.events("local", pending)
                if sid in ack:
                    self.manager.acknowledge(sid, ack[sid])
        await self.store.expire_requests("local")
        self.spawn(self.listen())
        specs = {}
        rows = self.manager.db.execute("SELECT * FROM bindings WHERE closed IS NULL").fetchall()
        for row in rows:
            try:
                info = await asyncio.to_thread(self.hub.store.run, "v2_input",
                                               dict(room=row["room"], restore=row["agent"]))
                if info:
                    folder = await asyncio.to_thread(worktrees.verify, self.manager.home, row, info)
                    specs[row["id"]] = self.spec(row["room"], info, row["id"], folder)
            except (KeyError, ValueError):
                LOG.warning("Session no longer available for this participant")
        await self.manager.restore(lambda row: specs.get(row["id"]))
        for room, mid, aid, retry in await asyncio.to_thread(self.hub.store.run, "v2_pending", {}):
            session = self.manager.rooms.get((aid, room))
            previous = self.manager.db.execute(
                """SELECT d.status FROM deliveries d JOIN bindings b ON d.session=b.id
                   WHERE b.agent=? AND b.room=? AND b.closed IS NULL AND d.id=?""",
                (aid, room, mid)).fetchone()
            if previous and not session:
                self.manager.db.execute("""UPDATE deliveries SET status='failed'
                    WHERE session IN (SELECT id FROM bindings WHERE agent=? AND room=? AND closed IS NULL)
                    AND id=? AND status IN ('queued', 'sending', 'sent')""", (aid, room, mid))
                await self.status(room, [mid], "failed", "The session could not resume. Check the agent settings.")
                continue
            if not previous or (retry and previous[0] == "failed"):
                await self.status(room, [mid], "waiting")
                self.spawn(self.deliver(room, mid, retry))
            elif previous[0] == "queued":
                self.spawn(self.resume_queued(session, room, mid))
            elif mid in session.active:
                self.by_turn.setdefault((session.id, session.adapter.turn_id), []).append(mid)
            else:
                # A sent message must never run again automatically. Let the owner
                # retry if the provider did not return a recoverable result.
                self.manager.db.execute("UPDATE deliveries SET status='failed' WHERE session=? AND id=?",
                                        (session.id, mid))
                await self.status(room, [mid], "failed", "The session was interrupted. Check the work before retrying.")

    async def resume_queued(self, session, room, mid):
        try:
            await session.start()
        except Exception:
            self.manager.db.execute(
                "UPDATE deliveries SET status='failed' WHERE session=? AND id=? AND status='queued'",
                (session.id, mid))
            await self.status(room, [mid], "failed", "Unable to restart the provider. Check the saved settings.")

    async def listen(self):
        from .link import local
        while True:
            try:
                await local(self.manager, self.events)
            except Exception:
                LOG.exception("Reconnecting the session journal")
            await asyncio.sleep(1)

    async def prepare(self, room, info, reset=False):
        old = await self.store.current(info["agent"], room)
        if old and old["provider"] != info["provider"]:
            reset = True
        if old and not reset:
            sid = old["id"]
            root = await asyncio.to_thread(worktrees.verify, self.manager.home, old, info)
        else:
            sid = "s_"+uuid.uuid4().hex
            root = None
        if root and info["project"] and root.name != sid:
            raise ValueError("This chat predates session worktrees. Start a new session to keep the original files.")
        current = self.manager.rooms.get((info["agent"], room))
        if (info["project"] or reset) and not (root and current and current.state in ("Working","Waiting on owner")):
            try:
                root = await asyncio.to_thread(worktrees.prepare, self.manager.home, info["project"],
                        info["agent"], sid, info["repo"], readonly=info["readonly"])
            except ValueError:
                from network import delivery
                if (not root or not info["repo"] or not (root/".git").is_file() or
                    Path(worktrees.git(root, "rev-parse","--path-format=absolute","--git-common-dir")).resolve()
                    != delivery.cache(info["repo"]).resolve()):
                    raise
                LOG.warning("Continuing from existing worktree while repository refresh is unavailable")
        spec = self.spec(room, info, sid, root)
        spec.session_id = await self.store.ensure(spec, reset=reset)
        return spec

    def spec(self, room, info, sid="", root=None):
        root = root or self.manager.home / "work" / hashlib.sha256(room.encode()).hexdigest()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        opts = info["options"]
        return SessionSpec(sid, info["agent"], room, host="local", cwd=root, author=info["name"],
                           instructions=info["instructions"], project=info["project"],
                           provider=info["provider"], permission=opts.get("approval") or opts["permission"], options=opts,
                           model=info["model"], effort=info["effort"])

    def spawn(self, awaitable):
        task = asyncio.create_task(awaitable)
        self.tasks.add(task)
        def done(t):
            self.tasks.discard(t)
            if not t.cancelled() and t.exception():
                LOG.error("Session task stopped: %s", type(t.exception()).__name__)
        task.add_done_callback(done)

    async def close(self):
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.manager.close()
        await self.store.close()

    async def post(self, data):
        await asyncio.to_thread(self.hub.store.run, "v2_post", data)
        self.hub.changed()

    async def status(self, room, ids, state, failure=""):
        await asyncio.to_thread(self.hub.store.run, "v2_status",
                                dict(room=room, ids=ids, status=state, failure=failure))
        self.hub.changed()

    async def deliver(self, room, mid, retry=False):
        async with self.rooms.setdefault(room, asyncio.Lock()):
            try:
                capabilities = {}
                if self.native:
                    from network.providers import host_catalog
                    tools = ["Codex CLI", "Claude Code CLI"]
                    capabilities = dict(tools=tools, catalog=await asyncio.to_thread(host_catalog, tools))
                info = await asyncio.to_thread(self.hub.store.run, "v2_input",
                                               dict(room=room, id=mid, capabilities=capabilities))
                if not info:
                    self.hub.changed()
                    return
                current = self.manager.rooms.get((info["agent"], room))
                if current and current.spec.provider != info["provider"]:
                    await current.close()
                spec = await self.prepare(room, info)
                session = self.manager.session(spec)
                await session.options(spec.options)
                await session.configure(spec.model, spec.effort, spec.permission, spec.instructions)
                fresh = not session.spec.provider_session_id
                await session.start()
                await self.store.bind(session.id, session.spec.provider_session_id, session.adapter.instruction_sources)
                text = info["text"]
                if fresh and info["history"] and await self.store.fresh_room(session.id):
                    previous = [labelled(a, at, body) for _, a, at, body in info["history"]]
                    note = ""
                    if len(previous) > 20:
                        with tempfile.NamedTemporaryFile(mode="w", dir=self.manager.home, prefix="history-",
                                                         suffix=".md", encoding="utf8", delete=False) as archive:
                            archive.write("\n\n".join(previous))
                            path = archive.name
                        note = f"Earlier conversation: {path}\n\n"
                    text = note + "\n\n".join(previous[-20:] + [labelled("the owner", time.time(), text)])
                accepted = await session.deliver(text, mid, retry=retry)
                if not accepted and retry:
                    queued = self.manager.db.execute(
                        "SELECT 1 FROM deliveries WHERE session=? AND id=? AND status='queued'",
                        (session.id, mid)).fetchone()
                    if not queued and mid not in session.active:
                        await self.status(room, [mid], "failed", "Check the last result before trying again.")
            except Exception as exc:
                LOG.exception("Delivery failed")
                await self.status(room, [mid], "failed", str(exc)[:320])

    async def capture(self, sid, job, summary, checks=()):
        from network import delivery
        binding = await self.store.lookup(sid)
        if binding["closed"]:
            raise ValueError("This session is closed.")
        data = dict(agent=binding["agent"], session=sid, job=job)
        grant = await asyncio.to_thread(self.hub.store.run, "v2_artifact", data)
        _, _, branch = await asyncio.to_thread(delivery.setup, grant["repo"])
        root = Path(binding["folder"])
        tip = await asyncio.to_thread(worktrees.git, root, "rev-parse", "HEAD")
        artifact = await asyncio.to_thread(delivery.session_artifact, root, grant["repo"], branch,
                                           grant["paths"], summary, list(checks), job)
        if tip != await asyncio.to_thread(worktrees.git,root,"rev-parse","HEAD"):
            raise ValueError("The branch moved during delivery.")
        artifact.update(session=sid, session_tip=tip)
        await asyncio.to_thread(self.hub.store.run, "v2_artifact", dict(data,grant=grant,artifact=artifact))
        return artifact

    async def delivery_complete(self, artifacts, revision):
        for item in artifacts:
            if "session_tip" not in item:
                continue
            await self.store.delivered(item["session"], item["session_tip"])
            binding = await self.store.lookup(item["session"])
            session = self.manager.rooms.get((binding["agent"], binding["room"]))
            if session and session.id == item["session"]:
                await session.deliver("Delivery completed. New head: " + revision,
                                      "delivery-"+revision, "system")

    async def control(self, room, data, device):
        import shlex
        from dataclasses import replace
        async with self.rooms.setdefault(room, asyncio.Lock()):
            sid = data["session"]
            row = await self.store.lookup(sid)
            if row["room"] != room or row["closed"]:
                raise RuntimeError("This session is no longer active.")
            session = self.manager.rooms.get((row["agent"], room))
            if not session or session.id != sid:
                raise RuntimeError("The session host is offline.")
            action = data["action"]
            if action == "decide":
                key = str(data["request"])
                pending = next((r for r in await self.store.requests()
                                if r["session"] == sid and str(r["data"]["id"]) == key
                                and r["turn"] == (data.get("turn") or r["turn"])), None)
                if not pending or key not in session.requests:
                    raise RuntimeError("This request has already been answered or closed.")
                from .decisions import validate
                validate(pending["data"], data["decision"])
                await session.decide(key, data["decision"], device)
            elif action in ("stop", "interrupt"):
                await session.stop(data.get("turn") or "")
                if action == "interrupt":
                    async with asyncio.timeout(30):
                        while session.state in ("Working", "Waiting on owner"):
                            await asyncio.sleep(.05)
            elif action == "compact":
                await session.compact()
            elif action == "retry":
                await session.start()
            elif action == "new":
                await session.close()
                info = await asyncio.to_thread(self.hub.store.run,"v2_input",dict(room=room,restore=row["agent"]))
                spec = await self.prepare(room, info, reset=True)
                new = self.manager.session(spec, reset=True)
                new.transition("Asleep")
                return {"session": new.id}
            elif action == "terminal":
                if not session.spec.provider_session_id:
                    raise ValueError("Start a conversation first.")
                await session.sleep()
                if session.state != "Asleep":
                    raise RuntimeError("Stop or finish the current turn first.")
                import engines
                tools = engines.discover()
                cli = ([tools.get("Codex CLI", "codex"), "resume"] if row["provider"]=="codex"
                       else [tools.get("Claude Code CLI", "claude"), "--resume"])
                return {"command": "cd " + shlex.quote(row["folder"]) + " && " +
                        shlex.join([*cli, session.spec.provider_session_id])}
            else:
                raise ValueError("Unknown session control")
            return {"session": sid}

    async def events(self, peer, events):
        batch = [asdict(e) if not isinstance(e, dict) else e for e in events]
        async with self.lock:
            for sid in {v["session"] for v in batch}:
                binding = await self.store.lookup(sid)
                if binding["host"] != peer or any(e["room"] != binding["room"] for e in batch if e["session"] == sid):
                    raise PermissionError
            for e in batch:
                k = e["session"], e["item"]
                if e["type"] == "item.started":
                    self.steps[k] = e["data"]
                elif e["type"] == "request.opened":
                    params = e["data"].setdefault("params", {})
                    step = self.steps.get(k, {})
                    for name in ("changes", "diff", "command", "cwd"):
                        value = step.get(name) or step.get("item", {}).get(name)
                        if value:
                            params.setdefault(name, value)
                elif e["type"] == "item.completed":
                    self.steps.pop(k, None)
            ack = await self.store.ingest(batch)
            if any(e["type"] in ("request.opened","request.closed") for e in batch):
                self.hub.changed()
            for e in batch:
                key = e["session"], e["item"]
                typ, data = e["type"], e["data"]
                if typ == "session.state":
                    self.states[e["session"]] = e
                if typ == "text.delta":
                    old = self.partials.get(key, {}).get("data", {}).get("text", "")
                    self.partials[key] = dict(e, data=dict(text=old+data["text"], replace=True))
                elif typ == "item.started" and data.get("discard_item"):
                    self.partials.pop((e["session"], data["discard_item"]), None)
                elif typ == "item.completed":
                    self.partials.pop(key, None)
                elif typ == "turn.started":
                    if not data.get("steered") or e["session"] not in self.active:
                        self.active[e["session"]] = e
                    else:
                        self.active[e["session"]]["data"]["message_ids"] = data["message_ids"]
                    self.by_turn[e["session"], e["turn"]] = data["message_ids"]
                    await self.status(e["room"], data["message_ids"], "answering")
                elif typ in ("turn.stopped", "turn.failed", "turn.completed"):
                    self.partials = {k:v for k,v in self.partials.items() if (v["session"], v["turn"]) != (e["session"], e["turn"])}
                    self.active.pop(e["session"], None)
                    ids = self.by_turn.pop((e["session"], e["turn"]), [])
                    await self.status(e["room"], ids, {"turn.completed":"answered", "turn.stopped":"cancelled",
                                      "turn.failed":"failed"}[typ], str(data.get("error") or "")[:320])
            for (pid, key), (token, rooms) in list(self.subscribers.items()):
                if not self.hub.registry.authenticated(pid, token):
                    self.subscribers.pop((pid, key), None)
                    continue
                await self.push(pid, key, [v for v in batch if v["room"] in rooms])
            return ack

    async def push(self, pid, key, rows):
        if not rows:
            return
        try:
            await self.network.stream(pid, dict(subscription=key, stream=rows))
        except Exception:
            LOG.warning("Dropped disconnected browser subscription")
            self.subscribers.pop((pid, key), None)

    async def subscribe(self, pid, token, d):
        key, rooms, after = d["subscription"], d["open"], d.get("after", {})
        if not re.fullmatch("[0-9a-f]{32}", key) or not isinstance(rooms, list) or not isinstance(after, dict):
            raise ValueError("Invalid subscription")
        async with self.lock:
            self.subscribers.pop((pid, key), None)
            if rooms:
                self.subscribers[pid, key] = (token, set(rooms))
                for room in rooms:
                    for e in await self.store.replay(room, after):
                        await self.push(pid, key, [e])
                    meta = [dict(e, data=dict(e["data"], replace=True))
                            for e in (*self.active.values(), *self.states.values()) if e["room"] == room]
                    await self.push(pid, key, meta)
                    await self.push(pid, key, [e for e in self.partials.values() if e["room"] == room])
        return {}
