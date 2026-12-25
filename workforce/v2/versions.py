"""Local provider availability, interactive sign-in and CLI compatibility checks."""
import asyncio
import json
from pathlib import Path
import sys
import time

TESTED = "0.179.0"


async def check(executable, home):
    proc = await asyncio.create_subprocess_exec(
        str(executable), "--version", stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT)
    raw, _ = await proc.communicate()
    version = raw.decode(errors="replace").strip().split()[-1]
    record = Path(home) / "codex-contract.json"
    if record.exists():
        try:
            prior = json.loads(record.read_bytes())
            if prior["installed"] == version and prior.get("status") != "Running":
                return prior
        except (ValueError, KeyError):
            pass
    status = dict(installed=version, tested=TESTED, at=time.time(),
                  status="Tested" if version == TESTED else "Running")

    def write():
        temp = record.with_suffix(".tmp")
        temp.write_text(json.dumps(status), encoding="utf8")
        temp.replace(record)

    write()
    if version != TESTED:
        for flags in ([], ["--comparison"], ["--hold"]):
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "v2.tests.contract", "--codex", str(executable), *flags,
                cwd=Path(__file__).resolve().parents[1],
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            try:
                output, _ = await proc.communicate()
            except asyncio.CancelledError:
                if proc.returncode is None:
                    proc.terminate()
                    await proc.wait()
                raise
            status.setdefault("checks", []).append(output.decode(errors="replace"))
            if proc.returncode:
                status["status"] = "Failed"
                break
        else:
            status["status"] = "Passed"
        write()
    return status


# The paired companion and the AI Box run exactly the same provider commands.
# Login links and codes are transient and never enter the session or agent journal.
CLOUD = {"Claude": "Claude Code CLI", "Codex": "Codex CLI"}
LOCAL = {"llama.cpp": 18080, "Ollama": 11434}


