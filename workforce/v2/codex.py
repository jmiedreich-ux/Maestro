"""Codex app-server transport. One stdio connection per agent, one thread per room."""
from __future__ import annotations

import asyncio
from collections import Counter
from hashlib import sha256
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import AsyncIterator

from .base import Decision, Event, SessionSpec


class CodexError(RuntimeError):
    """The app-server rejected a request."""

    def __init__(self, error):
        self.error = error
        super().__init__(error.get("message") or "Codex rejected the request")


def failure_kind(error):
    """Classify server errors without dropping their native recovery details."""
    if isinstance(error, CodexError):
        error = error.error
    if not isinstance(error, dict):
        return ""
    info = error.get("codexErrorInfo") or error.get("code")
    if info in ("rateLimitExceeded", "rate_limit_exceeded", "usageLimitExceeded"):
        return "rate_limit"
    if info in ("unauthorized", "authentication_error", "invalid_api_key"):
        return "auth"
    if info in ("contextWindowExceeded", "context_length_exceeded"):
        return "context"
    if info in ("sessionBudgetExceeded", "insufficient_quota") or (
            isinstance(info, str) and info.endswith("SpendLimitExceeded")):
        return "quota"
    status = error.get("httpStatusCode") or error.get("status") or error.get("code")
    if status in (401, "401"):
        return "auth"
    if status in (429, "429"):
        return "rate_limit"
    # RPC errors store provider details in data. Transport failures place the
    # HTTP status under a named codexErrorInfo variant.
    children = [error.get("data"), error.get("error")]
    if isinstance(info, dict):
        children.extend(info.values())
    for child in children:
        if kind := failure_kind(child):
            return kind
    message = str(error.get("message", "")).lower()
    if re.search(r"\b(rate limit(?:ed)?|too many requests|usage limit|http 429)\b", message):
        return "rate_limit"
    if re.search(r"\b(unauthorized|authentication failed|login required|http 401)\b", message):
        return "auth"
    return ""


def _log(directory, agent_id, session_id=""):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    tag = sha256(agent_id.encode()).hexdigest()[:16]
    if session_id:
        tag += "-" + sha256(session_id.encode()).hexdigest()[:16]
    name = f"codex-{tag}"
    logger = logging.Logger(name, logging.INFO)
    logger.addHandler(RotatingFileHandler(directory / (name + ".log"),
                      maxBytes=5 << 20, backupCount=3, encoding="utf-8"))
    return logger


_THREAD_FIELD = re.compile(r'\bthread(?:Id|_id)"?\s*[:=]\s*"?([\w-]+)')
_COLOR = re.compile(r"\x1b\[[\d;]*m")


def _executable(name):
    if os.name != "nt" or str(name) != "codex":
        return name
    root = Path(os.environ["APPDATA"]) / "npm/node_modules/@openai/codex"
    return next(root.glob("node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe"),
                shutil.which("codex.exe") or "codex.exe")


def _approval(mode):
    if mode not in ("never", "on-request", "review"):
        raise ValueError(f"Unsupported Codex approval mode: {mode}")
    return {"approvalPolicy": "on-request" if mode == "review" else mode,
            "approvalsReviewer": "auto_review" if mode == "review" else "user"}


