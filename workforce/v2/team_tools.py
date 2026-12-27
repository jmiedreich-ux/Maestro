"""Maestro MCP tools shared by the Codex stdio child and the Claude SDK."""
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import sys
import uuid


def _tool(operation, help_text, required=(), **fields):
    return dict(name=operation, description=help_text, inputSchema=dict(
        type="object", properties=fields, required=list(required), additionalProperties=False))


TEXT = {"type": "string"}
STRINGS = {"type": "array", "items": TEXT}
ISSUE_NOTE = dict(type="string", description=(
    "One public sentence for the linked GitHub issue, up to 420 characters. "
    "Explain the resolution, remaining work or blocker. No private information, links or mentions."))
TOOLS = [
    _tool("library_offer", "Prepare a scoped Library upload. The host supplies the current project or personal scope.",
          ("name","bytes","sha","parts","kind"), name=TEXT, bytes={"type":"integer"}, sha=TEXT, parts=STRINGS, kind=TEXT, source=TEXT),
    _tool("library_put", "Upload one base64 chunk of your pending Library file.", ("id","index","body"), id=TEXT, index={"type":"integer"}, body=TEXT),
    _tool("library_finish", "Finish your pending Library upload for review.", ("id",), id=TEXT),
    _tool("library_cancel", "Cancel your unfinished Library upload.", ("id",), id=TEXT),
    _tool("library_manifest", "Read a file manifest within this conversation's access.", ("id",), id=TEXT),
    _tool("library_get", "Read one file chunk within this conversation's access.", ("id","index"), id=TEXT, index={"type":"integer"}),
    _tool("sprint_status", "Read the current sprint, its ID, state and scope."),
    _tool("pause_sprint", "Pause new sprint work. Let current turns finish.", ("sprint",), sprint=TEXT),
    _tool("stop_sprint", "Stop this sprint. Preserve work and cancel automatic continuation.", ("sprint",), sprint=TEXT),
    _tool("resume_sprint", "Resume the same sprint.", ("sprint",), sprint=TEXT),
    _tool("complete_sprint", "Finish the sprint after its work is complete.", ("sprint",), sprint=TEXT),
    _tool("work_details", "Read the task, work status, evidence and review of a project assignment.", ("assignment",), assignment=TEXT),
    _tool("edit_work", "Revise planned work. Use the version from list_work and either replace with objective or append.", ("assignment","version"), assignment=TEXT, version=TEXT, objective=TEXT, append=TEXT),
    _tool("list_conversations", "List project topics, their versions and any closure conflicts."),
    _tool("close_conversation", "Close an existing topic. Preserve queued work and history.", ("topic","version"), topic=TEXT, version={"type":"integer"}),
    _tool("machine_maintenance", "Manage registered hosts via Fabric. Administrator only. Use maintain to install, repair or update uv, ruff or ty from PyPI, or activate a staged machine tool. Check status for the version.",
          ("action",), action=dict(type="string",enum=["status","inventory","diagnostics","maintain","update"]),
          host=TEXT, tool=TEXT, request=TEXT),
    _tool("schedule_reminder", "Schedule a single follow-up here. Give an ISO 8601 date with UTC offset.", ("at","text"), at=TEXT,text=TEXT,assignment=TEXT),
    _tool("list_reminders", "List your reminders in this conversation."),
    _tool("reschedule_reminder", "Change a pending follow-up to a new ISO time with UTC offset.", ("id","at"), id=TEXT,at=TEXT),
    _tool("cancel_reminder", "Cancel your pending follow-up.", ("id",), id=TEXT),
    _tool("send_team", "Send one message to named project teammates. A notice is available with their next turn. Request an answer to wake them.", ("to","text"), to=STRINGS, text=TEXT, expect_reply={"type":"boolean"}),
    _tool("project_info", "Read the current project, membership, runtime choices and effective access."),
    _tool("api_catalog", "List operations available to this session and their input schemas."),
    _tool("change_options", "List supported project, team, model and runtime proposals."),
    _tool("propose_change", "Submit a Captain-requested administration change in private Leader chat. actions is a JSON list from change_options.", ("summary","actions"), summary=TEXT, actions=TEXT),
    _tool("change_status", "Check the outcome of a proposal you submitted.", ("review",), review=TEXT),
    _tool("send_message", "Ask a teammate or return an answer. Returning an answer wakes its requester once. Use send_team for a shared announcement.", ("to", "text"),
          to=TEXT, text=TEXT, expect_reply={"type": "boolean"}),
    _tool("ask_owner", "Ask the owner for a decision. Reuse the decision ID for a follow-up.",
          ("question",), question=TEXT, options=STRINGS, decision_id=TEXT),
    _tool("assign", "Delegate a task. Optional paths are suggestions. The Leader coordinates merges.", ("to", "task"),
          to=TEXT, task=TEXT, paths=STRINGS, assignment=TEXT),
    _tool("attach_evidence", "Save project evidence without changing work. Only cite messages from the shared project channel. Files are references, never uploaded.",
          ("assignment","note"), assignment=TEXT,note=TEXT,revision=TEXT,files=STRINGS,message=TEXT,corrects=TEXT,key=TEXT),
    _tool("set_activity", "Describe current activity on this assignment without changing work status.",
          ("assignment","description"), assignment=TEXT,description=TEXT,waiting={"type":"boolean"}),
    _tool("update_work", "Explicitly change work status. The Leader owns completion. This never starts execution.",
          ("assignment","status"), assignment=TEXT,status=dict(type="string",enum=["In progress","In review","Blocked","Completed"]),note=TEXT),
    _tool("stop_assignment","Stop this assignment and its pending deliveries.",("assignment",),assignment=TEXT),
    _tool("resume_assignment","Lift this assignment stop without replaying cancelled work.",("assignment",),assignment=TEXT),
    _tool("interrupt_developer","Interrupt exactly the active developer turn from team_status. Supply a correction for the developer inbox.",
          ("agent","session","turn","guidance"),agent=TEXT,session=TEXT,turn=TEXT,guidance=TEXT),
    _tool("guidance_inbox","Read corrections and delivery receipts in this project."),
    _tool("acknowledge_guidance","Explicitly acknowledge a received correction.",("id",),id=TEXT),
    _tool("report", "Legacy evidence attachment. Prefer attach_evidence and conversation.", ("assignment", "status", "summary"),
          assignment=TEXT, revision=TEXT, status=dict(type="string", enum=["done", "blocked", "partial"]), summary=TEXT, issue_note=ISSUE_NOTE),
    _tool("list_work", "List work and assignment IDs in this project."),
    _tool("schedule", "Start work now or queue it for later.", ("objective", "when"),
          objective=TEXT, when=dict(type="string", enum=["now", "next_sprint", "backlog"])),
    _tool("schedule_many", "Create separate assignments from one request. Each item has an objective and timing. Returns one receipt per assignment. No GitHub writes.",
          ("items",), items=dict(type="array", minItems=1, items=dict(type="object",
          properties=dict(objective=TEXT, when=dict(type="string", enum=["now", "next_sprint", "backlog"])),
          required=["objective", "when"], additionalProperties=False))),
    _tool("defer", "Move an existing assignment to a later queue.", ("assignment", "when"),
          assignment=TEXT, when=dict(type="string", enum=["next_sprint", "backlog"])),
    _tool("start_sprint", "Start the queued sprint."),
    _tool("request_review", "Ask for an independent review.", ("assignment","reviewer"), assignment=TEXT, reviewer=TEXT, focus=TEXT),
    _tool("sign_off", "Record the Leader's assessment. Check ready_for, then call complete_sprint when ready. For linked issues give verification and an issue_note. LIMITED leaves them open.",
          ("assignment", "disposition", "summary"), assignment=TEXT,
          disposition=dict(type="string", enum=["ACCEPTED", "LIMITED"]), summary=TEXT, deferred=STRINGS,
          verification=dict(type="string", description="Private evidence of the checks you actually performed and their results. Omit for unverified work."),
          revision=dict(type="string", description="Full published commit SHA for a direct Git delivery."),
          issue_note=ISSUE_NOTE),
    _tool("read_room", "Read earlier messages in this conversation.", before=TEXT, count={"type": "integer"}),
    _tool("architecture_lookup", "Read this project's components, evidence, decisions and changes. Search by path, part or agent. Set working for your own checkout.",query=TEXT,base=TEXT,head=TEXT,offset={"type":"integer"},working={"type":"boolean"}),
    _tool("propose_design", "Propose intended design once. Each part is title|observed component path|purpose. Each edge is source title|target title|relationship.", ("parts",),parts=STRINGS,edges=STRINGS),
    _tool("component_owner", "Maintain component ownership, preserving explicit overrides.", ("component","primary"),component=TEXT,primary=TEXT,backup=TEXT),
    _tool("library_search", "Find relevant entries in the Library.", ("query",), query=TEXT),
    _tool("library_read", "Read one accessible Library entry.", ("id",), id=TEXT),
    _tool("team_status", "List teammates, their IDs, roles and availability."),
    _tool("desktop_status", "Check this machine's interactive Windows display before desktop testing. Background coding, CLI tools and headless tests do not need a desktop."),
]
for entry in TOOLS:
    if entry["name"] in ("send_message", "send_team", "report"):
        entry["inputSchema"]["properties"].update(
            visibility=dict(type="string", enum=["routine","meaningful"]),
            exchange=dict(type="string",description="Existing message ID for this exchange in the same conversation."),
            exchange_summary=dict(type="string",description="Short plain-language description of routine coordination."))
