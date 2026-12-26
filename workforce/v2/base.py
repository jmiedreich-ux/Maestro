"""Provider-independent contract for a live Maestro session."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Protocol
import time

Decision = dict


@dataclass
class SessionSpec:
    session_id: str
    agent_id: str
    room_id: str
    provider: str = "codex"
    provider_session_id: str = ""
    cwd: Path = field(default_factory=Path.cwd)
    instructions: str = ""
    model: str = ""
    effort: str = ""
    permission: str = "review"
    options: dict = field(default_factory=dict)
    team_token: str = field(default="", repr=False)
    tools_socket: str = ""
    api_tools: list = field(default_factory=list,repr=False)
    host: str = ""
    project: str = ""
    author: str = ""
    idle_minutes: int | None = None


@dataclass
class Event:
    type: str
    data: dict = field(default_factory=dict)
    turn: str = ""
    item: str = ""
    session: str = ""
    room: str = ""
    seq: int = 0
    at: float = field(default_factory=time.time)
    v: int = 1


class Adapter(Protocol):
    async def open(self, spec: SessionSpec) -> str: ...
    async def resume(self, spec: SessionSpec) -> str: ...
    async def send(self, text: str, message_id: str, images: list[Path] = ()) -> None: ...
    async def steer(self, text: str, message_id: str) -> bool: ...
    async def stop(self) -> None: ...
    async def decide(self, request_id: str, decision: Decision) -> None: ...
    async def configure(self, model: str | None, effort: str | None, permission: str | None) -> None: ...
    async def inject(self, text: str) -> None: ...
    async def close(self) -> None: ...
    def events(self) -> AsyncIterator[Event]: ...


def instructions(name, role, project, goal, team, role_md, project_rules, memory, leader_rules=""):
    roster = ", ".join(f"{a['name']} ({a['role']}, {a['machine']})" for a in team)
    return "\n".join(filter(None, (
        f"You are {name}, {role} on the {project} project in Maestro.",
        f"Project goal: {goal}", f"Team: {roster}",
        "Maestro tools let you message teammates, assign work, ask the owner and deliver code.",
        "When several messages arrive together, each starts with [From <name>]. A message with no label is from the owner.",
        role_md, leader_rules, project_rules, memory)))


def session_material(s, a, p, route, docs, *, preview=False, library=None):
    """Resolve the same introduction and tool restrictions for delivery and inspection."""
    from network import governance, machines

    aid = a["id"]
    runtime = route["runtime"]
    options = machines.settings_for(s, aid, runtime)
    provider = {"Claude Code CLI": "claude", "Codex CLI": "codex", "Qwen CLI": "qwen"}.get(runtime)
    if provider == "qwen":
        options.setdefault("permission", "default")
    elif provider == "claude":
        options.setdefault("permission", "auto")
    elif provider == "codex":
        options.setdefault("approval", "on-request" if options.get("sandbox") == "read-only" else "review")
    repo = governance.project_repo(p) if p and p.get("repo") else ""
    readonly = bool(p and governance.protected(p))
    if readonly:
        if provider in ("claude", "qwen"):
            options["permission"] = "plan"
        elif provider == "codex":
            options.update(sandbox="read-only", approval="on-request", network="off")
    from network import topics
    from .routing import participant
    team = [participant(s,k) for k in topics.roster(s,p)] if p else [a]
    from network import guidance, mission, standards
    pid = p["id"] if p else ""
    approved, issues = guidance.active(s, aid, pid)
    def personal(file):
        return guidance.remaining(s, f"file/{aid}/{file}", docs.get(file, ""))
    def project(field):
        return guidance.remaining(s, f"project/{pid}/{field}", (p or {}).get(field, ""))
    leader_rules = guidance.remaining(s, f"file/{aid}/projects/{pid}/Leader Rules.md",
                                      docs.get("Leader Rules.md", ""))
    leader_context = "\n\n".join(filter(None, (
        docs.get("Leadership preferences (generated).md"), leader_rules
    )))
    intro = instructions(a["name"], a["role"], p["name"] if p else "private workspace",
                         project("goal"), team, personal("Role.md"), project("rules"),
                         personal("Memory.md"), leader_context)
    intro = mission.include("\n\n".join(filter(None,[guidance.render(approved), intro])))
    if repo:
        intro += ("\nThis project is read-only." if readonly else
                  "\nWork in your own checkout. Before coding, bring it up to date with the project branch. "
                  "Preserve work in progress. File suggestions are advisory. Coordinate overlapping edits with "
                  "the Leader, who coordinates merges and releases. Use Git directly. Include the repository "
                  "revision and relevant checks when reporting changes.")
    from . import team_guidance
    intro += "\n\n" + team_guidance.handbook(a["role"], bool(p and aid == p["lead"]))
    from network import architecture
    evidence = architecture.context(library,s,p,aid)
    if evidence:
        intro += "\n\n" + evidence
    result = dict(agent=aid, name=a["name"], repo=repo, readonly=readonly, provider=provider,
                  model=route["model"], effort=route["level"], instructions=intro,
                  options=options, project=(p or {}).get("id", ""))
    if preview:
        result.update(architecture=evidence, mission=mission.load(), standards=standards.preview(s,pid,aid),
                      guidance=approved, guidance_issues=issues)
    return result


def settings_preview(s, aid, pid, drafts=None, library=None):
    """Owner-only inspection. Never start a model, create a job or refresh an agent file."""
    import model
    from network import agent_files, leader_preferences, specialists
    from .routing import participant

    model.check(isinstance(aid, str) and (aid in s["agents"] or aid in specialists.ROLES),
                "Choose a current agent.")
    model.check(isinstance(pid, str) and (not pid or pid in s["projects"]), "Choose a current project.")
    p = s["projects"].get(pid)
    from network import topics
    model.check(not p or aid in topics.roster(s,p), "Choose a project this agent belongs to.")
    if drafts is not None:
        model.check(p and aid == p["lead"] and isinstance(drafts, dict) and drafts.keys() <= {"", pid},
                    "Only the current Leader can preview project preferences.")
        for scope, choices in drafts.items():
            leader_preferences.validate(scope, choices)
        book = s.get("_operations", {})
        s = dict(s, _operations=dict(book, leadership={**book.get("leadership", {}), **drafts}))
    a = participant(s, aid)
    docs = {k + ".md": v for k, v in agent_files.personal(s, aid, preview=True).items()}
    if p and p["lead"] == aid:
        docs["Leadership preferences (generated).md"] = leader_preferences.guidance(s, pid)
        docs["Leader Rules.md"] = agent_files.peek(aid, "projects", pid, name="Leader Rules")
    route = model.engine(a)
    result = session_material(s, a, p, route, docs, preview=True, library=library)
    result.update(runtime=route["runtime"], role=docs["Role.md"], memory=docs["Memory.md"],
                  leadership=docs.get("Leadership preferences (generated).md", ""),
                  rules=docs.get("Leader Rules.md", ""))
    return result
