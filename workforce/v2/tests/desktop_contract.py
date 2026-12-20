"""Run python -m v2.tests.desktop_contract with no live service, provider or account."""
import asyncio
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory

from .. import link
from ..base import SessionSpec
from ..desktop import Bridge, Companion, _proof, _read, _write
from ..manager import Manager


async def rejected(port, token):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        challenge = (await _read(reader))["challenge"]
        await _write(writer, dict(proof=_proof(token, "desktop", challenge)))
        assert await reader.read(1) == b""
    finally:
        writer.close()
        await writer.wait_closed()


async def wait_for(predicate):
    while not predicate():
        await asyncio.sleep(.01)


async def check(root):
    exchange = root / "exchange"
    exchange.mkdir(mode=0o700)
    manager = Manager(root / "desktop", None)
    session = manager.session(SessionSpec("", "adapter", "dm.all.adapter", cwd=root))
    session.transition("Asleep")
    initial, = manager.pending(session.id)

    async def upstream(payload):
        return [event.seq for event in bridge.pending(payload["session"])]

    async def command(payload):
        if payload["op"] == "status":
            return dict(state=session.state, pending=await companion.request(dict(session=session.id)))
        await session.close()
        return session.id

    bridge = Bridge(exchange, upstream)
    companion = Companion(exchange, manager, command)
    await bridge.start()
    try:
        first = json.loads(bridge.path.read_bytes())
        assert bridge.server.sockets[0].getsockname()[0] == "127.0.0.1"
        await rejected(first["port"], secrets.token_urlsafe(32))
        assert not bridge.online.is_set() and json.loads(bridge.path.read_bytes()) == first
        task = asyncio.create_task(companion.run())
        await companion.online.wait()
        await bridge.online.wait()
        assert json.loads(bridge.path.read_bytes())["token"] != first["token"]
        batches = link.batches(bridge)
        assert await anext(batches) == [initial]
        assert await bridge.command({"op": "status"}) == dict(state="Asleep", pending=[initial.seq])
        assert await bridge.command({"op": "close"}) == session.id
        latest, = await anext(batches)
        assert latest.seq > initial.seq and latest.type == "session.state"
        assert list(manager.pending(session.id)) == [initial, latest]
        link.acknowledge(bridge, {session.id: initial.seq})
        await wait_for(lambda: list(manager.pending(session.id)) == [latest])
        await batches.aclose()
        print("PASS loopback authentication, token rotation, commands, upstream and partial acknowledgement")

        # Reconnect with an unacknowledged event. The old token cannot rejoin.
        companion.writer.close()
        await wait_for(lambda: not bridge.online.is_set())
        await rejected(first["port"], first["token"])
        await companion.online.wait()
        await bridge.online.wait()
        assert list(bridge.pending(session.id)) == [latest]
        await bridge.close()
        await wait_for(lambda: not companion.online.is_set())
        assert not bridge.path.exists()
        assert list(manager.pending(session.id)) == [latest]
        # Fresh service process has no cache. Replay must come from the desktop.
        bridge = Bridge(exchange, upstream)
        await bridge.start()
        await bridge.online.wait()
        replay = link.batches(bridge)
        assert await anext(replay) == [latest]
        await replay.aclose()
        link.acknowledge(bridge, {session.id: latest.seq})
        await wait_for(lambda: not list(manager.pending(session.id)))
        assert not list(bridge.pending(session.id))
        print("PASS stale token rejected, companion reconnected, service restart replayed only unacknowledged events")
    finally:
        await companion.close()
        await bridge.close()
        await manager.close()
    assert task.done() and not list(exchange.iterdir())


async def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    with TemporaryDirectory() as folder:
        async with asyncio.timeout(20):
            await check(Path(folder).resolve())


if __name__ == "__main__":
    asyncio.run(main())