_SCHEMAS = {t["name"]: t["inputSchema"] for t in TOOLS}
_LIMIT = 4 << 20


def _validate(name, args):
    schema = _SCHEMAS.get(name) if isinstance(name,str) else None
    if not schema or not isinstance(args, dict):
        raise ValueError("Unknown team tool or invalid arguments.")
    fields = schema["properties"]
    if args.keys() - fields.keys():
        raise ValueError("Only the listed tool arguments are accepted.")
    for key in schema["required"]:
        if key not in args or args[key] in ("", []):
            raise ValueError("Missing " + key + ".")
    for key, value in args.items():
        spec = fields[key]
        if name == "schedule_many":
            if not isinstance(value, list) or not value:
                raise ValueError("Supply at least one assignment.")
            for item in value:
                _validate("schedule", item)
            continue
        expected = {"string": str, "boolean": bool, "integer": int, "array": list}[spec["type"]]
        if (type(value) is not expected or ("enum" in spec and value not in spec["enum"])
                or (expected is list and not all(isinstance(x, str) for x in value))):
            raise ValueError("Invalid " + key + ".")


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _result(text, error=False):
    return dict(content=[dict(type="text", text=text)], isError=error)


class Server:
    """Resolve identity at the host, using only the active session and its adapter."""

    def __init__(self, manager, invoke):
        self.manager, self.invoke = manager, invoke
        self.listener = None
        self.clients = set()

    async def start(self):
        if self.listener is None:
            self.secret = secrets.token_bytes(32)
            self.listener = await asyncio.start_server(self._serve, "127.0.0.1", 0, limit=_LIMIT)
            self.address = "127.0.0.1:" + str(self.listener.sockets[0].getsockname()[1])
        return self.address

    def _token(self, spec):
        # Stable across reconnects, different for every room, session and host lifetime.
        identity = _json([spec.session_id, spec.agent_id, spec.room_id, spec.project]).encode()
        return hmac.digest(self.secret, identity, "sha256").hex()

    def attach(self, spec):
        if self.listener is None or not spec.session_id:
            raise RuntimeError("Start the team server and bind the session first.")
        spec.team_token = self._token(spec)
        spec.tools_socket = self.address
        return spec

    async def close(self):
        if self.listener is None:
            return
        self.listener.close()
        clients = tuple(self.clients)
        for task in clients:
            task.cancel()
        await asyncio.gather(*clients, return_exceptions=True)
        await self.listener.wait_closed()
        self.listener = None

    async def _serve(self, reader, writer):
        task = asyncio.current_task()
        self.clients.add(task)
        try:
            try:
                async with asyncio.timeout(10):
                    challenge = secrets.token_bytes(32)
                    writer.write(challenge)
                    await writer.drain()
                    proof = await reader.readexactly(32)
                    payload = await reader.readuntil(b"\n")
                digest = challenge + hashlib.sha256(payload).digest()
                session = next((s for s in self.manager.rooms.values() if s.spec.team_token
                                and s.spec.tools_socket == self.address
                                and hmac.compare_digest(proof, hmac.digest(
                                    s.spec.team_token.encode(), digest, "sha256"))), None)
                if not session or not hmac.compare_digest(session.spec.team_token, self._token(session.spec)):
                    response = _result("No active team session.", True)
                elif payload==b'"catalog"\n':
                    response = {"tools": catalog(session.spec)}
                elif not session.adapter or not session.adapter.turn_id:
                    response = _result("No active team session.", True)
                else:
                    response = await self._dispatch(session, session.adapter.turn_id, payload)
                wire = _json(response).encode()
                if len(wire) >= _LIMIT or any(s.spec.team_token and s.spec.team_token.encode() in wire
                                              for s in self.manager.rooms.values()):
                    wire = _json(_result("The result cannot be returned to this session.", True)).encode()
            except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                return
            except Exception:
                wire = _json(_result("The team tool could not complete.", True)).encode()
            writer.write(wire + b"\n")
            await writer.drain()
        except OSError:
            pass
        finally:
            writer.close()
            self.clients.discard(task)

    async def _dispatch(self, session, turn, payload):
        packet = json.loads(payload)
        if isinstance(packet,dict):
            if set(packet)!={"id","operation","arguments"}:
                return _result("Invalid operation request.",True)
            call_id,tool,arguments=packet["id"],packet["operation"],packet["arguments"]
        elif isinstance(packet,list) and len(packet)==3:
            call_id, tool, arguments = packet
        else:
            return _result("Invalid tool request.",True)
        if not isinstance(call_id, str) or not call_id or len(call_id) > 256:
            return _result("Invalid tool call ID.", True)
        try:
            if isinstance(tool,str) and any(x["name"]==tool for x in session.spec.api_tools):
                if not isinstance(arguments,dict):
                    raise ValueError("Use named arguments.")
            else:
                _validate(tool, arguments)
            value = await self.invoke(session, turn, tool, arguments, call_id)
        except PermissionError:
            return _result("This session cannot perform that action.", True)
        except ValueError as exc:
            return _result(str(exc), True)
        return _result(_json(value))


