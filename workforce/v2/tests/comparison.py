"""Linux comparison of the actual interactive terminal and app-server request."""
import asyncio
import difflib
import os
import re
import select
import subprocess
import time

from .standin import blocks


def terminal(executable, box, question):
    import pty
    import termios
    main, child = pty.openpty()
    termios.tcsetwinsize(child, (40, 140))
    output = bytearray()
    with subprocess.Popen([executable, "--no-daemon", "--no-alt-screen", question], env=box.env, cwd=box.cwd,
                          stdin=child, stdout=child, stderr=child) as proc:
        try:
            start = time.monotonic()
            while not box.requests:
                if proc.poll() is not None or time.monotonic() - start > 18:
                    raise RuntimeError("Interactive CLI did not send the request. " +
                                       re.sub(r"\x1b\[.*?[a-zA-Z]", "", output.decode(errors="replace"))[-900:])
                if select.select([main], [], [], 0.2)[0]:
                    data = os.read(main, 65536)
                    output.extend(data)
                    if b"\x1b[6n" in data:
                        os.write(main, b"\x1b[1;1R")
            return box.requests[0]
        finally:
            proc.terminate()
            os.close(main)
            os.close(child)


async def compare(trial, *, strict=False):
    box = trial.box
    question = "Measure the CLI request"
    direct = await asyncio.to_thread(terminal, trial.agent.executable, box, question)
    await trial.start()
    try:
        await trial.send(question)
        await trial.until("turn.completed")
        actual = box.requests[-1]
        for body in (direct, actual):
            assert blocks(body, "user")[-1] == question
        for k in ("model", "reasoning", "instructions"):
            assert actual.get(k) == direct.get(k), k
        def prompts(body):
            return [x for x in blocks(body, "developer") + blocks(body, "system")
                    if x != trial.spec.instructions]
        def tools(body):
            return {tool.get("name", tool["type"]): tool for tool in body["tools"]}
        cli, api = tools(direct), tools(actual)
        print("Only terminal", sorted(cli.keys()-api.keys()), "only adapter", sorted(api.keys()-cli.keys()))
        print("Changed tool definitions", [k for k in cli.keys() & api.keys() if cli[k] != api[k]])
        a, b = prompts(direct), prompts(actual)
        diff = list(difflib.unified_diff("\n".join(a).splitlines(), "\n".join(b).splitlines(), n=0))
        print("Instruction differences", len(diff), "\n".join(diff)[:2200])
        assert not diff
        # The specification records these differences in the native 0.179.0
        # clients. Keep the raw difference visible and reject any new drift.
        if strict:
            assert cli == api, "The native clients expose different tools"
        assert cli.keys()-api.keys() <= {
            "list_mcp_resource_templates", "list_mcp_resources",
            "read_mcp_resource", "mcp__codex_tui"}
        assert api.keys()-cli.keys() <= {"goals"}
        assert all(cli[k] == api[k] for k in cli.keys() & api.keys())
        print("PASS interactive CLI comparison against documented baseline", direct["model"], direct.get("reasoning"))
    finally:
        await trial.agent.close()
