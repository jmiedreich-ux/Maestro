"""Durable, version-specific Library skill assignments. No runtime grants."""

import time
from model import check, field, require_entry
from . import enrichment

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_skills(
 agent TEXT NOT NULL,scope TEXT NOT NULL,name TEXT NOT NULL,item TEXT NOT NULL,
 assigned REAL NOT NULL, PRIMARY KEY(agent,scope,name));
CREATE TABLE IF NOT EXISTS skill_history(
 agent TEXT NOT NULL,previous TEXT NOT NULL,item TEXT NOT NULL,at REAL NOT NULL);
"""


def title(name):
    return (
        name.rsplit(".", 1)[0]
        if name.lower().endswith((".md", ".txt", ".json", ".csv"))
        else name
    )


def roster(s):
    from .specialists import NAMES

    return {
        **s["agents"],
        **{k: dict(id=k, name=name, enabled=True) for k, name in NAMES.items()},
    }


def visible(s, agent, scope):
    if agent not in s["agents"] and agent in roster(s):
        return scope == "workspace"
    if not s["agents"].get(agent, {}).get("enabled"):
        return False
    if scope == "workspace" or scope == "personal/" + agent:
        return True
    prefix, _, pid = scope.partition("/")
    project = s["projects"].get(pid)
    return bool(
        prefix == "project"
        and project
        and project["status"] != "archived"
        and agent in project["team"]
    )


def assign(lib, s, d):
    agent = field(d, "agent", 80)
    require_entry(roster(s), agent)
    item = field(d, "id", 64)
    remove = d.get("remove") is True
    with lib.tx(True) as db:
        x = db.execute(
            "SELECT * FROM items WHERE id=? AND kind='Skill'", (item,)
        ).fetchone()
        check(x, "Select a Library skill.")
        key = (agent, x["scope"], x["name"])
        old = db.execute(
            "SELECT item FROM agent_skills WHERE agent=? AND scope=? AND name=?", key
        ).fetchone()
        previous = old["item"] if old else ""
        check(
            previous == d.get("previous", ""),
            "Assignment changed. Refresh and try again.",
        )
        now = time.time()
        if remove:
            check(previous == item, "Select the assigned version.")
            db.execute(
                "DELETE FROM agent_skills WHERE agent=? AND scope=? AND name=?", key
            )
        else:
            check(
                visible(s, agent, x["scope"]), "This agent cannot use this collection."
            )
            check(
                x["status"] == "Published" and x["extract"].strip(),
                "Choose a published text skill.",
            )
            check(previous != item, "Skill already assigned.")
            db.execute(
                "INSERT OR REPLACE INTO agent_skills VALUES(?,?,?,?,?)",
                (*key, item, now),
            )
        db.execute(
            "INSERT INTO skill_history VALUES(?,?,?,?)",
            (agent, previous, "" if remove else item, now),
        )
        lib.event(
            db,
            "",
            ("Removed from " if remove else "Assigned to ") + roster(s)[agent]["name"],
            item,
        )
        return dict(agent=agent, item=item, removed=remove)


def dashboard(lib, s):
    """Owner projection. Never include the catalog in the worker state."""
    with lib.tx() as db:
        guides = {}
        for row in db.execute("""SELECT id,name,scope,version,status,source,
        length(trim(extract))>0 AS readable FROM items WHERE kind='Skill' AND
        (status='Published' OR id IN (SELECT item FROM agent_skills)) ORDER BY name,version DESC"""):
            guide = dict(row)
            guide["title"] = title(row["name"])
            guide["eligible"] = [
                a
                for a in roster(s)
                if row["status"] == "Published"
                and row["readable"]
                and visible(s, a, row["scope"])
            ]
            guides[row["id"]] = guide
        assigned = {aid: [] for aid in roster(s)}
        if guides:
            evidence = enrichment.assessments(db)
            for row in db.execute("SELECT * FROM agent_skills ORDER BY name"):
                aid = row["agent"]
                if aid not in assigned:
                    continue
                x = guides[row["item"]]
                ratings = [
                    a
                    for a in evidence
                    if a["agent"] == aid and a.get("guide") == x["id"]
                ]
                stats = enrichment.metrics(ratings)
                assigned[aid].append(
                    dict(
                        id=x["id"],
                        at=row["assigned"],
                        active=aid in x["eligible"],
                        level=stats["level"],
                        confidence=stats["confidence"]
                        if stats["count"]
                        else "No evidence",
                        count=stats["count"],
                    )
                )
        return dict(guides=guides, assigned=assigned)


def active(db, s, aid, scopes):
    return {
        x["id"]: dict(x)
        for x in db.execute(
            """SELECT i.id,i.scope,i.name,i.version
    FROM agent_skills a JOIN items i ON i.id=a.item
    WHERE a.agent=? AND i.status='Published' AND i.kind='Skill' ORDER BY a.assigned DESC,i.name""",
            (aid,),
        )
        if x["scope"] in scopes and visible(s, aid, x["scope"])
    }


def assessment(db, s, j, d):
    guide = field(d, "guide", 64, True)
    if not guide:
        label = field(d, "skill", 80)
        check(
            not label.casefold().startswith("@library/"),
            "Use the assigned skill selector.",
        )
        return label, label.casefold(), ""
    key = "@library/" + guide
    previous = db.execute(
        "SELECT 1 FROM assessments WHERE job=? AND attempt=? AND skill=?",
        (j["id"], j["attempt"], key),
    ).fetchone()
    item = db.execute(
        "SELECT name,scope,version FROM items WHERE id=? AND kind='Skill'", (guide,)
    ).fetchone()
    check(
        item
        and (
            previous
            or guide
            in active(db, s, j["agent"], {"workspace", "project/" + j["project"]})
        ),
        "Select a skill assigned to this agent and project.",
    )
    return title(item["name"]) + " v" + str(item["version"]), key, guide
