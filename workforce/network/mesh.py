"""Bounded request/response protocol over authenticated data channels."""

import asyncio
import logging
import secrets
import time
from pathlib import Path

from .identity import private_write, secret
from .transport import rendezvous
from v2 import link as streaming

LOG = logging.getLogger("maestro.network")


async def worker_packet(sender, packet):
    raw=streaming.packed(packet)
    if len(raw)<=streaming.FRAME:
        return await sender.send(packet)
    async with sender.stream_lock:
        for part in streaming.fragments(raw):
            await sender.send({"worker_fragment":part})


class Endpoint:
    def __init__(self, lib, broker, ice=(), relay=False):
        self.lib, self.broker, self.ice, self.relay = lib, broker, ice, relay

    async def connect(self, key, side):
        return await rendezvous(self.lib, self.broker, key, side, self.ice, self.relay)


class Network:
    def __init__(self, hub, endpoint, *, events=None):
        self.hub, self.endpoint = hub, endpoint
        self.events = events
        self.senders = {}
        self.commands = {}
        self.tasks = {}
        self.links = {}
        self.revision = 0

        def change():
            self.revision += 1

        hub.changed = change

    async def serve(self):
        # Existing two-console launchers construct Network without a session hook.
        sessions=getattr(self.hub,"sessions",None)
        own_sessions=sessions is not None and sessions.network is None
        try:
            if own_sessions:
                await sessions.start(self)
            while True:
                active = {
                    r["id"]
                    for r in self.hub.registry.peers()
                    if r["status"] in ("active", "pending")
                }
                for pid in active:
                    if pid not in self.tasks or self.tasks[pid].done():
                        self.tasks[pid] = asyncio.create_task(self.accept(pid))
                for pid in set(self.tasks) - active:
                    task = self.tasks.pop(pid)
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                await asyncio.sleep(0.5)
        finally:
            for task in self.tasks.values():
                task.cancel()
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)
            if own_sessions:
                await sessions.close()

    async def accept(self, pid):
        delay = 1
        while record := self.hub.registry.get(pid, True):
            link = None
            try:
                link = await self.endpoint.connect(record["secret"], "hub")
                delay = 1
                if record["status"] == "pending":
                    request = await asyncio.wait_for(link.receive(), 10)
                    self.hub.registry.enroll(pid, record["secret"], request["enroll"])
                    await link.send({"accepted": pid, "role": record["role"]})
                    self.hub.changed()
                    await asyncio.sleep(0.6)
                else:
                    self.links[pid] = link
                    self.hub.online[pid] = link.state
                    self.hub.changed()
                    await self.exchange(pid, link)
            except Exception as e:
                LOG.info("Peer %s disconnected (%s)", pid, type(e).__name__)
            finally:
                if link:
                    link.close()
                if self.links.pop(pid, None):
                    self.hub.online.pop(pid, None)
                    self.hub.changed()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 15)

    def _sender(self, pid, role):
        peer = self.hub.registry.get(pid)
        if not peer or peer["role"] != role:
            raise PermissionError
        if pid not in self.senders:
            raise ConnectionError("Peer is offline")
        return self.senders[pid]

    async def stream(self, pid, frame):
        if set(frame) != {"subscription", "stream"}:
            raise ValueError("Invalid subscription frame")
        return await streaming.stream(self._sender(pid, "console"), frame)

    async def command(self, pid, command):
        sender = self._sender(pid, "worker")
        rid = "c_" + secrets.token_hex(12)
        future = self.commands[pid, rid] = asyncio.get_running_loop().create_future()
        try:
            await worker_packet(sender,{"command":command,"id":rid})
            packet = await future
            if "error" in packet:
                raise ValueError(packet["error"])
            return packet["result"]
        finally:
            self.commands.pop((pid, rid), None)

    async def exchange(self, pid, link):
        sender = self.senders[pid] = streaming.Sender(link)
        receiver = streaming.Receiver()
        receiver.worker_payload=streaming.Fragments()
        try:
            async with asyncio.TaskGroup() as tasks:
                pump = tasks.create_task(sender.run())
                try:
                    await self._receive(pid, link, sender, receiver)
                finally:
                    pump.cancel()
        finally:
            receiver.worker_payload.close()
            receiver.close()
            self.senders.pop(pid, None)
            for (peer, _), future in list(self.commands.items()):
                if peer == pid and not future.done():
                    future.set_exception(ConnectionError("Worker disconnected"))

    async def _receive(self, pid, link, sender, receiver):
        revision = self.revision
        last = time.monotonic()
        while True:
            try:
                request = await asyncio.wait_for(link.receive(), 0.5)
            except TimeoutError:
                if time.monotonic() - last > 35:
                    raise ConnectionError
            else:
                last = time.monotonic()
                peer = self.hub.registry.get(pid)
                if not peer:
                    return
                if "worker_fragment" in request:
                    if peer["role"]!="worker":
                        raise PermissionError
                    request=receiver.worker_payload.join(request["worker_fragment"])
                    if request is None:
                        continue
                if "events" in request:
                    if peer["role"] != "worker" or not self.events:
                        raise PermissionError
                    batch = receiver.receive(request)
                    if batch:
                        ack = await self.events(pid, batch)
                        if ack is None:
                            ack = streaming.acknowledgements(batch)
                        if ack:
                            await sender.send({"ack": ack})
                elif "result" in request:
                    if peer["role"] != "worker":
                        raise PermissionError
                    future = self.commands.get((pid, request["id"]))
                    if future and not future.done():
                        future.set_result(request)
                elif "ping" in request:
                    await sender.send({"pong": True})
                else:
                    rid = request["id"]
                    try:
                        data = await self.hub.handle(pid, request["request"])
                        if not self.hub.registry.get(pid):
                            return
                        await streaming.response(sender, rid, data)
                    except PermissionError:
                        await sender.send(dict(id=rid, error="Permission denied"))
                    except (ValueError, KeyError, TypeError) as e:
                        await sender.send(dict(id=rid, error=str(e)[:180]))
            if revision != self.revision:
                revision = self.revision
                await sender.send({"changed": revision})


