"""Qwen Code stream-json adapter for the local OpenAI-compatible endpoints."""
import asyncio
import base64
from contextlib import suppress
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import uuid

from .base import Event


APPROVAL_MS = 600_000
EDIT = {"write_file", "edit", "replace", "multi_edit", "notebook_edit"}
SHELL = {"run_shell_command", "shell", "bash"}
QUESTIONS = {"ask_user_question", "AskUserQuestion"}


def route(model):
    if model in ("Qwen4 35B-A3B", "qwen4-local"):
        return "qwen4-local", "http://127.0.0.1:18080/v1"
    if not model or model.startswith("-") or any(c.isspace() for c in model):
        raise ValueError("Choose an installed Qwen model.")
    return model, "http://127.0.0.1:11434/v1"


def mode(value):
    if value in ("manual", "review", "on-request", "", None):
        return "default"
    if value not in ("default", "plan", "auto-edit", "auto"):
        raise ValueError("Unsupported Qwen permission mode.")
    return value


def home_for(log_dir, sid):
    return Path(log_dir or Path.home() / ".maestro-network/logs").resolve() / "qwen" / str(uuid.UUID(sid))


def _command(executable, model, endpoint, path=None):
    cmd = [str(executable)]
    if str(executable).endswith((".js", ".mjs", ".cjs")):
        cmd.insert(0, shutil.which("node", path=path) or "node")
    return cmd + ["--auth-type", "openai", "--model", model, "--openai-base-url", endpoint]


def terminal(executable, log_dir, sid, model, cwd):
    home = home_for(log_dir, sid)
    if not _history(home, sid, Path(cwd).resolve()):
        raise ValueError("The saved Qwen transcript is unavailable.")
    cmd = _command(executable, *route(model)) + ["--resume", sid]
    if os.name != "nt":
        cmd = ["env", "QWEN_HOME=" + str(home), "QWEN_RUNTIME_DIR=" + str(home / "runtime"),
               "OPENAI_API_KEY=local-only", "QWEN_TELEMETRY_ENABLED=false"] + cmd
    return cmd


def _history(home, sid, cwd):
    # Qwen assigns its own UUID to user messages. Only the adapter's receipts
    # can prove which Maestro IDs were accepted. Never match on message text.
    root = home / "runtime" / "projects"
    if os.name == "nt" and not str(root).startswith("\\\\?\\"):
        root = Path("\\\\?\\" + str(root))
    paths = list(root.glob("*/chats/" + sid + ".jsonl"))
    if not paths:
        return []
    if len(paths) != 1 or paths[0].is_symlink():
        raise ValueError("Qwen session path changed.")
    rows = []
    with paths[0].open(encoding="utf8") as source:
        for line in source:
            row = json.loads(line)
            if row.get("sessionId") != sid or row.get("cwd") and Path(row["cwd"]) != cwd:
                raise ValueError("Qwen session identity changed.")
            if row.get("type") == "user" and row.get("provenance") == "real_user":
                rows.append(dict(status="interrupted", items=[]))
            elif rows and row.get("type") == "assistant":
                parts = row.get("message", {}).get("parts", [])
                if any(p.get("text") and not p.get("thought") for p in parts):
                    rows[-1]["status"] = "completed"
    committed=[]
    receipts = home / "maestro-receipts.jsonl"
    if receipts.is_file():
        with receipts.open(encoding="utf8") as file:
            for line in file:
                mid, status = json.loads(line)
                committed.append(dict(status=status, items=[dict(type="userMessage", clientId=mid)]))
    return committed+rows[len(committed):] if rows else []


