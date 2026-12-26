"""Worker-side CLI discovery and fixed, noninteractive provider adapters."""

from pathlib import Path
import os, re, shutil, subprocess, tempfile

TOOLS = {"Codex CLI": "codex", "Claude Code CLI": "claude", "Qwen CLI": "qwen"}
# Only the host's verified tool selector writes these absolute paths.
selected_tools = {}
LEVELS = {
    "Codex CLI": ["low", "medium", "high", "xhigh"],
    "Claude Code CLI": ["low", "medium", "high", "xhigh", "max"],
    "Qwen CLI": [],
}


def run_background(task):
    """Run a worker or companion loop without allocating Windows console windows."""
    import asyncio
    if os.name != "nt":
        return asyncio.run(task)

    # Claude's SDK uses AnyIO, which passes creationflags=0 to the current
    # loop. Keep this local to Maestro's background loop, including SDK resumes.
    class BackgroundLoop(asyncio.ProactorEventLoop):
        async def subprocess_exec(self, *args, **kwargs):
            flags = kwargs.get("creationflags", 0)
            if not flags & (subprocess.CREATE_NEW_CONSOLE | subprocess.DETACHED_PROCESS):
                kwargs["creationflags"] = flags | subprocess.CREATE_NO_WINDOW
            return await super().subprocess_exec(*args, **kwargs)

    with asyncio.Runner(loop_factory=BackgroundLoop) as runner:
        return runner.run(task)


def discover():
    directories = [
        Path.home() / ".local" / "bin",
        *[Path(p) for p in os.get_exec_path() if os.path.isabs(p)],
    ]
    pinned = os.environ.get("MAESTRO_CLI_BIN")
    if pinned and os.path.isabs(pinned):
        directories.insert(0, Path(pinned))
    paths = os.pathsep.join(str(f) for f in directories)
    result = {}
    for label, tool in TOOLS.items():
        if tool in selected_tools:
            result[label] = str(selected_tools[tool])
            continue
        path = shutil.which(tool + (".exe" if os.name == "nt" else ""), path=paths)
        if not path and label=="Qwen CLI" and os.name=="nt":
            shim=shutil.which("qwen.cmd",path=paths)
            if shim:
                entry=Path(shim).parent / "node_modules/@qwen-code/qwen-code/cli-entry.js"
                if not entry.is_file():
                    entry=Path(shim).parent.parent / "@qwen-code/qwen-code/cli-entry.js"
                if entry.is_file() and shutil.which("node",path=paths):
                    path=str(entry)
        if path and Path(path).is_absolute():
            result[label] = str(Path(path))
    return result


def executable(path):
    if str(path).endswith((".js",".mjs",".cjs")):
        return [shutil.which("node") or "node",str(path)]
    return [str(path)]


def validate(route):
    runtime = route.get("runtime")
    if runtime not in TOOLS:
        raise ValueError("Select a supported CLI")
    model = route.get("model", "")
    level = route.get("level", "")
    if not isinstance(model, str) or (
        model and not (runtime=="Qwen CLI" and model=="Qwen4 35B-A3B") and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:@+-]{0,119}", model)
    ):
        raise ValueError("Enter a model ID, without command options.")
    if not isinstance(level, str) or level and level not in LEVELS[runtime]:
        raise ValueError("Unsupported effort level")
    return dict(runtime=runtime, model=model, level=level)


# Empty options deliberately leave CLI permission and tool policy to the host.
OPTIONS = {
    "Qwen CLI": {"permission":("default","plan","auto-edit","auto")},
    "Codex CLI": {
        "sandbox": ("read-only", "workspace-write"),
        "approval": ("on-request", "never", "review"),
        "network": ("on", "off"),
        "search": ("disabled", "cached", "live"),
        "agents": ("on", "off"),
        "shell": ("on", "off"),
        "apps": ("on", "off"),
        "hooks": ("on", "off"),
        "summary": ("auto", "concise", "detailed", "none"),
        "profile": "profile",
    },
    "Claude Code CLI": {
        "prompts": ("none",),
        "permission": ("manual", "auto", "acceptEdits", "plan", "dontAsk"),
        "tools": ("default", "inspect", "none"),
        "settings": ("user", "user,project", "user,project,local", "none"),
        "mcp": ("off",),
        "skills": ("off",),
        "browser": ("off",),
        "budget": "budget",
    },
}


def validate_options(runtime, options):
    if not isinstance(options, dict) or runtime not in OPTIONS:
        raise ValueError("Choose a supported runtime.")
    for k, v in options.items():
        allowed = OPTIONS[runtime].get(k)
        if not isinstance(v, str) or not allowed:
            raise ValueError("Unknown runtime option.")
        if allowed == "profile":
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", v):
                raise ValueError("Enter a local profile name without paths or flags.")
        elif allowed == "budget":
            if not re.fullmatch(r"[0-9]{1,6}(?:[.][0-9]{1,2})?", v) or float(v) <= 0:
                raise ValueError("Enter a positive USD budget with up to two decimals.")
        elif v not in allowed:
            raise ValueError("Unsupported value for " + k + ".")
    if options.get("sandbox") == "read-only" and (
        options.get("approval") == "review" or options.get("network") == "on"
    ):
        raise ValueError(
            "Read-only mode conflicts with workspace networking or automatic review."
        )
    return dict(options)


