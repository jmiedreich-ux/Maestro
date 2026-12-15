"""Bounded request/response protocol over authenticated data channels."""

import asyncio
import logging
import secrets
import time
from pathlib import Path

from .identity import private_write, secret
from .transport import rendezvous

LOG = logging.getLogger("maestro.network")


class Endpoint:
    def __init__(self, lib, broker, ice=(), relay=False):
        self.lib, self.broker, self.ice, self.relay = lib, broker, ice, relay

    async def connect(self, key, side):
        return await rendezvous(self.lib, self.broker, key, side, self.ice, self.relay)


class Network:
    def __init__(self, hub, endpoint):
        self.hub, self.endpoint = hub, endpoint
        self.tasks = {}
        self.links = {}
        self.revision = 0

        def change():
            self.revision += 1

        hub.changed = change

    async def serve(self):
        try:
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

    async def exchange(self, pid, link):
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
                if not self.hub.registry.get(pid):
                    return
                if "ping" in request:
                    await link.send({"pong": True})
                else:
                    rid = request["id"]
                    try:
                        data = await self.hub.handle(pid, request["request"])
                        if not self.hub.registry.get(pid):
                            return
                        await link.send(dict(id=rid, response=data))
                    except PermissionError:
                        await link.send(dict(id=rid, error="Permission denied"))
                    except (ValueError, KeyError, TypeError) as e:
                        await link.send(dict(id=rid, error=str(e)[:180]))
            if revision != self.revision:
                revision = self.revision
                await link.send({"changed": revision})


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
    def __init__(self, endpoint, device):
        self.endpoint = endpoint
        self.device = device
        self.link = None
        self.pending = {}
        self.online = asyncio.Event()
        self.change = lambda: None

    async def serve(self):
        delay = 1
        while True:
            try:
                self.link = await self.endpoint.connect(self.device["secret"], "node")
                delay = 1
                self.online.set()
                self.change()
                last = ping = time.monotonic()
                while True:
                    try:
                        packet = await asyncio.wait_for(self.link.receive(), 1)
                    except TimeoutError:
                        if time.monotonic() - last > 28:
                            raise ConnectionError
                    else:
                        last = time.monotonic()
                        if "changed" in packet:
                            self.change()
                        if "id" in packet:
                            f = self.pending.get(packet["id"])
                            if f and not f.done():
                                f.set_result(packet)
                    if time.monotonic() - ping > 7:
                        await self.link.send({"ping": True})
                        ping = time.monotonic()
            except Exception as e:
                LOG.info("Link unavailable (%s)", type(e).__name__)
            finally:
                self.online.clear()
                if self.link:
                    self.link.close()
                self.link = None
                for f in list(self.pending.values()):
                    if not f.done():
                        f.set_exception(
                            ConnectionError(
                                "Connection lost. Verify the result before retrying."
                            )
                        )
                self.change()
            await asyncio.sleep(delay)
            delay = min(15, delay * 2)

    async def request(self, message):
        if len(self.pending) >= 64:
            raise ConnectionError("Queue full")
        await asyncio.wait_for(self.online.wait(), 5)
        link = self.link
        if not link:
            raise ConnectionError
        rid = secrets.token_hex(10)
        f = self.pending[rid] = asyncio.get_running_loop().create_future()
        try:
            await link.send(dict(id=rid, request=message))
            result = await asyncio.wait_for(f, 20)
            if "error" in result:
                raise ValueError(result["error"])
            return result["response"]
        finally:
            self.pending.pop(rid, None)
