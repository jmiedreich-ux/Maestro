"""Shared, readable operating guidance for session startup and What the agent gets."""
from pathlib import Path


def handbook(role, leader=None):
    # In a project the current appointment takes precedence over a profile title.
    if leader is None:
        leader = role == "Leader"
    common, *sections = Path(__file__).with_name("Team.md").read_text(encoding="utf8").split("\n## ")
    wanted = ("Leader" if leader else
              "Administrator" if role.casefold() == "system administrator" else
              "Developer" if role in ("MCL Engineer", "Developer") else "Support")
    return common + "## " + next(part for part in sections if part.startswith(wanted + "\n"))
