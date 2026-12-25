"""Machine-scoped provider health. Only sanitized state is shared with consoles."""
import asyncio
import logging
import re
import time

import model
from v2.versions import CLOUD, LOCAL, ProviderLogin, login_prompt

NAMES = (*CLOUD, *LOCAL)
STATES = {"missing", "connected", "unknown", "signed_out", "unreachable", "no_model"}


def provider(a):
    runtime = a.get("runtime")
    for name, key in CLOUD.items():
        if runtime in (key, name):
            return name
    if runtime == "Qwen CLI" or runtime in ("Local llama.cpp", "Local Ollama"):
        return "llama.cpp" if "qwen4" in a["model"].lower() else "Ollama"
    return ""


def set_fallback(s, data):
    from v2 import routing
    from . import machines
    aid = model.field(data, "agent")
    host = next((h for h in machines.hosts(s) if aid in h["cli_agents"]), None)
    model.check(host and aid != "librarian", "Choose a supported chat agent.")
    saved = s.setdefault("_specialists", {}).setdefault("fallbacks", {})
    if data.get("fallback") is None:
        saved.pop(aid, None)
        return
    a = routing.participant(s, aid)
    route = model.engine(data["fallback"])
    model.require_model(s, route)
    model.check(provider(a) in CLOUD and provider(route) and provider(route) != provider(a)
                and route["model"] and not route["level"] and host["ready"],
                "Choose another available provider on the same machine.")
    model.validate_host(dict(host, seen=time.time()), route)
    saved[aid] = dict(route, primary=provider(a), machine=host["id"])


def chat_route(s, aid, host, route, health, binding=None):
    name = provider(route)
    if binding is None and health.get(name) != "signed_out":
        return route
    # A paired host revalidates an existing session on each turn. Never
    # redirect that session when the primary account comes back online.
    if binding and binding == name.lower():
        return route
    other = s.get("_specialists", {}).get("fallbacks", {}).get(aid)
    if (other and other["primary"] == name and other["machine"] == host
            and (health.get(provider(other)) == "connected" if binding is None else
                 binding == {"Claude": "claude", "Codex": "codex", "Ollama": "qwen",
                             "llama.cpp": "qwen"}.get(provider(other)))):
        target = model.engine(other)
        model.require_model(s, target)
        return target
    if binding:
        return route
    raise ValueError(f"{name} sign-in required. Open Machines → AI Providers, then retry.")


def machine_state(h):
    if h["id"] == "server":
        return ""
    if not h.get("execution_ready",h["desktop"]):
        return "offline"
    try:
        if tuple(map(int, h["companion"].split(".")[:2])) >= (0, 10):
            return ""
    except (TypeError, ValueError, AttributeError):
        pass
    return "update"


def invalidate():
    from . import providers
    with providers.LOCK:
        providers.CACHE.update(at=0, qwen_at=0)


