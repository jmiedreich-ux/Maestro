"""Paired Stage 2 or --full Stage 8 benchmark. No model calls unless --run is specified.

The bare arm talks directly to the installed Codex CLI's stdio app-server.
This allows comparable first-token timing without buffering an entire exec message.
The other arm uses Runtime.deliver, Manager, the local link and V2 storage.
Each arm receives the same developer instructions and tool settings. Consequently
there are no V2-only tokens to subtract. No real conversation is replayed.
"""
import argparse
import ast
import asyncio
from contextlib import closing
from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from statistics import median
import subprocess
import tempfile
import time
from types import SimpleNamespace

import model
from network import conversations, agent_files, machines, providers
from ..codex import Codex
from ..runtime import Runtime
from .historical import CASES, structural


MODEL, EFFORT = "gpt-6-astra", "high"
PRIVATE = ("Work only in the supplied local checkout. Do not access outside files, network, "
           "teammates or external services, commit, or change configuration. ")
TASKS = [
    ("questions", "aeacdf54cf89b4f860b10f5f4e1c86368fae544a",
     PRIVATE + "Read workforce/network/conversation_view.py. A genuinely new Leader question "
     "can be absorbed into an older question when a thread is quoted. Name the function and "
     "the two fields involved, and explain which should select the decision to update. "
     "Answer in one sentence. No edits."),
    ("peer-limit", "5c5a3df400d3e5c938f823014596346ef3dd5935",
     PRIVATE + "In workforce/network/dialogue.py only, fix ask so the context fit uses the "
     "server-provided turn['chat_context_bytes'] value after checkout metadata is added "
     "and before serializing the prompt. Keep one fit call. Check syntax."),
    ("envelope", "dd245c50a15d0d45de8e701070458752d69367f0",
     PRIVATE + "In workforce/network/source_review.py only, extract envelope(answer) and use "
     "it from report. Accept a single complete JSON object, plain or inside a complete bare "
     "or json Markdown fence. Reject truncated, multiple, nonobject or trailing content by "
     "returning an empty dict. Keep the rest of the public interface and check syntax."),
]


FULL = TASKS + [(name, revision, PRIVATE + "Edit only workforce/network/" + file +
                 ". " + request + " Check syntax.")
                for name, (revision, file, request) in CASES.items()]


def target(name):
    filename = CASES[name][1] if name in CASES else (
        "dialogue.py" if name == "peer-limit" else "source_review.py")
    return "workforce/network/" + filename


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, stderr=subprocess.PIPE)


def checkout(git, commit, cwd):
    cwd.mkdir(parents=True, exist_ok=True)
    run("git", "init", "-q", str(cwd))
    run("git", "fetch", "-q", "--no-tags", "--depth=1", str(git), commit, cwd=cwd)
    run("git", "checkout", "-q", "--detach", commit, cwd=cwd)
    if run("git", "remote", cwd=cwd).strip() or run("git", "rev-parse", "HEAD", cwd=cwd).strip() != commit:
        raise RuntimeError("Checkout does not match the pinned source")


