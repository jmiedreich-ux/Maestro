"""Ordered journal delivery and bounded live streaming on paired Maestro links."""
import asyncio
import base64
from collections import deque
from dataclasses import asdict, replace
import json
from tempfile import SpooledTemporaryFile

from .base import Event

FRAME = 4 << 20
BATCH = 256 << 10
DELTA = {"text.delta", "thinking.delta", "output.delta"}


def packed(obj):
    # Match network.transport.Link.send, including non-ASCII escapes.
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode()


class Sender:
    """All writes on this connection go through a single prioritized pump."""
    def __init__(self, link):
        self.link = link
        self.control = asyncio.Queue(16)
        self.live = deque(maxlen=8)
        self.ready = asyncio.Event()
        self.space = asyncio.Event()
        self.stream_lock = asyncio.Lock()
        self.closed = False
        self.batch = 0

    async def send(self, frame, *, live=False, supersedes=None):
        if self.closed:
            raise ConnectionError("Peer disconnected")
        if len(packed(frame)) > FRAME:
            raise ValueError("Packet exceeds the peer frame limit")
        if live:
            if len(self.live) == self.live.maxlen:
                return False
            self.live.append(frame)
            self.ready.set()
            return True
        while self.control.full() and not self.closed:
            self.space.clear()
            await self.space.wait()
        if self.closed:
            raise ConnectionError("Peer disconnected")
        # A completed item must never be followed by a stale partial sentence.
        # Only drop previews that would otherwise be overtaken on this link.
        if self.live:
            self.live = remaining_previews(self.live, supersedes or frame)
        done = asyncio.get_running_loop().create_future()
        self.control.put_nowait((frame, done))
        self.ready.set()
        await done
        return True

    async def run(self):
        try:
            while True:
                await self.ready.wait()
                if self.control.empty():
                    frame, done = self.live.popleft(), None
                else:
                    frame, done = self.control.get_nowait()
                self.space.set()
                if not self.live and self.control.empty():
                    self.ready.clear()
                try:
                    if "events" in frame:
                        self.batch += 1
                        frame["batch"] = self.batch
                    await self.link.send(frame)
                except BaseException:
                    if done and not done.done():
                        done.set_exception(ConnectionError("Peer disconnected"))
                    raise
                else:
                    if done and not done.done():
                        done.set_result(None)
        finally:
            self.closed = True
            self.space.set()
            while not self.control.empty():
                _, done = self.control.get_nowait()
                if not done.done():
                    done.set_exception(ConnectionError("Peer disconnected"))


def is_live(frame):
    rows = frame.get("stream")
    return bool(rows) and all(isinstance(r, dict) and r.get("type") in DELTA
                              and not r.get("data", {}).get("replace") for r in rows)


def remaining_previews(queue, saved):
    """Cull only older deltas replaced in this subscription, session and turn."""
    key = "stream" if "stream" in saved else "events"
    rows = saved.get(key)
    if not rows:
        return queue
    cutoffs = {}
    for row in rows:
        typ, data = row["type"], row["data"]
        if typ in ("turn.completed", "turn.stopped", "turn.failed"):
            item, channel = None, None
        elif typ == "item.completed":
            item, channel = row["item"], None
        elif typ == "item.started" and data.get("discard_item"):
            item, channel = data["discard_item"], None
        elif typ in DELTA and data.get("replace"):
            item, channel = row["item"], typ
        else:
            continue
        target = (row["session"], row["turn"], item, channel)
        cutoffs[target] = max(cutoffs.get(target, 0), row["seq"])
    if not cutoffs:
        return queue

    def keep(row):
        sid, turn, item = row["session"], row["turn"], row["item"]
        return row["seq"] > max(cutoffs.get((sid, turn, None, None), 0),
                                cutoffs.get((sid, turn, item, None), 0),
                                cutoffs.get((sid, turn, item, row["type"]), 0))

    retained = deque(maxlen=queue.maxlen)
    for frame in queue:
        if key not in frame or saved.get("subscription") != frame.get("subscription"):
            retained.append(frame)
        elif previews := [row for row in frame[key] if keep(row)]:
            retained.append({**frame, key: previews})
    return retained


def fragments(raw):
    # Base64 keeps the escaped size predictable even for diffs or images.
    chunk = 190 * 1024
    for part, offset in enumerate(range(0, len(raw), chunk)):
        data = base64.b64encode(raw[offset:offset + chunk]).decode("ascii")
        yield {"part": part, "last": offset + chunk >= len(raw), "data": data}


async def response(sender, rid, data):
    """Keep single-frame responses compatible with existing paired nodes."""
    packet = {"id": rid, "response": data}
    raw = packed(packet)
    if len(raw) <= FRAME:
        await sender.send(packet)
        return
    for fragment in fragments(raw):
        await sender.send({"id": rid, "response_fragment": fragment})


async def stream(sender, frame):
    live = is_live(frame)
    raw = packed(frame)
    if len(raw) < BATCH:
        sent = await sender.send(frame, live=live)
        if live:
            await asyncio.sleep(0)
        return sent
    async with sender.stream_lock:
        for fragment in fragments(raw):
            await sender.send({"stream_fragment": fragment}, supersedes=frame if not fragment["part"] else None)
    return True


