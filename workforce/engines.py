"""Worker-side CLI discovery and fixed, noninteractive provider adapters."""

from pathlib import Path
import os, re, shutil, subprocess, tempfile

TOOLS = {"Codex CLI": "codex", "Claude Code CLI": "claude", "Qwen CLI": "qwen"}
LEVELS = {
    "Codex CLI": ["low", "medium", "high", "xhigh"],
    "Claude Code CLI": ["low", "medium", "high", "xhigh", "max"],
    "Qwen CLI": [],
}


def discover():
    directories = [
        Path.home() / ".local" / "bin",
        *[Path(p) for p in os.get_exec_path() if os.path.isabs(p)],
    ]
    paths = os.pathsep.join(str(f) for f in directories)
    result = {}
    for label, tool in TOOLS.items():
        path = shutil.which(tool + (".exe" if os.name == "nt" else ""), path=paths)
        if path and Path(path).is_absolute():
            result[label] = str(Path(path))
    return result


def validate(route):
    runtime = route.get("runtime")
    if runtime not in TOOLS:
        raise ValueError("Select a supported CLI")
    model = route.get("model", "")
    level = route.get("level", "")
    if not isinstance(model, str) or (
        model and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:@+-]{0,119}", model)
    ):
        raise ValueError("Enter a model ID, without command options.")
    if not isinstance(level, str) or level and level not in LEVELS[runtime]:
        raise ValueError("Unsupported effort level")
    return dict(runtime=runtime, model=model, level=level)


def command(route, tools):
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
            "--sandbox",
            "read-only",
            "--ephemeral",
        ]
        if effort:
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
    elif name == "Claude Code CLI":
        cmd += ["-p", "--tools", "", "--no-session-persistence"]
        if effort:
            cmd += ["--effort", effort]
    else:
        cmd += [
            "--approval-mode",
            "plan",
            "-p",
            "Respond to the request supplied on stdin.",
        ]
    if spec["model"]:
        cmd += ["--model", spec["model"]]
    if name == "Codex CLI":
        cmd += ["-"]
    return cmd


def probe(route, tools, live=False):
    cmd = command(route, tools)
    name = route["runtime"]
    with tempfile.TemporaryDirectory() as tmp:

        def run(args, text="", limit=12):
            return subprocess.run(
                args,
                input=text.encode(),
                capture_output=True,
                cwd=tmp,
                timeout=limit,
                shell=False,
            )

        try:
            if live:
                response = run(cmd, "Reply with exactly MAESTRO_OK. Use no tools.", 75)
                if (
                    response.returncode == 0
                    and response.stdout.strip() == b"MAESTRO_OK"
                ):
                    return "Test passed. The CLI returned MAESTRO_OK."
                return "Test failed. Check login, model access and supported CLI flags."
            if run([cmd[0], "--version"]).returncode:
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