def score(name, cwd, answer):
    changes = run("git", "status", "--porcelain", "--untracked-files=all", cwd=cwd).splitlines()
    if name == "questions":
        text = re.sub(r"[\x60*]","",answer.lower())
        if re.search(r"\bdecision_id\b.{0,25}\b(?:ignored|ignore|never|not|unrelated|irrelevant)\b(?!\s+(?:the\s+)?(?:quoted\s+)?reply_to)|"
                     r"\breply_to\b\s+(?:alone|only|should|must)\s+(?!not|never)|"
                     r"\b(?:ignore|rather than|instead of|not)\s+(?:the\s+)?(?:explicit\s+)?decision_id\b",text):
            return False
        return not changes and all(k in text for k in ("leader_message", "reply_to", "decision_id")) and bool(
            re.search(r"(?:only|explicit|should|must|sole)\b.{0,70}\bdecision_id\b|"
                      r"\bdecision_id\b.{0,45}\b(?:only|alone|explicit|should|must)\b", text, re.S))
    file = target(name)
    if changes != [" M " + file] or (cwd / file).is_symlink():
        return False
    code = (cwd / file).read_text()
    tree = ast.parse(code)
    compile(tree, file, "exec")
    if name in CASES:
        return structural(name, tree, cwd)
    functions = {v.name: v for v in tree.body if isinstance(v, ast.FunctionDef)}
    if name == "peer-limit":
        ask = functions["ask"]
        calls = [v for v in ast.walk(ask) if isinstance(v, ast.Call) and ast.unparse(v.func) == "fit"]
        if len(calls) != 1:
            return False
        call = calls[0]
        assignments = {ast.unparse(t): x for x in ast.walk(ask) if isinstance(x, ast.Assign) for t in x.targets}
        return (assignments["context['checkout']"].lineno < call.lineno < assignments["payload"].lineno
                and "turn['chat_context_bytes']" in ast.unparse(call) and "context" in ast.unparse(call))
    if "envelope" not in functions or not any(isinstance(v, ast.Call) and ast.unparse(v.func) == "envelope"
                                               for v in ast.walk(functions["report"])):
        return False
    # Never execute candidate code on the host. Exercise the extracted parser
    # against the repository's real release manifest inside a read-only sandbox.
    source = "\n".join(ast.unparse(v) for v in tree.body if isinstance(v, ast.Import))
    source += "\n" + ast.unparse(functions["envelope"]) + "\n"
    source += "raw=" + repr((cwd / "workforce/release.json").read_text()) + "\n"
    source += """
import json
obj = json.loads(raw)
fence = chr(96)*3
for v in (raw, fence+'json\\n'+raw+fence, fence+'\\n'+raw+fence):
    assert envelope(v)==obj
for v in (raw+raw, raw+'tail', raw.strip()[:-1], '['+raw+']', fence+'json\\n'+raw, raw+fence):
    assert envelope(v)=={}
print('verified')
"""
    result = subprocess.run(["bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/usr", "/usr",
                             "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                             "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
                             "/usr/bin/python3", "-I", "-B", "-"], env={}, input=source,
                            text=True, capture_output=True, timeout=10)
    return result.returncode == 0 and result.stdout.strip() == "verified"


