"""Durable hub projection of sequenced host events. Room messages stay in the office."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time
import uuid

from .base import SessionSpec


LATEST = {"plan.updated", "diff.updated", "usage.updated"}
ENDS = {"turn.completed", "turn.stopped", "turn.failed"}
SAVED = LATEST | ENDS | {"session.state", "turn.started", "item.completed", "request.opened",
                         "request.closed", "compacted", "notice"}

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS sessions(
    id TEXT PRIMARY KEY, agent TEXT NOT NULL, room TEXT NOT NULL, project TEXT,
    host TEXT NOT NULL, provider TEXT NOT NULL, provider_session TEXT, folder TEXT,
    branch TEXT, state TEXT NOT NULL, model TEXT, effort TEXT, permission TEXT,
    rules_hash TEXT, seen_message TEXT, last_seq INTEGER NOT NULL DEFAULT 0,
    opened REAL, used REAL, closed REAL);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_session ON sessions(agent,room) WHERE closed IS NULL;
CREATE INDEX IF NOT EXISTS by_room ON sessions(room,opened);
CREATE TABLE IF NOT EXISTS dispatched(session TEXT REFERENCES sessions(id) ON DELETE CASCADE,
    message TEXT,turn TEXT,PRIMARY KEY(session,message));
CREATE TABLE IF NOT EXISTS delivered(session TEXT PRIMARY KEY, revision TEXT);
CREATE TABLE IF NOT EXISTS turns(
    id TEXT PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id),
    provider_turn TEXT, trigger TEXT NOT NULL, messages TEXT NOT NULL, assignment TEXT,
    state TEXT NOT NULL, error TEXT, model TEXT, effort TEXT, input_tokens INTEGER,
    cached_tokens INTEGER, output_tokens INTEGER, started REAL, ended REAL);
CREATE INDEX IF NOT EXISTS turns_by_session ON turns(session,provider_turn);
CREATE TABLE IF NOT EXISTS items(
    session TEXT NOT NULL, seq INTEGER NOT NULL, turn TEXT, item TEXT,
    type TEXT NOT NULL, kind TEXT, at REAL NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY(session,seq));
CREATE INDEX IF NOT EXISTS items_by_turn ON items(turn);
CREATE INDEX IF NOT EXISTS latest ON items(session,turn,type);
CREATE TABLE IF NOT EXISTS requests(
    id TEXT PRIMARY KEY, session TEXT NOT NULL, turn TEXT NOT NULL, kind TEXT NOT NULL,
    shown TEXT NOT NULL, state TEXT NOT NULL, answer TEXT, device TEXT, opened REAL, answered REAL);
CREATE INDEX IF NOT EXISTS open_requests ON requests(session,state);
CREATE TABLE IF NOT EXISTS tool_calls(
    session TEXT NOT NULL, call TEXT NOT NULL, tool TEXT NOT NULL, arguments TEXT NOT NULL,
    result TEXT, at REAL, PRIMARY KEY(session,call));
CREATE TABLE IF NOT EXISTS pending_posts(
    session TEXT NOT NULL, seq INTEGER NOT NULL, PRIMARY KEY(session,seq),
    FOREIGN KEY(session,seq) REFERENCES items(session,seq) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS sources(
    session TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE, files TEXT NOT NULL);
"""


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def unpack(row):
    return dict(v=1, session=row["session"], room=row["room"], agent=row["agent"], seq=row["seq"], at=row["at"],
                turn=row["turn"], item=row["item"], type=row["type"], data=json.loads(row["data"]))


def bounded(data):
    """Keep only the final 64 KiB of terminal output in the hub, even on peer uploads."""
    if data.get("kind") != "command":
        return data
    data = dict(data)
    item = dict(data.get("item") or {})
    size = data.get("output_bytes") or 0
    for source, key in ((item, "aggregatedOutput"), (data, "output")):
        if isinstance(source.get(key), str):
            raw = source[key].encode()
            size = max(size, len(raw))
            source[key] = raw[-65536:].decode("utf8", "ignore")
    if item:
        data["item"] = item
    data["output_bytes"] = size
    return data


