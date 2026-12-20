"""Authenticated Windows service/desktop handoff over a loopback TCP stream."""
import asyncio
from dataclasses import asdict
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import NamedTemporaryFile

from . import link
from .base import Event


def _descriptor(folder):
    folder = Path(folder).absolute()
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError("Missing protected desktop exchange folder.")
    return folder / "desktop-v2.json"


def _proof(token, role, nonce):
    return hmac.digest(token.encode(), (role + ":" + nonce).encode(), "sha256").hex()


async def _read(reader):
    raw = await reader.readuntil(b"\n")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("Invalid desktop packet.")
    return obj


async def _write(writer, packet):
    raw = link.packed(packet)
    if len(raw) > link.FRAME:
        raise ValueError("Desktop packet exceeds the frame limit.")
    writer.write(raw + b"\n")
    await writer.drain()


_DISCONNECT = (OSError, ValueError, TypeError, KeyError, asyncio.IncompleteReadError,
               asyncio.LimitOverrunError, RecursionError)


class _Endpoint:
    def __init__(self, folder, handler):
        self.path = _descriptor(folder)
        self.handler = handler
        self.online = asyncio.Event()
        self.writer = None
        self.calls = {}
        self.rpc_lock = asyncio.Lock()
        self.closed = False

    async def _send_rpc(self, writer, packet):
        raw = link.packed(packet)
        if len(raw) <= link.FRAME:
            await _write(writer, packet)
            return
        if len(raw) > 144 << 20:
            raise ValueError("Desktop source payload exceeds the transfer limit.")
        async with self.rpc_lock:
            try:
                for part in link.fragments(raw):
                    await _write(writer, dict(rpc_fragment=part))
            except BaseException:
                writer.close()
                raise

    async def _call(self, payload, *, timeout):
        if not self.online.is_set() or self.writer is None:
            raise ConnectionError("The desktop link is offline.")
        if len(self.calls) >= 64:
            raise ConnectionError("The desktop request queue is full.")
        key = secrets.token_hex(16)
        future = self.calls[key] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(timeout):
                await self._send_rpc(self.writer, dict(request=payload, id=key))
                reply = await future
            if "error" in reply:
                raise ValueError(reply["error"])
            return reply["result"]
        finally:
            self.calls.pop(key, None)

    async def _respond(self, writer, packet):
        try:
            if self.handler is None:
                raise PermissionError("No upstream handler.")
            result = await self.handler(packet["request"])
            await self._send_rpc(writer, dict(id=packet["id"], result=result))
        except (ValueError, PermissionError) as exc:
            await _write(writer, dict(id=packet["id"], error=str(exc)[:240]))
        except Exception:
            await _write(writer, dict(id=packet["id"], error="Desktop request failed."))

    async def _receive(self, reader, writer, tasks):
        active = set()

        def done(task):
            active.discard(task)
            tasks.discard(task)
            if not task.cancelled() and task.exception():
                writer.close()

        while True:
            packet = await _read(reader)
            if "rpc_fragment" in packet:
                fragment = packet["rpc_fragment"]
                if self.rpc_parts.parts >= 777 or len(link.packed(fragment)) >= link.BATCH:
                    raise ValueError("Invalid desktop source transfer.")
                packet = self.rpc_parts.join(fragment)
                if packet is None:
                    continue
                if not isinstance(packet, dict) or "id" not in packet:
                    raise ValueError("Invalid desktop request.")
            if "request" in packet:
                if len(active) >= 64:
                    raise ValueError("Too many concurrent requests.")
                task = asyncio.create_task(self._respond(writer, packet))
                active.add(task)
                tasks.add(task)
                task.add_done_callback(done)
            elif "id" in packet:
                future = self.calls.get(packet["id"])
                if future is not None and not future.done():
                    future.set_result(packet)
            else:
                await self._frame(packet)

    async def _connected(self, reader, writer):
        self.writer = writer
        self.rpc_parts = link.Fragments()
        self.online.set()
        pump = asyncio.create_task(self._publish(writer))
        tasks = set()
        receive = asyncio.create_task(self._receive(reader, writer, tasks))
        try:
            finished, _ = await asyncio.wait([pump, receive], return_when=asyncio.FIRST_COMPLETED)
            for task in finished:
                task.result()
        finally:
            self.online.clear()
            for future in self.calls.values():
                if not future.done():
                    future.set_exception(ConnectionError("Desktop link disconnected."))
            self.calls.clear()
            pending = [pump, receive, *tasks]
            for task in pending:
                task.cancel()
            writer.close()
            await asyncio.gather(*pending, return_exceptions=True)
            self.rpc_parts.close()
            self.writer = None


