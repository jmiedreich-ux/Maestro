"""Offline test with real Qwen Code and a guarded local Chat Completions endpoint."""
import argparse
import asyncio
from dataclasses import replace
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import uuid

from ..base import SessionSpec
from ..manager import Manager
from ..team_tools import Server
from ..qwen import Qwen, route, terminal
from .qwen_spike import Endpoint, ENTRY, GUARD, ROOT


class ToolEndpoint(Endpoint):
    def do_POST(self):
        if self.server.script not in ("discover", "team", "shell") or self.path.split("?")[0] != "/v1/chat/completions":
            return super().do_POST()
        shell = self.server.script=="shell"
        discover = self.server.script == "discover"
        self.server.script = "team" if discover else "reply"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        name = "mcp__maestro__team_status"
        if shell:
            method,args="run_shell_command",dict(command="git --version")
        elif discover:
            method, args = "tool_search", {"query": "select:" + name}
        elif any(t["function"]["name"] == name for t in body["tools"]):
            method, args = name, {}
        else:
            method, args = "tool_call", {"name": name, "arguments": {}}
        tool = dict(index=0, id="call_"+uuid.uuid4().hex, type="function",
                    function=dict(name=method, arguments=json.dumps(args)))
        ident = "chatcmpl-"+uuid.uuid4().hex
        for delta, reason in [(dict(role="assistant", tool_calls=[tool]), None), ({}, "tool_calls")]:
            event = dict(id=ident, object="chat.completion.chunk", model=body["model"],
                         choices=[dict(index=0, delta=delta, finish_reason=reason)])
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