async def request(address, token, operation, arguments, call_id=None):
    """Internal team API. Same session binding and operation registry as MCP."""
    if not isinstance(operation,str) or not isinstance(arguments,dict):
        raise ValueError("Use a named operation and arguments.")
    return await _exchange(address,token,dict(id=str(call_id) if call_id is not None else uuid.uuid4().hex,
                                             operation=operation,arguments=arguments))


async def call(address, token, tool, arguments, call_id=None):
    return await _exchange(address,token,[str(call_id) if call_id is not None else uuid.uuid4().hex,tool,arguments])


async def _exchange(address, token, packet):
    """One challenge per local connection. The session secret never goes over the wire."""
    host, _, port = address.partition(":")
    if host != "127.0.0.1" or not token:
        return _result("No local team connection.", True)
    try:
        payload = (_json(packet) + "\n").encode()
        if len(payload) > _LIMIT:
            return _result("Team request is too large.", True)
        reader, writer = await asyncio.open_connection(host, int(port), limit=_LIMIT)
        try:
            async with asyncio.timeout(10):
                challenge = await reader.readexactly(32)
                proof = hmac.digest(token.encode(), challenge + hashlib.sha256(payload).digest(), "sha256")
                writer.write(proof + payload)
                await writer.drain()
            return json.loads(await reader.readuntil(b"\n"))
        finally:
            writer.close()
    except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        return _result("The local team service is unavailable.", True)


