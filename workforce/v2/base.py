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
    host: str = ""
    project: str = ""
    author: str = ""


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
