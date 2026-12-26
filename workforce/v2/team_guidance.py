"""Shared, readable operating guidance for session startup and What the agent gets."""
from pathlib import Path


def handbook(role, leader=False):
    common, *sections = Path(__file__).with_name("Team.md").read_text(encoding="utf8").split("\n## ")
    wanted = ("Leader" if leader or role == "Leader" else
              "Administrator" if role.casefold() == "system administrator" else
              "Developer" if role in ("MCL Engineer", "Developer") else "Support")
    return common + "## " + next(part for part in sections if part.startswith(wanted + "\n"))
