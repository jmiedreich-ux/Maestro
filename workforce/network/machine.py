"""One independently stoppable runtime per assigned identity."""

import asyncio
import json
import logging
import platform
import threading
from pathlib import Path

import relay
import worker

from .identity import private_write


class PeerClient:
    fabric=True
    def __init__(self, node, key):
        self.node, self.key = node, key
        self.loop = asyncio.get_running_loop()

    def call(self, op, **data):
        if self.stop.is_set():
            raise PermissionError("Agent stopped")
        if op=="sync":
            from .providers import host_catalog
            data["catalog"]=host_catalog(data["tools"])
        future = asyncio.run_coroutine_threadsafe(
            self.node.request(dict(op=op, key=self.key, data=data)), self.loop
        )
        try:
            result = future.result(28)
            if op == "sync" and "conversation" in result:
                from .dialogue import respond

                respond(
                    result.pop("conversation"),
                    data["tools"],
                    lambda **reply: self.call("answer", **reply),
                )
            return result
        except TimeoutError:
            future.cancel()
            raise ConnectionError("Peer timeout")


async def supervise(node, home, allow_cli=False):
    running = {}
    home = Path(home) / "agents"
    try:
        while True:
            try:
                await node.online.wait()
                state = await node.request({"op": "offers"})
                members = set(state["members"])
                for offer in state["offers"]:
                    aid = offer["agent"]
                    if not relay.valid_id(aid):
                        continue
                    try:
                        cfg = await node.request(
                            dict(op="accept", os=platform.system(), **offer)
                        )
                    except ValueError:
                        continue
                    if cfg["agent"] != aid:
                        raise PermissionError
                    private_write(home / aid / "agent.json", cfg)
                    members.add(aid)
                    if aid in running:
                        running[aid][0].set()
                for aid, (stop, task) in list(running.items()):
                    if aid not in members:
                        stop.set()
                    if task.done():
                        running.pop(aid)
                        if task.exception():
                            logging.warning(
                                "Agent %s stopped (%s)",
                                aid,
                                type(task.exception()).__name__,
                            )
                for aid in members - running.keys():
                    if not relay.valid_id(aid):
                        continue
                    root = home / aid
                    path = root / "agent.json"
                    if not path.exists():
                        continue
                    cfg = json.loads(path.read_text())
                    for folder in ("work", "messages", "jobs"):
                        (root / folder).mkdir(mode=0o700, exist_ok=True)
                    cfg.update(
                        workspace_root=str(root / "work"),
                        relay_root=str(root / "messages"),
                        shared=str(root / "jobs"),
                        projects={},
                        provision=True,
                        transport="files",
                        service="Maestro Network",
                        managed=allow_cli,
                    )
                    stop = threading.Event()
                    client = PeerClient(node, cfg.pop("key"))
                    running[aid] = (
                        stop,
                        asyncio.create_task(
                            asyncio.to_thread(worker.serve, client, cfg, stop)
                        ),
                    )
            except (ConnectionError, TimeoutError, ValueError):
                pass
            await asyncio.sleep(2)
    finally:
        for stop, _ in running.values():
            stop.set()
        await asyncio.gather(*(t for _, t in running.values()), return_exceptions=True)