def _claude_call_id(name, args):
    # The host already scopes these keys by session and provider turn.
    # SDK versions that invoke the callback directly have no MCP request context.
    try:
        from mcp.server.lowlevel.server import request_ctx
        request = request_ctx.get()
    except (ImportError, LookupError):
        request = None
    native = getattr(request, "request_id", None)
    if type(native) in (str, int) and str(native):
        return "claude-rpc:" + hashlib.sha256(_json(native).encode()).hexdigest()
    if name in ("read_room", "team_status", "list_work", "architecture_lookup", "library_search", "library_read",
                "sprint_status", "work_details", "list_conversations", "project_info", "api_catalog"):
        return None  # Repeated reads can observe changes during a turn.
    canonical = json.dumps([name, args], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "claude-action:" + hashlib.sha256(canonical.encode()).hexdigest()


def catalog(spec):
    return [*spec.api_tools,*TOOLS]


def claude_server(spec):
    from claude_agent_sdk import create_sdk_mcp_server, tool

    def bind(entry):
        @tool(entry["name"], entry["description"], entry["inputSchema"])
        async def run(args):
            return await call(spec.tools_socket, spec.team_token, entry["name"], args,
                              _claude_call_id(entry["name"], args))
        return run

    return create_sdk_mcp_server(name="maestro", version="1.0.0", tools=[bind(t) for t in catalog(spec)])


async def _rpc(request, address, token):
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
        return dict(jsonrpc="2.0", id=None, error=dict(code=-32600, message="Invalid request"))
    if "id" not in request:
        return None
    method, params = request.get("method"), request.get("params", {})
    key = request["id"]
    response = dict(jsonrpc="2.0", id=key)
    if type(key) not in (str, int) or not isinstance(params, dict):
        response["error"] = dict(code=-32602, message="Invalid parameters")
    elif method == "initialize":
        response["result"] = dict(protocolVersion=params.get("protocolVersion", "2025-06-18"),
                                  capabilities={"tools": {}}, serverInfo=dict(name="maestro", version="1.0.0"))
    elif method == "ping":
        response["result"] = {}
    elif method == "tools/list":
        listing=await _exchange(address,token,"catalog")
        if "tools" not in listing:
            response["error"]=dict(code=-32603,message="Cannot read the bound tool catalog.")
        else:
            response["result"]=listing
    elif method == "tools/call":
        response["result"] = await call(address, token, params.get("name"), params.get("arguments", {}), key)
    else:
        response["error"] = dict(code=-32601, message="Method not found")
    return response


async def serve():
    address = os.environ.pop("MAESTRO_TOOLS_SOCKET", "")
    token = os.environ.pop("MAESTRO_SESSION_TOKEN", "")
    while line := await asyncio.to_thread(sys.stdin.buffer.readline):
        try:
            response = await _rpc(json.loads(line), address, token)
        except (ValueError, RecursionError):
            response = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))
        if response is not None:
            # MCP stdio is UTF-8 on every host. A Windows pipe may otherwise use
            # the active ANSI code page, corrupting discovery and non-ASCII replies.
            sys.stdout.buffer.write((_json(response)+"\n").encode("utf-8"))
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    asyncio.run(serve())
