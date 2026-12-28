"""Private UTF-8 Markdown for people, projects and assignment handoffs."""

import hashlib
import os
from pathlib import Path
import re
import tempfile
from model import check

ROOT = Path.home() / ".maestro-network/live/hub/agents"


def folder(*ids):
    check(all(re.fullmatch(r"[A-Za-z0-9_-]+", v) for v in ids), "Invalid context key.")
    path = ROOT.joinpath(*ids)
    check(path.resolve() == path, "Unsafe agent context folder.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def put(path, text):
    check(path.resolve() == path and path.suffix == ".md", "Unsafe context file.")
    if path.exists() and path.read_text(encoding="utf8") == text:
        return
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, mode="w", encoding="utf8"
    ) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def read(path, default=""):
    if not path.exists():
        put(path, default)
    check(path.resolve() == path and path.is_file(), "Invalid context file.")
    return path.read_text(encoding="utf8")


def peek(*ids, name, fallback=""):
    """Read a private guide without creating a folder or materializing a default."""
    check(all(re.fullmatch(r"[A-Za-z0-9_-]+", v) for v in ids), "Invalid context key.")
    path = ROOT.joinpath(*ids, name + ".md")
    check(path.resolve() == path and path.suffix == ".md", "Unsafe context file.")
    if not path.exists():
        return fallback
    check(path.is_file(), "Invalid context file.")
    return path.read_text(encoding="utf8")


def personal(s, aid, *, preview=False):
    from . import handbooks as h, specialists as sp

    a = s["agents"].get(aid)
    if not a:
        a = dict(
            name=sp.NAMES[aid],
            role=sp.ROLES[aid],
            memory=sp.profile(s, aid).get("memory", ""),
            skills=sp.st.DUTIES[sp.ROLES[aid]],
        )
    role = a["role"]
    profile = "# " + a["name"] + "\n\n" + role + "\n"
    defaults = {
        "Profile": profile,
        "Skills": a.get("skills", ""),
        "Memory": a.get("memory", ""),
        "Role": h.ROLES.get(role, role),
    }
    if preview:
        return {k: peek(aid, name=k, fallback=v) for k, v in defaults.items()}
    root = folder(aid)
    return {k: read(root / (k + ".md"), v) for k, v in defaults.items()}


def sync_profile(s, aid, changed):
    from . import handbooks as h, specialists as sp

    root = folder(aid)
    a = s["agents"].get(aid) or sp.profile(s, aid)
    for k in ("skills", "memory"):
        if k in changed:
            put(root / (k.title() + ".md"), a.get(k, ""))
    if "name" in changed or "role" in changed:
        put(root / "Profile.md", "# " + a["name"] + "\n\n" + a["role"] + "\n")
    if "role" in changed:
        put(root / "Role.md", h.ROLES.get(a["role"], a["role"]))


def project(s, aid, pid):
    from . import specialists as sp

    p = s["projects"][pid]
    from . import topics
    check(aid in topics.roster(s,p), "Not on this project.")
    root = folder(aid, "projects", pid)
    team = [
        "- " + topics.label(s, i) + " · " + (
            sp.ROLES[i] if i in sp.ROLES else s["agents"][i]["role"])
        for i in topics.roster(s, p)
    ]
    body = "\n\n".join(
        [
            "# " + p["name"],
            p.get("goal", ""),
            p.get("repo", ""),
            "## Team\n" + "\n".join(team),
            "## Project rules\n" + p.get("rules", ""),
        ]
    )
    put(root / "Project.md", body)
    result = {"Project": body, "Notes": read(root / "Notes.md")}
    if aid == p["lead"]:
        result["Leader Rules"] = read(root / "Leader Rules.md")
        from . import leader_preferences

        guidance = leader_preferences.guidance(s, pid)
        generated = root / "Leadership preferences (generated).md"
        if guidance or generated.exists():
            put(generated, guidance)
        if guidance:
            result["Leadership preferences (generated)"] = guidance
    return result


def context(s, aid, pid="", assignment=""):
    docs = personal(s, aid)
    if pid:
        docs.update(project(s, aid, pid))
        if assignment:
            x = s["_operations"]["plans"][assignment]
            check(x["project"] == pid, "Wrong project handoff.")
            docs["Handoff"] = read(
                folder(aid, "projects", pid, "handoffs") / (assignment + ".md")
            )
    return {k + ".md": v for k, v in docs.items()}


def handoff(s, j, text):
    x = s["_operations"]["plans"][j["assignment"]]
    check(j["project"] == x["project"] and j["id"] in x["jobs"], "Invalid handoff.")
    root = folder(j["agent"], "projects", x["project"], "handoffs")
    put(
        root / (x["id"] + ".md"),
        "# "
        + s["projects"][x["project"]]["name"]
        + "\n\n"
        + x["task"]
        + "\n\n## Latest handoff\n"
        + text
        + "\n",
    )


def rules(s, pid):
    a = s["projects"][pid]["lead"]
    text = project(s, a, pid)["Leader Rules"]
    return dict(leader=a, text=text, version=hashlib.sha256(text.encode()).hexdigest())


def save(s, pid, d):
    current = rules(s, pid)
    check(
        s["projects"][pid]["status"] != "archived"
        and current["leader"] == d.get("leader")
        and current["version"] == d.get("version"),
        "Leader or rules changed. Reopen the page.",
    )
    text = d.get("text")
    check(
        isinstance(text, str) and len(text) <= 8000 and "\x00" not in text,
        "Use up to 8,000 characters.",
    )
    put(folder(current["leader"], "projects", pid) / "Leader Rules.md", text)
    return rules(s, pid)


def initialize(s):
    from . import settings_files
    for key in settings_files.defaults():
        settings_files.read(key)
    for pid in ["",*s["projects"]]:
        settings_files.sync_execution(s,pid)
    from . import specialists as sp

    for aid in [*s["agents"], *sp.ROLES]:
        personal(s, aid)
        for pid, p in s["projects"].items():
            if aid in p["team"] or aid in sp.ROLES:
                project(s, aid, pid)
