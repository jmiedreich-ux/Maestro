"""Evidence and source observations. Only the Captain can attest an outcome."""

import hashlib
import json
import re
import time
from collections import defaultdict

from model import check, field, require_entry
from relay import source_path

from . import github_link as gh
from . import specialists, stewards
from .context import terms

SCHEMA = """
CREATE TABLE IF NOT EXISTS maps(project TEXT, origin TEXT, fingerprint TEXT, observed REAL, data TEXT,PRIMARY KEY(project,origin));
CREATE TABLE IF NOT EXISTS map_changes(project TEXT,origin TEXT,at REAL,revision TEXT,summary TEXT);
CREATE TABLE IF NOT EXISTS assessments(job TEXT,attempt INTEGER,skill TEXT,at REAL,data TEXT,PRIMARY KEY(job,attempt,skill));
CREATE TABLE IF NOT EXISTS assessments_log(at REAL,data TEXT);
CREATE TABLE IF NOT EXISTS work_checks(id TEXT PRIMARY KEY,job TEXT,attempt INTEGER,at REAL,status TEXT,model TEXT,packet TEXT,answer TEXT,source TEXT);
CREATE TABLE IF NOT EXISTS component_notes(project TEXT,component TEXT,notes TEXT,secondary TEXT,links TEXT,PRIMARY KEY(project,component));
CREATE TABLE IF NOT EXISTS criteria(id TEXT PRIMARY KEY,goal TEXT,model TEXT);
"""


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def current_map(db, p, origin):
    row = db.execute(
        "SELECT * FROM maps WHERE project=? AND origin=?", (p["id"], origin)
    ).fetchone()
    if row:
        x = json.loads(row["data"])
        if x["repo"] == p.get("repo", ""):
            return dict(
                x, at=row["observed"], revision=row["fingerprint"], origin=origin
            )
    return {}


def record(db, p, origin, scan):
    pid = p["id"]
    scan["repo"] = p.get("repo", "")
    prior = current_map(db, p, origin)
    rev = fingerprint(scan)
    now = time.time()
    if rev != prior.get("revision"):
        old = prior.get("files", {})
        files = scan["files"]
        changed = sorted(
            k for k in old.keys() | files.keys() if old.get(k) != files.get(k)
        )
        db.execute(
            "INSERT INTO map_changes VALUES(?,?,?,?,?)",
            (
                pid,
                origin,
                now,
                rev,
                json.dumps(
                    dict(
                        total=len(changed),
                        paths=changed[:40],
                        repo=scan["repo"],
                        commit=scan.get("commit", ""),
                    )
                ),
            ),
        )
    db.execute(
        "INSERT OR REPLACE INTO maps VALUES(?,?,?,?,?)",
        (pid, origin, rev, now, json.dumps(scan)),
    )
    return dict(revision=rev)


def observe(lib, s, actor, d):
    p = require_entry(s["projects"], d.get("project"))
    check(
        p.get("repo", "").strip()
        and actor in p["team"]
        and p["status"] != "archived"
        and s["agents"][actor]["runtime"] != "Host inventory",
        "Choose an active team checkout.",
    )
    files = d["files"]
    edges = d["edges"]
    check(
        isinstance(files, dict)
        and len(files) <= 850
        and all(
            source_path(k) and isinstance(v, str) and re.fullmatch("[a-f0-9]{40}", v)
            for k, v in files.items()
        ),
        "Invalid source manifest",
    )
    check(
        isinstance(edges, list)
        and len(edges) <= 4000
        and all(
            isinstance(x, list)
            and len(x) == 2
            and all(isinstance(k, str) and k in files for k in x)
            for x in edges
        ),
        "Invalid dependency",
    )
    with lib.tx(True) as db:
        return record(
            db,
            p,
            actor,
            dict(files=files, edges=edges, partial=bool(d.get("partial", True))),
        )


