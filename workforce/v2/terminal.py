"""Run with python -m v2.terminal --agent NAME --room dm.all.NAME inside workforce."""
import argparse
import asyncio
import json
from pathlib import Path
import socket
import uuid

from .base import SessionSpec
from .codex import Codex
from .manager import Manager


async def client(args):
    manager = Manager(args.home, lambda _: Codex(executable=args.codex, log_dir=args.home / "logs"),
                      args.idle_minutes)
    spec = SessionSpec("", args.agent, args.room, cwd=args.cwd.resolve(), host=socket.gethostname(),
                       model=args.model, effort=args.effort, permission=args.permission,
                       instructions=args.instructions.read_text(encoding="utf8") if args.instructions else "")
    from .versions import check
    version = asyncio.create_task(check(args.codex, args.home))
    session = manager.session(spec)

    async def display():
        while True:
            event = await manager.events.get()
            if event.type in ("text.delta", "thinking.delta", "output.delta"):
                print(event.data["text"], end="", flush=True)
            else:
                print("\n", event.type, json.dumps(event.data, ensure_ascii=False), flush=True)

    printer = asyncio.create_task(display())
    try:
        try:
            await session.start()
            print("Thread", session.spec.provider_session_id)
        except Exception as exc:
            print("Session unavailable.", exc, "Use /retry or /new.")
        print("/stop  /decide ID JSON  /model NAME EFFORT  /retry  /new  /terminal  /quit")
        while True:
            try:
                value = await asyncio.to_thread(input, "> ")
                if value in ("/quit", "/terminal"):
                    if session.state in ("Working", "Waiting on owner"):
                        print("Finish this turn or use /stop first.")
                        continue
                    await session.close()
                    if value == "/terminal":
                        print("codex resume", session.spec.provider_session_id)
                    break
                if value == "/stop":
                    await session.stop()
                elif value == "/compact":
                    await session.compact()
                elif value == "/new":
                    await session.close()
                    session = manager.session(spec, reset=True)
                    await session.start()
                elif value == "/retry":
                    await session.start()
                elif value.startswith("/model "):
                    _, model, effort = value.split()
                    await session.configure(model, effort)
                elif value.startswith("/decide "):
                    _, request, decision = value.split(" ", 2)
                    await session.decide(request, json.loads(decision))
                elif value:
                    await session.deliver(value, uuid.uuid4().hex)
            except (ValueError, RuntimeError) as error:
                print(error)
            except EOFError:
                while session.state in ("Working", "Waiting on owner"):
                    await asyncio.sleep(.1)
                break
    finally:
        printer.cancel()
        version.cancel()
        await asyncio.gather(version, return_exceptions=True)
        await manager.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--room", required=True)
    parser.add_argument("--home", type=Path, default=Path.home()/".maestro-v2")
    parser.add_argument("--cwd", type=Path, default=Path.cwd())
    parser.add_argument("--instructions", type=Path)
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--model", default="")
    parser.add_argument("--effort", default="")
    parser.add_argument("--permission", choices=["review", "on-request", "never"], default="review")
    parser.add_argument("--idle-minutes", type=float, default=30)
    asyncio.run(client(parser.parse_args()))
