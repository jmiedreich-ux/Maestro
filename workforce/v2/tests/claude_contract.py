"""python -m v2.tests.claude_contract --claude /path/to/claude

A real Claude Code process and SDK talk to a disposable loopback Messages
endpoint. No model, account, saved CLI state or existing repository is used.
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch
import uuid

from aiohttp import web

from ..base import SessionSpec
from .contract import Trial


def blocks(message):
    content = message["content"]
    return [{"type": "text", "text": content}] if isinstance(content, str) else content


class Messages:
    def __init__(self, cwd):
        self.cwd = cwd
        self.calls = []
        self.results = {}
        self.release = asyncio.Event()
        self.first = "Remember " + uuid.uuid4().hex
        self.payload = "written by the Claude Code tool " + uuid.uuid4().hex
        self.files = {name: cwd / (name + ".txt") for name in ("allow", "deny")}

    async def endpoint(self, request):
        if request.path == "/v1/messages/count_tokens":
            return web.json_response({"input_tokens": 123})
        if request.path != "/v1/messages" or request.method != "POST":
            return web.Response(status=404)
        body = await request.json()
        messages = body["messages"]
        # Claude may append system guidance after the latest user turn.
        current = blocks(next(m for m in reversed(messages) if m["role"]=="user"))
        text = "\n".join(p.get("text", "") for p in current)
        task = next((x for x in (self.first, "Check resume", "Interrupt stream",
                                 "After stop", "Write allow", "Write deny") if x in text), "")
        result = next((p for p in current if p["type"] == "tool_result"), None)
        tool_id = "toolu_" + uuid.uuid4().hex
        write = task.startswith("Write ") and result is None
        if result:
            self.results[result["tool_use_id"]] = result
        elif task:
            self.calls.append((task, body, tool_id))
        if write:
            name = task.split()[-1]
            item = dict(type="tool_use", id=tool_id, name="Write",
                        input=dict(file_path=str(self.files[name]), content=self.payload))
        else:
            item = dict(type="text", text="Streaming a reply.")
        reason = "tool_use" if write else "end_turn"
        message = dict(id="msg_"+uuid.uuid4().hex, type="message", role="assistant",
                       model=body.get("model"), stop_reason=None, stop_sequence=None, content=[],
                       usage=dict(input_tokens=123, output_tokens=1))
        if not body.get("stream"):
            return web.json_response(dict(message, content=[item], stop_reason=reason))

        response = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                                               "Cache-Control": "no-cache"})
        await response.prepare(request)

        async def send(kind, **fields):
            data = json.dumps(dict(type=kind, **fields))
            await response.write(f"event: {kind}\ndata: {data}\n\n".encode())

        try:
            await send("message_start", message=message)
            await send("content_block_start", index=0,
                       content_block=dict(item, input={}) if write else dict(type="text", text=""))
            if write:
                await send("content_block_delta", index=0, delta=dict(
                    type="input_json_delta", partial_json=json.dumps(item["input"])))
            else:
                for part in ("Streaming ", "a reply."):
                    await send("content_block_delta", index=0, delta=dict(type="text_delta", text=part))
                    if task == "Interrupt stream" and not result:
                        await self.release.wait()
                    await asyncio.sleep(0.15)
            await send("content_block_stop", index=0)
            await send("message_delta", delta=dict(stop_reason=reason, stop_sequence=None),
                       usage=dict(output_tokens=10))
            await send("message_stop")
        except ConnectionError:
            pass  # The interrupt test closes its stream before the second token.
        return response


@asynccontextmanager
async def isolated(root):
    cwd = root / "project"
    cwd.mkdir()
    home = root / "home"
    config = home / ".claude"
    config.mkdir(parents=True)
    provider = Messages(cwd)
    app = web.Application(client_max_size=16 << 20)
    app.router.add_route("*", "/{path:.*}", provider.endpoint)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}"
        env = {k: os.environ[k] for k in ("PATH", "LANG", "SYSTEMROOT", "SystemRoot") if k in os.environ}
        env.update(HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(config),
                   TMPDIR=str(root), TMP=str(root), TEMP=str(root), TERM="dumb",
                   ANTHROPIC_BASE_URL=url, ANTHROPIC_API_KEY="isolated-loopback-only",
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
                   DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1",
                   NO_PROXY="localhost,127.0.0.1", HTTP_PROXY=url, HTTPS_PROXY=url)
        with patch.dict(os.environ, env, clear=True):
            yield provider
    finally:
        provider.release.set()
        await runner.cleanup()


class ClaudeTrial(Trial):
    def __init__(self, executable, spec, root):
        from ..claude import Claude
        self.spec = spec
        self.agent = Claude(executable=executable, log_dir=root/"logs", env=dict(os.environ))
        self.stream = self.agent.events()
        self.history = []

    async def streamed(self, prompt):
        await self.send(prompt)
        first = await self.until("text.delta")
        second = await self.until("text.delta")
        assert first.turn and first.turn == second.turn and first.item == second.item
        assert first.data["text"] + second.data["text"] == "Streaming a reply."
        done = await self.until("turn.completed")
        assert done.turn == first.turn

    async def write(self, provider, decision):
        prompt = "Write " + decision
        await self.send(prompt)
        approval = await self.until("request.opened")
        assert approval.data["method"] == "claude/canUseTool"
        assert not any(path.exists() for path in provider.files.values())
        name, _, tool_id = provider.calls[-1]
        assert name == prompt
        assert tool_id not in provider.results
        await self.agent.decide(approval.data["id"], {"behavior": decision})
        await self.until("turn.completed")
        result = provider.results[tool_id]
        assert bool(result.get("is_error")) == (decision == "deny")
        if decision == "deny":
            assert not provider.files[decision].exists()
        else:
            assert provider.files[decision].read_text().rstrip("\n") == provider.payload
        print("PASS Write", decision, "verified on disk and in the next Messages request", flush=True)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--claude", default=shutil.which("claude"))
    args = parser.parse_args()
    if not args.claude or not __debug__:
        parser.error("Provide Claude Code 2.1.353 and run with assertions enabled.")
    executable = str(Path(args.claude).absolute())
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        async with isolated(root) as provider:
            version = subprocess.check_output([executable, "--version"], cwd=provider.cwd,
                                              text=True, timeout=20).strip()
            assert version.split()[0] == "2.1.353", version
            print("Testing", version, "using loopback Messages", flush=True)
            spec = SessionSpec(uuid.uuid4().hex, "adapter", "dm.all.adapter", provider="claude",
                               cwd=provider.cwd, model="claude-sonnet-4-6", effort="medium",
                               permission="default", instructions="Isolated Maestro adapter check.")
            trial = ClaudeTrial(executable, spec, root)
            try:
                await trial.start()
                await trial.streamed(provider.first)
                assert provider.calls[-1][0] == provider.first
                print("PASS live streaming", flush=True)
            finally:
                await trial.agent.close()
            resumed = ClaudeTrial(executable, replace(spec, provider_session_id=trial.sid), root)
            try:
                sid = await resumed.agent.resume(resumed.spec)
                assert sid == trial.sid
                await resumed.streamed("Check resume")
                prompt, body, _ = provider.calls[-1]
                assert prompt == "Check resume"
                assert any(provider.first in block.get("text", "")
                           for message in body["messages"][:-1] if message["role"] == "user"
                           for block in blocks(message))
                print("PASS same native session and prior transcript on resume", flush=True)
                await resumed.write(provider, "deny")
                await resumed.write(provider, "allow")
                await resumed.send("Interrupt stream")
                first = await resumed.until("text.delta")
                assert first.data["text"] == "Streaming "
                await resumed.agent.stop()
                stopped = await resumed.until("turn.stopped")
                assert stopped.turn == first.turn
                provider.release.set()
                await resumed.streamed("After stop")
                print("PASS interrupted stream and next turn", flush=True)
            finally:
                provider.release.set()
                await resumed.agent.close()


if __name__ == "__main__":
    asyncio.run(main())
