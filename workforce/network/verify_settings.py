"""Compare the settings preview with real session inputs in an isolated directory."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

import model
from . import agent_files, guidance, leader_preferences, mission, operations, settings_files, standards
from v2.base import session_material, settings_preview
from v2.team_guidance import handbook


def verify(state, source):
    candidates = [p for p in state["projects"].values() if p.get("status") == "active"
                  and state["agents"][p["lead"]]["runtime"] in
                  ("Claude Code CLI", "Codex CLI", "Qwen CLI")]
    if not candidates:
        raise ValueError("Select a snapshot containing an active project with a CLI Leader.")
    original = agent_files.ROOT
    try:
        with TemporaryDirectory() as tmp:
            agent_files.ROOT = Path(tmp).resolve()
            system = (source / "_settings" / "System.md").read_text(encoding="utf8")
            settings_files.parse(system)
            agent_files.put(settings_files.path("System"), system)
            for project in candidates:
                check_project(state, project, source.resolve())
    finally:
        agent_files.ROOT = original
    print(f"Matched {len(candidates)} project introductions. Preview left saved choices intact.")


def check_project(state, p, source):
    pid, aid = p["id"], p["lead"]
    agent = state["agents"][aid]
    for name in ("Role.md", "Memory.md", "Skills.md", "Profile.md", "projects/" + pid + "/Leader Rules.md"):
        path = source / aid / name
        if not path.resolve().is_relative_to(source):
            raise ValueError("Unexpected guide location.")
        if path.is_file():
            target = agent_files.folder(aid, *Path(name).parts[:-1]) / path.name
            agent_files.put(target, path.read_text(encoding="utf8"))
    saved = deepcopy(state["_operations"])
    docs = agent_files.context(state, aid, pid)
    session = session_material(state, agent, p, model.engine(agent), docs)
    preview = settings_preview(state, aid, pid)
    assert all(preview[key] == value for key, value in session.items())
    # Check guidance as assembled, including the repository-specific instructions.
    intro = session["instructions"]
    assert handbook(agent["role"], leader=True) in intro
    assert "Route integration, release decisions" not in intro
    assert "Coordinate overlapping edits with the Leader" not in intro
    for member in p["team"]:
        person = state["agents"].get(member)
        if member != aid and person and person["role"] == "Developer":
            developer = settings_preview(state, member, pid)["instructions"]
            assert handbook(person["role"], leader=False) in developer
            assert handbook(agent["role"], leader=True) not in developer
    if preview["repo"]:
        assert "Approved delivery paths" not in session["instructions"]
        assert ("This project is read-only." if preview["readonly"] else "Work in your own checkout.") in session["instructions"]
    assert preview["mission"] == mission.load()
    assert session["instructions"].startswith(preview["mission"]["text"])
    assert preview["standards"] == standards.preview(state, pid, aid)
    assert guidance.remaining(state,"project/"+pid+"/rules",p.get("rules","")) in preview["instructions"]
    assert preview["role"] == docs["Role.md"]
    assert preview["memory"] == docs["Memory.md"]
    assert preview["rules"] == docs.get("Leader Rules.md", "")
    # Exercise every real product choice on an isolated copy, even when
    # a saved mandatory standard would suppress the project exception.
    layer=dict(state,_operations=dict(state['_operations']))
    layer["_operations"].pop("standards",None)
    for field, spec in leader_preferences.FIELDS.items():
        for key, (_, sentence) in spec["choices"].items():
            draft = {"": {field: key}, pid: {}}
            result = settings_preview(layer, aid, pid, draft)
            assert sentence in result["leadership"] and sentence in result["instructions"]
            draft[pid][field] = "none"
            assert not settings_preview(layer, aid, pid, draft)["leadership"]
            assert result["options"] == session["options"]
            fixed=dict(layer,_operations=dict(layer['_operations']))
            operations.transition(fixed,None,"ops_action",dict(action="inheritance",mode="required",allow_agent=False,allow_project=False,
                                      key=field,version=fixed["_operations"]["version"]))
            locked=settings_preview(fixed,aid,pid,draft)
            assert sentence in locked["leadership"]
            assert next(v for v in locked["standards"] if v["key"]==field)["conflicts"]
    assert saved == state["_operations"]
    assert preview == operations.transition(state, None, "ops_context",
                                             dict(view="session", agent=aid, project=pid))


if __name__ == "__main__":
    db = Path(sys.argv[1]).resolve()
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        state = json.loads(connection.execute("SELECT data FROM state").fetchone()[0])
    verify(state, db.parent / "agents")