class Bridge(_Endpoint):
    """Mesh-facing Manager. Durable storage stays on the companion until the hub acks."""
    def __init__(self, folder, upstream=None):
        super().__init__(folder, upstream)
        self.server = None
        self.clients = set()
        self.events = asyncio.Queue(1024)
        self._acks = {}
        self._wake = asyncio.Event()
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.executescript("""
            CREATE TABLE bindings(id TEXT PRIMARY KEY, seq INTEGER, ack INTEGER DEFAULT 0);
            CREATE TABLE journal(session TEXT, seq INTEGER, event BLOB, PRIMARY KEY(session,seq));
        """)

    def _rotate(self):
        token = secrets.token_urlsafe(32)
        with NamedTemporaryFile("w", encoding="ascii", dir=self.path.parent, delete=False) as out:
            temp = Path(out.name)
            json.dump(dict(port=self.port, token=token), out)
        try:
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)
        self.token = token

    async def start(self):
        if self.server or self.closed:
            raise RuntimeError("Desktop bridge is already started or closed.")
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", 0, limit=link.FRAME)
        self.port = self.server.sockets[0].getsockname()[1]
        try:
            self._rotate()
        except OSError:
            self.server.close()
            await self.server.wait_closed()
            self.server = None
            raise

    async def _accept(self, reader, writer):
        task = asyncio.current_task()
        self.clients.add(task)
        receiver = None
        try:
            if self.writer or self.closed or len(self.clients) > 16:
                return
            nonce = secrets.token_hex(32)
            token = self.token
            async with asyncio.timeout(5):
                await _write(writer, dict(challenge=nonce))
                hello = await _read(reader)
                if (self.writer or token != self.token or
                        not hmac.compare_digest(hello["proof"], _proof(token, "desktop", nonce))):
                    return
                # Claim this connection and invalidate all outstanding handshakes
                # before yielding to the event loop.
                self._rotate()
                self.writer = writer
                await _write(writer, dict(proof=_proof(token, "service", nonce)))
            receiver = self.receiver = link.Receiver()
            await self._connected(reader, writer)
        except _DISCONNECT:
            pass
        finally:
            if self.writer is writer:
                self.writer = None
            if receiver is not None:
                receiver.close()
            writer.close()
            self.clients.discard(task)

    async def command(self, command):
        # A new session can issue a nested source request before it opens.
        return await self._call(command, timeout=240)

    async def _frame(self, packet):
        for event in self.receiver.receive(packet):
            sid, seq = event.session, event.seq
            row = self.db.execute("SELECT seq,ack FROM bindings WHERE id=?", (sid,)).fetchone()
            if row and seq <= row[0]:
                if seq <= row[1]:
                    self._queue_ack(sid, row[1])
                continue
            self.db.execute("INSERT INTO bindings(id,seq) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET seq=excluded.seq",
                            (sid, seq))
            if event.type not in link.DELTA and event.type != "item.started":
                self.db.execute("INSERT INTO journal VALUES(?,?,?)", (sid, seq, link.packed(asdict(event))))
            if event.type not in link.DELTA or not self.events.full():
                try:
                    await self.events.put(event)
                except asyncio.CancelledError:
                    # A disconnected stream will replay any unacknowledged event.
                    self.db.execute("DELETE FROM journal WHERE session=? AND seq=?", (sid, seq))
                    self.db.execute("UPDATE bindings SET seq=? WHERE id=?", (row[0] if row else 0, sid))
                    raise

    def pending(self, session, after=0):
        for raw, in self.db.execute("SELECT event FROM journal WHERE session=? AND seq>? ORDER BY seq",
                                    (session, after)):
            yield Event(**json.loads(raw))

    def acknowledge(self, session, seq):
        self.db.execute("DELETE FROM journal WHERE session=? AND seq<=?", (session, seq))
        self.db.execute("UPDATE bindings SET ack=max(ack,?) WHERE id=?", (seq, session))
        self._queue_ack(session, seq)

    def _queue_ack(self, session, seq):
        self._acks[session] = max(self._acks.get(session, 0), seq)
        self._wake.set()

    async def _publish(self, writer):
        while True:
            await self._wake.wait()
            self._wake.clear()
            batch, self._acks = self._acks, {}
            await _write(writer, dict(ack=batch))

    async def close(self):
        self.closed = True
        if self.server:
            self.server.close()
            tasks = tuple(self.clients)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self.server.wait_closed()
            try:
                if json.loads(self.path.read_bytes())["token"] == self.token:
                    self.path.unlink()
            except (OSError, ValueError, KeyError):
                pass
        self.db.close()


class Companion(_Endpoint):
    """Keep one Manager alive across service restarts and mesh outages."""
    def __init__(self, folder, manager, command):
        super().__init__(folder, command)
        self.manager = manager
        self.runner = None

    async def request(self, payload):
        # Allow the service's 130s HTTP request plus chunk transfer time.
        return await self._call(payload, timeout=180)

    async def _frame(self, packet):
        link.acknowledge(self.manager, packet["ack"])

    async def _publish(self, writer):
        await link.publish(self.manager, self)

    async def send(self, frame, **kwargs):
        self.batch += 1
        await _write(self.writer, dict(frame, batch=self.batch))
        return True

    async def _connect(self):
        if self.path.is_symlink() or self.path.stat().st_size > 1024:
            raise ValueError("Invalid desktop exchange file.")
        info = json.loads(self.path.read_bytes())
        port, token = info["port"], info["token"]
        if type(port) is not int or not 0 < port < 65536 or not isinstance(token, str) or len(token) != 43:
            raise ValueError("Invalid desktop endpoint.")
        reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=link.FRAME)
        try:
            async with asyncio.timeout(5):
                challenge = (await _read(reader))["challenge"]
                await _write(writer, dict(proof=_proof(token, "desktop", challenge)))
                result = await _read(reader)
                if not hmac.compare_digest(result["proof"], _proof(token, "service", challenge)):
                    raise PermissionError("Desktop service unavailable.")
            self.batch = 0
            await self._connected(reader, writer)
        finally:
            writer.close()

    async def run(self):
        self.runner = asyncio.current_task()
        try:
            while not self.closed:
                try:
                    await self._connect()
                except _DISCONNECT:
                    pass
                if not self.closed:
                    # The Manager journal retains all durable events during outages.
                    try:
                        async with asyncio.timeout(1):
                            while True:
                                await self.manager.events.get()
                    except TimeoutError:
                        pass
        finally:
            self.runner = None

    async def close(self):
        self.closed = True
        if self.runner and self.runner is not asyncio.current_task():
            self.runner.cancel()
            await asyncio.gather(self.runner, return_exceptions=True)
