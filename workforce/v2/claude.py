"""Claude Agent SDK session adapter. One SDK connection per agent and room."""
import asyncio
import base64
from dataclasses import replace
import difflib
import json
import mimetypes
from pathlib import Path
import shutil
import time
import uuid

from .base import Event


def mode(value):
    value = {"review": "auto", "manual": "default", "on-request": "default"}.get(value, value or "auto")
    if value not in ("auto", "default", "acceptEdits", "plan", "dontAsk"):
        raise ValueError("Unsupported Claude permission mode.")
    return value


def sdk_options(saved):
    """Translate the same saved machine and agent options used by the CLI."""
    from engines import validate_options
    cfg = validate_options("Claude Code CLI", saved)
    sources = cfg.get("settings", "user,project,local")
    options = dict(setting_sources=[] if sources == "none" else sources.split(","),
                   strict_mcp_config=cfg.get("mcp") == "off")
    if "tools" in cfg:
        options["tools"] = {"default": {"type": "preset", "preset": "claude_code"},
                            "inspect": ["Read", "Glob", "Grep"], "none": []}[cfg["tools"]]
    if "budget" in cfg:
        options["max_budget_usd"] = float(cfg["budget"])
    flags = {}
    if cfg.get("skills") == "off":
        flags["disable-slash-commands"] = None
    if cfg.get("browser") == "off":
        flags["no-chrome"] = None
    options["extra_args"] = flags
    return options


def history(sdk, sid, cwd, never_sent=False):
    rows = sdk.get_session_messages(sid, directory=str(cwd))
    if not rows and not never_sent:
        raise RuntimeError("Claude did not find the saved session in this project.")
    result = []
    for row in rows:
        if row.session_id != sid:
            raise RuntimeError("Claude returned another session.")
        if row.type == "user":
            content = row.message.get("content", [])
            if isinstance(content, list) and any(b.get("type") == "tool_result" for b in content):
                continue
            result.append(dict(status="interrupted", items=[dict(type="userMessage", clientId=row.uuid)]))
        elif result and row.type == "assistant":
            if not any(b.get("type") == "tool_use" for b in row.message.get("content", [])):
                result[-1]["status"] = "completed"
    return result