class Access:
    def __init__(self, hub):
        self.hub = hub
        self.login = ProviderLogin()
        self.states = {}
        self.locks = {}
        self.rejected = set()

    def outcome(self, host, runtime, error):
        name = {"claude": "Claude", "codex": "Codex"}.get(runtime)
        if not name:
            return
        key = host.removeprefix("win:") if host != "local" else "server"
        pair = key, name
        if error is None:
            if pair not in self.rejected:
                return
            self.rejected.discard(pair)
            state = "connected"
        elif re.search(r"not logged in|please (?:log|sign) in|authentication required|"
                       r"refresh token (?:has )?(?:expired|been revoked)|invalid_grant|"
                       r"(?:invalid|expired) (?:oauth|access) token", str(error), re.I):
            self.rejected.add(pair)
            state = "signed_out"
        else:
            return
        self.states = {**self.states, key: {**self.states.get(key, {}), name: state}}
        self.hub.changed()

    async def hosts(self):
        return await asyncio.to_thread(self.hub.store.run, "v2_provider_hosts", {})

    async def command(self, key, packet):
        if key == "server":
            return await self.login.command(packet)
        try:
            return await asyncio.wait_for(
                self.hub.sessions.remote.command("win:" + key, packet), 18)
        except (TimeoutError, ValueError, OSError, RuntimeError, PermissionError):
            raise ValueError("Check the Windows Runtime or reopen the sign-in on the original device.") from None

    async def refresh(self, h):
        key = h["id"]
        async with self.locks.setdefault(key, asyncio.Lock()):
            issue = machine_state(h)
            result = {}
            if not issue:
                try:
                    result = await self.command(key, dict(action="provider", op="status"))
                except (ValueError, OSError, RuntimeError):
                    issue = "unknown"
            if not isinstance(result, dict):
                result = {}
            fresh = {k: issue or (result[k] if isinstance(result.get(k), str)
                                   and result[k] in STATES else "unknown") for k in NAMES}
            for name in CLOUD:
                if fresh[name] == "signed_out":
                    self.rejected.discard((key, name))
                elif fresh[name] == "connected" and (key, name) in self.rejected:
                    fresh[name] = "signed_out"
            old = self.states.get(key)
            if old != fresh:
                self.states = {**self.states, key: fresh}
                # State transitions only. Never log provider prompts or console inputs.
                report = logging.warning if "signed_out" in fresh.values() else logging.info
                report("Provider health on %s: %s", "server" if key == "server" else "Windows", fresh)
                if key == "server" and old:
                    await asyncio.to_thread(invalidate)
                    if self.hub.library.team:
                        self.hub.library.team.wake.set()
                self.hub.changed()
            return fresh

    async def watch(self):
        while True:
            try:
                hosts = await self.hosts()
                await asyncio.gather(*(self.refresh(h) for h in hosts))
            except Exception as exc:
                logging.warning("Provider check failed (%s)", type(exc).__name__)
            await asyncio.sleep(60)

    async def handle(self, data, owner):
        op = data.get("op")
        if op == "fallback":
            model.check(isinstance(data.get("fallback"), (dict, type(None))) and "fallback" in data,
                        "Choose a fallback or turn it off.")
            await asyncio.to_thread(self.hub.store.run, "v2_provider_fallback",
                                    dict(agent=data.get("agent"), fallback=data["fallback"]))
            self.hub.changed()
            return {}
        h = next((h for h in await self.hosts() if h["id"] == data.get("machine")), None)
        model.check(h, "Choose a registered machine.")
        if op == "refresh":
            return dict(health=await self.refresh(h))
        name = model.field(data, "provider")
        if op == "start_local":
            model.check(h["id"] == "server" and name in LOCAL and
                        self.states.get("server", {}).get(name) == "unreachable",
                        "Check the local service first.")
            args = (["--user", "start", "qwen4-local"] if name == "llama.cpp" else
                    ["--no-ask-password", "start", "ollama"])
            proc = await asyncio.create_subprocess_exec(
                "systemctl", *args, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            try:
                result = await asyncio.wait_for(proc.wait(), 12)
            except TimeoutError:
                proc.kill()
                await proc.wait()
                raise ValueError("The service is taking longer to start. Check again shortly.") from None
            model.check(result == 0, "The host could not start the service. Check System Health.")
            return dict(health=await self.refresh(h))
        model.check(name in CLOUD and op in ("start", "submit", "poll", "cancel"),
                    "Choose a supported sign-in action.")
        model.check(not machine_state(h), "Connect and update the Windows Runtime first.")
        packet = dict(action="provider", op=op, owner=owner, provider=name)
        if op == "start":
            packet["renew"] = (h["id"], name) in self.rejected or data.get("renew") is True
        if op == "submit":
            packet["code"] = model.field(data, "code", 2048)
        reply = await self.command(h["id"], packet)
        state = reply.get("state") if isinstance(reply, dict) else None
        model.check(state in ("connected", "failed", "cancelled", "expired", "waiting",
                              "starting", "checking"), "Check the provider and try again.")
        if state == "connected":
            self.rejected.discard((h["id"], name))
            fresh = await self.refresh(h)
            model.check(fresh[name] == "connected", "Could not confirm the sign-in. Check again.")
        if state == "waiting":
            url, device = str(reply.get("url", "")), str(reply.get("device", ""))
            prompt = login_prompt(name, url + "\n" + device + "\n")
            model.check(prompt and prompt.get("url") == url and prompt.get("device", "") == device,
                        "The provider returned an unexpected sign-in address.")
            return dict(state=state, **prompt)
        return dict(state=state)

    def decorate(self, snapshot):
        agents = {**snapshot["agents"], **{a["id"]: a for a in snapshot.get("specialists", [])}}
        for h in snapshot["machines"]:
            h["providers"] = self.states.get(h["id"], {})
            for aid in h["cli_agents"]:
                a = agents.get(aid)
                if not a or not a.get("enabled", True):
                    continue
                name = a["provider"] = provider(a)
                extra = a.get("sprint_model", "").split(" / ")[0] if a.get("sprint_model") else ""
                a["usesProviders"] = list(dict.fromkeys(filter(None, (name, extra))))
                if h["providers"].get(name) == "signed_out":
                    a["providerNotice"] = name + " sign-in required"
                    other = snapshot["providerFallbacks"].get(aid)
                    if (other and other["machine"] == h["id"] and other["primary"] == name
                            and h["providers"].get(provider(other)) == "connected"
                            and other["model"] in h["catalog"].get(other["runtime"], {}).get("models", {})):
                        a["fallbackReady"] = True
