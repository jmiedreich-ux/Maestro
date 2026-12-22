"""Optional cloud providers for text-only specialist reviews. Never route implicitly."""

import json, re, time, subprocess, tempfile, threading
from model import check
import engines
import platform, queue

LOCK = threading.Lock()
CACHE = {}
LAST_TOOLS = {}
FLAGS = [
    "--disable",
    "apps",
    "--disable",
    "hooks",
    "--disable",
    "multi_agent",
    "--disable",
    "shell_tool",
    "--disable",
    "unified_exec",
    "-c",
    'web_search="disabled"',
]


def cloud(name):
    return name.startswith(("Codex / ", "Claude / "))


def codex_meta(path, cwd):
    proc = subprocess.Popen(
        [path, "app-server", *FLAGS],
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    )
    try:
        deadline = time.monotonic() + 8
        # Windows select() cannot wait on anonymous subprocess pipes.
        lines = queue.Queue()

        def read_lines():
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        threading.Thread(target=read_lines, daemon=True).start()

        def call(i, method, params):
            obj = dict(method=method, params=params)
            if i:
                obj["id"] = i
            proc.stdin.write(json.dumps(obj).encode() + b"\n")
            if not i:
                return
            while time.monotonic() < deadline:
                try:
                    raw = lines.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    break
                if raw is None:
                    break
                result = json.loads(raw)
                if result.get("id") == i:
                    return result.get("result") or {}
            raise ValueError("Codex metadata unavailable.")

        call(
            1,
            "initialize",
            dict(clientInfo=dict(name="maestro", title="Maestro", version="1.0.0")),
        )
        call(None, "initialized", {})
        models = call(2, "model/list", dict(limit=100, includeHidden=False)).get(
            "data", []
        )
        rows = {
            "Codex / " + m["model"]: [
                x["reasoningEffort"] for x in m["supportedReasoningEfforts"]
            ]
            for m in models
            if re.fullmatch(r"[A-Za-z0-9_.-]+", m["model"])
        }
        limits = {}
        try:
            limits = call(3, "account/rateLimits/read", {}).get("rateLimits") or {}
        except ValueError:
            pass
        windows = [
            {k: w.get(k) for k in ("usedPercent", "windowDurationMins", "resetsAt")}
            for w in [limits.get("primary"), limits.get("secondary")]
            if w
        ]
        return rows, windows
    finally:
        proc.terminate()
        try:
            proc.wait(2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def claude_meta(path, cwd):
    """Ask the installed CLI for its picker. No user turn is sent."""
    request = dict(
        type="control_request", request_id="catalog", request=dict(subtype="initialize")
    )
    result = subprocess.run(
        [
            path,
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--tools",
            "",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--setting-sources",
            "",
            "--disable-slash-commands",
        ],
        input=(
            json.dumps(request)
            + "\n"
            + json.dumps(
                dict(
                    type="control_request",
                    request_id="limits",
                    request=dict(subtype="get_usage"),
                )
            )
            + "\n"
        ).encode(),
        capture_output=True,
        cwd=cwd,
        timeout=12,
    )
    levels, ids, aliases = {}, {}, {}
    quota = []
    for line in result.stdout.splitlines():
        msg = json.loads(line)
        if msg.get("type") != "control_response":
            continue
        data = msg.get("response", {}).get("response") or {}
        if msg["response"].get("request_id") == "limits":
            from datetime import datetime

            limits = data.get("rate_limits") or {}
            for k, label in (
                ("five_hour", "5 hours"),
                ("seven_day", "7 days"),
                ("seven_day_opus", "Opus · 7 days"),
                ("seven_day_sonnet", "Sonnet · 7 days"),
            ):
                window = limits.get(k) if isinstance(limits, dict) else None
                if not isinstance(window, dict):
                    continue
                used = window.get("utilization_precise")
                if used is None:
                    used = window.get("utilization")
                if not isinstance(used, (int, float)):
                    continue
                try:
                    reset = int(datetime.fromisoformat(window["resets_at"]).timestamp())
                except (KeyError, ValueError, TypeError, OverflowError):
                    reset = None
                quota.append(dict(label=label, usedPercent=used, resetsAt=reset))
            continue
        for item in data.get("models", []):
            value = item.get("value", "")
            label = item.get("displayName", "")
            match = re.fullmatch(
                r"(Opus|Sonnet|Haiku|Fable) (\d+(?:\.\d+){0,2})", label
            )
            if not match:
                continue
            family = match[1].lower()
            model_id = "claude-" + family + "-" + match[2].replace(".", "-")
            name = "Claude / " + label
            if value == family:
                aliases["Claude / " + family] = name
            elif value == model_id or re.fullmatch(
                re.escape(model_id) + r"-\d{8}", value
            ):
                model_id = value
            else:
                continue
            ids[name] = model_id
            levels[name] = [
                v
                for v in (item.get("supportedEffortLevels") or [])
                if v in ("low", "medium", "high", "xhigh", "max")
            ]
    ordered = {}
    for family in ("Fable", "Opus", "Sonnet", "Haiku"):
        names = [k for k in levels if k.startswith("Claude / " + family + " ")]
        for name in sorted(
            names, key=lambda k: tuple(map(int, k.split()[-1].split("."))), reverse=True
        ):
            ordered[name] = levels[name]
    return ordered, ids, aliases, quota


def metadata(refresh=False):
    with LOCK:
        tools = engines.discover()
        if (
            not refresh
            and CACHE.get("at", 0) > time.time() - 60
            and tools == LAST_TOOLS
        ):
            return CACHE.copy()
        LAST_TOOLS.clear()
        LAST_TOOLS.update(tools)
        levels = {}
        ids, aliases = {}, {}
        claude_windows = []
        windows = []
        status = {"Claude": "CLI not installed", "Codex": "CLI not installed"}
        with tempfile.TemporaryDirectory() as cwd:
            versions = {}
            for runtime, exe in tools.items():
                try:
                    result = subprocess.run(
                        engines.executable(exe)+["--version"], cwd=cwd, capture_output=True, timeout=4
                    )
                    match = re.search(rb"\b\d+\.\d+\.\d+[\w.-]*", result.stdout)
                    if result.returncode == 0 and match:
                        versions[runtime] = match[0].decode("ascii")
                except (OSError, subprocess.SubprocessError):
                    pass
            if "Codex CLI" in versions:
                try:
                    rows, windows = codex_meta(tools["Codex CLI"], cwd)
                    levels.update(rows)
                    status["Codex"] = "Catalog available" if rows else "Check sign-in"
                except (ValueError, KeyError, OSError, TypeError):
                    status["Codex"] = "Catalog unavailable"
            if "Claude Code CLI" in versions:
                status["Claude"] = "Check sign-in"
                try:
                    res = subprocess.run(
                        [tools["Claude Code CLI"], "auth", "status", "--json"],
                        capture_output=True,
                        cwd=cwd,
                        timeout=5,
                    )
                    if res.returncode == 0 and json.loads(res.stdout).get("loggedIn"):
                        status["Claude"] = "Signed in · catalog unavailable"
                        rows, ids, aliases, claude_windows = claude_meta(
                            tools["Claude Code CLI"], cwd
                        )
                        if rows:
                            levels.update(rows)
                            status["Claude"] = (
                                "Signed in · " + str(len(rows)) + " versions"
                            )
                except (
                    OSError,
                    ValueError,
                    subprocess.SubprocessError,
                    AttributeError,
                    TypeError,
                ):
                    pass
        CACHE.update(
            host=platform.node(),
            versions=versions,
            ids=ids,
            aliases=aliases,
            at=time.time(),
            status=status,
            levels=levels,
            windows=windows,
            claudeWindows=claude_windows,
        )
        return CACHE.copy()


def delivery_catalog(runtime):
    """Use the CLI's local picker for Codex. Leave account polling to Settings."""
    if runtime == "Codex CLI":
        path = engines.discover().get(runtime)
        if not path:
            return {}
        try:
            with tempfile.TemporaryDirectory() as cwd:
                def read(*args):
                    return subprocess.check_output([path, *args], cwd=cwd, timeout=4,
                                                   stderr=subprocess.DEVNULL)

                version = re.search(rb"\b\d+\.\d+\.\d+[\w.-]*", read("--version"))
                rows = json.loads(read("debug", "models"))["models"]
                models = {
                    row["slug"]: [v["effort"] for v in row["supported_reasoning_levels"]
                                  if v["effort"] in engines.LEVELS[runtime]]
                    for row in rows if row["visibility"] == "list"
                    and re.fullmatch(r"[A-Za-z0-9_.-]+", row["slug"])
                }
                if version and models:
                    return {runtime: dict(version=version[0].decode("ascii"), models=models)}
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            # Older installations may only support app-server model/list.
            pass
    return host_catalog([runtime])


def host_catalog(tools):
    """Return only executable model IDs and efforts for this worker account."""
    if not tools:
        return {}
    info = metadata()
    result = {}
    if "Qwen CLI" in tools and info["versions"].get("Qwen CLI")=="0.30.8":
        from . import specialists
        # Probe loopback model endpoints only, independently of provider sign-ins.
        with LOCK:
            if CACHE.get("qwen_at",0)<time.time()-60:
                CACHE.update(qwen_models={m:[] for m in specialists.installed() if m.lower().startswith("qwen")},
                             qwen_at=time.time())
            models=CACHE.get("qwen_models",{})
        if models:
            result["Qwen CLI"]=dict(version="0.30.8",models=dict(models))
    for label, levels in info["levels"].items():
        runtime = "Claude Code CLI" if label.startswith("Claude / ") else "Codex CLI"
        if runtime not in tools or runtime not in info["versions"]:
            continue
        key = info["ids"].get(label, label.split(" / ", 1)[1])
        result.setdefault(runtime, dict(version=info["versions"][runtime], models={}))[
            "models"
        ][key] = [v for v in levels if v in engines.LEVELS[runtime]]
    return result


def options(local, refresh=False):
    info = metadata(refresh)
    return dict(info, local=local, models=local + list(info["levels"]))


def validate(policy, models, efforts, consent):
    check(isinstance(efforts, dict), "Check effort.")
    for m in models:
        check(m in policy["enabled"], "Model disabled or unavailable. Check Settings.")
        level = efforts.get(m, "")
        check(
            isinstance(level, str)
            and (not level or level in policy["levels"].get(m, [])),
            "Unsupported reasoning effort.",
        )
        if cloud(m):
            check(
                consent is True,
                "Confirm sharing evidence with the selected cloud provider.",
            )


def invoke(name, effort, prompt, source, images=(), runtime_options=None, workspace_spec=None):
    from . import mission
    prompt = mission.include(prompt)
    from . import settings_files
    provider, model = name.split(" / ", 1)
    info = metadata(True)
    name = info["aliases"].get(name, name)
    levels = info["levels"]
    if provider == "Claude":
        model = info["ids"].get(name)
        check(model, "Claude model unavailable.")
    check(
        name in levels and (not effort or effort in levels[name]), "Model unavailable."
    )
    tools = engines.discover()
    if runtime_options is not None:
        tool="Codex CLI" if provider=="Codex" else "Claude Code CLI"
        flags=engines.native_flags(tool,runtime_options.get(tool,{}))
        if provider=="Codex":
            cmd=[tools[tool],"exec","--skip-git-repo-check","--ephemeral","--json",*flags,"--model",model]
            if effort:
                cmd+=["-c","model_reasoning_effort="+json.dumps(effort)]
            cmd+=["-"]
        else:
            cmd=[tools[tool],"-p","--no-session-persistence","--output-format","json",*flags,"--model",model]
            if effort:
                cmd+=["--effort",effort]
    elif provider == "Codex":
        cmd = [
            tools["Codex CLI"],
            "exec",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--json",
            *FLAGS,
            "--model",
            model,
        ]
        if effort:
            cmd += ["-c", "model_reasoning_effort=" + json.dumps(effort)]
        cmd += ["-"]
    else:
        cmd = [
            tools["Claude Code CLI"],
            "-p",
            "--tools",
            "",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--setting-sources",
            "",
            "--disable-slash-commands",
            "--output-format",
            "json",
            "--model",
            model,
        ]
        if effort:
            cmd += ["--effort", effort]
    payload = prompt + "\n\n" + source
    if images:
        check(provider == "Claude", "Visual review requires a compatible provider.")
        blocks = [dict(type="text", text=payload)]
        for filename, mime, data in images:
            blocks.extend(
                [
                    dict(type="text", text=filename),
                    dict(
                        type="image",
                        source=dict(type="base64", media_type=mime, data=data),
                    ),
                ]
            )
        cmd[cmd.index("--output-format") + 1] = "stream-json"
        cmd += ["--input-format", "stream-json", "--verbose"]
        payload = (
            json.dumps(dict(type="user", message=dict(role="user", content=blocks)))
            + "\n"
        )
    from v2 import worktrees as workspaces
    with workspaces.review(workspace_spec) as (cwd, revision):
        res = subprocess.run(
            cmd,
            input=payload.encode(),
            capture_output=True,
            cwd=cwd,
            timeout=settings_files.options()["review_seconds"],
        )
    check(res.returncode == 0, "Provider failed.")
    usage = {}
    text = ""
    if provider == "Codex":
        for line in res.stdout.splitlines():
            obj = json.loads(line)
            if obj.get("type") == "turn.completed":
                usage = obj.get("usage") or {}
            item = obj.get("item") or {}
            if (
                obj.get("type") == "item.completed"
                and item.get("type") == "agent_message"
            ):
                text = item["text"]
    else:
        result = (
            next(
                (
                    obj
                    for obj in map(json.loads, res.stdout.splitlines())
                    if obj.get("type") == "result"
                ),
                {},
            )
            if images
            else json.loads(res.stdout)
        )
        check(not result.get("is_error"), "Claude failed.")
        text = result["result"]
        usage = result.get("usage") or {}
    check(text.strip(), "Empty response.")
    return text, {
        key: usage.get(key)
        for key in (
            "input_tokens",
            "output_tokens",
            "cached_input_tokens",
            "cache_read_input_tokens",
        )
        if isinstance(usage.get(key), int)
    }