def github_snapshot(lib, p, branch=""):
    from urllib.parse import quote

    repo = gh.repository(p["repo"])
    base = "repos/" + repo
    branch = branch or gh.api(base)["default_branch"]
    check(
        re.fullmatch(r"[A-Za-z0-9_.\-/]{1,150}", branch) and ".." not in branch,
        "Choose a valid branch",
    )
    head = gh.api(base + "/commits/" + quote(branch, safe=""))["sha"]
    with lib.tx() as db:
        old = current_map(db, p, "github")
        if old.get("commit") == head and old.get("branch") == branch:
            return False
    tree = gh.api(base + "/git/trees/" + head + "?recursive=1")
    files = {
        x["path"]: x["sha"]
        for x in tree["tree"]
        if x["type"] == "blob" and x["mode"] != "120000" and source_path(x["path"])
    }
    check(
        not tree.get("truncated") and len(files) <= 12000,
        "Repository is too large for a complete baseline. Previous map retained.",
    )
    with lib.tx(True) as db:
        record(
            db,
            p,
            "github",
            dict(files=files, edges=[], commit=head, branch=branch, partial=False),
        )

    return True


def track_baselines(hub, stop):
    import logging

    while not stop.wait(300):
        try:
            projects = hub.store.run("state", {})["projects"]
            from . import components

            mcl_project = components.project({"projects": projects})
            if mcl_project and mcl_project["status"] == "active" and gh.enabled:
                try:
                    with hub.library.tx() as db:
                        last = db.execute("SELECT sha FROM mcl_head").fetchone()
                    if (
                        not last
                        or last[0] != gh.api(components.BASE + "/commits/main")["sha"]
                    ):
                        components.sync(hub.library)
                        hub.changed()
                except (ValueError, OSError, KeyError):
                    logging.warning(
                        "Component metadata unavailable. Retained prior catalog."
                    )
            for p in projects.values():
                if stop.is_set():
                    return
                if p["status"] != "active" or not p.get("repo"):
                    continue
                with hub.library.tx() as db:
                    previous = current_map(db, p, "github")
                if not previous:
                    continue
                try:
                    if github_snapshot(hub.library, p, previous["branch"]):
                        hub.changed()
                except (ValueError, OSError, KeyError):
                    logging.warning("Architecture refresh deferred for %s", p["id"])
        except Exception:
            logging.exception("Architecture monitor deferred")


