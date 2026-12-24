"""Build the owner-visible sources for a single writing request, without starting a session."""

import hashlib
import json
import time

from model import check
from . import agent_files, agent_skills, handbooks, leader_preferences, providers
from . import settings_files, specialists, stewards

MAX_CHARS = 20000
MAX_SOURCES = 28


def preference(s):
    saved = s.get("_operations", {}).get("writing", {})
    name = saved.get("model", stewards.QWEN4)
    return dict(model=name, effort=saved.get("effort", ""), cloud=providers.cloud(name),
                version=saved.get("version", 0))


def save(s, d):
    current = preference(s)
    check(current["version"] == d.get("version"), "The helper changed. Reopen its settings.")
    info = specialists.run(s, None, "special_catalog", d)
    model, effort = d.get("model"), d.get("effort", "")
    check(isinstance(model, str), "Choose an available model.")
    # This saves a preference only. Each cloud request needs its own confirmation.
    providers.validate(info, [model], {model: effort}, True)
    s["_operations"]["writing"] = dict(model=model, effort=effort, version=current["version"] + 1)
    return preference(s)


def decisions(s, pid, lib):
    talk = s.get("_talk", {})
    records = []
    for row in talk.get("decisions", {}).get(pid, []):
        if row.get("superseded") or row.get("milestone") or row.get("status","Accepted")!="Accepted":
            continue
        body = row["text"]
        if row.get("reason"):
            body += "\n\n" + row["reason"]
        records.append((row["at"], "Project decision", body))
    for room, messages in talk.get("rooms", {}).items():
        if not room.startswith("channel." + pid + ".") or room in talk.get("trash", {}):
            continue
        for m in messages:
            feedback = m.get("feedback", {})
            if m.get("decision") and not feedback.get("dismissed") and not m.get("superseded"):
                records.append((m["at"], "Conversation decision", feedback.get("note") or m["text"]))
    if lib:
        with lib.tx() as db:
            records.extend(db.execute(
                """SELECT updated, 'Library decision', extract FROM items
                   WHERE scope=? AND kind='Lesson' AND status='Published'
                   AND name LIKE 'Engineering decision %.md' AND extract<>'' ORDER BY updated DESC LIMIT 29""",
                ("project/" + pid,),
            ).fetchall())
    seen = set()
    for at, label, body in sorted(records, key=lambda row: row[0], reverse=True):
        if body.strip() not in seen:
            seen.add(body.strip())
            title = " ".join(body.split())
            if len(title) > 65:
                title = title[:65].rstrip() + "…"
            yield label + " · " + title + time.strftime(" · %b %d, %Y", time.gmtime(at)), body


