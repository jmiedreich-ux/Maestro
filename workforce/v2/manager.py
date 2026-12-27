"""One live adapter per agent and room. Providers own their transcripts."""
import asyncio
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid

from .base import Event
from .host_files import HostFiles

LATEST = {"usage.updated", "diff.updated", "plan.updated"}


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Manager:
    requeue_unconfirmed = True

    def __init__(self, home, factory, idle_minutes=30):
        self.home = Path(home)
        self.home.mkdir(mode=0o700, exist_ok=True, parents=True)
        self.files = HostFiles(self.home)
        self.factory = factory
        self.idle = idle_minutes * 60
        self.events = asyncio.Queue()
        self.rooms = {}
        # A room binding is a saved return address and provider checkpoint.
        # Only one checkpoint per agent/project may own a live CLI.
        self.project_slots = {}
        self.recovering = set()
        self.warming = set()
        self.db = sqlite3.connect(self.home / "host.db", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS bindings(
          id TEXT PRIMARY KEY,agent TEXT,room TEXT,provider TEXT,host TEXT,folder TEXT,
          thread TEXT DEFAULT '',rules TEXT DEFAULT '',state TEXT DEFAULT 'Asleep',
          seq INTEGER DEFAULT 0,closed REAL,sources TEXT DEFAULT '[]');
        CREATE UNIQUE INDEX IF NOT EXISTS active_room ON bindings(agent,room) WHERE closed IS NULL;
        CREATE TABLE IF NOT EXISTS deliveries(
          session TEXT,id TEXT,text TEXT,trigger TEXT,images TEXT,status TEXT,
          PRIMARY KEY(session,id));
        CREATE TABLE IF NOT EXISTS project_sessions(
          agent TEXT, project TEXT, checkpoint TEXT, PRIMARY KEY(agent,project));
        CREATE TABLE IF NOT EXISTS paused(session TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS journal(
          session TEXT,seq INTEGER,event TEXT,PRIMARY KEY(session,seq));
        """)

        if "sent_at" not in {r[1] for r in self.db.execute("pragma table_info(deliveries)")}:
            self.db.execute("alter table deliveries add column sent_at REAL")
        self.db.execute("CREATE INDEX IF NOT EXISTS last_delivery ON deliveries(session,status,sent_at DESC)")
        self.files.sync(self.db)
        for row in self.db.execute("SELECT id FROM bindings"):
            self.files.journal(self.db, row["id"])

    async def restore(self, resolve):
        """Resolve current settings and tokens on the host, never from an old transcript."""
        tasks = []
        for row in self.db.execute("SELECT * FROM bindings WHERE closed IS NULL").fetchall():
            spec = resolve(dict(row))
            if spec and spec.host == row["host"] and spec.provider == row["provider"]:
                session = self.session(spec)
                if row["state"] in ("Working", "Starting", "Waiting on owner"):
                    tasks.append(session.resume_checkpoint())
                elif session.can_warm():
                    tasks.append(session.warm())
                else:
                    session.transition("Asleep")
        return await asyncio.gather(*tasks, return_exceptions=True)

    def cancel_queued(self,sid,ids):
        self.db.executemany("UPDATE deliveries SET status='cancelled' WHERE session=? AND id=? AND status IN ('queued','sending')",
                            [(sid,mid) for mid in ids])

    def session(self, spec, reset=False):
        key = spec.agent_id, spec.room_id
        row = self.db.execute("SELECT * FROM bindings WHERE agent=? AND room=? AND closed IS NULL", key).fetchone()
        if row and (reset or row["provider"] != spec.provider or row["host"] != spec.host):
            if key in self.rooms:
                raise RuntimeError("Close the current session before replacing it.")
            self.db.execute("UPDATE bindings SET closed=? WHERE id=?", (time.time(), row["id"]))
            row = None
        if not row:
            sid = spec.session_id or "s_" + uuid.uuid4().hex
            self.db.execute("INSERT INTO bindings(id,agent,room,provider,host,folder) VALUES(?,?,?,?,?,?)",
                            (sid, *key, spec.provider, spec.host, str(spec.cwd.resolve())))
            row = self.db.execute("SELECT * FROM bindings WHERE id=?", (sid,)).fetchone()
        if row["folder"] != str(spec.cwd.resolve()):
            raise ValueError("Resume from the original working folder.")
        if key not in self.rooms:
            self.rooms[key] = Session(self, replace(spec, session_id=row["id"],
                                                   provider_session_id=row["thread"]), row)
        room = self.rooms[key]
        if spec.idle_minutes is not None:
            room.set_idle(spec.idle_minutes)
        return room

    def apply_idle(self, policy):
        """Reconcile open rooms without resetting their inactivity clocks."""
        for room in list(self.rooms.values()):
            minutes = policy.get(room.spec.agent_id, policy["default"])
            if room.set_idle(minutes) and room.can_warm():
                task = asyncio.create_task(room.warm())
                self.warming.add(task)
                task.add_done_callback(self.warming.discard)

    def pending(self, session, after=0):
        for row in self.db.execute("SELECT event FROM journal WHERE session=? AND seq>? ORDER BY seq",
                                   (session, after)):
            yield Event(**json.loads(row[0]))

    def save_event(self, event):
        self.db.execute("INSERT INTO journal VALUES(?,?,?)",
                        (event.session, event.seq, json.dumps(asdict(event), ensure_ascii=False)))

    def acknowledge(self, session, seq):
        self.db.execute("DELETE FROM journal WHERE session=? AND seq<=?", (session, seq))
        self.files.journal(self.db, session)

    async def close(self):
        for task in list(self.recovering):
            task.cancel()
        if self.recovering:
            await asyncio.gather(*self.recovering, return_exceptions=True)
        if self.warming:
            await asyncio.gather(*self.warming, return_exceptions=True)
        for room in list(self.rooms.values()):
            await room.close()
        self.db.close()


class Session:
    def __init__(self, manager, spec, row):
        self.manager, self.db, self.spec = manager, manager.db, spec
        self.id, self.seq, self.rules = spec.session_id, row["seq"], row["rules"]
        self.state = "Asleep"
        self.previous = row["state"]
        self.idle_seconds = manager.idle if spec.idle_minutes is None else spec.idle_minutes * 60
        self.idle_since = None
        self.adapter = self.pump = self.timer = None
        self.lock = asyncio.Lock()
        self.active = []
        self.interrupted = False
        self.requests = set()

    def emit(self, event):
        self.seq += 1
        event = replace(event, session=self.id, room=self.spec.room_id, seq=self.seq)
        if event.type in ("output.delta", "item.completed"):
            event = self.manager.files.output(event)
        saved = event.type not in {"text.delta", "thinking.delta", "output.delta", "item.started"}
        if saved:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.execute("UPDATE bindings SET seq=?,state=? WHERE id=?", (self.seq, self.state, self.id))
                if event.type in LATEST:
                    self.db.execute("DELETE FROM journal WHERE session=? AND json_extract(event,'$.type')=? AND json_extract(event,'$.turn')=?",
                                    (self.id, event.type, event.turn))
                self.manager.save_event(event)
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise
            if event.type in LATEST:
                self.manager.files.journal(self.db, self.id)
            else:
                self.manager.files.append(event)
        self.manager.events.put_nowait(event)

    def set_idle(self, minutes):
        if type(minutes) is not int or not 0 <= minutes <= 525600:
            raise ValueError("Invalid session timeout.")
        if self.idle_seconds == minutes * 60:
            return False
        self.spec.idle_minutes = minutes
        self.idle_seconds = minutes * 60
        self.schedule_sleep()
        return True

    def preferred(self):
        if not self.spec.project:
            return True
        key=self.spec.agent_id,self.spec.project
        row=self.db.execute("SELECT checkpoint FROM project_sessions WHERE agent=? AND project=?",key).fetchone()
        if row and self.db.execute("SELECT 1 FROM bindings WHERE id=? AND closed IS NULL",(row[0],)).fetchone():
            return row[0]==self.id
        # Migrate without changing a single old folder, thread, event or message.
        row=self.db.execute("""SELECT b.id FROM bindings b
            LEFT JOIN deliveries d ON d.session=b.id
            WHERE b.agent=? AND b.closed IS NULL AND substr(b.room,instr(b.room,'.')+1,?)=?
            GROUP BY b.id ORDER BY b.state IN ('Working','Starting','Waiting on owner') DESC,
            b.room=? DESC, max(d.sent_at) DESC,b.id LIMIT 1""",
            (key[0],len(key[1])+1,key[1]+".","channel."+key[1]+".general")).fetchone()
        return not row or row[0]==self.id

    async def claim_project(self):
        if not self.spec.project:
            return
        key=self.spec.agent_id,self.spec.project
        slot=self.manager.project_slots
        prior=slot.get(key)
        if prior is not None and prior is not self:
            if prior.lock.locked() or prior.state not in ("Idle","Asleep","Broken"):
                raise RuntimeError("The previous project turn is still running.")
            # Take the lock before yielding to another opener on this host.
            async with prior.lock:
                await prior.detach()
                prior.transition("Asleep")
        slot[key]=self
        self.db.execute("INSERT OR REPLACE INTO project_sessions VALUES (?,?,?)", (*key,self.id))

    def can_warm(self):
        return (self.state == "Asleep" and self.preferred() and not self.idle_seconds and self.spec.provider_session_id
                and self.previous != "Broken" and not self.db.execute(
                    "SELECT 1 FROM paused WHERE session=?", (self.id,)).fetchone())

    async def warm(self):
        # Reconnect an existing thread without sending a new turn or draining its queue.
        async with self.lock:
            if self.manager.rooms.get((self.spec.agent_id, self.spec.room_id)) is self and self.can_warm():
                try:
                    await self.connect()
                except Exception as exc:
                    if self.state != "Broken":
                        self.transition("Broken", str(exc))

    def transition(self, state, reason=""):
        self.state = state
        self.idle_since = asyncio.get_running_loop().time() if state == "Idle" else None
        self.schedule_sleep()
        self.emit(Event("session.state", dict(state=state, reason=reason)))

    def schedule_sleep(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.idle_since is not None and self.idle_seconds:
            handle = asyncio.get_running_loop().call_at(
                self.idle_since + self.idle_seconds, lambda: asyncio.create_task(self.sleep(handle)))
            self.timer = handle

    async def sleep(self, timer=None):
        async with self.lock:
            if timer is not None and timer is not self.timer:
                return
            if self.state == "Idle":
                await self.detach()
                self.transition("Asleep")

    async def detach(self):
        if self.pump and self.pump is not asyncio.current_task():
            self.pump.cancel()
            await asyncio.gather(self.pump, return_exceptions=True)
        self.pump = None
        if self.adapter:
            adapter, self.adapter = self.adapter, None
            await adapter.close()

    async def close(self):
        async with self.lock:
            if self.state in ("Working", "Waiting on owner"):
                raise RuntimeError("Stop or finish this turn first.")
            await self.detach()
            self.transition("Asleep")
            self.manager.rooms.pop((self.spec.agent_id, self.spec.room_id), None)
            key = self.spec.agent_id,self.spec.project
            if self.manager.project_slots.get(key) is self:
                self.manager.project_slots.pop(key)

    def occupied(self):
        prior=self.manager.project_slots.get((self.spec.agent_id,self.spec.project))
        return prior is not None and prior is not self and (prior.lock.locked() or
                    prior.state not in ("Idle","Asleep","Broken"))

    async def resume_checkpoint(self):
        if not self.occupied():
            return await self.start()
        if getattr(self,"recovering",False):
            return
        self.recovering=True
        async def later():
            try:
                while self.occupied():
                    await asyncio.sleep(1)
                if self.manager.rooms.get((self.spec.agent_id,self.spec.room_id)) is self:
                    await self.start()
            finally:
                self.recovering=False
        task=asyncio.create_task(later())
        self.manager.recovering.add(task)
        task.add_done_callback(self.manager.recovering.discard)

    async def start(self):
        async with self.lock:
            await self.connect()
            await self.drain()

    async def connect(self):
        if self.adapter and self.state not in ("Asleep", "Broken"):
            return
        await self.claim_project()
        await self.detach()
        resume = bool(self.spec.provider_session_id)
        self.transition("Starting")
        for attempt in range(3 if resume else 1):
            try:
                self.adapter = self.manager.factory(self.spec)
                if resume:
                    self.spec.never_sent = not self.db.execute(
                        "SELECT 1 FROM deliveries WHERE session=? AND status!='queued' LIMIT 1",
                        (self.id,)).fetchone()
                    sid = await self.adapter.resume(self.spec)
                    if sid != self.spec.provider_session_id:
                        raise RuntimeError("The provider returned another thread.")
                else:
                    sid = await self.adapter.open(self.spec)
                    self.spec.provider_session_id = sid
                    self.rules = fingerprint(self.spec.instructions)
                break
            except Exception as exc:
                await self.detach()
                if not resume or attempt == 2:
                    self.transition("Broken", str(exc))
                    raise
                await asyncio.sleep(attempt + 1)
        sources = getattr(self.adapter, "instruction_sources", [])
        self.db.execute("UPDATE bindings SET thread=?,rules=?,sources=? WHERE id=?",
                        (sid, self.rules, json.dumps(sources), self.id))
        self.manager.files.sync(self.db)
        running = False
        if resume:
            history = self.adapter.history
            last = history[-1] if history else {}
            known = {v.get("clientId") for t in history for v in t.get("items", [])
                     if v.get("type") == "userMessage"}
            for row in self.db.execute("SELECT id FROM deliveries WHERE session=? AND status='sending'", (self.id,)).fetchall():
                provider_id = getattr(self.adapter, "client_id", lambda mid: mid)(row["id"])
                if provider_id in known:
                    self.sent(row["id"])
                else:
                    status = "queued" if self.manager.requeue_unconfirmed and self.spec.provider!="qwen" else "failed"
                    self.db.execute("UPDATE deliveries SET status=? WHERE session=? AND id=?",
                                    (status, self.id, row["id"]))
            running = last.get("status") == "inProgress"
            self.active = [v["clientId"] for v in last.get("items", []) if v.get("clientId")] if running else []
        if resume and self.previous in ("Working", "Waiting on owner", "Broken"):
            history = getattr(self.adapter, "history", [])
            last = history[-1] if history else {}
            self.interrupted = last.get("status") == "interrupted"
            self.emit(Event("notice", dict(level="info", text="Session restarted",
                                           last_status=last.get("status"))))
        self.previous = "Idle"
        self.transition("Working" if running else "Idle")
        self.pump = asyncio.create_task(self.listen(self.adapter))

    async def options(self, values):
        async with self.lock:
            startup = lambda opts: {k:v for k,v in opts.items() if k not in ("approval", "permission")}
            if self.adapter and startup(self.spec.options) != startup(values):
                if self.state in ("Working", "Waiting on owner"):
                    self.next_options = dict(values)
                    return
                await self.detach()
                self.transition("Asleep")
            self.next_options = None
            self.spec.options = dict(values)

    async def configure(self, model=None, effort=None, permission=None, instructions=None):
        async with self.lock:
            if self.state in ("Working", "Waiting on owner"):
                proposed = (model, effort, permission, instructions)
                current = (self.spec.model,self.spec.effort,self.spec.permission,self.spec.instructions)
                self.pending_config = proposed if any(v is not None and v != old
                                                      for v,old in zip(proposed,current)) else None
                return
            self.pending_config = None
            await self.apply_config(model, effort, permission, instructions)

    async def apply_config(self, model, effort, permission, instructions):
        if self.adapter:
            await self.adapter.configure(model, effort, permission)
        if permission is not None:
            field = "approval" if self.spec.provider == "codex" else "permission"
            self.spec.options = dict(self.spec.options, **{field: permission})
        for key, value in (("model", model), ("effort", effort), ("permission", permission),
                           ("instructions", instructions)):
            if value is not None:
                setattr(self.spec, key, value)

    async def deliver(self, text, message_id, trigger="owner", images=(), *, retry=False):
        async with self.lock:
            inserted = self.db.execute("INSERT OR IGNORE INTO deliveries(session,id,text,trigger,images,status) VALUES(?,?,?,?,?,'queued')",
                (self.id, message_id, text, trigger, json.dumps(list(map(str, images)))))
            if not inserted.rowcount:
                if not retry or not self.db.execute(
                    "UPDATE deliveries SET status='queued' WHERE session=? AND id=? AND status='failed'",
                    (self.id, message_id)).rowcount:
                    return False
            if trigger in ("owner","sprint_resume"):
                self.db.execute("DELETE FROM paused WHERE session=?", (self.id,))
            elif self.db.execute("SELECT 1 FROM paused WHERE session=?", (self.id,)).fetchone():
                return True
            await self.connect()
            if (self.state == "Working" and trigger == "owner" and not images and not getattr(self, "next_options", None)
                    and not getattr(self, "pending_config", None)
                    and self.rules == fingerprint(self.spec.instructions)):
                self.db.execute("UPDATE deliveries SET status='sending' WHERE session=? AND id=?", (self.id, message_id))
                if await self.adapter.steer(text, message_id):
                    self.sent(message_id)
                    self.emit(Event("turn.started", dict(message_ids=list(self.active), steered=True,
                                    model=self.adapter.model, effort=self.adapter.effort), turn=self.adapter.turn_id))
                    return True
                self.db.execute("UPDATE deliveries SET status='queued' WHERE session=? AND id=?", (self.id, message_id))
            await self.drain()
            return True

    def sent(self, message_id):
        self.db.execute("UPDATE deliveries SET status='sent',sent_at=? WHERE session=? AND id=?",
                        (time.time(), self.id, message_id))
        self.manager.files.delivered(self.id, message_id)
        self.manager.files.sync(self.db)
        self.active.append(message_id)

    async def drain(self):
        if self.state != "Idle" or self.db.execute("SELECT 1 FROM paused WHERE session=?", (self.id,)).fetchone():
            return
        if getattr(self, "pending_config", None):
            await self.apply_config(*self.pending_config)
            self.pending_config = None
        if getattr(self, "next_options", None):
            self.spec.options, self.next_options = self.next_options, None
            await self.detach()
            self.transition("Asleep")
            await self.connect()
            return await self.drain()
        msg = self.db.execute("SELECT * FROM deliveries WHERE session=? AND status='queued' ORDER BY rowid LIMIT 1",
                              (self.id,)).fetchone()
        if not msg:
            return
        text = msg["text"]
        if self.interrupted and msg["trigger"] == "owner":
            text = "[Maestro: the previous turn was interrupted]\n" + text
        updated = fingerprint(self.spec.instructions)
        if updated != self.rules:
            if self.spec.provider == "codex":
                await self.adapter.inject(self.spec.instructions)
            else:
                text = "[Maestro: project rules updated]\n" + self.spec.instructions + "\n" + text
        self.transition("Working")
        self.db.execute("UPDATE deliveries SET status='sending' WHERE session=? AND id=?", (self.id, msg["id"]))
        try:
            await self.adapter.send(text, msg["id"], [Path(p) for p in json.loads(msg["images"])])
        except Exception as exc:
            from .codex import CodexError
            if isinstance(exc, CodexError):
                self.db.execute("UPDATE deliveries SET status='failed' WHERE session=? AND id=?", (self.id, msg["id"]))
            self.transition("Broken", str(exc))
            raise
        if msg["trigger"] == "owner":
            self.interrupted = False
        self.sent(msg["id"])
        self.rules = updated
        self.db.execute("UPDATE bindings SET rules=? WHERE id=?", (updated, self.id))

    async def compact(self):
        async with self.lock:
            await self.connect()
            if self.state != "Idle":
                raise RuntimeError("Wait for the current turn before compacting.")
            self.transition("Working")
            try:
                await self.adapter.compact()
            except Exception:
                self.transition("Idle")
                raise

    async def cancel_work(self, ids):
        """Cancel only matching deliveries, including ones queued behind an unrelated turn."""
        async with self.lock:
            self.manager.cancel_queued(self.id,ids)
            if not set(ids).intersection(self.active):
                return
            if self.adapter is None:
                raise RuntimeError("Wait for reconnection.")
            await self.adapter.stop()
        async with asyncio.timeout(20):
            while set(ids).intersection(self.active):
                await asyncio.sleep(.05)

    async def stop(self, expected=None):
        async with self.lock:
            if expected is not None and (not expected or not self.adapter or expected != self.adapter.turn_id):
                raise RuntimeError("That turn has already ended.")
            if self.state in ("Working", "Waiting on owner"):
                await self.adapter.stop()
                self.db.execute("INSERT OR IGNORE INTO paused VALUES(?)", (self.id,))

    async def decide(self, request_id, decision, device="owner"):
        async with self.lock:
            if request_id not in self.requests:
                raise ValueError("Request no longer open.")
            await self.adapter.decide(request_id, decision)
            self.requests.remove(request_id)
            # Only the provider receives input values. The journal records the outcome.
            audit = {k:decision[k] for k in ("decision","action","behavior","scope") if k in decision}
            self.emit(Event("request.closed", dict(id=request_id, decision=audit, by="owner", device=device),
                            turn=self.adapter.turn_id))
            if not self.requests:
                self.transition("Working")

    async def listen(self, adapter):
        try:
            async for event in adapter.events():
                async with self.lock:
                    if adapter is not self.adapter:
                        return
                    if event.type == "session.state":
                        if event.data["state"] == "Broken":
                            await self.recover(event.data.get("reason", "Process exited"))
                            return
                        continue
                    if event.type == "turn.started":
                        event.data.update(message_ids=list(self.active), permission=self.adapter.permission)
                    if event.type == "request.opened":
                        self.requests.add(event.data["id"])
                        self.transition("Waiting on owner")
                    if event.type == "request.closed":
                        if event.data["id"] not in self.requests:
                            continue
                        self.requests.remove(event.data["id"])
                        if not self.requests:
                            self.transition("Working")
                    self.emit(event)
                    if event.type in ("turn.completed", "turn.failed", "turn.stopped"):
                        if event.type == "turn.failed":
                            self.db.executemany("UPDATE deliveries SET status='failed' WHERE session=? AND id=?",
                                                [(self.id, mid) for mid in self.active])
                        if event.type == "turn.failed" and event.data.get("failure_kind") in ("auth","rate_limit","quota","context"):
                            self.active.clear()
                            self.end_requests("Provider stopped")
                            self.transition("Broken", str(event.data.get("error")))
                            return
                        self.active.clear()
                        self.end_requests("Turn ended")
                        self.transition("Idle")
                        await self.drain()
            async with self.lock:
                if adapter is self.adapter:
                    await self.recover("Provider disconnected")
        except Exception as exc:
            self.transition("Broken", str(exc))

    def end_requests(self, reason):
        for key in self.requests:
            self.emit(Event("request.closed", dict(id=key, decision=reason, by="system")))
        self.requests.clear()

    async def recover(self, reason):
        self.end_requests("Session restarted")
        if self.active:
            self.emit(Event("turn.stopped", dict(error=reason), turn=getattr(self.adapter, "turn_id", "") or ""))
            self.active.clear()
        self.previous = self.state
        self.transition("Broken", reason)
        await self.connect()
        await self.drain()