async def check(entry, root, server):
    (root / "guard.cjs").write_text(GUARD)
    cwd = root / "project"
    cwd.mkdir()
    server.target = cwd / "base.py"
    server.release = threading.Event()
    server.calls = []
    server.script = "reply"
    port = server.server_port
    url = f"http://127.0.0.1:{port}"
    node = Path(shutil.which("node")).resolve()
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "ComSpec", "PATHEXT") if k in os.environ}
    env.update(HOME=str(root), USERPROFILE=str(root), APPDATA=str(root), LOCALAPPDATA=str(root),
               TMPDIR=str(root), TEMP=str(root), TMP=str(root), PROGRAMDATA=str(root),
               PATH=os.pathsep.join([str(node.parent),str(Path(shutil.which("git")).parent),os.defpath]), PROBE_PORT=str(port),
               HTTPS_PROXY=url, HTTP_PROXY=url, NODE_OPTIONS='--require="'+(root/"guard.cjs").as_posix()+'"')

    if os.name=="nt":
        win=Path(os.environ["SYSTEMROOT"])
        env.update({k:os.environ[k] for k in ("ProgramFiles","ProgramFiles(x86)","ProgramW6432","SystemDrive","OS","PROCESSOR_ARCHITECTURE") if k in os.environ})
        env["PATH"]=os.pathsep.join(str(p) for p in [node.parent,win/"System32",win,win/"System32/WindowsPowerShell/v1.0",Path(shutil.which("git")).parent])
        env["PATH"]+=os.pathsep+str(Path(shutil.which("pwsh") or shutil.which("powershell")).parent)
        env["PSModulePath"]=str(Path(os.environ["SYSTEMROOT"])/"System32/WindowsPowerShell/v1.0/Modules")
    def adapter():
        return Qwen(entry, root / "logs", env, endpoint=url+"/v1")

    async def until(name, *, shell=False):
        events = []
        # Windows may probe the shell even on a resumed text-only turn.
        async with asyncio.timeout(120 if os.name == "nt" else 70 if shell else 24):
            async for e in current.events():
                events.append(e)
                if e.type == name:
                    return events
                if shell and e.type == "request.opened":
                    assert e.data["params"].get("command")=="git --version"
                    await current.decide(e.data["id"], {"behavior": "allow"})
                    continue
                if e.type.startswith("turn.") and e.type != "turn.started" or e.type in ("request.opened", "session.state"):
                    raise AssertionError((name, e.type, e.data.get("error")))
        raise AssertionError(name)

    assert route("Qwen4 35B-A3B") == ("qwen4-local", "http://127.0.0.1:18080/v1")
    assert route("qwen3.5:4b") == ("qwen3.5:4b", "http://127.0.0.1:11434/v1")
    spec = SessionSpec(uuid.uuid4().hex, "adapter", "dm.all.adapter", provider="qwen", cwd=cwd,
                       model="Qwen4 35B-A3B", permission="default", instructions="Isolated Maestro Qwen check.")
    manager = Manager(root/"host", None)
    room = manager.session(spec)
    calls = []

    async def invoke(session, turn, tool, args, key):
        calls.append((session.id, turn, tool, args))
        return dict(active_session=session.id)

    tools = Server(manager, invoke)
    await tools.start()
    spec = tools.attach(room.spec)
    first = "Remember " + uuid.uuid4().hex
    mid = uuid.uuid4().hex
    current = adapter()
    room.adapter = current
    try:
        sid = await current.open(spec)
        await current.send(first, mid)
        events = await until("turn.completed")
        assert [e.data["text"] for e in events if e.type == "text.delta"] == ["Local ", "reply."]
        assert events[-1].turn == events[0].turn
        assert any(e.data.get("text") == "Local reply." for e in events if e.type == "item.completed")
        assert any(spec.instructions in str(b["messages"]) for b in server.calls)
        assert spec.team_token not in str(server.calls)
        assert server.calls[0]["model"] == "qwen4-local"
        names = [t["function"]["name"] for t in server.calls[0]["tools"]]
        assert "write_file" in names and "tool_search" in names
        assert "mcp__maestro__team_status" in str(server.calls[0]["messages"])
        print("PASS local routing and streaming", flush=True)
        server.script = "write"
        await current.send("Prepare the source", uuid.uuid4().hex)
        approval = (await until("request.opened"))[-1]
        assert approval.data["method"] == "qwen/canUseTool" and approval.data["kind"] == "edit"
        assert approval.data["params"]["timeoutMs"] == 600000
        await current.decide(approval.data["id"], {"behavior": "deny"})
        await until("turn.completed")
        assert not server.target.exists()
        print("PASS native write denied", flush=True)
        server.script = "write"
        await current.send("Allow one isolated write", uuid.uuid4().hex)
        approval = (await until("request.opened"))[-1]
        assert approval.data["kind"] == "edit"
        await current.decide(approval.data["id"], {"behavior": "allow"})
        await until("turn.completed")
        assert server.target.read_text() == (ROOT/"base.py").read_text()
        print("PASS allowed one native write, verified exact file", flush=True)
        server.script = "discover"
        await current.send("Check the team", uuid.uuid4().hex)
        events = await until("turn.completed")
        assert calls == [(room.id, events[0].turn, "team_status", {})], calls
        assert room.id in str(server.calls[-1]["messages"])
        assert spec.team_token not in str(events) + str(server.calls)
        print("PASS actual team_status over authenticated MCP", flush=True)
        server.script="shell"
        await current.send("Check Git's installed version.",uuid.uuid4().hex)
        events=await until("turn.completed", shell=True)
        results=[e.data for e in events if e.type=="item.completed" and e.data.get("kind")=="command"]
        assert len(results)==1 and "git version" in results[0]["output"].lower(),results
        print("PASS native command", results[0]["output"].strip()[:100], flush=True)
        server.marker = "Stop " + uuid.uuid4().hex
        server.script = "hold"
        await current.send(server.marker, uuid.uuid4().hex)
        await until("text.delta")
        assert not await current.steer("Queue this", uuid.uuid4().hex)
        await current.stop()
        server.release.set()
        await until("turn.stopped")
        print("PASS busy turn queues and interruption", flush=True)
    finally:
        server.release.set()
        await current.close()
        room.adapter = None
        await tools.close()
        await manager.close()
    current = adapter()
    try:
        assert await current.resume(replace(spec, provider_session_id=sid)) == sid
        assert any(item.get("clientId") == mid for t in current.history for item in t["items"])
        await current.send("After stop", uuid.uuid4().hex)
        await until("turn.completed")
        assert first in str(server.calls[-1]["messages"])
        assert spec.team_token not in str(server.calls)
        assert not any("managed memory extraction" in str(b["messages"][0]).lower() for b in server.calls)
        print("PASS native resume, delivery identity and no background extraction", flush=True)
    finally:
        await current.close()
    argv = terminal(entry, root/"logs", sid, spec.model, cwd)
    assert argv[-2:] == ["--resume", sid]
    assert spec.team_token not in str(argv)
    files = Path("\\\\?\\" + str(root)) if os.name == "nt" else root
    for path in files.rglob("*"):
        if path.is_file():
            assert spec.team_token.encode() not in path.read_bytes(), path.name
    print("PASS terminal resume arguments, no persisted MCP credential", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--entry", type=Path, default=ENTRY)
    entry = parser.parse_args().entry.resolve(strict=True)
    assert __debug__ and json.loads((entry.parent/"package.json").read_bytes())["version"] == "0.30.8"
    prefix = "\\\\?\\" if os.name == "nt" else ""
    with tempfile.TemporaryDirectory(dir=prefix+tempfile.gettempdir()) as folder, ThreadingHTTPServer(("127.0.0.1", 0), ToolEndpoint) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(check(entry, Path(folder.removeprefix(prefix)).resolve(), server))
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
