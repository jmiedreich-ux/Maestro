"""Run from workforce with python -m network --help."""

import argparse
import asyncio
import getpass
import json
import logging
import os
import webbrowser
from pathlib import Path

from aiohttp import web

from . import console, control, identity, machine, mesh, transport


def endpoint(args, broker):
    ice = json.loads(os.environ.pop("MAESTRO_ICE_SERVERS", "[]"))
    if not isinstance(ice, list) or not all(
        isinstance(x, str)
        and x.startswith(("turn:", "stun:"))
        and not any(c.isspace() for c in x)
        for x in ice
    ):
        raise ValueError(
            "Set MAESTRO_ICE_SERVERS to a JSON array of STUN or TURN URLs."
        )
    if args.relay_only and not any(x.startswith("turn:") for x in ice):
        raise ValueError("Relay mode requires TURN")
    return mesh.Endpoint(
        transport.load(), transport.check_url(broker), ice, args.relay_only
    )


async def run(args):
    home = args.home.expanduser().resolve()
    device = home / "device.json"
    if args.command == "join":
        invite = identity.decode_invite(
            getpass.getpass("Machine invitation (hidden) ").strip()
        )
        await mesh.enroll(endpoint(args, invite["broker"]), invite, device)
        print("Paired as", invite["role"])
        return
    if args.command == "node":
        info = json.loads(device.read_text())
        node = mesh.Node(endpoint(args, info["broker"]), info)
        if info["role"] == "worker":
            print("Worker starting", flush=True)
            async with asyncio.TaskGroup() as group:
                group.create_task(node.serve())
                group.create_task(machine.supervise(node, home, args.allow_cli))
        else:
            runner = web.AppRunner(
                console.application(node, args.port),
                access_log=None,
                shutdown_timeout=2,
            )
            await runner.setup()
            mobile = None
            try:
                await web.TCPSite(runner, "127.0.0.1", args.port).start()
                mobile = await console.listen_phone(node, home)
                url = f"http://127.0.0.1:{args.port}/"
                print("Console", url, flush=True)
                if not args.no_browser:
                    webbrowser.open(url)
                await node.serve()
            finally:
                if mobile:
                    await mobile.cleanup()
                await runner.cleanup()
        return
    registry = identity.Registry(home)
    if args.command in ("init", "reset-owner"):
        if args.command == "init" and registry.configured():
            raise ValueError(
                "Owner already exists. Use reset-owner to replace credentials."
            )
        name = input("Owner name ").strip()
        password = getpass.getpass("Password (15 or more characters) ")
        if password != getpass.getpass("Confirm password "):
            raise ValueError("Passwords differ")
        registry.set_owner(name, password)
        print("Owner saved. Previous sessions ended.")
        return
    if not registry.configured():
        raise ValueError("Run init first.")
    if args.command == "invite":
        print(
            registry.invite(
                args.name, args.role, args.hours, transport.check_url(args.broker)
            )
        )
    elif args.command == "list":
        for row in registry.peers():
            print(row["id"], row["name"], row["role"], row["status"])
    elif args.command == "revoke":
        registry.revoke(args.peer)
        registry.record(args.peer, "local revoke", "revoked")
    else:
        end = endpoint(args, args.broker)
        hub = control.Hub(home, args.broker)
        try:
            hub.agents.launch()
            print("Maestro hub started", flush=True)
            network = mesh.Network(hub, end, events=hub.sessions.events)
            await hub.sessions.start(network)
            await network.serve()
        finally:
            await hub.sessions.close()
            hub.close()


def main():
    if os.name != "nt":
        os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="command", required=True)
    for cmd in (
        "init",
        "reset-owner",
        "invite",
        "list",
        "revoke",
        "hub",
        "join",
        "node",
    ):
        c = cmds.add_parser(cmd)
        c.add_argument(
            "--home",
            type=Path,
            default=Path.home()
            / ".maestro-network"
            / ("node" if cmd in ("join", "node") else "hub"),
        )
        if cmd in ("hub", "invite"):
            c.add_argument(
                "--broker",
                default=os.environ.get("MAESTRO_BROKER", "ws://127.0.0.1:8790/signal"),
            )
        if cmd in ("hub", "join", "node"):
            c.add_argument("--relay-only", action="store_true")
        if cmd == "invite":
            c.add_argument("--role", choices=("console", "worker"), required=True)
            c.add_argument("--name", required=True)
            c.add_argument("--hours", type=int, default=0)
        if cmd == "revoke":
            c.add_argument("peer")
        if cmd == "node":
            c.add_argument(
                "--allow-cli",
                action="store_true",
                help="Allow managed CLI execution under this OS account",
            )
            c.add_argument("--no-browser", action="store_true")
            c.add_argument("--port", type=int, default=8787)
    logging.getLogger("maestro.network").setLevel(logging.INFO)
    logging.basicConfig(level=logging.WARNING)
    try:
        asyncio.run(run(p.parse_args()))
    except KeyboardInterrupt:
        pass
    except TimeoutError:
        p.exit(
            1,
            "Connection timed out. Check the invitation, broker and ICE configuration.\n",
        )
    except (ValueError, OSError, PermissionError, RuntimeError) as exc:
        p.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
