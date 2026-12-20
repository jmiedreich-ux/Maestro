"""python -m v2.tests.contract [--hold | --comparison] --codex /path/to/codex"""
import argparse
import asyncio
import shutil
import time
import uuid

from .standin import Fixture
from ..base import SessionSpec
from ..codex import Codex


class Trial:
    def __init__(self, fixture, executable, room):
        self.box = fixture
        self.agent = Codex(executable=executable, log_dir=fixture.root / "logs", env=fixture.env)
        self.spec = SessionSpec(session_id=uuid.uuid4().hex, agent_id="adapter",
                                room_id=room, cwd=fixture.cwd, model="gpt-5.4",
                                effort="medium", permission="on-request",
                                instructions="This is an isolated Maestro adapter check.")
        self.stream = self.agent.events()
        self.history = []

    async def start(self):
        self.sid = await self.agent.open(self.spec)
        assert self.sid
        return self

    async def send(self, text):
        await self.agent.send(text, uuid.uuid4().hex)

    async def until(self, kind, match=lambda e: True):
        async with asyncio.timeout(90):
            async for e in self.stream:
                self.history.append(e)
                if e.type == kind and match(e):
                    return e
                if e.type in {"turn.completed", "turn.stopped", "turn.failed", "request.opened"}:
                    raise AssertionError((kind, e.type, e.data, [x.type for x in self.history[-18:]]))
        raise AssertionError("Adapter ended before " + kind)

    async def approval(self, decision, delay=0):
        await self.send("Approve " + uuid.uuid4().hex)
        request = await self.until("request.opened")
        start = time.monotonic()
        count = len(self.box.requests)
        print("Approval pending", request.data["method"], time.time(), flush=True)
        while time.monotonic() - start < delay:
            await asyncio.sleep(min(30, delay - (time.monotonic() - start)))
            assert self.agent.process.returncode is None
            assert len(self.box.requests) == count
            print("Still awaiting decision", round(time.monotonic()-start), flush=True)
        await self.agent.decide(request.data["id"], {"decision": decision})
        await self.until("turn.completed")
        outputs = [v["output"] for v in self.box.requests[-1]["input"]
                   if v.get("type") == "function_call_output"]
        assert outputs, "Model did not receive the tool result"
        assert ("approval-confirmed" in outputs[-1]) == (decision == "accept"), outputs[-1]
        print("PASS", decision, "after", round(time.monotonic()-start), "seconds", flush=True)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", default=shutil.which("codex"))
    parser.add_argument("--hold", action="store_true")
    parser.add_argument("--comparison", action="store_true")
    parser.add_argument("--strict-tools", action="store_true",
                        help="Require even terminal-specific tools to match")
    args = parser.parse_args()
    if args.hold and (args.comparison or args.strict_tools):
        parser.error("Run the hour-long hold separately.")
    assert args.codex and __debug__
    from .scenarios import lifecycle, git_check
    from .team import check
    def trial(room="dm.all.adapter"):
        return Trial(box, args.codex, room)

    if args.comparison or args.strict_tools:
        from .comparison import compare
        with Fixture() as box:
            await compare(trial(), strict=args.strict_tools)
        return
    with Fixture() as box:
        one = await trial().start()
        try:
            if args.hold:
                await one.approval("accept", 3600)
                return
            await one.approval("accept")
            await one.approval("decline")
        finally:
            await one.agent.close()
    with Fixture() as box:
        first, second = trial(), trial("channel.adapter.general")
        try:
            await first.start()
            await lifecycle(first, second, args.codex)
        finally:
            await first.agent.close()
            await second.agent.close()
    for test in (git_check, check):
        with Fixture() as box:
            case = trial()
            try:
                await test(case)
            finally:
                await case.agent.close()


if __name__ == "__main__":
    asyncio.run(main())