def native_flags(runtime, options):
    o = validate_options(runtime, options)
    args = []
    if runtime == "Codex CLI":
        if "profile" in o:
            args += ["--profile", o["profile"]]
        if o.get("approval") == "review":
            args += ["--approve-for-me"]
        else:
            if "sandbox" in o:
                args += ["--sandbox", o["sandbox"]]
            if "approval" in o:
                args += ["-c", 'approval_policy="' + o["approval"] + '"']
        for k, setting in (
            ("search", "web_search"),
            ("summary", "model_reasoning_summary"),
        ):
            if k in o:
                args += ["-c", setting + '="' + o[k] + '"']
        if "network" in o:
            args += [
                "-c",
                "sandbox_workspace_write.network_access="
                + str(o["network"] == "on").lower(),
            ]
        for k, feature in (
            ("agents", "multi_agent"),
            ("agents", "multi_agent_v2"),
            ("shell", "shell_tool"),
            ("apps", "apps"),
            ("hooks", "hooks"),
        ):
            if k in o:
                args += ["--enable" if o[k] == "on" else "--disable", feature]
    elif runtime=="Qwen CLI":
        if o.get("permission"):
            args += ["--approval-mode",o["permission"]]
    else:
        if o.get("prompts") == "none":
            args += ["--permission-prompts", "none"]
        if "permission" in o:
            args += ["--permission-mode", o["permission"]]
        if "settings" in o:
            args += [
                "--setting-sources",
                "" if o["settings"] == "none" else o["settings"],
            ]
        if "tools" in o:
            args += [
                "--tools",
                {"default": "default", "none": "", "inspect": "Read,Glob,Grep"}[
                    o["tools"]
                ],
            ]
        if o.get("mcp") == "off":
            args += ["--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
        if o.get("skills") == "off":
            args += ["--disable-slash-commands"]
        if o.get("browser") == "off":
            args += ["--no-chrome"]
        if "budget" in o:
            args += ["--max-budget-usd", o["budget"]]
    return args


def command(route, tools, options=None):
    spec = validate(route)
    name = spec["runtime"]
    if name not in tools:
        raise ValueError("CLI unavailable to the worker account")
    cmd = [tools[name]]
    effort = spec["level"]
    if name == "Codex CLI":
        cmd += [
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
            *native_flags(name, options or {}),
        ]
        if effort:
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
    else:
        raise ValueError("Open the agent’s conversation to use this live session.")
    if spec["model"]:
        cmd += ["--model", spec["model"]]
    if name == "Codex CLI":
        cmd += ["-"]
    return cmd


def qwen_probe(folder, route, path):
    import uuid
    from v2.base import SessionSpec
    from v2.qwen import Qwen

    async def run():
        adapter=Qwen(path, folder/"logs")
        try:
            await adapter.open(SessionSpec("probe","probe","probe",provider="qwen",cwd=folder,
                                           model=route["model"],permission="plan"))
            await adapter.send("Reply only MAESTRO_OK. Do not use tools.",uuid.uuid4().hex)
            async for event in adapter.events():
                if event.type=="request.opened":
                    await adapter.decide(event.data["id"],dict(behavior="deny"))
                if event.type=="turn.completed" and adapter.last_text.strip()=="MAESTRO_OK":
                    return "Test passed. Qwen returned MAESTRO_OK."
                if event.type in ("turn.failed","turn.completed","turn.stopped","session.state"):
                    break
            return "Test failed. Check the local Qwen endpoint and model."
        finally:
            await adapter.close()
    return run_background(run())


def probe(route, tools, live=False):
    name = route["runtime"]
    cmd = executable(tools[name]) if name in ("Claude Code CLI","Qwen CLI") else command(route, tools)
    with tempfile.TemporaryDirectory() as tmp:

        def run(args, text="", limit=12):
            return subprocess.run(
                args,
                input=text.encode(),
                capture_output=True,
                cwd=tmp,
                timeout=limit,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

        try:
            if live and name=="Qwen CLI":
                return qwen_probe(Path(tmp),validate(route),tools[name])
            if live and name == "Claude Code CLI":
                from v2.claude import probe
                return probe(Path(tmp), validate(route), cmd[0])
            if live:
                response = run(cmd, "Reply with exactly MAESTRO_OK. Use no tools.", 75)
                if (
                    response.returncode == 0
                    and response.stdout.strip() == b"MAESTRO_OK"
                ):
                    return "Test passed. The CLI returned MAESTRO_OK."
                return "Test failed. Check login, model access and supported CLI flags."
            if run(executable(tools[name])+["--version"]).returncode:
                return "CLI failed its version check."
            if name == "Qwen CLI":
                return "CLI detected. Use Test connection to confirm model access."
            auth = run(
                [cmd[0], "login", "status"]
                if name == "Codex CLI"
                else [cmd[0], "auth", "status"]
            )
            return (
                "Signed in on this machine."
                if auth.returncode == 0
                else "Login not confirmed. Sign in under the worker account."
            )
        except subprocess.TimeoutExpired:
            return "The CLI timed out."
        except OSError:
            return "The worker could not launch this CLI."