def private_copy(args, home):
    # Select only operational fields. No database backup, keys, transcript,
    # personal Markdown, source grants or stored provider sessions are copied.
    with closing(sqlite3.connect(args.office.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        live = json.loads(conn.execute("SELECT data FROM state").fetchone()[0])
    room = next(r for r in live["_talk"]["rooms"] if r.startswith("dm.all.")
                and live["agents"].get(r.split(".")[-1], {}).get("role") == "Leader"
                and live["agents"][r.split(".")[-1]].get("model") == MODEL)
    aid = room.split(".")[-1]
    member = live["agents"][aid]
    if not member.get("local") or member["level"] != EFFORT or member["runtime"] != "Codex CLI":
        raise ValueError("Check the local Leader model and effort")
    profile = {k: member[k] for k in ("id", "role", "runtime", "level", "model", "enabled")}
    versions, _ = providers.codex_meta(str(args.codex), str(home))
    levels = versions["Codex / " + MODEL]
    if EFFORT not in levels:
        raise ValueError("CLI does not support the benchmark effort")
    profile.update(name=member["role"], machine="local", local=True, memory="", skills="",
                   control=dict(mode=member["control"]["mode"], seen=time.time(),
                                tools={"Codex CLI": str(args.codex)},
                                catalog={"Codex CLI":dict(models={MODEL:levels})}))
    state = model.initial()
    state["agents"][aid] = profile
    state["_specialists"] = {"allowed": live["_specialists"]["allowed"]}
    conversations.book(state)["rooms"][room] = []
    options = machines.settings_for(live, aid, "Codex CLI")
    if options.get("profile"):
        raise ValueError("Do not use a personal CLI profile in this comparison")
    machines.operations.book(state)["runtime"] = {
        "server": dict(revision=0, defaults={}, agents={aid: {"Codex CLI": options}})}
    agent_files.ROOT = home / "agents"
    store = conversations.Workspace(home / "office.db")
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE state SET data=? WHERE id=1", (json.dumps(state),))
    return room, store


async def check_host(executable):
    """Prove the selected model can actually invoke Git without contacting a model."""
    from .standin import Fixture
    with Fixture() as box:
        def script(body):
            if len(box.requests) == 1:
                tools = next((i["tools"] for i in body["input"] if i["type"] == "additional_tools"), [])
                if not any(t.get("name") == "functions" and any(
                        x["name"] == "exec" for x in t["tools"]) for t in tools):
                    return "Missing command interface."
                return dict(type="custom_tool_call", id="ctc_1", call_id="call_local",
                            namespace="functions", name="exec",
                            input='text(await tools.exec_command({cmd:"git rev-parse --is-inside-work-tree"}))')
            return "Command finished."

        box.server.script = script
        from ..base import SessionSpec
        agent = Codex(str(executable), box.root / "logs", box.env)
        try:
            await agent.open(SessionSpec("check", "local", "private", cwd=box.cwd, model=MODEL, effort=EFFORT))
            await agent.send("Check the local Git checkout.", "local")
            async for event in agent.events():
                if event.type in ("turn.completed", "turn.stopped", "turn.failed"):
                    break
            if len(box.requests) == 2:
                item = box.requests[-1]["input"][-1]
                if item.get("call_id") == "call_local":
                    for part in item["output"]:
                        try:
                            result = json.loads(part["text"])
                        except (ValueError, KeyError):
                            continue
                        if result.get("exit_code") == 0 and result.get("output", "").strip() == "true":
                            print("PASS offline Git execution through the selected model's command host")
                            return
            raise RuntimeError("CLI command host unavailable. Verify the complete Codex package.")
        finally:
            await agent.close()


class Metrics:
    def __init__(self):
        self.first = self.total = self.tokens = None
        self.interventions = 0
        self.text = ""
        self.completed = False
        self.finished = asyncio.Event()

    def observe(self, kind, data):
        if kind == "text.delta" and data["text"] and self.first is None:
            self.first = time.perf_counter() - self.start
        if kind == "usage.updated" and not self.tokens:
            self.tokens = data.get("input_tokens")
        if kind == "item.completed" and data.get("kind") == "text":
            self.text = data["item"]["text"]
        if kind == "request.opened":
            self.interventions += 1
        if kind.startswith("turn.") and kind != "turn.started":
            self.completed = kind == "turn.completed"
            self.total = time.perf_counter() - self.start
            self.finished.set()


async def bare(codex, cwd, info, mid, timing):
    """Speak the native wire protocol directly, with no Maestro adapter or session manager."""
    opts = info["options"]
    approval = opts.get("approval", "review")
    config = {k: opts[name] for name, k in (("search", "web_search"),
              ("summary", "model_reasoning_summary")) if name in opts}
    if "network" in opts:
        config["sandbox_workspace_write.network_access"] = opts["network"] == "on"
    for key, feature in (("agents", "multi_agent"), ("agents", "multi_agent_v2"),
                         ("shell", "shell_tool"), ("apps", "apps"), ("hooks", "hooks")):
        if key in opts:
            config["features." + feature] = opts[key] == "on"
    policy = dict(approvalPolicy="on-request" if approval == "review" else approval,
                  approvalsReviewer="auto_review" if approval == "review" else "user")
    # Publish the same tool schemas to the bare CLI, with no real office or credentials.
    from ..base import SessionSpec
    from ..team_tools import Server
    from ..codex import _config
    team=Server(SimpleNamespace(rooms={}),None)
    await team.start()
    spec=team.attach(SessionSpec(mid,info["agent"],"private",options=opts))
    config.update(_config(spec))
    timing.start = time.perf_counter()
    proc = await asyncio.create_subprocess_exec(
        str(codex), "app-server", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=64 << 20)

    async def send(**data):
        proc.stdin.write(json.dumps(data).encode() + b"\n")
        await proc.stdin.drain()

    try:
        await send(id=1, method="initialize", params=dict(
            clientInfo=dict(name="maestro", title="Maestro", version="2.0.0")))
        while line := await proc.stdout.readline():
            row = json.loads(line)
            method, params = row.get("method"), row.get("params", {})
            if method and "id" in row:
                timing.observe("request.opened", {})
                # Both unattended arms stop on the first request for human input.
                timing.observe("turn.stopped", {})
                proc.terminate()
                return
            elif row.get("error"):
                raise RuntimeError("Native RPC failed")
            elif row.get("id") == 1:
                await send(method="initialized", params={})
                await send(id=2, method="thread/start", params=dict(cwd=str(cwd.resolve()),
                           config=config, model=MODEL, developerInstructions=info["instructions"],
                           sandbox=opts.get("sandbox", "workspace-write"), **policy))
            elif row.get("id") == 2:
                if row["result"]["model"] != MODEL:
                    raise ValueError("Unexpected Codex model")
                await send(id=3, method="turn/start", params=dict(
                    threadId=row["result"]["thread"]["id"], clientUserMessageId=mid,
                    input=[dict(type="text", text=info["text"])], model=MODEL, effort=EFFORT, **policy))
            elif method == "item/agentMessage/delta":
                timing.observe("text.delta", {"text": params["delta"]})
            elif method == "item/completed" and params["item"]["type"] == "agentMessage":
                timing.observe("item.completed", dict(kind="text", item=params["item"]))
            elif method == "thread/tokenUsage/updated":
                timing.observe("usage.updated", {"input_tokens": params["tokenUsage"]["last"]["inputTokens"]})
            elif method == "turn/completed":
                timing.observe("turn." + params["turn"]["status"], {})
                return
        raise RuntimeError("Bare CLI stopped before sending a result")
    finally:
        await team.close()
        proc.stdin.close()
        await proc.communicate()


async def maestro(codex, home, store, room, question, timing):
    class Measured(Runtime):
        async def events(self, peer, events):
            events = [e if isinstance(e, dict) else asdict(e) for e in events]
            ack = await super().events(peer, events)
            for e in events:
                timing.observe(e["type"], e["data"])
                if e["type"] == "request.opened":
                    session = next(r for r in self.manager.rooms.values() if r.id == e["session"])
                    self.spawn(session.stop())
                if e["type"] == "session.state" and e["data"]["state"] == "Broken":
                    timing.observe("turn.failed", {})
            return ack

    # No network listener, scheduler, production Library, notification sender or other agents.
    hub = SimpleNamespace(home=home, store=store, changed=lambda: None)
    runtime = Measured(hub, lambda _: Codex(str(codex), home / "logs"))
    # Include production discovery and MCP startup on the Maestro arm.
    runtime.native = True
    await runtime.start(SimpleNamespace())
    try:
        pump = next(t for t in runtime.tasks if t.get_coro().__name__ == "listen")
        mid = store.run("post", dict(room=room, text=question))["id"]
        timing.start = time.perf_counter()
        await runtime.deliver(room, mid)
        if not runtime.manager.rooms:
            raise RuntimeError("No benchmark room opened")
        current = next(iter(runtime.manager.rooms.values()))
        if current.state == "Broken" or not current.adapter:
            raise RuntimeError("No active local adapter")
        done = asyncio.create_task(timing.finished.wait())
        await asyncio.wait([pump, done], return_when=asyncio.FIRST_COMPLETED)
        if pump.done():
            done.cancel()
            await pump
            raise RuntimeError("Session link stopped")
        history = store.run("history", dict(room=room))["messages"]
        if timing.completed and (len(history) < 2 or history[-1]["text"] != timing.text):
            raise RuntimeError("The final message did not reach the room")
    finally:
        await runtime.close()


def check_cases(args):
    """Prove patch checks reject the parent and accept the historical correction."""
    for name, fix, _ in FULL if args.full else TASKS:
        baseline = run("git", "--git-dir", str(args.git), "rev-parse", fix+"^").strip()
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp).resolve()
            checkout(args.git, baseline, cwd)
            if name == "questions":
                data = (cwd / "workforce/network/conversation_view.py").read_text()
                assert all(t in data for t in ("leader_message", "reply_to", "decision_id"))
            else:
                assert not score(name, cwd, "")
                path = target(name)
                if name in CASES:
                    try:
                        prior = structural(name, ast.parse((cwd / path).read_text()), cwd)
                    except (KeyError, ValueError):
                        prior = False
                    assert not prior, name
                (cwd / path).write_text(run("git", "--git-dir", str(args.git), "show", fix+":"+path))
                assert score(name, cwd, ""), name
        print("Verified", name, baseline)


def plan(git, office, full=False):
    """Pin the paired checkouts and runner implementation before using quota."""
    source = Path(__file__).resolve().parents[2]
    digest = hashlib.sha256()
    for folder in ("v2", "network", "."):
        for path in sorted((source / folder).glob("*.py")):
            digest.update(path.relative_to(source).as_posix().encode() + b"\0")
            digest.update(path.read_bytes())
    digest.update(Path(__file__).read_bytes())
    digest.update(Path(__file__).with_name("historical.py").read_bytes())
    with closing(sqlite3.connect(office.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        live = json.loads(conn.execute("SELECT data FROM state").fetchone()[0])
    aid = next(r.split(".")[-1] for r in live["_talk"]["rooms"] if r.startswith("dm.all.")
               and live["agents"].get(r.split(".")[-1], {}).get("role") == "Leader"
               and live["agents"][r.split(".")[-1]].get("model") == MODEL)
    options = machines.settings_for(live, aid, "Codex CLI")
    digest.update(json.dumps(options, sort_keys=True).encode())
    for index, (name, fix, question) in enumerate(FULL if full else TASKS):
        base = run("git", "--git-dir", str(git), "rev-parse", fix+"^").strip()
        for rep in range(3):
            arms = ("bare", "maestro") if (index+rep) % 2 == 0 else ("maestro", "bare")
            for arm in arms:
                yield dict(task=name, revision=base, repetition=rep+1, arm=arm,
                           benchmark=digest.hexdigest(), model=MODEL, effort=EFFORT), question


def read_results(path):
    if not path or not path.exists():
        return []
    content = path.read_text()
    if content and not content.endswith("\n"):
        raise ValueError("Results file ends in a partial line. Inspect it before resuming.")
    return [json.loads(line) for line in content.splitlines()]


def validate(rows, schedule):
    if len(rows) > len(schedule):
        raise ValueError("Unexpected extra results. Keep this file for inspection.")
    for row, (key, _) in zip(rows, schedule):
        if type(row.get("repetition")) is not int or any(row.get(k) != v for k, v in key.items()):
            raise ValueError("Results do not match the pinned code and trial order. Use a new file.")
        if not isinstance(row.get("passed"), bool) or type(row.get("interventions")) is not int or row["interventions"] < 0:
            raise ValueError("Missing outcome or intervention count")
        if (type(row.get("tokens")) is not int or row["tokens"] <= 0 or
                not all(type(row.get(k)) in (int, float) and math.isfinite(row[k]) for k in ("first", "total"))
                or row["total"] <= 0 or not 0 <= row["first"] <= row["total"]):
            raise ValueError("Incomplete provider measurements. Inspect the last trial before spending more quota.")


def summary(rows, schedule):
    validate(rows, schedule)
    if len(rows) != len(schedule):
        raise ValueError("Incomplete benchmark")
    stats = {}
    for arm in ("bare", "maestro"):
        group = [r for r in rows if r["arm"] == arm]
        complete = all(r["first"] is not None and r["total"] is not None and r["tokens"] for r in group)
        stats[arm] = dict(passed=sum(r["passed"] for r in group),
                          interventions=sum(r["interventions"] for r in group),
                          **{k: median(r[k] for r in group) if complete else None
                             for k in ("first", "total", "tokens")})
    a, b = stats["bare"], stats["maestro"]
    print(json.dumps(stats, indent=2))
    if not a["tokens"] or not b["tokens"]:
        raise ValueError("Timing or input token evidence incomplete")
    if not a["passed"] and not b["passed"]:
        raise RuntimeError("Neither arm completed any task. No usable comparison.")
    full = len(schedule) == 60
    marks = dict(passed=b["passed"] >= a["passed"] - int(full), interventions=b["interventions"] <= a["interventions"],
                 first=b["first"] <= a["first"] + 1, total=b["total"] <= a["total"] * 1.10,
                 tokens=abs(b["tokens"] - a["tokens"]) * 20 <= a["tokens"])
    print("Full comparison" if full else "Short comparison", marks)
    return all(marks.values())


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", type=Path, required=True)
    parser.add_argument("--git", type=Path, required=True)
    parser.add_argument("--office", type=Path, required=True)
    parser.add_argument("--results", type=Path)
    parser.add_argument("--full", action="store_true", help="Use all ten historical tasks")
    parser.add_argument("--run", action="store_true", help="Spend quota for 18 turns, or 60 with --full")
    args = parser.parse_args()
    os.environ["MAESTRO_CLI_BIN"]=str(args.codex.resolve().parent)
    if not __debug__:
        raise RuntimeError("Keep assertions enabled")
    if run(str(args.codex), "--version").strip() != "codex-cli 0.179.0":
        raise ValueError("Expected codex-cli 0.179.0")
    if args.run and not args.results:
        parser.error("Use --results to save measurements")
    os.umask(0o077)
    await asyncio.wait_for(check_host(args.codex), 45)
    catalog=await asyncio.to_thread(providers.host_catalog,["Codex CLI"])
    model.validate_host(dict(seen=time.time(),catalog=catalog,tools=list(catalog)),dict(runtime="Codex CLI",model=MODEL,level=EFFORT))
    check_cases(args)
    rows = read_results(args.results)
    pending = args.results.with_name(args.results.name + ".pending") if args.results else None
    if pending and pending.exists():
        raise RuntimeError("An earlier trial may already have run. Reconcile its pending record before resuming.")
    schedule = list(plan(args.git, args.office, args.full))
    assert len(schedule) == (60 if args.full else 18)
    if args.results:
        criteria = args.results.with_name(args.results.name + ".criteria.json")
        manifest = json.dumps(dict(
            tasks=schedule, scorer=Path(__file__).with_name("historical.py").read_text(),
            base_checks=Path(__file__).read_text().split("def score(", 1)[1].split("def private_copy(", 1)[0],
            thresholds=dict(max_fewer_passes=int(args.full), extra_interventions=0,
                            extra_first_seconds=1, total_ratio=1.10, input_token_ratio=[.95, 1.05]),
            measurements="Median first text, total seconds, first request input tokens. Identical developer instructions and tool settings.",
        ), indent=2, ensure_ascii=False)
        if criteria.exists():
            if criteria.read_text() != manifest:
                raise ValueError("Scoring criteria changed. Use a new results file.")
        elif not rows:
            with criteria.open("x") as file:
                file.write(manifest)
                file.flush()
                os.fsync(file.fileno())
        else:
            raise ValueError("The original criteria file is required to resume.")
    validate(rows, schedule)
    for key, question in schedule[len(rows):]:
        name, base, arm = key["task"], key["revision"], key["arm"]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            room, store = private_copy(args, home)
            if args.run and schedule != list(plan(args.git, args.office, args.full)):
                raise RuntimeError("Code or runtime settings changed during the comparison.")
            cwd = home / "sessions/work" / hashlib.sha256(room.encode()).hexdigest()
            checkout(args.git, base, cwd)
            if not args.run or arm == "bare":
                msg = store.run("post", dict(room=room, text=question))
                info = store.run("v2_input", dict(room=room, id=msg["id"]))
                assert info["model"] == MODEL and info["effort"] == EFFORT
                assert not info["history"] and info["text"] == question
            if not args.run:
                print("Prepared isolated private room. No model calls.")
                return
            print("Starting", name, key['repetition'], arm, flush=True)
            # Reserve the trial before any provider call. An interruption leaves
            # a receipt so a restart cannot silently spend quota on it again.
            with pending.open("x") as receipt:
                print(json.dumps(key), file=receipt, flush=True)
                os.fsync(receipt.fileno())
            if read_results(args.results) != rows:
                pending.unlink()
                raise RuntimeError("Another comparison advanced the results. Reload before continuing.")
            timing = Metrics()
            if arm == "bare":
                await bare(args.codex, cwd, info, msg["id"], timing)
            else:
                await maestro(args.codex, home, store, room, question, timing)
            try:
                passed = (timing.completed and run("git", "rev-parse", "HEAD", cwd=cwd).strip() == base
                          and score(name, cwd, timing.text))
            except (SyntaxError, KeyError, ValueError, OSError, subprocess.SubprocessError):
                passed = False
            # Retain only the answer and tracked target patch, inside the private proof directory.
            evidence=args.results.with_name(f"{args.results.name}.{len(rows)+1:02}.evidence")
            diff="" if name=="questions" else run("git","diff","--no-ext-diff","--no-textconv","HEAD","--",target(name),cwd=cwd)
            with evidence.open("x") as out:
                json.dump(dict(key,answer=timing.text,patch=diff),out)
                out.flush()
                os.fsync(out.fileno())
            row = dict(key, first=timing.first, total=timing.total, tokens=timing.tokens,
                       interventions=timing.interventions, passed=passed)
            with args.results.open("a") as out:
                print(json.dumps(row), file=out, flush=True)
                os.fsync(out.fileno())
            print(row, flush=True)
            rows.append(row)
            validate(rows, schedule)
            pending.unlink()
    if not summary(rows, schedule):
        raise SystemExit("Investigate the differences before moving on.")


if __name__ == "__main__":
    asyncio.run(main())
