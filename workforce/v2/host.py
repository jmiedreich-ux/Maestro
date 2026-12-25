"""Persistent paired machine host. All repository bytes travel through the hub."""
import asyncio
import base64
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import shlex
import tempfile
import time

import engines
from . import decisions, team_tools, worktrees, versions
from .base import SessionSpec
from .manager import Manager
from .worktrees import component, git


def _valid_sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("Expected a pinned revision.")
    return value


def _source(home, sid, repo, source):
    """Import a verified Git bundle into a private bare cache, never the live branch."""
    head = _valid_sha(source["base"])
    branch, ref = source["branch"], source["ref"]
    if (source["repository"] != repo or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo)
            or not re.fullmatch("refs/maestro/export/[0-9a-f]{32}", ref)):
        raise ValueError("Unexpected source bundle.")
    raw = base64.b64decode(source["bundle"], validate=True)
    if hashlib.sha256(raw).hexdigest() != source["sha256"]:
        raise ValueError("The source transfer was incomplete.")
    cache = home / "repositories" / component(sid)
    if cache.resolve() != cache:
        raise ValueError("Unsafe repository path.")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not (cache / "HEAD").exists():
        git(cache, "init", "--bare")
    if os.name == "nt":
        git(cache, "config", "--local", "core.longpaths", "true")
    git(cache, "check-ref-format", "refs/heads/" + branch)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        path = Path(tmp) / "source.bundle"
        path.write_bytes(raw)
        git(cache, "bundle", "verify", str(path))
        if git(cache, "bundle", "list-heads", str(path)) != head + " " + ref:
            raise ValueError("Unexpected source revision.")
        git(cache, "fetch", "--no-tags", str(path), ref + ":refs/remotes/origin/" + branch)
    return cache, head, branch