def snapshot(s, lib, scope):
    check(isinstance(scope, dict), "Reopen writing help.")
    pid, aid = scope.get("project", ""), scope.get("agent", "")
    guide, field = scope.get("guide", ""), scope.get("field", "")
    check(all(isinstance(k, str) and len(k) <= 100 for k in (pid, aid, guide, field)),
          "Reopen writing help.")
    p = s["projects"].get(pid)
    check(not pid or p, "This project is no longer available.")
    if guide.startswith("project."):
        check(p and guide == "project." + pid, "Check the project for these Leader Rules.")
    if guide.startswith("role."):
        check(aid and guide == "role." + aid, "Check the agent for this role.")
    if p and not aid and not scope.get("role"):
        aid = p["lead"]
    a = s["agents"].get(aid)
    check(not aid or aid in specialists.ROLES or a and (not p or aid in p["team"]),
          "This agent is no longer on the selected project.")
    draft = scope.get("brief", {})
    check(isinstance(draft, dict) and set(draft) <= {"goal", "rules", "notes"}
          and all(isinstance(v, str) and len(v) <= 8000 for v in draft.values()),
          "Shorten the project details first.")
    saved_role = specialists.ROLES.get(aid) or (a or {}).get("role", "")
    role = scope.get("role") or saved_role or ("Leader" if guide == "leadership" else "")
    check(isinstance(role, str) and len(role) <= 100, "Check the selected role.")
    new_role = bool(aid and role != saved_role)
    agent = specialists.NAMES.get(aid) or (a or {}).get("name", "")
    identity = " · ".join(dict.fromkeys(x for x in (agent, role) if x))
    items = []

    def add(label, body, limit=2400):
        if body and body.strip():
            items.append((label, body.strip(), limit))

    from . import guidance
    def original(key,body):
        return guidance.remaining(s,key,body or "")
    approved, _ = guidance.active(s,aid,pid)
    for row in approved:
        if row["label"]!="Reference":
            add(row["label"]+" · "+row["source"],row["text"])
    if p:
        add("Project", p["name"])
    if identity:
        add("Agent role · Unsaved" if new_role else "Agent role", identity)
    if aid:
        personal = agent_files.personal(s, aid, preview=True)
        if new_role:
            add("New role instructions", handbooks.ROLES.get(role))
        elif guide != "role." + aid:
            add(agent + " · Role instructions", original(f"file/{aid}/Role.md",personal["Role"]), 3600)
        if field != "skills":
            skills = scope.get("skills", personal["Skills"])
            check(isinstance(skills, str) and len(skills) <= 32000, "Check the agent’s responsibilities.")
            suffix = " · Unsaved" if skills != personal["Skills"] else ""
            add(agent + " · Responsibilities" + suffix, original(f"file/{aid}/Skills.md",skills), 1200)
        if aid in specialists.ROLES and field != "memory":
            add(agent + " · Standing guidance", original(f"file/{aid}/Memory.md",personal["Memory"]))
    elif role:
        add("Role instructions", handbooks.ROLES.get(role))
    if p or draft:
        for key, name in (("goal", "Objective"), ("rules", "Team instructions"), ("notes", "Project notes")):
            if key == field and scope.get("editingProject"):
                continue
            value = (p or {}).get(key, "")
            changed = draft.get(key, value) != value
            add(name + (" · Unsaved" if changed else ""), original(f"project/{pid}/{key}",draft.get(key, value)), 4000 if key == "rules" else 1800)
    if p and aid == p["lead"] and role == "Leader":
        if guide != "project." + pid:
            add("Leader Rules", original(f"file/{aid}/projects/{pid}/Leader Rules.md",
                    agent_files.peek(aid, "projects", pid, name="Leader Rules")), 3600)
        if guide != "leadership":
            add("Leadership preferences", leader_preferences.guidance(s, pid))
    if guide != "Common":
        add("Common instructions", original("file/_settings/Common.md",settings_files.read("Common")), 3200)
    if guide != "handbook":
        add("Workspace handbook", original("handbook",s.get("handbook")), 3600)
    if p:
        for label, body in decisions(s, pid, lib):
            add(label, body, 1350)
    if role == "Leader":
        for lesson in s.get("_leadership", {}).get("lessons", {}).values():
            if not lesson.get("retired") and lesson.get("project", "") in ("", pid):
                add("Project leadership lesson" if lesson.get("project") else "Workspace leadership lesson",
                    lesson["text"], 1000)
    guides = []
    if role in ("Leader", "Developer", "MCL Engineer") or aid in ("dee", "reviewer") or guide == "Review":
        guides.append("Engineering judgment")
    if aid in ("dee", "reviewer") or guide in ("Engineering judgment", "Source check"):
        guides.append("Review")
    if aid == "librarian" or guide == "Context policy":
        guides.append("Second opinion")
    if aid or guide in ("Common", "handbook", "Second opinion"):
        guides.append("Context policy")
    for name in guides:
        if name != guide:
            add(name, original("file/_settings/"+name+".md",settings_files.read(name)), 1600)
    if aid and lib:
        scopes = ["workspace"] + (["project/" + pid] if pid else [])
        with lib.tx() as db:
            for item in agent_skills.active(db, s, aid, scopes).values():
                row = db.execute("SELECT extract FROM items WHERE id=?", (item["id"],)).fetchone()
                if row:
                    add("Skill · " + item["name"], guidance.library_excerpt(s,lib,item["id"],row[0] or ""), 1200)

    # Reserve room for later sources, so one long handbook cannot crowd out decisions.
    remaining, sources = MAX_CHARS, []
    for i, (label, body, limit) in enumerate(items[:MAX_SOURCES]):
        reserve = sum(min(len(v), 420) for _, v, _ in items[i+1:MAX_SOURCES])
        part = body[:min(limit, remaining - reserve)].rstrip()
        remaining -= len(part)
        sources.append(dict(id="S" + str(i + 1), label=label, text=part, excerpt=part != body))
    from . import mission
    result = dict(mission=mission.load(),helper=preference(s), project=p["name"] if p else "", agent=identity,
                  sources=sources, omitted=len(items)-len(sources))
    result["version"] = hashlib.sha256(json.dumps([scope, result], sort_keys=True).encode()).hexdigest()
    return result
