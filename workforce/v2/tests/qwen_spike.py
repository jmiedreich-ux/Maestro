"""Offline Qwen Code stream-json protocol probe. No credentials or external endpoint."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import uuid


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT.parents[2] / "v2-host-cli/node_modules/@qwen-code/qwen-code/cli-entry.js"
GUARD = """
const net=require('node:net');
const connect=net.Socket.prototype.connect;
net.Socket.prototype.connect=function(...args) {
  const first=Array.isArray(args[0])?args[0][0]:args[0];
  const host=typeof first==='object'?first.host:args[1];
  const port=typeof first==='object'?first.port:first;
  if(host!=='127.0.0.1'||Number(port)!==Number(process.env.PROBE_PORT))
    throw new Error('Only the loopback protocol fixture is available');
  return connect.apply(this,args);
};
"""


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path.split("?")[0] != "/v1/chat/completions":
            self.send_error(404)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append(body)
        messages = body["messages"]
        current = str(messages[-1].get("content"))
        script = self.server.script
        tool = None
        if script == "write" and messages[-1]["role"] != "tool":
            self.server.script = "reply"
            names = [x["function"]["name"] for x in body["tools"]]
            name = next((n for n in names if n.lower() in ("write_file", "write")), None)
            if not name:
                print("No writer offered", names, flush=True)
            else:
                data = dict(file_path=str(self.server.target), content=(ROOT/"base.py").read_text())
                tool = dict(index=0, id="call_" + uuid.uuid4().hex, type="function",
                            function=dict(name=name, arguments=json.dumps(data)))
        self.send_response(200)
        model = body["model"]
        ident = "chatcmpl-" + uuid.uuid4().hex
        if not body.get("stream"):
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(dict(id=ident, model=model, object="chat.completion",
                choices=[dict(index=0, message=dict(role="assistant", content="Local reply."), finish_reason="stop")])).encode())
            return
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def chunk(delta, finish=None):
            event = dict(id=ident, object="chat.completion.chunk", model=model,
                         choices=[dict(index=0, delta=delta, finish_reason=finish)])
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.flush()

        try:
            if tool:
                chunk(dict(role="assistant", tool_calls=[tool]))
                chunk({}, "tool_calls")
            else:
                chunk(dict(role="assistant", content="Local "))
                if script == "hold" and self.server.marker in current:
                    self.server.script = "reply"
                    self.server.release.wait(15)
                chunk(dict(content="reply."))
                chunk({}, "stop")
            self.wfile.write(b"data: [DONE]\n\n")
        except ConnectionError:
            pass


class Client:
    def __init__(self, process, server):
        self.process, self.server = process, server
        self.events = []

    async def send(self, data):
        self.process.stdin.write((json.dumps(data) + "\n").encode())
        await self.process.stdin.drain()

    async def control(self, subtype, **params):
        await self.send(dict(type="control_request", request_id=subtype, request=dict(subtype=subtype, **params)))

    async def prompt(self, text):
        await self.send(dict(type="user", message=dict(role="user", content=text),
                             uuid=str(uuid.uuid4()), parent_tool_use_id=None, session_id=self.sid))

    async def until(self, typ, timeout=18):
        async with asyncio.timeout(timeout):
            while True:
                raw = await self.process.stdout.readline()
                if not raw:
                    raise RuntimeError("CLI closed stdout")
                event = json.loads(raw)
                self.events.append(event)
                if event.get("event",{}).get("type") == typ or event["type"] == typ:
                    return event
                if event["type"] in ("result", "control_request"):
                    raise AssertionError("Unexpected " + event["type"] + " before " + typ)


@asynccontextmanager
async def session(entry, root, server, sid, resume=False):
    port = server.server_port
    url = f"http://127.0.0.1:{port}"
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "ComSpec", "PATHEXT") if k in os.environ}
    node = Path(shutil.which("node")).resolve()
    env.update(HOME=str(root), USERPROFILE=str(root), APPDATA=str(root), LOCALAPPDATA=str(root),
               TMPDIR=str(root), TEMP=str(root), TMP=str(root), PROGRAMDATA=str(root),
               PATH=str(node.parent)+os.pathsep+os.defpath, QWEN_HOME=str(root/".qwen"),
               QWEN_CODE_SYSTEM_SETTINGS_PATH=str(root/"system.json"),
               QWEN_TELEMETRY_ENABLED="false", QWEN_CODE_SKIP_UPDATE_CHECK_ONCE="1",
               OPENAI_API_KEY="loopback-only", OPENAI_BASE_URL=url+"/v1",
               NO_PROXY="127.0.0.1", HTTPS_PROXY=url, HTTP_PROXY=url, PROBE_PORT=str(port),
               NODE_OPTIONS='--require="'+(root/"guard.cjs").as_posix()+'"')
    proc = await asyncio.create_subprocess_exec(
        str(node), str(entry), "--auth-type", "openai", "--model", "qwen-probe",
        "--openai-base-url", url+"/v1", "--input-format", "stream-json",
        "--output-format", "stream-json", "--include-partial-messages",
        "--approval-mode", "default", "--resume" if resume else "--session-id", sid,
        cwd=root/"project", env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE, limit=8<<20)
    errors = asyncio.create_task(proc.stderr.read())
    cli = Client(proc, server)
    cli.sid = sid
    try:
        await cli.control("initialize", timeout={"canUseTool": 4000})
        reply = await cli.until("control_response")
        assert reply["response"]["subtype"] == "success"
        assert reply["response"]["response"]["session_id"] == sid
        yield cli
    finally:
        server.release.set()
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 6)
        except TimeoutError:
            proc.kill()
            await proc.wait()
        stderr = (await errors).decode(errors="replace")
        if stderr:
            print("STDERR", stderr[-1200:], flush=True)


async def check(entry, root, server):
    (root/"guard.cjs").write_text(GUARD)
    (root/".qwen").mkdir()
    (root/".qwen/settings.json").write_text(json.dumps(dict(memory=dict(
        enableManagedAutoMemory=False, enableManagedAutoDream=False, enableAutoSkill=False,
        enableTeamMemory=False, enableTeamMemorySync=False))))
    (root/"project").mkdir()
    server.target = root/"project/base.py"
    server.script = "reply"
    server.calls = []
    server.release = threading.Event()
    sid = str(uuid.uuid4())
    first = "Remember this token " + uuid.uuid4().hex
    async with session(entry, root, server, sid) as cli:
        await cli.prompt(first)
        result = await cli.until("result")
        assert result["result"] == "Local reply." and result["terminal_reason"] == "completed"
        assert [e["event"]["delta"]["text"] for e in cli.events if
                e.get("event", {}).get("type") == "content_block_delta"] == ["Local ", "reply."]
        print("PASS two live text deltas and completed result", flush=True)
        server.script = "write"
        await cli.prompt("Write the requested source file")
        req = await cli.until("control_request")
        assert req["request"]["subtype"] == "can_use_tool"
        await asyncio.sleep(2)
        assert not server.target.exists()
        await cli.send(dict(type="control_response", response=dict(subtype="success",
            request_id=req["request_id"], response=dict(behavior="deny", message="Denied."))))
        await cli.until("result")
        assert not server.target.exists()
        assert any("Reason: Denied." in str(e.get("message")) for e in cli.events if e["type"] == "user")
        print("PASS held permission for two seconds then denied", flush=True)
        server.script = "write"
        await cli.prompt("Request a second isolated write")
        await cli.until("control_request")
        started = asyncio.get_running_loop().time()
        await cli.until("result", 10)
        elapsed = asyncio.get_running_loop().time() - started
        assert not server.target.exists() and elapsed >= 3.5
        print("PASS approval timeout after", round(elapsed, 2), "seconds", flush=True)
        server.release.clear()
        server.script = "hold"
        server.marker = "interrupt " + uuid.uuid4().hex
        await cli.prompt(server.marker)
        await cli.until("content_block_delta")
        await cli.control("interrupt")
        stopped = await cli.until("control_response")
        assert stopped["response"]["request_id"] == "interrupt"
        server.release.set()
        assert (await cli.until("result"))["terminal_reason"] == "cancelled"
        print("PASS interrupted an active response", flush=True)

        server.release.clear()
        server.script = "hold"
        server.marker = "steer " + uuid.uuid4().hex
        await cli.prompt(server.marker)
        await cli.until("content_block_delta")
        count = len(server.calls)
        followup = "Change direction " + uuid.uuid4().hex
        await cli.prompt(followup)
        await asyncio.sleep(.5)
        assert len(server.calls) == count
        server.release.set()
        await cli.until("result")
        await cli.until("result", 6)
        assert followup in str(server.calls[-1]["messages"])
        print("PASS busy message was queued as a second turn", flush=True)
    async with session(entry, root, server, sid, True) as cli:
        await cli.prompt("Resume room")
        await cli.until("result")
        assert first in str(server.calls[-1]["messages"])
        assert not any("managed memory extraction" in str(b["messages"][0]).lower() for b in server.calls)
        print("PASS resumed same session, no automatic memory extraction", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--entry", type=Path, default=ENTRY)
    args = parser.parse_args()
    entry = args.entry.resolve(strict=True)
    assert json.loads((entry.parent/"package.json").read_bytes())["version"] == "0.30.8"
    prefix = "\\\\?\\" if os.name == "nt" else ""
    with tempfile.TemporaryDirectory(dir=prefix + tempfile.gettempdir()) as folder, ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(check(entry, Path(folder.removeprefix(prefix)).resolve(), server))
        finally:
            server.shutdown()
            threading.Event().wait(1)


if __name__ == "__main__":
    main()