class Claude:
    def __init__(self, executable=None, log_dir=None, env=None):
        self.executable = executable or shutil.which("claude")
        self.env = env or {}
        self.history, self.instruction_sources = [], []
        self.queue = asyncio.Queue()
        self.requests, self.tools = {}, {}
        self.thread_id = self.turn_id = self.injected = ""
        self.connection = None
        self.stopping = False

    @staticmethod
    def client_id(mid):
        try:
            return str(uuid.UUID(mid))
        except ValueError:
            return str(uuid.uuid5(uuid.NAMESPACE_URL, "maestro:message:" + mid))

    async def open(self, spec):
        return await self._attach(spec, False)

    async def resume(self, spec):
        if not spec.provider_session_id:
            raise ValueError("A Claude session ID is required.")
        return await self._attach(spec, True)

    async def _attach(self, spec, resume):
        import claude_agent_sdk as sdk
        if self.connection:
            raise RuntimeError("Claude is already connected.")
        self.sdk = sdk
        self.spec = spec
        self.cwd = spec.cwd.resolve()
        self.thread_id = spec.provider_session_id if resume else str(uuid.uuid4())
        self.model, self.effort = spec.model, spec.effort
        self.permission = mode(spec.options.get("permission", spec.permission))
        if resume:
            never_sent = getattr(spec, "never_sent", False) is True
            self.history = await asyncio.to_thread(history, sdk, self.thread_id, self.cwd, never_sent)
            # A binding saved before the first query has no transcript to resume.
            if never_sent and not self.history:
                resume = False
        await self._connect(resume)
        return self.thread_id

    async def _connect(self, resume):
        spec = self.spec
        saved = sdk_options(spec.options)
        servers = {}
        if not saved["strict_mcp_config"] and spec.team_token and spec.tools_socket:
            from .team_tools import claude_server
            servers["maestro"] = claude_server(spec)
        options = self.sdk.ClaudeAgentOptions(
            cli_path=self.executable, cwd=self.cwd, env=self.env, mcp_servers=servers,
            allowed_tools=["mcp__maestro"] if servers else [],
            system_prompt=dict(type="preset", preset="claude_code", append=spec.instructions),
            include_partial_messages=True, **saved,
            model=self.model or None, effort=self.effort or None, permission_mode=self.permission,
            session_id=None if resume else self.thread_id, resume=self.thread_id if resume else None,
            can_use_tool=self._approve, ask_when_auto_mode_cannot_check=True)
        self.client = self.sdk.ClaudeSDKClient(options=options)
        self.ready = asyncio.get_running_loop().create_future()
        self.closing = asyncio.Event()
        # The SDK enters an AnyIO task group. Exit it from the task that entered it.
        self.connection = asyncio.create_task(self._serve())
        await self.ready
        self.started_effort = self.effort

    async def _serve(self):
        try:
            async with self.client:
                self.ready.set_result(None)
                reader = asyncio.create_task(self._read())
                stop = asyncio.create_task(self.closing.wait())
                try:
                    await asyncio.wait([reader, stop], return_when=asyncio.FIRST_COMPLETED)
                    if not self.closing.is_set():
                        reader.result()
                        raise ConnectionError("Claude disconnected.")
                finally:
                    reader.cancel()
                    stop.cancel()
                    await asyncio.gather(reader, stop, return_exceptions=True)
        except Exception as exc:
            if not self.ready.done():
                self.ready.set_exception(exc)
            elif not self.closing.is_set():
                self.emit("session.state", dict(state="Broken", reason=str(exc)))

    def emit(self, kind, data, item=""):
        self.queue.put_nowait(Event(kind, data, self.turn_id, item))

    async def events(self):
        while (event := await self.queue.get()) is not None:
            yield event

    async def _disconnect(self):
        if self.connection:
            self.closing.set()
            self._cancel_requests()
            await self.connection
            self.connection = None

    async def close(self):
        await self._disconnect()
        self.queue.put_nowait(None)

    async def configure(self, model=None, effort=None, permission=None):
        if model is not None and model != self.model:
            await self.client.set_model(model or None)
            self.model = model
        if permission is not None and mode(permission) != self.permission:
            await self.client.set_permission_mode(mode(permission))
            self.permission = mode(permission)
        if effort is not None:
            self.effort = effort

    async def inject(self, text):
        self.injected = text

    async def steer(self, text, message_id):
        # During text generation Claude runs a subsequent turn. Let the manager
        # drain that durable FIFO. During tool execution Claude can join this turn.
        if (not self.turn_id or not self.tools or self.requests or self.stopping
                or self.started_effort != self.effort):
            return False
        mid = self.client_id(message_id)

        await self._query(text, mid)
        self.history[-1]["items"].append(dict(type="userMessage", clientId=mid))
        return True

    async def compact(self):
        if self.spec.options.get("skills") == "off":
            raise ValueError("Enable Claude skills and commands before using /compact.")
        await self._send("/compact", str(uuid.uuid4()), (), compact=True)

    async def _query(self, content, mid, compact=False):
        # Mark every chat message as literal. Only the explicit compact control
        # may invoke the native slash command or expand file mentions.
        async def prompt():
            yield dict(type="user", uuid=mid, parent_tool_use_id=None, session_id=self.thread_id,
                       client_composed=not compact, message=dict(role="user", content=content))

        await self.client.query(prompt(), session_id=self.thread_id)

    async def send(self, text, message_id, images=()):
        await self._send(text, message_id, images)

    async def _send(self, text, message_id, images, compact=False):
        if self.turn_id:
            raise RuntimeError("A Claude turn is active.")
        if self.effort != self.started_effort:
            await self._disconnect()
            await self._connect(bool(self.history))
        if self.injected and not compact:
            text = self.injected + "\n" + text
        content = []
        for path in images:
            media = mimetypes.guess_type(str(path))[0]
            if media not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
                raise ValueError("Unsupported Claude image format.")
            raw = await asyncio.to_thread(Path(path).read_bytes)
            content.append(dict(type="image", source=dict(type="base64", media_type=media,
                                                           data=base64.b64encode(raw).decode())))
        content.append(dict(type="text", text=text))
        mid = self.client_id(message_id)

        self.turn_id = str(uuid.uuid4())
        self.partial = {}
        self.tools.clear()
        self.context_used = self.last_model = None
        self.last_text = self.error = ""
        self.stopping = False
        self.emit("turn.started", dict(message_ids=[message_id], model=self.model, effort=self.effort))
        self.history.append(dict(status="inProgress", items=[dict(type="userMessage", clientId=mid)]))
        try:
            await self._query(content if images else text, mid, compact)
        except Exception as exc:
            # The host already saw turn.started. Finish via the event stream so
            # it correlates the failure with the same delivery and can retry it.
            if self.turn_id:
                self.history[-1]["status"] = "failed"
                self.emit("turn.failed", dict(error=f"Claude could not send the message ({type(exc).__name__}).",
                                              failure_kind="transport"))
                self.turn_id = ""
            return
        if not compact:
            self.injected = ""

    async def stop(self):
        if self.turn_id:
            self.stopping = True
            self._cancel_requests()
            await self.client.interrupt()

    def _cancel_requests(self):
        for future, *_ in list(self.requests.values()):
            if not future.done():
                future.set_result(self.sdk.PermissionResultDeny(message="Stopped.", interrupt=True))

    async def _approve(self, name, args, context):
        if self.spec.options.get("prompts") == "none" and name != "AskUserQuestion":
            return self.sdk.PermissionResultDeny(message="Unattended permission prompts are disabled.")
        key = context.tool_use_id or str(uuid.uuid4())
        suggestions = [] if context.auto_mode_unchecked or name == "AskUserQuestion" else [
            s for s in context.suggestions
            if s.type == "addRules" and s.behavior == "allow" and s.rules]
        persist = bool(suggestions) and all(s.destination == "localSettings" for s in suggestions)
        if name == "AskUserQuestion":
            args = {"questions": args.get("questions", [])}
        params = dict(toolName=name, input=args, command=args.get("command"), cwd=str(self.cwd),
                      title=context.title or name, description=context.description,
                      reason=context.decision_reason, blockedPath=context.blocked_path,
                      autoModeUnchecked=context.auto_mode_unchecked,
                      persistAllowed=persist, suggestions=[s.to_dict() for s in suggestions])
        if name == "AskUserQuestion":
            params["questions"] = args.get("questions", [])
        future = asyncio.get_running_loop().create_future()
        self.requests[key] = future, params, suggestions
        kind = {"Bash": "command", "PowerShell": "command", "Edit": "edit", "Write": "edit",
                "NotebookEdit": "edit", "AskUserQuestion": "question"}.get(name, "access" if context.blocked_path else "tool")
        self.emit("request.opened", dict(id=key, method="claude/canUseTool", params=params, kind=kind), key)
        try:
            return await future
        finally:
            self.requests.pop(key, None)
            self.emit("request.closed", dict(id=key), key)

    async def decide(self, request_id, decision):
        pending = self.requests.get(request_id)
        if not pending or pending[0].done():
            raise RuntimeError("The Claude request closed.")
        future, params, suggestions = pending
        if decision.get("behavior") == "deny":
            interrupt = decision.get("interrupt") is True
            if interrupt:
                self.stopping = True
            future.set_result(self.sdk.PermissionResultDeny(message="Declined by owner.", interrupt=interrupt))
            return
        scope = decision.get("scope", "once")
        if decision.get("behavior") != "allow" or scope not in ("once", "session", "always"):
            raise ValueError("Choose an offered Claude action.")
        updates = None
        args = params["input"]
        if scope != "once":
            if not suggestions or "questions" in params:
                raise ValueError("This permission applies only to this call.")
            if scope == "always" and not params["persistAllowed"]:
                raise ValueError("Claude did not offer a persistent local permission.")
            updates = suggestions if scope == "always" else [replace(s, destination="session") for s in suggestions]
        if "questions" in params:
            answers = decision.get("answers")
            if (not isinstance(answers, dict) or set(answers) != {q["question"] for q in params["questions"]}
                    or not all(isinstance(v, str) and v.strip() for v in answers.values())):
                raise ValueError("Answer each Claude question.")
            args = dict(args, answers=answers)
        future.set_result(self.sdk.PermissionResultAllow(updated_input=args, updated_permissions=updates))

    async def _read(self):
        sdk = self.sdk
        async for message in self.client.receive_messages():
            sid = getattr(message, "session_id", None)
            if isinstance(message, sdk.SystemMessage):
                if message.subtype == "compact_boundary":
                    self.emit("compacted", message.data)
                elif message.subtype == "init":
                    sid = message.data.get("session_id")
            if sid and sid != self.thread_id:
                raise RuntimeError("Claude switched to an unexpected session.")
            if getattr(message, "parent_tool_use_id", None):
                continue
            if isinstance(message, sdk.StreamEvent):
                self._partial(message.event)
            elif isinstance(message, sdk.AssistantMessage):
                self.error = message.error or self.error
                if message.usage:
                    self.last_model = message.model
                    self.context_used = sum(message.usage.get(key) or 0 for key in (
                        "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
                for block in message.content:
                    if isinstance(block, sdk.TextBlock):
                        self._text("text", block.text)
                    elif isinstance(block, sdk.ThinkingBlock):
                        self._text("thinking", "")
                    elif isinstance(block, sdk.ToolUseBlock):
                        self._start_tool(block)
            elif isinstance(message, sdk.UserMessage) and isinstance(message.content, list):
                for block in message.content:
                    if isinstance(block, sdk.ToolResultBlock):
                        self._finish_tool(block, message.tool_use_result)
            elif isinstance(message, sdk.ResultMessage):
                self._finish(message)

    def _partial(self, event):
        typ, index = event.get("type"), event.get("index")
        if typ == "content_block_start":
            kind = event["content_block"]["type"]
            if kind in ("text", "thinking"):
                iid = uuid.uuid4().hex
                self.partial[index] = kind, iid
                self.emit("item.started", dict(kind=kind), iid)
        elif typ == "content_block_delta" and index in self.partial:
            kind, iid = self.partial[index]
            if kind == "text" and event["delta"].get("text"):
                self.emit("text.delta", dict(text=event["delta"]["text"]), iid)

    def _text(self, kind, text):
        iid = uuid.uuid4().hex
        for index, (label, key) in self.partial.items():
            if kind == label:
                iid = key
                del self.partial[index]
                break
        self.emit("item.completed", dict(kind=kind, text=text), iid)
        if kind == "text":
            self.last_text = text

    def _start_tool(self, block):
        name, args = block.name, block.input
        if name == "AskUserQuestion":
            args = {"questions": args.get("questions", [])}
        kind = {"Bash": "command", "PowerShell": "command", "Edit": "edit", "Write": "edit",
                "NotebookEdit": "edit", "Agent": "subagent", "Task": "subagent",
                "WebSearch": "search"}.get(name, "tool")
        data = dict(kind=kind, title=args.get("description") or name,
                    item=dict(tool=name, action=args, status="Running"))
        if kind == "command":
            data.update(command=args.get("command", ""), cwd=str(self.cwd))
        elif kind == "edit":
            path = args.get("file_path") or args.get("notebook_path", "")
            before = args.get("old_string", "")
            after = args.get("new_string", args.get("content", args.get("new_source", "")))
            patch = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), path, path))
            data["item"]["changes"] = [dict(path=path, diff=patch)]
        elif name == "TodoWrite":
            self.emit("plan.updated", dict(steps=[dict(step=t.get("content"), status=t.get("status"))
                                                  for t in args.get("todos", [])]))
        self.tools[block.id] = (time.monotonic(), data)
        self.emit("item.started", data, block.id)

    def _finish_tool(self, block, result):
        iid = block.tool_use_id
        started, data = self.tools.pop(iid, (time.monotonic(), dict(kind="tool", item={})))
        item = dict(data["item"], status="Failed" if block.is_error else "Done")
        done = dict(data, item=item, ms=round(1000 * (time.monotonic() - started)))
        if data["kind"] == "command":
            text = block.content if isinstance(block.content, str) else json.dumps(block.content, ensure_ascii=False)
            code = result.get("exitCode") if isinstance(result, dict) else None
            done.update(output=text, output_bytes=len(text.encode()), exit=code)
        elif item.get("tool") and item["tool"] != "AskUserQuestion":
            item["result"] = block.content
        self.emit("item.completed", done, iid)

    def _finish(self, result):
        if not self.turn_id:
            return
        if result.usage:
            usage = result.usage
            context = (result.model_usage or {}).get(self.last_model, {}).get("contextWindow")
            self.emit("usage.updated", dict(input_tokens=usage.get("input_tokens"),
                      context_size=context, context_used=self.context_used,
                      cached_tokens=usage.get("cache_read_input_tokens"), output_tokens=usage.get("output_tokens"),
                      usage=usage, cost_usd=result.total_cost_usd))
        data = dict(ms=result.duration_ms)
        if self.stopping or result.terminal_reason in ("aborted_streaming", "aborted_tools"):
            state = "stopped"
        elif result.is_error or self.error:
            state = "failed"
            failure = {401: "auth", 403: "auth", 429: "rate_limit"}.get(result.api_error_status)
            data["failure_kind"] = failure or {"authentication_failed": "auth", "billing_error": "quota",
                "rate_limit": "rate_limit", "context_window_exceeded": "context"}.get(self.error, "")
            data["error"] = "; ".join(result.errors or []) or result.result or self.error or result.subtype
        else:
            state = "completed"
            if result.result and result.result != self.last_text:
                self._text("text", result.result)
        if self.history:
            self.history[-1]["status"] = "interrupted" if state == "stopped" else state
        self.emit("turn." + state, data)
        self.turn_id = ""
        self.stopping = False


def probe(folder, route, executable):
    """Use the same session client for an explicitly requested connection check."""
    from .base import SessionSpec
    async def check():
        agent = Claude(executable=executable)
        spec = SessionSpec("probe", "probe", "probe", provider="claude", cwd=folder,
                           model=route["model"], effort=route["level"], options={"tools":"none"})
        try:
            await agent.open(spec)
            await agent.send("Reply with exactly MAESTRO_OK. Use no tools.", str(uuid.uuid4()))
            async for e in agent.events():
                if e.type == "request.opened":
                    await agent.decide(e.data["id"], {"behavior":"deny", "interrupt":True})
                if e.type == "turn.completed" and agent.last_text.strip()=="MAESTRO_OK":
                    return "Test passed. The CLI returned MAESTRO_OK."
                if e.type in ("turn.failed","turn.completed","turn.stopped"):
                    break
            return "Test failed. Check the model and account."
        finally:
            await agent.close()
    from engines import run_background
    return run_background(check())
