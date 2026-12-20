"""Loopback Responses provider for the real Codex CLI. Nothing goes to a model."""
import json
import os
import subprocess
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def blocks(body, role):
    return [part["text"] for i in body.get("input", []) if i.get("role") == role
            for part in i["content"] if "text" in part]


def command(body, script, approval=False):
    names = {tool.get("name") for tool in body["tools"]}
    if "exec_command" in names:
        name, args = "exec_command", {"cmd": script, "yield_time_ms": 10000}
    elif "shell_command" in names:
        name, args = "shell_command", {"command": script}
    else:
        name, args = "shell", {"command": ["sh", "-c", script]}
    if approval:
        args.update(sandbox_permissions="require_escalated", justification="Run the isolated local check?")
    return function(name, args)


def function(name, args):
    return dict(id="fc_"+uuid.uuid4().hex, type="function_call", name=name,
                call_id="call_"+uuid.uuid4().hex, arguments=json.dumps(args))


def reply(body):
    current = blocks(body, "user")[-1]
    tail = body["input"]
    if any(item.get("type") == "function_call_output" for item in
           tail[max(i for i, x in enumerate(tail) if x.get("role") == "user")+1:]):
        return "Command returned."
    if current.startswith("Approve "):
        return command(body, "echo approval-confirmed", True)
    return "Received your message."


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("/responses"):
            self.send_error(404)
            return
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Content-Encoding") == "zstd":
            import zstandard
            raw = zstandard.ZstdDecompressor().decompress(raw)
        body = json.loads(raw)
        self.server.requests.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        seq = 0

        def send(name, **params):
            nonlocal seq
            seq += 1
            data = json.dumps(dict(type=name, sequence_number=seq, **params))
            self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())
            self.wfile.flush()

        try:
            response = dict(id="resp_"+uuid.uuid4().hex, object="response", created_at=int(time.time()),
                            status="in_progress", model=body["model"], output=[])
            send("response.created", response=response)
            result = self.server.script(body)
            if isinstance(result, str):
                item = dict(id="msg_"+uuid.uuid4().hex, type="message", role="assistant",
                            content=[], status="in_progress")
                send("response.output_item.added", output_index=0, item=item)
                for part in (result[:4], result[4:]):
                    send("response.output_text.delta", item_id=item["id"], output_index=0,
                         content_index=0, delta=part)
                    time.sleep(0.15)
                item.update(content=[dict(type="output_text", text=result, annotations=[])], status="completed")
            else:
                item = result
                send("response.output_item.added", output_index=0, item=item)
            send("response.output_item.done", output_index=0, item=item)
            send("response.completed", response=dict(response, status="completed", output=[item],
                 usage=dict(input_tokens=50, output_tokens=10, total_tokens=60)))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Cancelling a streamed turn can also produce WSAECONNABORTED on Windows.
            pass


class Fixture:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.cwd = self.root / "repo"
        self.home = self.root / "codex"
        self.cwd.mkdir()
        self.home.mkdir()
        subprocess.run(["git", "init", "-q", str(self.cwd)], check=True)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests = []
        self.server.script = reply
        self.requests = self.server.requests
        self.env = {k: v for k, v in os.environ.items() if k in (
            "PATH", "SYSTEMROOT", "SystemRoot", "TMPDIR", "LANG", "TERM", "TMP", "TEMP")}
        self.env.update(CODEX_HOME=str(self.home), HOME=str(self.root),
                        USERPROFILE=str(self.root), NO_PROXY="127.0.0.1", TERM="xterm-256color")
        self.url = "http://127.0.0.1:%d/v1" % self.server.server_port
        (self.home / "config.toml").write_text(f'''
model = "gpt-5.4"
model_reasoning_effort = "medium"
model_provider = "maestro-test"
approval_policy = "on-request"
sandbox_mode = "workspace-write"
check_for_update_on_startup = false

[model_providers.maestro-test]
name = "Maestro local adapter test"
base_url = "{self.url}"
wire_api = "responses"
requires_openai_auth = false

[projects.{json.dumps(str(self.cwd))}]
trust_level = "trusted"
''', encoding="utf8")

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()