def structure(db, p, origin=""):
    owners = [
        dict(x)
        for x in db.execute("SELECT * FROM ownership WHERE project=?", (p["id"],))
    ]
    baseline = current_map(db, p, "github")
    workers = {i: current_map(db, p, i) for i in p["team"]}
    # A provisioned but empty agent directory is not a checkout.
    if baseline:
        workers = {k: (x if x.get("files") else {}) for k, x in workers.items()}
    sources = [k for k, x in workers.items() if x]
    scan = baseline if origin == "github" else workers.get(origin)
    if not scan:
        scan = (
            workers.get(p["lead"])
            or max(workers.values(), key=lambda x: x.get("at", 0), default={})
            or baseline
        )
    files = scan.get("files", {})
    root = baseline.get("files", {})
    overrides = sorted(
        [
            (v.strip().strip("/"), o["component"])
            for o in owners
            for v in re.split(r"[,;\n]", o["paths"])
            if v.strip()
        ],
        key=lambda x: -len(x[0]),
    )

    def component(path):
        return next(
            (
                name
                for prefix, name in overrides
                if path == prefix or path.startswith(prefix + "/")
            ),
            path.rpartition("/")[0] or "Root",
        )

    grouped = defaultdict(dict)
    for o in owners:
        grouped[o["component"]] = {}
    for path in files:
        grouped[component(path)][path] = files[path]
    links = defaultdict(set)
    incoming = defaultdict(set)
    for path, dest in scan.get("edges", []):
        a, b = component(path), component(dest)
        if a != b:
            links[a].add(b)
            incoming[b].add(a)
    delta = defaultdict(list)
    if baseline and scan and scan.get("origin") != "github":
        for path in sorted(files.keys() | root.keys()):
            if files.get(path) != root.get(path):
                delta[component(path)].append(path)
                grouped.setdefault(component(path), {})
    notes = {
        r["component"]: r
        for r in db.execute("SELECT * FROM component_notes WHERE project=?", (p["id"],))
    }
    library = {
        r["id"]: dict(r)
        for r in db.execute(
            "SELECT id,name,kind,version FROM items WHERE scope=? AND status='Published'",
            ("project/" + p["id"],),
        )
    }
    rows = []
    for name, paths in sorted(grouped.items()):
        note = notes.get(name, dict(notes="", secondary="", links="[]"))
        owner = next((x["agent"] for x in owners if x["component"] == name), "")
        rows.append(
            dict(
                name=name,
                paths=next(
                    (o["paths"] for o in owners if o["component"] == name), None
                ),
                owner=owner if owner in p["team"] else "",
                notes=note["notes"],
                secondary=note["secondary"] if note["secondary"] in p["team"] else "",
                collection=[
                    library[i] for i in json.loads(note["links"]) if i in library
                ],
                count=len(paths),
                files=sorted(paths)[:60],
                depends=sorted(links[name]),
                affected=sorted(incoming[name]),
                changes=delta[name][:40],
                changed=len(delta[name]),
                revision=fingerprint(paths) if paths else "",
                context=fingerprint({k: grouped[k] for k in links[name]})
                if links[name]
                else "",
            )
        )
    history = []
    for x in db.execute(
        "SELECT * FROM map_changes WHERE project=? AND origin=? ORDER BY at DESC LIMIT 15",
        (p["id"], scan.get("origin", "")),
    ):
        h = json.loads(x["summary"])
        if h["repo"] == p.get("repo", ""):
            history.append(dict(h, at=x["at"], revision=x["revision"]))
    return dict(
        components=rows,
        library=list(library.values()),
        sources=sources,
        history=history,
        branch=baseline.get("branch", ""),
        commit=baseline.get("commit", ""),
        at=scan.get("at"),
        origin=scan.get("origin", ""),
        partial=scan.get("partial", False),
        revision=scan.get("revision", ""),
    )


def attempt(j):
    return dict(
        job=j["id"],
        agent=j["agent"],
        project=j["project"],
        attempt=j["attempt"],
        engine=j.get("engine") or {},
        state=j["state"],
        ended=j.get("ended"),
        seconds=round(j["ended"] - j["started"])
        if j.get("ended") and j.get("started")
        else None,
    )


def completed(s):
    records = dict(s.get("_experience", {}))
    for j in s["jobs"].values():
        if (
            j["state"] in ("done", "attention", "closed")
            and j.get("attempt")
            and j.get("result")
        ):
            records.setdefault(j["id"] + "." + str(j["attempt"]), attempt(j))
    return list(records.values())


def capture(s, j, lesson):
    if j.get("ended"):
        s.setdefault("_experience", {}).setdefault(
            j["id"] + "." + str(j["attempt"]),
            dict(
                attempt(j),
                lesson=lesson if isinstance(lesson, str) else "",
                **j.get("training_context", {}),
            ),
        )