async def enroll(endpoint, invite, path):
    import json

    path = Path(path)
    pending = path.with_suffix(".pending")
    if path.exists():
        raise ValueError("Device already paired. Use a new device directory.")
    if pending.exists():
        saved = json.loads(pending.read_text())
        if saved["peer"] != invite["peer"]:
            raise ValueError("Unfinished enrollment for another device")
        try:
            established = await asyncio.wait_for(
                endpoint.connect(saved["secret"], "node"), 10
            )
            established.close()
            pending.replace(path)
            return
        except (TimeoutError, ConnectionError):
            pass
    if invite["broker"] != endpoint.broker:
        raise ValueError("Signaling address mismatch")
    link = await asyncio.wait_for(endpoint.connect(invite["secret"], "node"), 90)
    try:
        device = {k: invite[k] for k in ("broker", "peer", "role")}
        device["secret"] = secret()
        private_write(pending, device)
        await link.send({"enroll": device["secret"]})
        result = await asyncio.wait_for(link.receive(), 10)
        if (
            result.get("accepted") != device["peer"]
            or result.get("role") != device["role"]
        ):
            raise PermissionError
        pending.replace(path)
    finally:
        link.close()


class Node:
    def __init__(self, endpoint, device, *, manager=None, command=None):
        self.endpoint = endpoint
        self.device = device
        self.manager, self.command = manager, command
        self.stream = lambda frame: None
        self.fragments = streaming.Fragments()
        self.sender = None
        self.link = None
        self.pending = {}
        self.online = asyncio.Event()
        self.change = lambda: None

    async def serve(self):
        delay = 0
        while True:
            try:
                # While disconnected, SQLite retains every saved event. Consume
                # the volatile queue so long-running commands cannot fill RAM.
                drain = asyncio.create_task(self._offline()) if self.manager else None
                try:
                    if delay:
                        await asyncio.sleep(delay)
                    self.link = await self.endpoint.connect(self.device["secret"], "node")
                finally:
                    if drain:
                        drain.cancel()
                        await asyncio.gather(drain, return_exceptions=True)
                delay = 0
                self.sender = streaming.Sender(self.link)
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(self.sender.run())
                    if self.manager:
                        tasks.create_task(streaming.publish(self.manager, self.sender))
                    self.online.set()
                    self.change()
                    await self._receive(tasks)
            except Exception as e:
                LOG.info("Link unavailable (%s)", type(e).__name__)
            finally:
                self.online.clear()
                self.fragments.close()
                self.sender = None
                if self.link:
                    self.link.close()
                self.link = None
                for f, response in list(self.pending.values()):
                    response.close()
                    if not f.done():
                        f.set_exception(
                            ConnectionError(
                                "Connection lost. Verify the result before retrying."
                            )
                        )
                self.change()
            delay = max(1, min(15, delay * 2))

    async def _offline(self):
        while True:
            await self.manager.events.get()

    async def _receive(self, tasks):
        last = ping = time.monotonic()
        while True:
            try:
                packet = await asyncio.wait_for(self.link.receive(), 1)
            except TimeoutError:
                if time.monotonic() - last > 28:
                    raise ConnectionError
            else:
                last = time.monotonic()
                if "worker_fragment" in packet:
                    if self.device["role"]!="worker":
                        raise PermissionError
                    packet=self.fragments.join(packet["worker_fragment"])
                    if packet is None:
                        continue
                if "ack" in packet:
                    if self.manager:
                        streaming.acknowledge(self.manager, packet["ack"])
                elif "command" in packet:
                    tasks.create_task(self._dispatch(packet))
                elif "stream_fragment" in packet:
                    frame = self.fragments.join(packet["stream_fragment"])
                    if frame is not None:
                        self.stream(frame)
                elif "stream" in packet:
                    self.stream(packet)
                elif "changed" in packet:
                    self.change()
                elif "id" in packet:
                    request = self.pending.get(packet["id"])
                    if request and not request[0].done():
                        f, response = request
                        try:
                            result = response.receive(packet)
                        except (ValueError, TypeError) as exc:
                            f.set_exception(exc)
                        else:
                            if result is not None:
                                f.set_result(result)
            if time.monotonic() - ping > 7:
                await self.sender.send({"ping": True})
                ping = time.monotonic()

    async def _dispatch(self, packet):
        reply = {"id": packet["id"], "result": None}
        try:
            if self.device["role"] != "worker" or not self.command:
                raise PermissionError("No command handler")
            reply["result"] = await self.command(packet["command"])
            await worker_packet(self.sender,reply)
        except (ValueError, KeyError, TypeError, PermissionError, RuntimeError, OSError) as exc:
            await self.sender.send({"id": packet["id"], "result": None, "error": str(exc)[:180]})

    async def request(self, message):
        if len(self.pending) >= 64:
            raise ConnectionError("Queue full")
        await asyncio.wait_for(self.online.wait(), 5)
        link = self.sender
        if not link:
            raise ConnectionError
        rid = secrets.token_hex(10)
        f = asyncio.get_running_loop().create_future()
        response = streaming.Response(rid)
        self.pending[rid] = f, response
        try:
            async with response.timeout:
                if message.get("op")=="session":
                    response.timeout.reschedule(asyncio.get_running_loop().time()+180)
                    await worker_packet(link,dict(id=rid,request=message))
                else:
                    await link.send(dict(id=rid, request=message))
                result = await f
            if "error" in result:
                raise ValueError(result["error"])
            return result["response"]
        finally:
            self.pending.pop(rid, None)
            response.close()