def _config(spec):
    options = spec.options
    config = {key: options[k] for k, key in (
        ("search", "web_search"), ("summary", "model_reasoning_summary"),
        ("profile", "profile")) if k in options}
    if "network" in options:
        config["sandbox_workspace_write.network_access"] = options["network"] == "on"
    for key, feature in (("agents", "multi_agent"), ("agents", "multi_agent_v2"),
                         ("shell", "shell_tool"), ("apps", "apps"), ("hooks", "hooks")):
        if key in options:
            config["features." + feature] = options[key] == "on"
    if spec.team_token and spec.tools_socket:
        config["mcp_servers.maestro"] = {
            "command": sys.executable, "args": ["-B", "-P", "-m", "v2.team_tools"],
            "env": {"MAESTRO_SESSION_TOKEN": spec.team_token,
                    "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                    "MAESTRO_TOOLS_SOCKET": str(spec.tools_socket)},
            "default_tools_approval_mode": "approve"}
    return config


async def _lines(reader):
    # StreamReader.readline has a line limit. A single history reply can be many MB.
    pending = bytearray()
    while chunk := await reader.read(65536):
        pieces = chunk.split(b"\n")
        pending.extend(pieces[0])
        for part in pieces[1:]:
            if pending:
                yield pending
            pending = bytearray(part)
    if pending:
        yield pending


_servers = {}


class _Server:
    def __init__(self, key, adapter):
        self.key = key
        self.rooms = {}
        self.pending = {}
        self.serial = 0
        self.refs = 0
        self.ignored = Counter()
        self.process = None
        self.dead = False
        self.starting = asyncio.create_task(self.start(adapter))

    async def start(self, adapter):
        self.log = _log(adapter.log_dir, self.key[1])
        try:
            pipe = asyncio.subprocess.PIPE
            self.process = await asyncio.create_subprocess_exec(
                _executable(adapter.executable), "app-server",
                stdin=pipe, stdout=pipe, stderr=pipe,
                env=adapter.env,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except BaseException:
            self.log.handlers[0].close()
            raise
        self.stderr = asyncio.create_task(self.log_errors())
        self.reader = asyncio.create_task(self.read())
        await self.rpc("initialize", {"clientInfo": {
            "name": "maestro", "title": "Maestro", "version": "2.0.0"}})
        await self.write({"method": "initialized", "params": {}})

    async def log_errors(self):
        async for line in _lines(self.process.stderr):
            text = line.decode("utf-8", "replace").rstrip()
            # The process is shared. Never duplicate unattributed diagnostics
            # across sessions, even if there is currently just one subscriber.
            ids = set(_THREAD_FIELD.findall(_COLOR.sub("", text)))
            room = self.rooms.get(ids.pop()) if len(ids) == 1 else None
            logger = room.log if room else self.log
            logger.info("%s", text)

    async def write(self, obj):
        if self.dead:
            raise ConnectionError("Codex app-server has exited")
        stream = self.process.stdin
        stream.write(json.dumps(obj, ensure_ascii=False).encode() + b"\n")
        await stream.drain()

    async def rpc(self, method, params):
        self.serial += 1
        index = self.serial
        future = self.pending[index] = asyncio.get_running_loop().create_future()
        try:
            await self.write({"id": index, "method": method, "params": params})
            return await future
        finally:
            self.pending.pop(index, None)

    async def route(self, msg):
        method = msg.get("method")
        if not method:
            future = self.pending.get(msg.get("id"))
            if future and not future.done():
                if "error" in msg:
                    future.set_exception(CodexError(msg["error"]))
                else:
                    future.set_result(msg["result"])
            return
        params = msg.get("params")
        if not isinstance(params, dict):
            params = {}
        room = self.rooms.get(str(params.get("threadId", "")))
        if "id" in msg:
            if room and method in _REQUESTS:
                room.request(msg["id"], method, params)
            else:
                await self.write({"id": msg["id"], "error": {
                    "code": -32601, "message": "Unsupported request or inactive thread"}})
            return
        if room and room.notify(method, params):
            return
        if method in ("warning", "configWarning") and not params.get("threadId"):
            for target in self.rooms.values():
                target.notify(method, params)
            return
        self.ignored[method] += 1
        count = self.ignored[method]
        if count & (count - 1) == 0:
            self.log.info("Ignored %s (%d)", method, count)

    async def read(self):
        try:
            async for line in _lines(self.process.stdout):
                await self.route(json.loads(line))
        except Exception:
            self.log.exception("Could not read Codex app-server response")
        finally:
            self.dead = True
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(ConnectionError("Codex app-server disconnected"))
            for room in self.rooms.values():
                room.disconnected()

    async def release(self):
        self.refs -= 1
        if self.refs:
            return
        if _servers.get(self.key) is self:
            del _servers[self.key]
        if not self.starting.done():
            await asyncio.gather(self.starting, return_exceptions=True)
        if self.process:
            self.process.stdin.close()
            try:
                await asyncio.wait_for(self.process.wait(), timeout=5)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
            await asyncio.gather(self.reader, self.stderr)
            self.log.info("Ignored notification counts: %s", dict(self.ignored))
            for handler in self.log.handlers:
                handler.close()


_REQUESTS = {"item/commandExecution/requestApproval", "item/fileChange/requestApproval",
             "item/permissions/requestApproval", "mcpServer/elicitation/request",
             "item/tool/requestUserInput"}
_DELTAS = {"item/agentMessage/delta": "text.delta",
           "item/commandExecution/outputDelta": "output.delta",
           "item/reasoning/summaryTextDelta": "thinking.delta"}
_KINDS = {"agentMessage": "text", "commandExecution": "command", "fileChange": "edit",
          "mcpToolCall": "tool", "dynamicToolCall": "tool", "webSearch": "search",
          "collabAgentToolCall": "subagent", "subAgentActivity": "subagent"}


def _diff(diff):
    files = []
    added = removed = 0
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            files.append(line.rsplit(" b/", 1)[-1])
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk:
            added += line.startswith("+")
            removed += line.startswith("-")
    return {"files": files, "added": added, "removed": removed, "diff": diff}


class Codex:
    def __init__(self, executable="codex", log_dir=None, env=None):
        self.executable, self.env = executable, env
        self.log_dir = Path(log_dir or Path.home() / ".maestro-network/logs")
        self.server = self.process = None
        self.thread_id = self.turn_id = self.finished = self.partial = ""
        self.message_id = ""
        self.current = {}
        self.sandbox_policy = None
        self.instruction_sources = []
        self.history = []
        self.queue = asyncio.Queue()
        self.sending = asyncio.Lock()
        self.requests = {}

    async def open(self, spec: SessionSpec) -> str:
        return await self._attach(spec, False)

    async def resume(self, spec: SessionSpec) -> str:
        if not spec.provider_session_id:
            raise ValueError("A Codex thread ID is required to resume")
        return await self._attach(spec, True)

    async def _attach(self, spec, resume):
        if self.server:
            raise RuntimeError("This room is already connected")
        self.model, self.effort = spec.model, spec.effort
        self.sandbox_policy = None
        self.network = spec.options.get("network") == "on"
        self.permission = spec.options.get("approval", spec.permission) or "on-request"
        params = {"cwd": str(spec.cwd.resolve()), "config": _config(spec),
                  "sandbox": spec.options.get("sandbox", "workspace-write"),
                  **_approval(self.permission)}
        if self.model:
            params["model"] = self.model
        if resume:
            params["threadId"] = spec.provider_session_id
        elif spec.instructions:
            params["developerInstructions"] = spec.instructions
        key = (asyncio.get_running_loop(), spec.agent_id)
        server = _servers.get(key)
        if not server or server.dead:
            server = _servers[key] = _Server(key, self)
        server.refs += 1
        self.server = server
        try:
            await asyncio.shield(server.starting)
            self.process = server.process
            if resume and spec.provider_session_id in server.rooms:
                raise RuntimeError("This thread already has a subscriber")
            result = await server.rpc("thread/resume" if resume else "thread/start", params)
            thread = result["thread"]
            if resume and thread["id"] != spec.provider_session_id:
                raise RuntimeError("Codex did not resume the requested thread")
            if thread["id"] in server.rooms or server.dead:
                raise ConnectionError("Codex thread is unavailable")
            self.thread_id = thread["id"]
            self.history = thread.get("turns", [])
            self.instruction_sources = result.get("instructionSources") or []
            self.model = self.model or result.get("model")
            self.effort = self.effort or result.get("reasoningEffort")
            self.turn_id = self.partial = self.finished = ""
            if self.history and self.history[-1]["status"] == "inProgress":
                self.turn_id = self.history[-1]["id"]
            self.log = _log(self.log_dir, spec.agent_id, spec.session_id or self.thread_id)
            server.rooms[self.thread_id] = self
            return self.thread_id
        except BaseException:
            self.server = None
            await server.release()
            raise

    async def _rpc(self, method, **params):
        if not self.server:
            raise ConnectionError("Codex thread is closed")
        return await self.server.rpc(method, {"threadId": self.thread_id, **params})

    async def send(self, text: str, message_id: str, images: list[Path] = ()) -> None:
        async with self.sending:
            if self.turn_id:
                raise RuntimeError("Use steer during a running turn")
            inputs = [{"type": "text", "text": text}]
            inputs.extend({"type": "localImage", "path": str(p.resolve())} for p in images)
            self.message_id = message_id
            self.current = {"model": self.model, "effort": self.effort}
            settings = {k: v for k, v in self.current.items() if v}
            if self.sandbox_policy:
                settings["sandboxPolicy"] = self.sandbox_policy
            result = await self._rpc("turn/start", input=inputs, clientUserMessageId=message_id,
                                     **settings, **_approval(self.permission))
            turn = result["turn"]
            if turn["id"] != self.finished and turn["status"] == "inProgress":
                self.turn_id = turn["id"]

    async def steer(self, text: str, message_id: str) -> bool:
        async with self.sending:
            if not self.turn_id:
                return False
            try:
                await self._rpc("turn/steer", expectedTurnId=self.turn_id,
                                input=[{"type": "text", "text": text}],
                                clientUserMessageId=message_id)
            except CodexError as exc:
                detail = exc.error.get("data") or {}
                info = detail.get("codexErrorInfo") if isinstance(detail, dict) else None
                if ("no active turn" in str(exc).lower() or not self.turn_id
                        or isinstance(info, dict) and "activeTurnNotSteerable" in info):
                    return False
                raise
            return True

    async def stop(self) -> None:
        async with self.sending:
            target=self.turn_id
            # turn/start can return before the provider registers the active turn.
            for attempt in range(6):
                if not target or self.turn_id!=target:
                    return
                try:
                    await self._rpc("turn/interrupt", turnId=target)
                    return
                except CodexError as exc:
                    if "no active turn" not in str(exc).lower() or attempt==5:
                        raise
                    await asyncio.sleep(.1)

    async def configure(self, model=None, effort=None, permission=None, *, sandbox=None) -> None:
        if sandbox is not None and sandbox not in {"read-only", "workspace-write"}:
            raise ValueError(f"Unsupported Codex sandbox: {sandbox}")
        if permission is not None:
            _approval(permission)
            self.permission = permission
        if sandbox is not None:
            self.sandbox_policy = ({"type": "readOnly"} if sandbox == "read-only" else
                                   {"type": "workspaceWrite", "networkAccess": self.network})
        if model is not None:
            self.model = model
        if effort is not None:
            self.effort = effort

    async def inject(self, text: str) -> None:
        await self._rpc("thread/inject_items", items=[
            {"type": "message", "role": "developer",
             "content": [{"type": "input_text", "text": text}]}])

    async def compact(self) -> None:
        async with self.sending:
            if self.turn_id:
                raise RuntimeError("Wait for the current turn to finish before compacting.")
            self.message_id = ""
            self.current = {"model": self.model, "effort": self.effort}
            await self._rpc("thread/compact/start")

    async def close(self) -> None:
        server = self.server
        if not server:
            return
        self.server = None
        try:
            if not server.dead and self.process.returncode is None:
                await server.rpc("thread/unsubscribe", {"threadId": self.thread_id})
        except (ConnectionError, BrokenPipeError):
            pass
        finally:
            server.rooms.pop(self.thread_id, None)
            self.log.handlers[0].close()
            self.turn_id = ""
            self.requests.clear()
            self.queue.put_nowait(None)
            await server.release()

    async def events(self) -> AsyncIterator[Event]:
        while (event := await self.queue.get()) is not None:
            yield event

    def emit(self, name, data, turn="", item=""):
        self.queue.put_nowait(Event(name, data, turn or self.turn_id, item))

    def disconnected(self):
        if self.server:
            self.emit("session.state", {"state": "Broken", "reason": "Codex disconnected"})
            self.requests.clear()

    def request(self, native_id, method, params):
        key = str(native_id)
        self.requests[key] = native_id
        self.emit("request.opened", {"id": key, "method": method, "params": params},
                  params.get("turnId"), params.get("itemId", ""))

    def resolved(self, key):
        if key in self.requests:
            del self.requests[key]
            self.emit("request.closed", {"id": key})

    async def decide(self, request_id: str, decision: Decision) -> None:
        key = str(request_id)
        native_id = self.requests.pop(key)
        await self.server.write({"id": native_id, "result": decision})
        self.emit("request.closed", {"id": key})

    def notify(self, method, p):
        tid = p.get("turnId", "")
        if method == "turn/started":
            self.turn_id = p["turn"]["id"]
            ids = [self.message_id] if self.message_id else []
            self.emit("turn.started", {"message_ids": ids, **self.current})
        elif method == "turn/completed":
            turn = p["turn"]
            self.finished = turn["id"]
            name = {"completed": "completed", "interrupted": "stopped"}.get(turn["status"], "failed")
            for key in list(self.requests):
                self.resolved(key)
            data = {"ms": turn.get("durationMs"), "error": turn.get("error")}
            if name == "failed":
                data["failure_kind"] = failure_kind(data["error"])
            self.emit("turn." + name, data, self.finished)
            if self.turn_id == self.finished:
                self.turn_id = ""
            self.partial = ""
        elif method in _DELTAS:
            self.emit(_DELTAS[method], {"text": p["delta"]}, tid, p["itemId"])
        elif method in ("item/started", "item/completed"):
            item = p["item"]
            typ, iid = item["type"], item["id"]
            data = {"kind": _KINDS.get(typ, "other"),
                    "title": item.get("command") or item.get("tool") or typ}
            if method == "item/started":
                data.update({k:item[k] for k in ("changes", "command", "cwd", "diff") if k in item})
                if self.partial and self.partial != iid:
                    data["discard_item"] = self.partial
                self.partial = iid if typ == "agentMessage" else ""
                self.emit("item.started", data, tid, iid)
            else:
                if self.partial == iid:
                    self.partial = ""
                data["item"] = item
                if typ == "commandExecution":
                    data.update(command=item["command"], exit=item.get("exitCode"),
                                ms=item.get("durationMs"),
                                output_bytes=len((item.get("aggregatedOutput") or "").encode()))
                self.emit("item.completed", data, tid, iid)
                if typ == "contextCompaction":
                    self.emit("compacted", {}, tid, iid)
        elif method == "turn/plan/updated":
            self.emit("plan.updated", {"steps": p["plan"], "explanation": p.get("explanation")}, tid)
        elif method == "turn/diff/updated":
            self.emit("diff.updated", _diff(p["diff"]), tid)
        elif method == "thread/tokenUsage/updated":
            usage = p["tokenUsage"]
            self.emit("usage.updated", {"tokens": usage["total"]["totalTokens"],
                      "input_tokens": usage["last"].get("inputTokens"),
                      "cached_tokens": usage["last"].get("cachedInputTokens"),
                      "output_tokens": usage["last"].get("outputTokens"),
                      "context_used": usage["last"]["totalTokens"],
                      "context_size": usage.get("modelContextWindow")}, tid)
        elif method in ("error", "warning", "configWarning"):
            error = p.get("error") or {}
            data = {"level": "error" if method == "error" else "warning",
                    "text": error.get("message") or p.get("message") or p.get("summary", "")}
            if error:
                data.update(error=error, failure_kind=failure_kind(error),
                            will_retry=p.get("willRetry", False))
            self.emit("notice", data, tid)
        elif method == "serverRequest/resolved":
            self.resolved(str(p["requestId"]))
        else:
            return False
        return True
