"""Real CLI lifecycle checks. Every command and transcript is local and disposable."""
import asyncio
import subprocess
import uuid

from .standin import blocks, command, reply, function


def scenario(body):
    current = blocks(body, "user")[-1]
    if reply(body) == "Command returned.":
        return "Command returned."
    if current == "Stream a command":
        return command(body, "sleep 0.4; echo first; sleep 2; echo second")
    if current == "Steer this command":
        return command(body, "sleep 0.4; echo steering; sleep 3; echo finished")
    if current == "Call team tool":
        tools = [t for t in body["tools"] if "maestro" in t.get("name", "")]
        if not tools:
            return "Maestro was missing from the tool list."
        tool = tools[0]
        item = function("ping", {})
        if tool["type"] == "namespace":
            item["namespace"] = tool["name"]
        else:
            item["name"] = tool["name"]
        return item
    if current.startswith("Git check "):
        return command(body, current.removeprefix("Git check "))
    return reply(body)


async def lifecycle(trial, second, executable):
    box = trial.box
    box.server.script = scenario
    original = "Exact message\n  keep indentation, quotes \"{}\" and punctuation — ✓"
    await trial.send(original)
    await trial.until("text.delta")
    await trial.agent.server.route(dict(method="future/unknown", params=dict(threadId=trial.sid)))
    assert trial.agent.server.ignored["future/unknown"] == 1
    await trial.until("text.delta")
    await trial.until("turn.completed")
    assert blocks(box.requests[-1], "user")[-1] == original
    await trial.send("Continue")
    await trial.until("turn.completed")
    assert original in blocks(box.requests[-1], "user")
    assert "Received your message." in blocks(box.requests[-1], "assistant")
    print("PASS verbatim text, streaming, unknown event and memory")
    await trial.send("Stream a command")
    await trial.until("output.delta", lambda e: "first" in e.data["text"])
    item = await trial.until("item.completed", lambda e: e.data["kind"] == "command")
    assert item.data["exit"] == 0 and "second" in str(item.data)
    await trial.until("turn.completed")
    print("PASS command, incremental output and exit")
    for original, start in [("Steer this sentence", "text.delta"), ("Steer this command", "output.delta")]:
        await trial.send(original)
        await trial.until(start)
        instruction = "Changed direction " + uuid.uuid4().hex
        assert await trial.agent.steer(instruction, uuid.uuid4().hex)
        await trial.until("turn.completed")
        assert instruction in blocks(box.requests[-1], "user")
        print("PASS", original)
    await trial.send("Interrupt this")
    await trial.until("text.delta")
    await trial.agent.stop()
    await trial.until("turn.stopped")
    await trial.send("After interrupt")
    await trial.until("turn.completed")
    print("PASS stop and send")
    await second.start()
    assert trial.agent.process.pid == second.agent.process.pid
    await asyncio.gather(trial.send("First room"), second.send("Second room"))
    await asyncio.gather(trial.until("text.delta"), second.until("text.delta"))
    await asyncio.gather(trial.until("turn.completed"), second.until("turn.completed"))
    assert trial.sid != second.sid
    assert {"First room", "Second room"} == {blocks(v, "user")[-1] for v in box.requests[-2:]}
    await second.agent.close()
    print("PASS shared process, two simultaneous threads")
    await trial.send("Interrupted by host exit")
    await trial.until("text.delta")
    proc = trial.agent.process
    proc.kill()
    await proc.wait()
    await trial.agent.close()
    trial.spec.provider_session_id = trial.sid
    trial.agent = type(trial.agent)(executable=executable, log_dir=box.root / "logs", env=box.env)
    assert await trial.agent.resume(trial.spec) == trial.sid
    trial.stream = trial.agent.events()
    assert "interrupted" in str(trial.agent.history).lower(), str(trial.agent.history)[-600:]
    await trial.send("Confirm recovery")
    await trial.until("turn.completed")
    assert "First room" in blocks(box.requests[-1], "user")
    print("PASS process kill, resume, earlier exchange retained")
    rule = "Updated project rule " + uuid.uuid4().hex
    await trial.agent.inject(rule)
    await trial.send("Is the new instruction present?")
    await trial.until("turn.completed")
    assert rule in str(blocks(box.requests[-1], "developer"))
    print("PASS live instruction update")
    await trial.agent.close()
    result = await asyncio.to_thread(subprocess.run,
        [executable, "exec", "resume", trial.sid, "Verify terminal handoff"],
        env=box.env, cwd=box.cwd, capture_output=True, timeout=40)
    assert result.returncode == 0, result.stderr[-600:]
    assert "Confirm recovery" in blocks(box.requests[-1], "user")
    print("PASS terminal resume")


async def git_check(trial):
    box = trial.box
    box.server.script = scenario
    env = dict(box.env, GIT_CONFIG_NOSYSTEM="1")
    def git(*args):
        return subprocess.check_output(["git", *args], env=env, cwd=box.cwd, text=True).strip()
    git("config", "user.name", "Maestro check")
    git("config", "user.email", "check@localhost")
    remote = box.root / "destination.git"
    git("init", "--bare", "-q", str(remote))
    git("remote", "add", "origin", str(remote))
    (box.cwd / "contract.txt").write_text("Isolated adapter check\n")
    rules = box.home / "rules"
    rules.mkdir(exist_ok=True)
    (rules / "git.rules").write_text(
        'prefix_rule(pattern=["git","add"],decision="allow")\n'
        'prefix_rule(pattern=["git","commit"],decision="allow")\n'
        'prefix_rule(pattern=["git","push"],decision="forbidden")\n')
    await trial.start()
    for script in ("git add contract.txt", "git commit -m check", "git push origin HEAD:refs/heads/check"):
        await trial.send("Git check " + script)
        await trial.until("turn.completed")
        assert any(v.get("type") == "function_call_output" for v in box.requests[-1]["input"])
        if " add " in script:
            assert git("diff", "--cached", "--name-only") == "contract.txt"
        elif " commit " in script:
            assert git("show", "HEAD:contract.txt") == "Isolated adapter check"
        else:
            outputs = [v["output"] for v in box.requests[-1]["input"]
                       if v.get("type") == "function_call_output"]
            assert "forbid" in outputs[-1].lower() and "git push" in outputs[-1], outputs[-1]
            assert not git("ls-remote", "origin"), "Git push should have been rejected"
    print("PASS local add and commit, push refused")
    await trial.agent.close()