class Fragments:
    def __init__(self):
        self.parts = 0
        self.file = None

    def close(self):
        if self.file:
            self.file.close()
        self.file = None
        self.parts = 0

    def join(self, part):
        if (not isinstance(part, dict) or type(part.get("last")) is not bool
                or not isinstance(part.get("data"), str) or not part["data"]
                or type(part.get("part")) is not int or part["part"] != self.parts):
            raise ValueError("Out-of-order fragment")
        if not self.file:
            self.file = SpooledTemporaryFile(max_size=FRAME)
        self.file.write(base64.b64decode(part["data"], validate=True))
        self.parts += 1
        if part["last"]:
            try:
                self.file.seek(0)
                return json.load(self.file)
            finally:
                self.close()


class Response(Fragments):
    """Collect one pending request, with a timeout measured from last progress."""
    def __init__(self, rid):
        super().__init__()
        self.rid = rid
        self.timeout = asyncio.timeout(20)

    def receive(self, packet):
        if packet.get("id") != self.rid:
            raise ValueError("Wrong response id")
        if "response_fragment" not in packet:
            if self.parts or ("response" in packet) == ("error" in packet):
                raise ValueError("Invalid response")
            return packet
        if set(packet) != {"id", "response_fragment"} or len(packed(packet)) >= BATCH:
            raise ValueError("Invalid response fragment")
        part = packet["response_fragment"]
        result = self.join(part)
        if not part["last"]:
            if not self.timeout.expired():
                self.timeout.reschedule(asyncio.get_running_loop().time() + 20)
            return None
        if (not isinstance(result, dict) or set(result) != {"id", "response"}
                or result["id"] != self.rid):
            raise ValueError("Invalid reassembled response")
        return result


class Receiver(Fragments):
    """Reassemble a large saved item before exposing it to persistence or ack."""
    number = 0

    def receive(self, packet):
        if len(packed(packet)) >= BATCH or not isinstance(packet["events"], list):
            raise ValueError("Invalid event batch")
        if type(packet.get("batch")) is not int or packet["batch"] <= self.number:
            raise ValueError("Out-of-order batch")
        self.number = packet["batch"]
        rows = packet["events"]
        if "fragment" in packet:
            if rows:
                raise ValueError("Event mixed with a fragment")
            row = self.join(packet["fragment"])
            if row is None:
                return []
            rows = [row]
        elif self.file and not all(row.get("type") in DELTA for row in rows):
            raise ValueError("Unfinished event")
        events = [Event(**row) for row in rows]
        for e in events:
            if (e.v != 1 or type(e.seq) is not int or e.seq <= 0 or not e.session
                    or not all(isinstance(x, str) for x in (e.type, e.session, e.room, e.turn, e.item))
                    or not isinstance(e.data, dict)):
                raise ValueError("Invalid event")
        return events


def acknowledgements(events):
    ack = {}
    for event in events:
        if event.type not in DELTA and event.type != "item.started":
            ack[event.session] = max(ack.get(event.session, 0), event.seq)
    return ack


def acknowledge(manager, ack):
    for session, seq in ack.items():
        row = manager.db.execute("SELECT seq FROM bindings WHERE id=?", (session,)).fetchone()
        if not row or type(seq) is not int or not 0 < seq <= row[0]:
            raise ValueError("Invalid acknowledgement")
        manager.acknowledge(session, seq)


async def batches(manager):
    """Replay saved rows first, then consume new events in host sequence order."""
    watermark = dict(manager.db.execute("SELECT id,seq FROM bindings"))
    batch, size = [], 0
    for session, last in watermark.items():
        for event in manager.pending(session):
            if event.seq > last:
                break
            length = len(packed(asdict(event))) + 1
            if batch and size + length >= BATCH - 128:
                yield batch
                batch, size = [], 0
            batch.append(event)
            size += length
    if batch:
        yield batch

    queue = manager.events
    pending = None
    loop = asyncio.get_running_loop()
    while True:
        event = pending or await queue.get()
        pending = None
        if event.seq <= watermark.get(event.session, 0):
            continue
        if event.type in DELTA:
            deadline = loop.time() + .05
            size = len(event.data["text"].encode())
            while size < 4096 and loop.time() < deadline:
                try:
                    async with asyncio.timeout_at(deadline):
                        nxt = await queue.get()
                except TimeoutError:
                    break
                if ((nxt.session, nxt.turn, nxt.item, nxt.type) !=
                        (event.session, event.turn, event.item, event.type)):
                    pending = nxt
                    break
                length = len(nxt.data["text"].encode())
                if size + length > 4096:
                    pending = nxt
                    break
                size += length
                event = replace(nxt, data=dict(nxt.data, text=event.data["text"] + nxt.data["text"]))
            yield [event]
        else:
            batch = [event]
            size = len(packed(asdict(event))) + 1
            while size < BATCH - 128 and not queue.empty():
                nxt = queue.get_nowait()
                if nxt.seq <= watermark.get(nxt.session, 0):
                    continue
                size += len(packed(asdict(nxt))) + 1
                if nxt.type in DELTA or size >= BATCH - 128:
                    pending = nxt
                    break
                batch.append(nxt)
            yield batch


async def local(manager, events, peer_id="local"):
    """Deliver local events directly to the same durable hub callback."""
    async for batch in batches(manager):
        ack = await events(peer_id, batch)
        acknowledge(manager, acknowledgements(batch) if ack is None else ack)


async def publish(manager, sender):
    async for batch in batches(manager):
        rows = [asdict(event) for event in batch]
        live = batch[0].type in DELTA
        if len(rows) == 1 and len(raw := packed(rows[0])) >= BATCH - 128:
            if live:
                continue
            for fragment in fragments(raw):
                await sender.send({"events": [], "fragment": fragment},
                                  supersedes={"events": rows} if not fragment["part"] else None)
        else:
            await sender.send({"events": rows}, live=live)
            if live:
                await asyncio.sleep(0)