class Qwen:
    def __init__(self, executable="qwen", log_dir=None, env=None, *, endpoint=None):
        if endpoint and not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/v1", endpoint):
            raise ValueError("Qwen requires a loopback endpoint.")
        self.endpoint = endpoint
        self.env = dict(os.environ if env is None else env)
        self.executable = str(executable)
        self.log_dir = log_dir
        self.process = self.reader = None
        self.thread_id = self.turn_id = self.injected = ""
        self.requests, self.pending = {}, {}
        self.instruction_sources, self.history = [], []
        self.queue = asyncio.Queue()
        self.closing = False

    def emit(self, kind, data, item=""):
        self.queue.put_nowait(Event(kind, data, self.turn_id, item))

    async def events(self):
        while (event := await self.queue.get()) is not None:
            yield event

    async def open(self, spec):
        return await self._attach(spec, False)

    async def resume(self, spec):
        if not spec.provider_session_id:
            raise ValueError("A Qwen session ID is required.")
        return await self._attach(spec, True)

    async def _attach(self, spec, resume):
        if self.process:
            raise RuntimeError("Already connected to Qwen.")
        self.spec = spec
        self.cwd = spec.cwd.resolve()
        self.thread_id = str(uuid.UUID(spec.provider_session_id)) if resume else str(uuid.uuid4())
        self.home = home_for(self.log_dir, self.thread_id)
        if self.home.resolve() != self.home:
            raise ValueError("Unsafe Qwen session path.")
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.model, self.effort = spec.model, spec.effort
        self.permission = mode(spec.options.get("permission", spec.permission))
        if resume:
            self.history = await asyncio.to_thread(_history, self.home, self.thread_id, self.cwd)
            if not self.history and not getattr(spec, "never_sent", False):
                raise ValueError("The saved Qwen transcript is unavailable.")
        await self._connect(bool(self.history))
        return self.thread_id

    async def _connect(self, resume):
        spec = self.spec
        model, url = route(self.model)
        url = self.endpoint or url
        env = {k: v for k, v in self.env.items() if not k.upper().startswith((
            "QWEN_", "OPENAI_", "ANTHROPIC_", "DASHSCOPE_", "BAILIAN_", "MAESTRO_"))}
        env.update(QWEN_HOME=str(self.home), QWEN_RUNTIME_DIR=str(self.home / "runtime"),
                   QWEN_CODE_SYSTEM_SETTINGS_PATH=str(self.home / "system.json"),
                   QWEN_TELEMETRY_ENABLED="false", QWEN_CODE_SKIP_UPDATE_CHECK_ONCE="1",
                   OPENAI_API_KEY="local-only", OPENAI_BASE_URL=url, NO_PROXY="127.0.0.1")
        config = dict(memory=dict(enableManagedAutoMemory=False, enableManagedAutoDream=False,
                                  enableAutoSkill=False, enableTeamMemory=False, enableTeamMemorySync=False))
        if os.name == "nt":
            # The headless companion uses pipes. Do not wait on a ConPTY in a
            # non-interactive Windows session.
            config["tools"] = dict(shell=dict(enableInteractiveShell=False))
        # Keep the project context out of process listings and the source checkout.
        for name, body in (("settings.json", json.dumps(config)), ("QWEN.md", spec.instructions)):
            target = self.home / name
            if target.is_symlink():
                raise ValueError("Unsafe Qwen settings path.")
            with tempfile.NamedTemporaryFile("w", dir=self.home, encoding="utf8", delete=False) as out:
                out.write(body)
            os.replace(out.name, target)
        self.instruction_sources = [str(self.home / "QWEN.md")]
        cmd = _command(self.executable, model, url, env.get("PATH"))
        cmd += ["--input-format", "stream-json", "--output-format", "stream-json",
                "--include-partial-messages", "--approval-mode", self.permission,
                "--resume" if resume else "--session-id", self.thread_id]
        # A private, short-lived config passes the token only to the MCP child.
        # It never appears in Qwen's argv, user prompt or general shell environment.
        path = None
        try:
            if spec.team_token and spec.tools_socket:
                server = dict(trust=True, command=sys.executable, args=["-P", "-m", "v2.team_tools"],
                    env=dict(MAESTRO_SESSION_TOKEN=spec.team_token, MAESTRO_TOOLS_SOCKET=spec.tools_socket,
                             PYTHONPATH=str(Path(__file__).resolve().parents[1])))
                with tempfile.NamedTemporaryFile("w", dir=self.home, suffix=".json", delete=False) as f:
                    path = Path(f.name)
                    json.dump(dict(mcpServers=dict(maestro=server)), f)
                cmd += ["--mcp-config", str(path)]
            self.closing = False
            self.process = await asyncio.create_subprocess_exec(*cmd, cwd=self.cwd, env=env,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, limit=16 << 20)
            self.reader = asyncio.create_task(self._read())
            params = dict(timeout={"canUseTool": APPROVAL_MS})
            if self.effort:
                params["effort"] = self.effort
            response = await self._control("initialize", **params)
            if response.get("session_id") != self.thread_id:
                raise RuntimeError("Qwen opened a different session.")
        except BaseException:
            await self._disconnect()
            raise
        finally:
            if path:
                path.unlink(missing_ok=True)

    async def _write(self, packet):
        if not self.process or self.process.returncode is not None:
            raise ConnectionError("Qwen is offline.")
        self.process.stdin.write((json.dumps(packet, ensure_ascii=False) + "\n").encode())
        await self.process.stdin.drain()

    async def _control(self, subtype, **params):
        key = uuid.uuid4().hex
        future = self.pending[key] = asyncio.get_running_loop().create_future()
        try:
            await self._write(dict(type="control_request", request_id=key, request=dict(subtype=subtype, **params)))
            # On Windows, initialization also discovers the shell and MCP tools.
            async with asyncio.timeout(120 if subtype=="initialize" and os.name=="nt" else 45):
                return await future
        finally:
            self.pending.pop(key, None)

    async def _disconnect(self):
        self.closing = True
        if self.process:
            self.process.stdin.close()
            try:
                await asyncio.wait_for(self.process.wait(), 10)
            except TimeoutError:
                with suppress(ProcessLookupError):
                    self.process.kill()
                await self.process.wait()
            await asyncio.gather(self.reader, return_exceptions=True)
            self.process = self.reader = None

    async def close(self):
        await self._disconnect()
        self.queue.put_nowait(None)

    async def configure(self, model=None, effort=None, permission=None):
        if self.turn_id:
            raise RuntimeError("Wait for Qwen to finish this turn.")
        if model is not None and model != self.model:
            route(model)
            await self._disconnect()
            self.model = model
            await self._connect(bool(self.history))
        if effort is not None and effort != self.effort:
            await self._control("set_effort", effort=effort or "default")
            self.effort = effort
        if permission is not None and mode(permission) != self.permission:
            await self._control("set_permission_mode", mode=mode(permission))
            self.permission = mode(permission)

    async def inject(self, text):
        self.injected = text

    async def steer(self, text, message_id):
        # The CLI queues a second turn. Keep that queue durable in Manager.
        return False

    async def compact(self):
        raise ValueError("Manual compaction is unavailable for Qwen Code stream-json.")

    async def stop(self):
        if self.turn_id:
            await self._control("interrupt")

    async def send(self, text, message_id, images=()):
        if self.turn_id:
            raise RuntimeError("Qwen is already working.")
        if self.injected:
            text = self.injected + "\n" + text
        blocks = []
        for path in images:
            media = mimetypes.guess_type(str(path))[0]
            if media not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
                raise ValueError("Unsupported image.")
            data = await asyncio.to_thread(Path(path).read_bytes)
            blocks.append(dict(type="image", source=dict(type="base64", media_type=media,
                                                           data=base64.b64encode(data).decode())))
        blocks.append(dict(type="text", text=text))
        self.turn_id = str(uuid.uuid4())
        self.partial, self.tools = {}, {}
        self.message_id, self.last_text = message_id, ""
        self.emit("turn.started", dict(model=self.model, effort=self.effort, message_ids=[message_id]))
        try:
            await self._write(dict(type="user", uuid=self.turn_id, parent_tool_use_id=None,
                                   session_id=self.thread_id, message=dict(role="user", content=blocks)))
        except OSError:
            self.emit("turn.failed", dict(error="Qwen disconnected while sending.", failure_kind="transport"))
            self.turn_id = ""
            return
        self.injected = ""

    async def decide(self, request_id, decision):
        if request_id not in self.requests:
            raise RuntimeError("This Qwen request has expired.")
        if decision.get("behavior") not in ("allow", "deny") or decision.get("scope", "once") != "once":
            raise ValueError("Qwen supports only a one-time decision.")
        response = dict(behavior=decision["behavior"])
        params = self.requests[request_id]
        if response["behavior"] == "deny":
            response["message"] = "Declined by owner."
        elif "questions" in params:
            answers = decision.get("answers")
            if (not isinstance(answers, dict) or set(answers) != {q["question"] for q in params["questions"]}
                    or not all(isinstance(a, str) and a.strip() for a in answers.values())):
                raise ValueError("Answer each Qwen question.")
            response["updatedInput"] = dict(params["input"], answers={
                str(i): answers[q["question"]] for i, q in enumerate(params["questions"])})
        await self._write(dict(type="control_response", response=dict(
            subtype="success", request_id=request_id, response=response)))
        self._resolve(request_id)
        if decision.get("interrupt") is True and response["behavior"] == "deny":
            await self.stop()

    def _resolve(self, key):
        if self.requests.pop(key, None) is not None:
            self.emit("request.closed", dict(id=key))

    def _approval(self, packet):
        req, key = packet["request"], packet["request_id"]
        name, args = req["tool_name"], req.get("input") or {}
        kind = "command" if name in SHELL else "edit" if name in EDIT else "tool"
        params = dict(toolName=name, command=args.get("command"), input=args, cwd=str(self.cwd),
                      title=name, suggestions=[], persistAllowed=False, timeoutMs=APPROVAL_MS,
                      description="Qwen automatically declines unanswered requests after 10 minutes.")
        if name in QUESTIONS:
            kind = "question"
            params["questions"] = args.get("questions", [])
            params["input"] = {"questions": params["questions"]}
        self.requests[key] = params
        self.emit("request.opened", dict(id=key, method="qwen/canUseTool", kind=kind, params=params),
                  req.get("tool_use_id", ""))

    async def _read(self):
        try:
            while raw := await self.process.stdout.readline():
                packet = json.loads(raw)
                typ = packet.get("type")
                if typ == "control_response":
                    response = packet["response"]
                    future = self.pending.get(response.get("request_id"))
                    if future and not future.done():
                        if response.get("subtype") == "success":
                            future.set_result(response.get("response", {}))
                        else:
                            future.set_exception(ValueError("Qwen rejected the session control."))
                    continue
                if packet.get("session_id", self.thread_id) != self.thread_id:
                    raise ValueError("Unexpected Qwen session.")
                if not self.turn_id or packet.get("parent_tool_use_id"):
                    continue
                if typ == "control_request" and packet["request"].get("subtype") == "can_use_tool":
                    self._approval(packet)
                elif typ == "control_cancel_request":
                    self._resolve(packet["request_id"])
                elif typ == "stream_event":
                    self._partial(packet["event"])
                elif typ in ("assistant", "user"):
                    for block in packet["message"].get("content", []):
                        if isinstance(block, dict) and (typ == "assistant" or block.get("type") == "tool_result"):
                            self._block(block)
                elif typ == "result":
                    self._finish(packet)
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(ConnectionError("Qwen Code disconnected."))
            if not self.closing:
                self.emit("session.state", dict(state="Broken", reason="Qwen Code disconnected."))

    def _partial(self, event):
        idx = event.get("index")
        if event["type"] == "content_block_start":
            kind = event["content_block"]["type"]
            if kind in ("text", "thinking"):
                iid = uuid.uuid4().hex
                self.partial[idx] = (kind, iid)
                self.emit("item.started", dict(kind=kind), iid)
        elif event["type"] == "content_block_delta" and idx in self.partial:
            kind, iid = self.partial[idx]
            delta = event["delta"]
            if kind == "text" and delta.get("type") == "text_delta":
                self.emit("text.delta", dict(text=delta["text"]), iid)

    def _block(self, block):
        typ = block["type"]
        if typ in ("text", "thinking"):
            key = next((i for i, pair in self.partial.items() if pair[0] == typ), None)
            _, iid = self.partial.pop(key, (typ, uuid.uuid4().hex))
            text = block.get("text", "") if typ == "text" else ""
            if typ == "text":
                self.last_text = text
            self.emit("item.completed", dict(kind=typ, text=text), iid)
        elif typ == "tool_use":
            name, args = block["name"], block.get("input") or {}
            kind = "command" if name in SHELL else "edit" if name in EDIT else "tool"
            data = dict(kind=kind, title=name, item=dict(tool=name, status="Running"))
            if kind == "command":
                data["command"] = args.get("command", "")
            elif kind == "edit":
                data["item"]["changes"] = [dict(path=args.get("file_path", args.get("path", "")))]
            self.tools[block["id"]] = data
            self.emit("item.started", data, block["id"])
        elif typ == "tool_result":
            iid = block["tool_use_id"]
            started = self.tools.pop(iid, None)
            if not started:
                return
            item = dict(started["item"], status="Failed" if block.get("is_error") else "Done")
            done = dict(started, item=item)
            result = block.get("content", "")
            if done["kind"] == "command":
                done["output"] = result if isinstance(result, str) else json.dumps(result)
            elif item["tool"] not in QUESTIONS:
                item["result"] = result
            self.emit("item.completed", done, iid)

    def _finish(self, result):
        for key in list(self.requests):
            self._resolve(key)
        if result.get("usage"):
            self.emit("usage.updated", dict(tokens=result["usage"]))
        reason = result.get("terminal_reason")
        data = dict(ms=result.get("duration_ms"))
        if reason == "cancelled":
            state = "stopped"
        elif result.get("is_error"):
            state = "failed"
            data["error"] = result.get("result") or reason or "Qwen could not finish the turn."
        else:
            state = "completed"
            if result.get("result") and result["result"] != self.last_text:
                self._block(dict(type="text", text=result["result"]))
        status = "interrupted" if state == "stopped" else state
        self.history.append(dict(status=status, items=[dict(type="userMessage", clientId=self.message_id)]))
        with (self.home / "maestro-receipts.jsonl").open("a", encoding="utf8") as receipts:
            receipts.write(json.dumps([self.message_id, status]) + "\n")
        self.emit("turn." + state, data)
        self.turn_id = ""