def assess(db, s, d):
    j = require_entry(s["jobs"], d.get("job"))
    check(
        j["state"] in ("done", "attention", "closed")
        and j.get("result")
        and j["attempt"] == d["attempt"],
        "Reopen this completed attempt.",
    )
    from . import agent_skills

    skill, identity, guide = agent_skills.assessment(db, s, j, d)
    key = (j["id"], j["attempt"], identity)
    if d.get("remove") is True:
        db.execute("DELETE FROM assessments WHERE job=? AND attempt=? AND skill=?", key)
        db.execute(
            "INSERT INTO assessments_log VALUES(?,?)",
            (time.time(), json.dumps(dict(remove=key))),
        )
        return {}
    component = field(d, "component", 240, True)
    outcome = field(d, "outcome")
    check(
        outcome in ("Independent", "Guided", "Rework", "Regression", "Blocked"),
        "Select the demonstrated outcome.",
    )
    complexity = field(d, "complexity")
    check(complexity in ("Routine", "Complex", "Unknown"), "Select scope.")
    p = s["projects"][j["project"]]
    m = structure(db, p, j["agent"])
    part = next((x for x in m["components"] if x["name"] == component), None)
    check(not component or part, "Choose a mapped component.")
    data = dict(
        attempt(j),
        skill=skill,
        guide=guide,
        component=component,
        outcome=outcome,
        complexity=complexity,
        evidence=field(d, "evidence", 1200),
        contribution=field(d, "contribution", 500, True),
        at=time.time(),
        revision="",
        dependencies="",
    )
    if part and d.get("verified") is True:
        check(
            m["revision"]
            and d.get("revision") == m["revision"]
            and not m["partial"]
            and part["revision"],
            "Confirm against a complete current map.",
        )
        data.update(revision=part["revision"], dependencies=part["context"])
    db.execute(
        "INSERT OR REPLACE INTO assessments VALUES(?,?,?,?,?)",
        (*key, data["at"], json.dumps(data)),
    )
    db.execute(
        "INSERT INTO assessments_log VALUES(?,?)", (data["at"], json.dumps(data))
    )
    return {}


def metrics(rows):
    unique = {}
    for x in rows:
        k = x["job"]
        # Avoid inflating project familiarity by tagging a single assignment with multiple skills.
        risk = {
            "Regression": 4,
            "Rework": 3,
            "Guided": 2,
            "Independent": 1,
            "Blocked": 0,
        }
        if k not in unique or (x["attempt"], risk[x["outcome"]], x["at"]) > (
            unique[k]["attempt"],
            risk[unique[k]["outcome"]],
            unique[k]["at"],
        ):
            unique[k] = x
    valid = [x for x in unique.values() if x["outcome"] != "Blocked"]
    n = len(valid)
    good = [x for x in valid if x["outcome"] == "Independent"]
    hard = sum(x["complexity"] == "Complex" for x in good)
    regressions = sum(x["outcome"] == "Regression" for x in valid)
    level = "Unproven"
    if n:
        level = "Developing"
        if len(good) >= 3 and len(good) / n >= 0.75:
            level = "Proficient"
        if hard >= 2 and len(good) >= 5 and len(good) / n >= 0.8:
            level = "Advanced"
        if (
            hard >= 4
            and len(good) >= 8
            and len(good) / n >= 0.9
            and any(x["contribution"] for x in good)
            and not regressions
        ):
            level = "Expert"
    return dict(
        level=level,
        confidence="High" if n >= 10 else "Moderate" if n >= 4 else "Low",
        count=n,
        independent=len(good),
        complex=hard,
        regressions=regressions,
        rework=sum(x["outcome"] == "Rework" for x in valid),
        blocked=len(unique) - n,
    )


def engine(x):
    e = x.get("engine", {})
    return " · ".join(
        v
        for v in [
            e.get("runtime"),
            e.get("model") or "Model unspecified",
            e.get("level"),
        ]
        if v
    )


def assessments(db, pid=""):
    return [
        x
        for r in db.execute("SELECT data FROM assessments ORDER BY at DESC")
        if (x := json.loads(r[0])) and (not pid or x["project"] == pid)
    ]


def group(rows, key):
    groups = defaultdict(list)
    for x in rows:
        groups[key(x)].append(x)
    return [dict(name=name, **metrics(items)) for name, items in groups.items()]


def profiles(db, s):
    rows = assessments(db)
    agents = {}
    for aid in s["agents"]:
        own = [x for x in rows if x["agent"] == aid]
        agents[aid] = dict(
            skills=group(own, lambda x: x["skill"].casefold()),
            pairs=group(
                [x for x in own if x["engine"].get("model")],
                lambda x: x["skill"].casefold() + " · " + engine(x),
            ),
            projects=group(own, lambda x: x["project"]),
        )
    return dict(
        agents=agents,
        models=group(
            [x for x in rows if x["engine"].get("model")],
            lambda x: engine(x) + " · " + x["skill"].casefold(),
        ),
        facts=completed(s),
        evidence=rows,
    )