def _checkout(home, sid, info, source):
    project = component(info["project"] or "private")
    tree = home / "work" / project / component(sid)
    repo = info["repo"]
    if tree.resolve() != tree:
        raise ValueError("Unsafe session path.")
    if repo and tree.exists():
        cache = home / "repositories" / sid
        if (cache.resolve() != cache or not (tree / ".git").is_file() or
                Path(git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve() != cache
                or Path(git(tree, "rev-parse", "--show-toplevel")).resolve() != tree
                or git(tree, "remote", "get-url", "origin") != "https://github.com/" + repo + ".git"
                or git(tree, "remote", "get-url", "--push", "origin") != worktrees.BLOCKED):
            raise ValueError("Session repository changed. Start a new session.")
        if source:
            if source.get("current"):
                ref = "refs/remotes/origin/" + source["branch"]
                git(cache, "check-ref-format", ref)
                if git(cache, "rev-parse", ref) != _valid_sha(source["base"]):
                    raise ValueError("The project branch changed during refresh.")
            else:
                _, _, branch = _source(home, sid, repo, source)
                git(cache, "config", "maestro.releaseRef", "refs/remotes/origin/" + branch)
        return tree
    if source:
        source = _source(home, sid, repo, source)
    if repo and not source:
        raise ValueError("Missing session repository.")
    return worktrees.prepare(home, info["project"], info["agent"], sid, repo, source=source,
                             readonly=info["readonly"])


def _artifact(tree):
    """Return committed changes only. The hub checks repository identity and revision ancestry."""
    if not (tree / ".git").is_file():
        return None
    if git(tree, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Commit or set aside uncommitted files before reporting done.")
    ref = git(tree, "config", "--get", "maestro.releaseRef")
    git(tree, "check-ref-format", ref)
    tip = _valid_sha(git(tree, "rev-parse", "HEAD"))
    base = _valid_sha(git(tree, "merge-base", ref, tip))
    if tip == base:
        return None
    ref = "refs/maestro/export/" + secrets.token_hex(16)
    # Git for Windows can overflow GIT_DIR when pack-objects inherits the
    # linked checkout's longer metadata path. Run packing from its bare cache.
    cache = Path(git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    if cache != tree.parents[2] / "repositories" / tree.name:
        raise ValueError("Unexpected session repository.")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "changes.bundle"
        git(cache, "update-ref", ref, tip, "")
        try:
            git(cache, "bundle", "create", str(path), ref, "^" + base)
        finally:
            git(cache, "update-ref", "-d", ref, tip)
        git(cache, "bundle", "verify", str(path))
        if (git(tree, "rev-parse", "HEAD") != tip or git(tree, "status", "--porcelain")
                or git(tree, "bundle", "list-heads", str(path)) != tip + " " + ref):
            raise ValueError("The session changed during export. Review the new tip.")
        raw = path.read_bytes()
    return dict(base=base, tip=tip, ref=ref, bundle=base64.b64encode(raw).decode("ascii"),
                sha256=hashlib.sha256(raw).hexdigest())


class _Manager(Manager):
    # A paired host cannot prove a missing history entry was never accepted.
    requeue_unconfirmed = False

    def __init__(self, *args):
        super().__init__(*args)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS confirmed(session TEXT PRIMARY KEY, turn TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS receipts(session TEXT, message TEXT, turn TEXT, status TEXT,
                                                PRIMARY KEY(session,message));
            CREATE INDEX IF NOT EXISTS receipts_by_turn ON receipts(session,turn);
            CREATE TABLE IF NOT EXISTS outputs(turn TEXT,item TEXT,session TEXT,PRIMARY KEY(turn,item));
        """)
        self.confirmed = dict(self.db.execute("SELECT session,turn FROM confirmed"))
        self.progress = asyncio.Event()

    def save_event(self, event):
        """Keep receipts and output ownership after the hub clears the journal."""
        super().save_event(event)
        if event.type == "turn.started":
            self.db.executemany("INSERT OR REPLACE INTO receipts VALUES(?,?,?,'sent')",
                                [(event.session, mid, event.turn) for mid in event.data["message_ids"]])
        elif event.type in ("turn.completed", "turn.failed", "turn.stopped"):
            state = {"turn.completed": "answered", "turn.failed": "failed", "turn.stopped": "cancelled"}
            self.db.execute("UPDATE receipts SET status=? WHERE session=? AND turn=?",
                            (state[event.type], event.session, event.turn))
        elif event.type == "item.completed" and event.data.get("kind") == "command":
            self.db.execute("INSERT OR REPLACE INTO outputs VALUES(?,?,?)",
                            (event.turn, event.item, event.session))

    def acknowledge(self, session, seq):
        row = self.db.execute("""SELECT json_extract(event,'$.turn') FROM journal
                WHERE session=? AND seq<=? AND json_extract(event,'$.type')='turn.started'
                ORDER BY seq DESC LIMIT 1""", (session, seq)).fetchone()
        if row:
            # Write first. A crash before deletion merely replays the same sequence.
            self.db.execute("INSERT OR REPLACE INTO confirmed VALUES(?,?)", (session, row[0]))
            self.confirmed[session] = row[0]
        super().acknowledge(session, seq)
        self.progress.set()

    async def wait_started(self, session, turn):
        async with asyncio.timeout(60):
            while self.confirmed.get(session.id) != turn:
                self.progress.clear()
                if not session.adapter or session.adapter.turn_id != turn:
                    raise ValueError("This turn has ended.")
                await self.progress.wait()


class Host:
    def __init__(self, home, upstream, factory=None, catalog=None):
        self.home = Path(home).resolve()
        self.upstream = upstream
        self.manager = _Manager(self.home, factory or self._adapter)
        self.tools = team_tools.Server(self.manager, self.invoke)
        self.locks = {}
        self.restoring = set()
        self.recovery = None
        self.login = versions.ProviderLogin()
        self.catalog = catalog or worktrees.details
        self.catalog_time = 0

    def _adapter(self, spec):
        env = worktrees.environment(spec.author or spec.agent_id, spec.agent_id)
        tools = engines.discover()
        if spec.provider=="qwen":
            from .qwen import Qwen
            return Qwen(tools["Qwen CLI"],self.home/"logs",env)
        if spec.provider == "claude":
            from .claude import Claude
            return Claude(tools["Claude Code CLI"], self.home / "logs", env)
        if spec.provider != "codex":
            raise ValueError("Unsupported session provider.")
        from .codex import Codex
        return Codex(tools["Codex CLI"], self.home / "logs", env)

    async def _spec(self, sid, room, info, restore=False):
        root = self.home / "work" / component(info["project"] or "private") / component(sid)
        if restore and not root.is_dir():
            raise ValueError("The session checkout is missing.")
        source = None
        if info["repo"] and not restore:
            known = ref = ""
            if root.exists():
                await asyncio.to_thread(_checkout, self.home, sid, info, None)
                try:
                    ref = await asyncio.to_thread(git, root, "config", "--get", "maestro.releaseRef")
                    await asyncio.to_thread(git, root, "check-ref-format", ref)
                    known = await asyncio.to_thread(git, root, "rev-parse", "--verify", ref)
                except ValueError:
                    known = ref = ""  # First refresh of an older checkout.
            try:
                source = await self.upstream(dict(action="source", session=sid, known=known, ref=ref))
            except PermissionError:
                raise
            except (ValueError, OSError):
                if not root.exists():
                    raise
                info = dict(info, instructions=info["instructions"] +
                            "\nSource refresh failed. Verify the current project branch before editing.")
        cwd = await asyncio.to_thread(_checkout, self.home, sid, info, source)
        context = await asyncio.to_thread(worktrees.source_context, cwd) if info["repo"] else ""
        if os.environ.get("MAESTRO_SESSION_SERVICE")=="1":
            context += ("\nYou run under the Windows Runtime account. Use your current working folder. "
                        "Older paths in conversation history may refer to the former desktop profile. "
                        "Coding, builds and headless checks are independent of desktop availability. "
                        "Use desktop_status before interactive checks. An available display alone "
                        "does not verify keyboard or screen reader behavior.")
        opts = info["options"]
        spec = SessionSpec(sid, info["agent"], room, host="paired", cwd=cwd, author=info["name"],
                           idle_minutes=info.get("idle_minutes"),
                           instructions=info["instructions"] + context, project=info["project"],
                           provider=info["provider"], permission=opts.get("approval") or opts["permission"],
                           options=opts, model=info["model"], effort=info["effort"],api_tools=info.get("api_tools",[]))
        return self.tools.attach(spec)

    async def start(self):
        await self.tools.start()
        self.restoring = {sid for sid, in self.manager.db.execute("SELECT id FROM bindings WHERE closed IS NULL")}
        await self._restore()
        if self.restoring:
            self.recovery = asyncio.create_task(self._retry_restore())

    async def _retry_restore(self):
        delay = 1
        while self.restoring:
            await asyncio.sleep(delay)
            await self._restore()
            delay = min(delay * 2, 60)

    async def _restore(self):
        for sid in tuple(self.restoring):
            try:
                answer = await self.upstream(dict(action="restore", session=sid))
            except PermissionError:
                self.restoring.discard(sid)
                continue
            except (OSError, ValueError, RuntimeError):
                # Retry transport/office access only, never a provider prompt.
                continue
            async with self.locks.setdefault(sid, asyncio.Lock()):
                try:
                    row = self.manager.db.execute("SELECT * FROM bindings WHERE id=? AND closed IS NULL",
                                                  (sid,)).fetchone()
                    if not row or not answer or (row["agent"], row["room"]) in self.manager.rooms:
                        continue
                    info = answer["info"]
                    if (answer["room"], info["agent"], info["provider"]) != (
                            row["room"], row["agent"], row["provider"]):
                        continue
                    spec = await self._spec(sid, row["room"], info, True)
                    session = self.manager.session(spec)
                    queued = self.manager.db.execute("""SELECT 1 FROM deliveries WHERE session=?
                            AND status='queued' AND NOT EXISTS(SELECT 1 FROM paused WHERE session=?) LIMIT 1""",
                            (sid, sid)).fetchone()
                    if queued or (row["thread"] and row["state"] in ("Working", "Starting", "Waiting on owner")):
                        await session.start()
                    elif session.can_warm():
                        await session.warm()
                    else:
                        session.transition("Asleep")
                except Exception as exc:
                    logging.warning("Paired session recovery stopped (%s)", type(exc).__name__)
                finally:
                    self.restoring.discard(sid)

    async def close(self):
        if self.recovery:
            self.recovery.cancel()
            await asyncio.gather(self.recovery, return_exceptions=True)
        await self.login.close()
        await self.tools.close()
        await self.manager.close()

    async def invoke(self, session, turn, tool, arguments, call_id):
        await self.manager.wait_started(session, turn)
        payload = dict(action="tool", session=session.id, turn=turn, key=call_id, name=tool, args=arguments)
        if tool == "report" and arguments.get("status") == "done" and arguments.get("include_changes"):
            artifact = await asyncio.to_thread(_artifact, session.spec.cwd)
            if artifact:
                payload["artifact"] = artifact
        if not session.adapter or session.adapter.turn_id != turn:
            raise ValueError("The tool's turn has ended.")
        return await self.upstream(payload)

    async def command(self, packet):
        action = packet["action"]
        if action == "provider":
            data = await self.login.command(packet)
            changed = packet["op"] == "status" and data != getattr(self, "provider_states", data)
            if packet["op"] == "status":
                self.provider_states = data
            if changed or data.get("state") == "connected":
                self.catalog_time = 0
                self.manager.refresh_providers = True
            return data
        if action == "catalog":
            if time.monotonic() >= self.catalog_time:
                self.cached = await asyncio.to_thread(self.catalog)
                self.catalog_time = time.monotonic() + 300
            return self.cached
        sid = component(packet["session"])
        if action == "inspect":
            return self.inspect(sid, packet["id"])
        if action == "output":
            turn, item = packet["turn"], packet["item"]
            if not self.manager.db.execute("SELECT 1 FROM outputs WHERE session=? AND turn=? AND item=?",
                                           (sid, turn, item)).fetchone():
                raise ValueError("This output does not belong to the session.")
            return {"text": await asyncio.to_thread(self.manager.files.read, turn, item)}
        if action == "deliver":
            async with self.locks.setdefault(sid, asyncio.Lock()):
                return await self._deliver(packet)
        session = next((s for s in self.manager.rooms.values() if s.id == sid), None)
        if not session:
            raise ValueError("That session is not active on this machine.")
        if action == "delivered":
            revision = _valid_sha(packet["revision"])
            await session.deliver("Delivery completed. New head: " + revision, "delivery-" + revision, "system")
            return {}
        if action == "control":
            return await self._control(session, packet["data"], packet.get("device", "owner"))
        raise ValueError("Unsupported host command.")

    def inspect(self, sid, mid):
        row = self.manager.db.execute("""SELECT b.thread,d.status,r.status FROM bindings b
            LEFT JOIN deliveries d ON b.id=d.session AND d.id=?
            LEFT JOIN receipts r ON b.id=r.session AND r.message=d.id
            WHERE b.id=? AND b.closed IS NULL""", (mid, sid)).fetchone()
        if not row or not row[1]:
            return dict(status="missing", provider_session=row[0] if row else "")
        thread, status, terminal = row
        if status == "sent" and terminal in ("answered", "failed", "cancelled"):
            status = terminal
        elif sid in self.restoring and status not in ("failed", "cancelled"):
            status = "restoring"
        elif status in ("sent", "queued"):
            active = next((s for s in self.manager.rooms.values() if s.id == sid), None)
            if (not active or active.state == "Broken" or
                    (status == "sent" and mid not in active.active)):
                status = "failed"
        return dict(status=status, provider_session=thread)

    async def _deliver(self, packet):
        sid, room, info = packet["session"], packet["room"], packet["info"]
        row = self.manager.db.execute("SELECT * FROM bindings WHERE id=?", (sid,)).fetchone()
        if packet.get("resume") and (not row or not row["thread"]):
            raise ValueError("The original provider session is unavailable on this host.")
        if row and (row["closed"] or row["room"] != room or row["agent"] != info["agent"]
                    or row["provider"] != info["provider"]):
            raise ValueError("This is not the current session for that room.")
        current = self.manager.rooms.get((info["agent"], room))
        if current and current.id != sid:
            raise ValueError("Close the previous session first.")
        spec = await self._spec(sid, room, info)
        session = self.manager.session(spec)
        if session.id != sid:
            raise ValueError("The session binding changed.")
        self.restoring.discard(sid)
        await session.options(spec.options)
        await session.configure(spec.model, spec.effort, spec.permission, spec.instructions)
        await session.start()
        mid = packet["id"]
        retry = packet.get("retry") is True
        if retry and mid not in session.active and self.inspect(sid, mid)["status"] in ("failed", "sending"):
            # Only an explicit retry may reopen a send whose outcome was lost.
            self.manager.db.execute("UPDATE deliveries SET status='failed' WHERE session=? AND id=? AND status IN ('sent','sending')",
                                    (sid, mid))
        await session.deliver(packet["text"], mid, trigger=info.get("trigger", "owner"), retry=retry)
        return dict(provider_session=session.spec.provider_session_id,
                    sources=getattr(session.adapter, "instruction_sources", []))

    async def _control(self, session, data, device):
        action = data["action"]
        if action == "new":
            await session.close()
            self.manager.db.execute("UPDATE bindings SET closed=? WHERE id=?", (time.time(), session.id))
            self.manager.files.sync(self.manager.db)
        elif action == "decide":
            key = str(data["request"])
            if key not in session.requests or (data.get("turn") and data["turn"] != session.adapter.turn_id):
                raise ValueError("That request is no longer open.")
            row = self.manager.db.execute("""SELECT event FROM journal WHERE session=? AND
                    json_extract(event,'$.type')='request.opened' AND json_extract(event,'$.data.id')=?
                    ORDER BY seq DESC LIMIT 1""", (session.id, key)).fetchone()
            if row:
                decisions.validate(json.loads(row[0])["data"], data["decision"])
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
        elif action == "terminal":
            if os.environ.get("MAESTRO_SESSION_SERVICE")=="1":
                raise ValueError("This session belongs to the Runtime account. Continue in Maestro chat.")
            sid = session.spec.provider_session_id
            if not sid:
                raise ValueError("Start a conversation first.")
            await session.sleep()
            if session.state != "Asleep":
                raise ValueError("Finish the current turn first.")
            args = ["claude", "--resume", sid] if session.spec.provider == "claude" else ["codex", "resume", sid]
            if session.spec.provider=="qwen":
                from .qwen import terminal,home_for
                args=terminal(engines.discover()["Qwen CLI"],self.home/"logs",sid,session.spec.model,session.spec.cwd)
            if os.name == "nt":
                quote = lambda v: "'" + str(v).replace("'", "''") + "'"
                if session.spec.provider=="qwen":
                    home=home_for(self.home/"logs",sid)
                    env={"QWEN_HOME":home,"QWEN_RUNTIME_DIR":home/"runtime","OPENAI_API_KEY":"local-only","QWEN_TELEMETRY_ENABLED":"false"}
                    # Use a child process so resuming a session cannot change the user's shell.
                    script="Set-Location -LiteralPath "+quote(session.spec.cwd)+"; "
                    script+="".join("$env:"+k+"="+quote(v)+"; " for k,v in env.items())
                    script+="& "+" ".join(map(quote,args))
                    return {"command":"powershell.exe -NoProfile -Command "+quote(script)}
                return {"command": "Set-Location -LiteralPath " + quote(session.spec.cwd) +
                        "; & " + " ".join(map(quote, args))}
            return {"command": "cd " + shlex.quote(str(session.spec.cwd)) + " && " + shlex.join(args)}
        else:
            raise ValueError("Unknown session control.")
        return {"session": session.id}
