"""Deliver an agent response and optional structured requests to the workspace."""

import json
import subprocess
import tempfile
import threading

import engines


def ask(turn, tools, *, read=False):
    context = turn["context"]
    from . import github_link

    from .context import fit

    cmd = engines.command(turn["route"], tools, turn.get("cli_options"))
    instruction = turn["instructions"]
    from . import workspaces

    with (
        workspaces.project(turn.get("workspace_spec")) as (cwd, rev),
        tempfile.TemporaryFile() as out,
    ):
        if turn.get("workspace_spec"):
            context["checkout"] = dict(revision=rev, folder=str(cwd))
        fit(context,turn["chat_context_bytes"])
        payload = (
            instruction + "\n" + json.dumps(context, ensure_ascii=False)
        ).encode()
        result = subprocess.run(
            cmd,
            input=payload,
            cwd=cwd,
            stdout=out,
            stderr=subprocess.DEVNULL,
            timeout=turn["chat_seconds"],
            shell=False,
        )
        if result.returncode or out.tell() > 20000:
            return {}
        out.seek(0)
        text = out.read().decode("utf8").strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    metadata = {}
    milestone = ""
    proposal = None
    if text.startswith("{"):
        data = json.loads(text)
        if not isinstance(data, dict):
            return {}
        if "github_read" in data and "maestro" in context and not read:
            github_link.enrich(context, data["github_read"])
            return ask(turn, tools, read=True)
        metadata = {
            k: data[k] for k in ("action", "needs_decision", "decision_id", "decision_changed", "decision_state", "reply_agent") if k in data
        }
        if "maestro" in context:
            proposal = data.get("proposal")
        text = data.get("reply", "")
        if context["room"] == "plan":
            milestone = data.get("milestone", "")
    if (
        not isinstance(text, str)
        or len(text) > 3000
        or not isinstance(milestone, str)
        or len(milestone) > 1200
    ):
        return {}
    result = dict(text=text, milestone=milestone, **metadata)
    if proposal is not None:
        result["proposal"] = proposal
        if not text:
            result["text"] = "Please review this proposal."
    return result


def respond(turn, tools, send):
    def run():
        try:
            reply = ask(turn, tools)
        except (OSError, ValueError, subprocess.SubprocessError):
            reply = {}
        try:
            send(id=turn["id"], lease=turn["lease"], **reply)
        except (OSError, ValueError, RuntimeError):
            pass  # A stopped or replaced worker loses its lease.

    threading.Thread(target=run, daemon=True, name="Maestro conversation").start()