def familiarity(db, p, m):
    evidence = assessments(db, p["id"])
    for part in m["components"]:
        part["familiarity"] = []
        for aid in p["team"]:
            rows = [
                x
                for x in evidence
                if x["agent"] == aid and x["component"] == part["name"]
            ]
            if not rows:
                continue
            latest = next(
                (
                    x
                    for x in rows
                    if x["revision"] and x["outcome"] in ("Independent", "Guided")
                ),
                None,
            )
            currency = "Unverified"
            if latest and part["revision"] and not m["partial"]:
                if latest["revision"] != part["revision"]:
                    currency = "Source changed"
                elif latest["dependencies"] != part["context"]:
                    currency = "Check dependencies"
                else:
                    currency = "Source matched"
            part["familiarity"].append(
                dict(agent=aid, currency=currency, **metrics(rows))
            )
    return m


def briefing(lib, s, agent, pid, task):
    p = s["projects"][pid]
    if agent not in p["team"]:
        return {}
    with lib.tx() as db:
        m = familiarity(db, p, structure(db, p, agent))
        words = terms(task)
        scored = []
        for x in m["components"]:
            score = len(terms(x["name"] + " " + " ".join(x["files"])) & words) + (
                agent == x["owner"]
            )
            if score or p["lead"] == agent:
                info = dict(
                    component=x["name"],
                    owner=x["owner"],
                    secondary=x["secondary"],
                    purpose=x["notes"][:320],
                    references=[r["name"] for r in x["collection"][:5]],
                    depends=x["depends"][:6],
                    affected=x["affected"][:6],
                    changes=x["changes"][:4],
                )
                if agent == p["lead"]:
                    info["coverage"] = x["familiarity"][:5]
                scored.append((score, info))
        data = dict(
            source=m["origin"],
            revision=m["revision"],
            partial=m["partial"],
            commit=m["commit"],
            components=[x for _, x in sorted(scored, key=lambda pair: -pair[0])[:6]],
        )
        if agent == p["lead"]:
            rows = [x for x in assessments(db, pid) if x["agent"] in p["team"]]
            data["skill_evidence"] = group(
                rows, lambda x: x["agent"] + " · " + x["skill"] + " · " + engine(x)
            )[:10]
        while len(json.dumps(data)) > 6200:
            if len(data["components"]) > 1:
                data["components"].pop()
            elif data.get("skill_evidence"):
                data["skill_evidence"].pop()
            elif data["components"]:
                data["components"].pop()
            else:
                break
        return data