def _account(provider, path):
    import subprocess
    import tempfile
    import engines
    if not path:
        return "missing"
    args = ["auth", "status", "--json"] if provider == "Claude" else ["login", "status"]
    try:
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run(engines.executable(path) + args, cwd=cwd, capture_output=True,
                                    stdin=subprocess.DEVNULL, timeout=8,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if provider == "Claude":
            flag = json.loads(result.stdout).get("loggedIn")
            if flag is False:
                return "signed_out"
            return "connected" if flag is True and result.returncode == 0 else "unknown"
        output = (result.stdout + result.stderr).lower()
        if b"not logged in" in output or b"not signed in" in output:
            return "signed_out"
        return "connected" if not result.returncode and b"logged in" in output else "unknown"
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return "unknown"


def _local(port):
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/v1/models")
        r = conn.getresponse()
        rows = json.loads(r.read(1048576))["data"] if r.status == 200 else []
        if any(x["id"] == "qwen4-local" if port == 18080 else x["id"].lower().startswith("qwen")
               for x in rows):
            return "connected"
        return "no_model"
    except (OSError, http.client.HTTPException, KeyError, TypeError, ValueError, AttributeError):
        return "unreachable"
    finally:
        conn.close()


async def provider_status():
    import engines
    tools = engines.discover()
    probes = [asyncio.to_thread(_account, k, tools.get(t)) for k, t in CLOUD.items()]
    probes.extend(asyncio.to_thread(_local, port) for port in LOCAL.values())
    return dict(zip([*CLOUD, *LOCAL], await asyncio.gather(*probes)))


def login_prompt(provider, output):
    import re
    # Only provider-owned destinations, never an arbitrary CLI line or redirect.
    text = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", output)
    if provider == "Claude":
        match = re.search(r"https://claude\.ai/oauth/authorize\?[^\s<>\"']+(?=\s)", text)
        if match:
            return dict(url=match[0])
    elif provider == "Codex":
        url = "https://auth.openai.com/codex/device"
        match = re.search(r"(?m)^\s*([A-Z0-9]{3,7}-[A-Z0-9]{3,7})[ \t]*\r?\n", text)
        if url in text and match:
            return dict(url=url, device=match[1])


class ProviderLogin:
    """One short-lived attempt per provider, bound to its initiating console session."""
    def __init__(self):
        self.attempts = {}
        self.lock = asyncio.Lock()

    async def close(self):
        for flow in list(self.attempts.values()):
            flow["task"].cancel()
            await asyncio.gather(flow["task"], return_exceptions=True)
        self.attempts.clear()

    async def command(self, packet):
        import engines
        import re
        op = packet["op"]
        if op == "status":
            return await provider_status()
        name, owner = packet["provider"], packet["owner"]
        if name not in CLOUD or not re.fullmatch("[a-f0-9]{64}", owner):
            raise ValueError("Choose a supported provider.")
        async with self.lock:
            flow = self.attempts.get(name)
            if op == "start":
                if flow and not flow["task"].done():
                    if flow["owner"] != owner:
                        raise ValueError("A sign-in is in progress on another device.")
                    return self.view(flow)
                path = engines.discover().get(CLOUD[name])
                status = await asyncio.to_thread(_account, name, path)
                if status == "connected" and not packet.get("renew"):
                    return dict(state="connected")
                if status not in ("signed_out", "connected"):
                    raise ValueError("Check the provider installation and try again.")
                flow = dict(owner=owner, state="starting", until=time.monotonic()+600)
                self.attempts[name] = flow
                flow["task"] = asyncio.create_task(self.run(flow, name, path))
            elif not flow or flow["owner"] != owner:
                return dict(state="expired")
            elif op == "cancel":
                flow["task"].cancel()
                await asyncio.gather(flow["task"], return_exceptions=True)
                self.attempts.pop(name, None)
                return dict(state="cancelled")
            elif op == "submit":
                code = packet.get("code", "").strip()
                if name != "Claude" or flow["state"] != "waiting" or not re.fullmatch(
                        r"[a-zA-Z0-9_.~+/=#%:-]{4,2048}", code):
                    raise ValueError("Paste the complete code from Claude.")
                flow["state"] = "checking"
                flow.pop("prompt", None)
                flow["input"].write((code+"\n").encode())
            elif op != "poll":
                raise ValueError("Unknown sign-in action.")
            return self.view(flow)

    @staticmethod
    def view(flow):
        return dict(state=flow["state"], seconds=max(0, int(flow["until"]-time.monotonic())),
                    **flow.get("prompt", {}))

    async def run(self, flow, name, path):
        import os
        import subprocess
        import tempfile
        import engines
        args = ["auth", "login", "--claudeai"] if name == "Claude" else ["login", "--device-auth"]
        env = dict(os.environ, NO_COLOR="1", BROWSER="false")
        with tempfile.TemporaryDirectory() as cwd:
            proc = None
            try:
                proc = await asyncio.create_subprocess_exec(
                    *engines.executable(path), *args, cwd=cwd, env=env,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                buf = ""
                while True:
                    remaining = flow["until"]-time.monotonic()
                    if flow["state"] == "starting":
                        remaining = min(remaining, 25)
                    chunk = await asyncio.wait_for(proc.stdout.read(4096), remaining)
                    if not chunk:
                        break
                    if flow["state"] == "starting":
                        buf += chunk.decode(errors="replace")
                        prompt = login_prompt(name, buf)
                        if prompt:
                            flow.update(state="waiting", prompt=prompt, input=proc.stdin)
                            buf = ""
                        elif len(buf) > 32768:
                            break
                await asyncio.wait_for(proc.wait(), 5)
                result = await asyncio.to_thread(_account, name, path)
                flow["state"] = "connected" if not proc.returncode and result == "connected" else "failed"
            except asyncio.TimeoutError:
                flow["state"] = "expired" if time.monotonic() >= flow["until"] else "failed"
            except (OSError, ValueError, RuntimeError):
                flow["state"] = "failed"
            finally:
                flow.pop("prompt", None)
                flow.pop("input", None)
                if proc and proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                    await proc.wait()