class Store:
    """All SQLite access runs on a single worker. No provider or network I/O runs there."""

    def __init__(self, hub_folder, post=None):
        self.path = Path(hub_folder).resolve() / "v2.db"
        self.post = post
        self._writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Maestro V2 store")
        self._db = None
        self._posts = asyncio.Lock()
        self._closed = False

    def _work(self, fn, args):
        if self._db is None:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if self.path.is_symlink():
                raise ValueError("Unsafe hub database path")
            db = sqlite3.connect(self.path, timeout=10)
            try:
                self.path.chmod(0o600)
                db.row_factory = sqlite3.Row
                db.executescript(SCHEMA)
            except BaseException:
                db.close()
                raise
            self._db = db
        with self._db:
            return fn(self._db, *args)

    async def _run(self, fn, *args):
        if self._closed:
            raise RuntimeError("Hub store closed")
        return await asyncio.get_running_loop().run_in_executor(self._writer, self._work, fn, args)

    async def close(self):
        if not self._closed:
            self._closed = True
            try:
                await asyncio.get_running_loop().run_in_executor(
                    self._writer, lambda: self._db.close() if self._db else None)
            finally:
                self._writer.shutdown(wait=False)

    async def remote_turns(self):
        return await self._run(lambda db:[(r[0],r[1],r[2],r[3],json.loads(r[4])) for r in db.execute(
            """SELECT s.id,s.agent,s.room,t.provider_turn,t.messages FROM turns t JOIN sessions s ON s.id=t.session
            WHERE s.closed IS NULL AND s.host!='local' AND t.state='running' ORDER BY t.started""")])

    async def ended_attempts(self):
        return await self._run(lambda db: {tuple(row) for row in db.execute(
            """SELECT s.id,t.provider_turn,s.agent,s.room FROM turns t JOIN sessions s ON s.id=t.session
               WHERE t.ended IS NOT NULL AND t.state IN ('completed','failed','stopped')""")})

    async def was_sent(self,sid,mid):
        return await self._run(lambda db: bool(db.execute(
            "SELECT 1 FROM dispatched WHERE session=? AND message=?",(sid,mid)).fetchone()))

    async def authorize(self,sid,mid):
        def record(db):
            db.execute("INSERT OR REPLACE INTO dispatched VALUES(?,?,NULL)",(sid,mid))
        await self._run(record)

    async def ensure(self, spec: SessionSpec, reset=False):
        return await self._run(self._ensure, spec, reset)

    @staticmethod
    def _ensure(db, spec, reset):
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        row = db.execute("SELECT * FROM sessions WHERE agent=? AND room=? AND closed IS NULL",
                         (spec.agent_id, spec.room_id)).fetchone()
        folder = str(spec.cwd)
        if row and (reset or row["host"] != spec.host or row["provider"] != spec.provider):
            db.execute("UPDATE sessions SET closed=? WHERE id=?", (now, row["id"]))
            row = None
        if row:
            if row["folder"] != folder or row["project"] != spec.project:
                raise ValueError("The existing session belongs to another folder or project.")
            return row["id"]
        sid = spec.session_id
        if sid and db.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone():
            sid = ""
        sid = sid or "s_" + uuid.uuid4().hex
        db.execute("""INSERT INTO sessions(id,agent,room,project,host,provider,provider_session,
                    folder,state,model,effort,permission,rules_hash,opened,used)
                    VALUES(?,?,?,?,?,?,?,?,'Asleep',?,?,?,?,?,?)""",
                   (sid, spec.agent_id, spec.room_id, spec.project, spec.host, spec.provider,
                    spec.provider_session_id if not reset else "", folder, spec.model, spec.effort,
                    spec.permission, hashlib.sha256(spec.instructions.encode()).hexdigest(), now, now))
        return sid

    @staticmethod
    def _session(db, sid):
        row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            raise KeyError("Unknown session")
        return row

    async def worktrees(self):
        def rows(db):
            return [dict(r) for r in db.execute("""SELECT s.*,d.revision AS delivered FROM sessions s
                LEFT JOIN delivered d ON s.id=d.session WHERE s.host='local' AND s.project<>''""")]
        return await self._run(rows)

    async def delivered(self, sid, revision):
        await self._run(lambda db: db.execute("INSERT OR REPLACE INTO delivered VALUES(?,?)", (sid,revision)))

    async def current(self, aid, room):
        def row(db):
            value = db.execute("SELECT * FROM sessions WHERE agent=? AND room=? AND closed IS NULL",
                               (aid,room)).fetchone()
            return dict(value) if value else None
        return await self._run(row)

    async def requests(self):
        def read(db):
            return [dict(session=r["session"], room=r["room"], turn=r["turn"], agent=r["agent"],
                         folder=r["folder"], host=r["host"], data=json.loads(r["shown"]), key=r["id"])
                    for r in db.execute("""SELECT r.*,s.room,s.agent,s.folder,s.host FROM requests r
                         JOIN sessions s ON r.session=s.id WHERE r.state='open' AND s.closed IS NULL
                         ORDER BY r.opened""")]
        return await self._run(read)

    async def expire_requests(self, host):
        def expire(db):
            db.execute("""UPDATE requests SET state='expired',answered=? WHERE state='open'
                       AND session IN (SELECT id FROM sessions WHERE host=?)""", (time.time(), host))
        await self._run(expire)

    async def fresh_room(self, session):
        def check(db):
            r = self._session(db, session)
            return not db.execute("SELECT 1 FROM sessions WHERE room=? AND agent=? AND id<>? LIMIT 1",
                                  (r["room"], r["agent"], session)).fetchone()
        return await self._run(check)

    async def room_for(self, session):
        return (await self._run(self._session, session))["room"]

    async def lookup(self, session):
        def get(db):
            row = self._session(db, session)
            files = db.execute("SELECT files FROM sources WHERE session=?", (session,)).fetchone()
            return dict(row, instruction_sources=json.loads(files[0]) if files else [])
        return await self._run(get)

    async def bind(self, session, provider_session_id, sources=()):
        def apply(db):
            row = self._session(db, session)
            if row["closed"] or not provider_session_id or row["provider_session"] not in (
                    "", None, provider_session_id):
                raise ValueError("Session binding changed")
            db.execute("UPDATE sessions SET provider_session=? WHERE id=?", (provider_session_id, session))
            db.execute("INSERT OR REPLACE INTO sources VALUES(?,?)", (session, encode(sources)))
        await self._run(apply)

    async def delete_project(self, project):
        if not project:
            raise ValueError("Project ID required")
        def remove(db):
            for table in ("turns", "items", "requests", "tool_calls"):
                db.execute(f"DELETE FROM {table} WHERE session IN (SELECT id FROM sessions WHERE project=?)",
                           (project,))
            db.execute("DELETE FROM sessions WHERE project=?", (project,))
        async with self._posts:
            await self._run(remove)

    @staticmethod
    def page_cursor(event):
        # Keep the time even when the source is a replaceable usage/plan entry.
        key = encode([event["at"], event["session"], event["seq"]]).encode()
        return base64.urlsafe_b64encode(key).decode("ascii")

    async def page(self, room, before=None, limit=50, session=None):
        def read(db):
            clauses = ["s.room=?"]
            args = [room]
            if session is not None:
                clauses.append("i.session=?")
                args.append(session)
            if before is not None:
                # The item may already have been replaced by a later plan, diff or usage event.
                try:
                    key = base64.b64decode(before, altchars=b"-_", validate=True)
                    if key.startswith(b"["):
                        at, sid, seq = json.loads(key)
                    else:  # An open tab may still have a session/sequence cursor.
                        sid, seq = key[:-8].decode(), int.from_bytes(key[-8:], "big")
                        at = None
                    if not isinstance(sid,str) or type(seq) is not int or not 0 < seq < 2**63:
                        raise ValueError
                except (ValueError, TypeError):
                    raise ValueError("Invalid history cursor") from None
                anchor = db.execute("SELECT s.opened,i.at FROM sessions s LEFT JOIN items i "
                                    "ON i.session=s.id AND i.seq=? WHERE s.room=? AND s.id=?",
                                    (seq,room,sid)).fetchone()
                if not anchor or (session is not None and sid != session):
                    raise ValueError("Invalid history cursor")
                if at is None:
                    at = anchor["at"] or anchor["opened"]
                if type(at) not in (float,int) or not 0 <= at < 2**63:
                    raise ValueError("Invalid history cursor")
                clauses.append("(i.at,i.session,i.seq) < (?,?,?)")
                args.extend((at, sid, seq))
            sql = ("SELECT i.*,s.room,s.agent FROM items i JOIN sessions s ON i.session=s.id WHERE "
                   + " AND ".join(clauses) + " ORDER BY i.at DESC,i.session DESC,i.seq DESC LIMIT ?")
            rows = db.execute(sql, (*args, int(limit))).fetchall()
            return [unpack(row) for row in reversed(rows)]
        if int(limit) < 1:
            raise ValueError("Page size must be positive")
        return await self._run(read)

    async def replay(self, room, after):
        """Read in session sequence order, independently of other rooms' cursors."""
        def read(db):
            result = []
            for row in db.execute("SELECT id,agent FROM sessions WHERE room=? ORDER BY opened,id", (room,)):
                cursor = int(after.get(row[0], 0))
                result.extend(unpack(e) for e in db.execute(
                    "SELECT *,? AS room,? AS agent FROM items WHERE session=? AND seq>? ORDER BY seq",
                    (room, row[1], row[0], cursor)))
            return result
        return await self._run(read)

    async def owns_output(self, room, turn, item):
        return bool(await self.output_session(room,turn,item))

    async def output_session(self, room, turn, item):
        def check(db):
            rows = db.execute("""SELECT DISTINCT s.room,s.id,s.host FROM items i
                                JOIN sessions s ON s.id=i.session
                                WHERE i.turn=? AND i.item=? AND i.type='item.completed'
                                AND i.kind='command'""", (turn, item))
            matches=list(rows)
            return dict(matches[0]) if len(matches)==1 and matches[0]["room"]==room else None
        return await self._run(check)

    async def ingest(self, events):
        """Commit a host batch before acknowledging. Replays may retry pending room posts."""
        ack = await self._run(self._ingest, events)
        if self.post is not None and ack:
            await self.recover()
        return ack

    def _ingest(self, db, events):
        ack, rooms = {}, {}
        db.execute("BEGIN IMMEDIATE")
        for event in sorted(events, key=lambda e: e["seq"]):
            sid, seq, kind = event["session"], event["seq"], event["type"]
            if sid not in rooms:
                rooms[sid] = self._session(db, sid)
            row = rooms[sid]
            if event["room"] != row["room"] or event.get("v", 1) != 1:
                raise ValueError("Wrong room or protocol version")
            if type(seq) is not int or seq < 1 or not math.isfinite(event["at"]):
                raise ValueError("Invalid event sequence or time")
            if kind not in SAVED:
                continue
            high = ack.setdefault(sid, row["last_seq"])
            if seq <= high:
                continue
            turn, item = event.get("turn", ""), event.get("item", "")
            data, at = event["data"], event["at"]
            if kind == "item.completed":
                data = bounded(data)
            if kind in LATEST:
                db.execute("DELETE FROM items WHERE session=? AND turn=? AND type=?", (sid, turn, kind))
            db.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,?)",
                       (sid, seq, turn, item, kind, data.get("kind"), at, encode(data)))
            if kind == "session.state":
                db.execute("UPDATE sessions SET state=? WHERE id=?", (data["state"], sid))
            elif kind == "turn.started":
                messages = data.get("message_ids", [])
                if row["host"]!="local" and db.execute("SELECT 1 FROM dispatched WHERE session=?",(sid,)).fetchone():
                    for mid in messages:
                        if not db.execute("""UPDATE dispatched SET turn=? WHERE session=? AND message=?
                                          AND (turn IS NULL OR turn=?)""",(turn,sid,mid,turn)).rowcount:
                            raise PermissionError("Message was not dispatched to this session.")
                if data.get("steered"):
                    db.execute("UPDATE turns SET messages=? WHERE session=? AND provider_turn=? AND state='running'",
                               (encode(messages), sid, turn))
                else:
                    # A native identifier need not be unique across providers or hosts.
                    db.execute("""INSERT INTO turns(id,session,provider_turn,trigger,messages,assignment,
                                state,model,effort,started) VALUES(?,?,?,?,?,?,'running',?,?,?)""",
                               (f"{sid}:{seq}", sid, turn, data.get("trigger", "owner"),
                                encode(messages), data.get("assignment"), data.get("model"),
                                data.get("effort"), at))
                if messages:
                    db.execute("UPDATE sessions SET seen_message=? WHERE id=?", (messages[-1], sid))
            elif kind == "usage.updated":
                usage = data.get("tokens")
                values = usage if isinstance(usage, dict) else data
                db.execute("""UPDATE turns SET input_tokens=COALESCE(?,input_tokens),
                           cached_tokens=COALESCE(?,cached_tokens),output_tokens=COALESCE(?,output_tokens)
                           WHERE provider_turn=? AND session=? AND state='running'""",
                           (values.get("input_tokens", values.get("inputTokens")),
                            values.get("cached_tokens", values.get("cachedInputTokens")),
                            values.get("output_tokens", values.get("outputTokens")), turn, sid))
            elif kind == "request.opened":
                # Native RPC IDs are only unique during a process lifetime.
                request_kind = {
                    "item/commandExecution/requestApproval": "command",
                    "item/fileChange/requestApproval": "edit",
                    "item/permissions/requestApproval": "access",
                    "mcpServer/elicitation/request": "tool",
                    "item/tool/requestUserInput": "question",
                }.get(data.get("method"), data.get("kind", "question"))
                db.execute("""INSERT INTO requests(id,session,turn,kind,shown,state,opened)
                           VALUES(?,?,?,?,?,'open',?)""",
                           (f"{sid}:{seq}", sid, turn, request_kind,
                            encode(data), at))
            elif kind == "request.closed":
                status = "answered" if "decision" in data and data.get("by") != "system" else "expired"
                db.execute("""UPDATE requests SET state=?,answer=?,device=?,answered=?
                           WHERE session=? AND state='open' AND json_extract(shown,'$.id')=?""",
                           (status, encode(data.get("decision")), data.get("device", data.get("by")), at, sid, data["id"]))
            elif kind in ENDS:
                error = data.get("error")
                db.execute("""UPDATE requests SET state='expired',answered=? WHERE session=? AND turn=?
                              AND state='open'""", (at, sid, turn))
                db.execute("UPDATE turns SET state=?,error=?,ended=? WHERE provider_turn=? AND session=? AND state='running'",
                           (kind.split(".")[1], encode(error) if error else None, at, turn, sid))
                if kind == "turn.completed":
                    db.execute("""INSERT OR IGNORE INTO pending_posts
                        SELECT session,seq FROM items WHERE session=? AND turn=? AND type='item.completed'
                        AND kind='text' ORDER BY seq DESC LIMIT 1""", (sid, turn))
            db.execute("UPDATE sessions SET last_seq=?,used=? WHERE id=?", (seq, at, sid))
            ack[sid] = seq
        return ack

    @staticmethod
    def _next(db):
        row = db.execute("""SELECT i.*,s.room,s.agent,t.messages FROM pending_posts p
            JOIN items i ON i.session=p.session AND i.seq=p.seq
            JOIN sessions s ON s.id=p.session
            LEFT JOIN turns t ON i.turn=t.provider_turn AND t.session=p.session
            ORDER BY p.rowid LIMIT 1""").fetchone()
        if not row:
            return None
        event = unpack(row)
        data = event["data"]
        item = data.get("item") or {}
        return dict(event, agent_id=row["agent"], message_ids=json.loads(row["messages"] or "[]"),
                    text=data.get("text") or item.get("text", ""))

    async def recover(self):
        """Post after commit. The office deduplicates on (session,seq) across crash windows."""
        if self.post is None:
            return
        async with self._posts:
            while event := await self._run(self._next):
                if event["text"]:
                    await self.post(event)
                await self._run(self._posted, event["session"], event["seq"])

    @staticmethod
    def _posted(db, session, seq):
        db.execute("DELETE FROM pending_posts WHERE session=? AND seq=?", (session, seq))

    async def record_call(self, session, call, tool, arguments, result=None):
        """Reserve an idempotency key or save its result. Reusing a key cannot replace a result."""
        def save(db):
            self._session(db, session)
            payload = encode(arguments)
            inserted = db.execute("INSERT OR IGNORE INTO tool_calls VALUES(?,?,?,?,NULL,?)",
                                  (session, call, tool, payload, time.time())).rowcount
            row = db.execute("SELECT * FROM tool_calls WHERE session=? AND call=?", (session, call)).fetchone()
            if row["tool"] != tool or json.loads(row["arguments"]) != arguments:
                raise ValueError("Tool call ID was reused with different input")
            if row["result"] is not None:
                return False, json.loads(row["result"])
            if result is not None:
                db.execute("UPDATE tool_calls SET result=? WHERE session=? AND call=?",
                           (encode(result), session, call))
            return bool(inserted), result
        return await self._run(save)