def report(lib, s, op, d):
    if op == "baseline":
        p = require_entry(s["projects"], d["project"])
        github_snapshot(lib, p, field(d, "branch", 150, True))
        return {}
    with lib.tx(op in ("annotate", "assess", "checkwork", "lessonwork")) as db:
        if op == "annotate":
            p = require_entry(s["projects"], d["project"])
            m = structure(db, p, d.get("origin", ""))
            component = field(d, "component", 240)
            check(
                any(x["name"] == component for x in m["components"]),
                "Select a mapped component.",
            )
            secondary = field(d, "secondary", 80, True)
            check(not secondary or secondary in p["team"], "Select a team member.")
            links = d["links"]
            check(
                isinstance(links, list)
                and len(links) <= 30
                and set(links) <= {x["id"] for x in m["library"]},
                "Choose published project documents.",
            )
            db.execute(
                "INSERT OR REPLACE INTO component_notes VALUES(?,?,?,?,?)",
                (
                    p["id"],
                    component,
                    field(d, "notes", 1600, True),
                    secondary,
                    json.dumps(links),
                ),
            )
            return {}
        if op == "profiles":
            return profiles(db, s)
        if op == "map":
            p = require_entry(s["projects"], d["project"])
            return familiarity(db, p, structure(db, p, d.get("origin", "")))
        if op == "assess":
            return assess(db, s, d)
        j = require_entry(s["jobs"], d["job"])
        check(
            j["state"] in ("done", "attention", "closed")
            and j["attempt"] == d["attempt"]
            and j.get("result"),
            "Choose a completed attempt.",
        )
        scope = "project/" + j["project"]
        suggestion = (
            s.get("_experience", {})
            .get(j["id"] + "." + str(j["attempt"]), {})
            .get("lesson", "")
        )
        if op == "work":
            checks = [
                dict(x)
                for x in db.execute(
                    "SELECT id,at,status,model,answer,source FROM work_checks WHERE job=? AND attempt=? ORDER BY at DESC",
                    (j["id"], j["attempt"]),
                )
            ]
            files = [
                dict(x)
                for x in db.execute(
                    "SELECT id,name,version FROM items WHERE scope=? AND status IN ('Pending','Published') AND extract!=''",
                    (scope,),
                )
            ]
            return dict(
                checks=checks,
                suggestion=suggestion,
                files=files,
                local=bool(lib.team),
                model=specialists.engine(s, stewards.REVIEWER),
            )
        if op == "checkwork":
            check(lib.team, "Local reviews unavailable")
            check(
                not db.execute(
                    "SELECT 1 FROM work_checks WHERE job=? AND status IN ('Queued','Running')",
                    (j["id"],),
                ).fetchone(),
                "Already under review",
            )
            import secrets

            source = field(d, "source", 3000, True)
            reference = ""
            if d.get("item"):
                x = db.execute(
                    "SELECT * FROM items WHERE id=? AND scope=? AND status IN ('Pending','Published') AND extract!=''",
                    (d["item"], scope),
                ).fetchone()
                check(x, "Use a text artifact from this project.")
                reference = x["name"] + " v" + str(x["version"]) + " " + x["sha"]
                source += "\n" + x["extract"]
            check(
                source.strip(),
                "Supply actual implementation evidence or a project artifact.",
            )
            packet = (
                "Objective\n"
                + j["task"][:1450]
                + "\nReported result\n"
                + j["result"][:1250]
                + "\nEvidence and criteria\n"
                + source[:3600]
            )
            db.execute(
                "INSERT INTO work_checks VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    secrets.token_hex(12),
                    j["id"],
                    j["attempt"],
                    time.time(),
                    "Queued",
                    specialists.engine(s, stewards.REVIEWER),
                    packet,
                    "",
                    reference,
                ),
            )
            lib.team.wake.set()
            return {}
        if op == "lessonwork":
            personal = d.get("id") == "suggestion"
            if personal:
                check(suggestion, "This attempt has no suggested lesson.")
                scope = "personal/" + j["agent"]
            else:
                check(
                    db.execute(
                        "SELECT 1 FROM work_checks WHERE id=? AND job=? AND attempt=? AND status='Ready'",
                        (d["id"], j["id"], j["attempt"]),
                    ).fetchone(),
                    "Select the matching finished review.",
                )
            body = field(d, "text", 6000).encode()
            sha = hashlib.sha256(body).hexdigest()
            item = lib.offer(
                db,
                s,
                "",
                dict(
                    name=(
                        "Experience-" + j["id"] + "-" + str(j["attempt"])
                        if personal
                        else "Review-" + d["id"]
                    )
                    + ".md",
                    scope=scope,
                    source=(
                        "Agent suggestion · assignment "
                        if personal
                        else "Code & Fidelity Reviewer · assignment "
                    )
                    + j["id"]
                    + " · attempt "
                    + str(j["attempt"]),
                    kind="Lesson",
                    sha=sha,
                    bytes=len(body),
                    parts=[sha],
                ),
            )
            if item["status"] != "Uploading":
                return item
            db.execute(
                "INSERT OR REPLACE INTO chunks VALUES(?,?,?)", (item["id"], 0, body)
            )
            return lib.finish(
                db,
                db.execute("SELECT * FROM items WHERE id=?", (item["id"],)).fetchone(),
            )
    raise ValueError("Unknown enrichment request")
