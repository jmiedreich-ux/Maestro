"""A single-command private trial on one machine, with no external services."""

import asyncio
import getpass
import json
import os
import webbrowser
from argparse import ArgumentParser
from pathlib import Path

from aiohttp import web

from . import broker, console, control, identity, mesh, transport


def initialize(registry):
    if not registry.configured():
        owner = input("Choose an owner name ").strip()
        password = getpass.getpass("Password (15 or more characters) ")
        if password != getpass.getpass("Confirm password "):
            raise ValueError("Passwords differ")
        registry.set_owner(owner, password)


async def preview(home, port, open_browser, *, background=True):
    os.environ["MAESTRO_LOOPBACK_TEST"] = "1"
    lib = transport.load()
    hub = control.Hub(home / "hub", "ws://127.0.0.1:8790/signal", background=background)
    initialize(hub.registry)
    endpoint = mesh.Endpoint(lib, hub.broker)
    runners = []
    tasks = []

    async def listen(app, listen_port):
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
        await runner.setup()
        runners.append(runner)
        await web.TCPSite(runner, "127.0.0.1", listen_port).start()

    try:
        await listen(broker.application(), 8790)
        if background:
            hub.agents.launch()
        else:
            from v2.runtime import maintain
            tasks.append(asyncio.create_task(maintain(hub)))
        network = mesh.Network(hub, endpoint, events=hub.sessions.events)
        await hub.sessions.start(network)
        tasks.append(asyncio.create_task(network.serve()))
        path = home / "console" / "device.json"
        if not path.exists():
            code = hub.registry.invite("Preview console", "console", 0, hub.broker)
            await mesh.enroll(endpoint, identity.decode_invite(code), path)
        device = json.loads(path.read_text())
        if not hub.registry.get(device["peer"]):
            raise ValueError(
                "The preview console is revoked. Choose a new preview folder."
            )
        node = mesh.Node(endpoint, device)
        tasks.append(asyncio.create_task(node.serve()))
        await asyncio.wait_for(node.online.wait(), 20)
        await listen(console.application(node, port), port)
        mobile = await console.listen_phone(node, home)
        if mobile:
            runners.append(mobile)
        url = f"http://127.0.0.1:{port}/"
        print("Maestro local preview", url, flush=True)
        if open_browser:
            webbrowser.open(url)
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for runner in reversed(runners):
            await runner.cleanup()
        await hub.sessions.close()
        hub.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument(
        "--home", type=Path, default=Path.home() / ".maestro-network" / "preview"
    )
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    if os.name != "nt":
        os.umask(0o077)
    try:
        asyncio.run(
            preview(args.home.expanduser().resolve(), args.port, not args.no_browser)
        )
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, RuntimeError) as e:
        p.exit(1, str(e) + "\n")
