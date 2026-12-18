"""Optional cloud providers for text-only specialist reviews. Never route implicitly."""

import json, os, re, time, subprocess, tempfile, threading, select
from model import check
import engines

LOCK = threading.Lock()
CACHE = {}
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
        pending = b""

        def call(i, method, params):
            nonlocal pending
            obj = dict(method=method, params=params)
            if i:
                obj["id"] = i
            proc.stdin.write(json.dumps(obj).encode() + b"\n")
            if not i:
                return
            while time.monotonic() < deadline:
                if b"\n" not in pending:
                    if not select.select(
                        [proc.stdout], [], [], max(0, deadline - time.monotonic())
                    )[0]:
                        break
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    pending += chunk
                    continue
                raw, pending = pending.split(b"\n", 1)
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
        if not refresh and CACHE.get("at", 0) > time.time() - 300:
            return CACHE.copy()
        tools = engines.discover()
        levels = {}
        ids, aliases = {}, {}
        claude_windows = []
        windows = []
        status = {"Claude": "CLI not installed", "Codex": "CLI not installed"}
        with tempfile.TemporaryDirectory() as cwd:
            if "Codex CLI" in tools:
                try:
                    rows, windows = codex_meta(tools["Codex CLI"], cwd)
                    levels.update(rows)
                    status["Codex"] = "Catalog available" if rows else "Check sign-in"
                except (ValueError, KeyError, OSError, TypeError):
                    status["Codex"] = "Catalog unavailable"
            if "Claude Code CLI" in tools:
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
            ids=ids,
            aliases=aliases,
            at=time.time(),
            status=status,
            levels=levels,
            windows=windows,
            claudeWindows=claude_windows,
        )
        return CACHE.copy()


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


def invoke(name, effort, prompt, source):
    provider, model = name.split(" / ", 1)
    info = metadata()
    name = info["aliases"].get(name, name)
    levels = info["levels"]
    if provider == "Claude":
        model = info["ids"].get(name)
        check(model, "Claude model unavailable.")
    check(
        name in levels and (not effort or effort in levels[name]), "Model unavailable."
    )
    tools = engines.discover()
    if provider == "Codex":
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
    with tempfile.TemporaryDirectory() as cwd:
        res = subprocess.run(
            cmd,
            input=(prompt + "\n\n" + source).encode(),
            capture_output=True,
            cwd=cwd,
            timeout=300,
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
        result = json.loads(res.stdout)
        check(not result.get("is_error"), "Claude failed.")
        text = result["result"]
        usage = result.get("usage") or {}
    check(text.strip(), "Empty response.")
    return text[:5000], {
        key: usage.get(key)
        for key in (
            "input_tokens",
            "output_tokens",
            "cached_input_tokens",
            "cache_read_input_tokens",
        )
        if isinstance(usage.get(key), int)
    }
