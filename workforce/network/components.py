"""GitHub-backed reusable components. This module never installs dependencies."""

import base64
import json
import re
import time
import secrets
from collections import defaultdict
from pathlib import PurePosixPath

from model import check, field, require_entry
from . import github_link as gh
from .context import terms

REPO = gh.OWNER + "/Maestro-Components"
BASE = "repos/" + REPO
SCHEMA = """
CREATE TABLE IF NOT EXISTS mcl_releases(package TEXT,version TEXT,name TEXT,data TEXT,PRIMARY KEY(package,version,name));
CREATE TABLE IF NOT EXISTS mcl_reviews(id TEXT PRIMARY KEY,packet TEXT,status TEXT,answer TEXT,at REAL,model TEXT);
UPDATE mcl_reviews SET status='Queued' WHERE status='Running';
CREATE TABLE IF NOT EXISTS mcl_head(id INTEGER PRIMARY KEY,sha TEXT,checked REAL);
CREATE TABLE IF NOT EXISTS mcl_pins(project TEXT,package TEXT,version TEXT,at REAL,PRIMARY KEY(project,package));
CREATE TABLE IF NOT EXISTS mcl_history(project TEXT,package TEXT,version TEXT,at REAL);
"""
DIRECTOR = """One of your chief responsibilities is finding reuse opportunities across authorized projects. Search the Maestro Component Library (MCL) before recommending new code. Flag duplication with concrete evidence. Distinguish local reuse from extraction for several projects. Recommend reuse, consolidation, extraction or retirement with compatibility and migration risks. Enforce Maestro.Components naming, minimal dependencies, stable APIs, accessibility, theming and independence from Maestro services and app rules. Review engineering, UX, design fidelity and meaningful tests using real behavior. Cite evidence, identify gaps and give one useful verification step. Never claim unseen code, change pins or publish automatically."""
RULES = "Check Maestro Component Library (MCL) matches before implementing. Reuse suitable controls. Keep project-only rules local. Use Maestro.Components namespaces and explicit package versions. Suggest extraction or upgrades with evidence. A recorded pin is not proof of installation."


def project(s):
    for p in s["projects"].values():
        if (
            p.get("repo", "")
            .strip()
            .removesuffix(".git")
            .removeprefix("https://github.com/")
            .casefold()
            == REPO.casefold()
        ):
            return p


def load_catalog():
    head = gh.api(BASE + "/commits/main")["sha"]
    check(re.fullmatch("[a-f0-9]{40}", head), "Invalid component revision")
    file = gh.api(BASE + "/contents/catalog.json?ref=" + head)
    doc = json.loads(base64.b64decode(file["content"]))
    check(
        doc.get("schema") == 1
        and isinstance(doc.get("components"), list)
        and 0 < len(doc["components"]) <= 500,
        "Check the component manifest",
    )
    tags = {}
    seen = set()
    rows = []
    for raw in doc["components"]:
        x = {
            k: field(raw, k, 500)
            for k in "package namespace name framework summary version tag sha256 source limitations status changes".split()
        }
        package = x["package"]
        version = x["version"]
        name = x["name"]
        tag = x["tag"]
        check(
            re.fullmatch(r"Maestro\.Components(?:\.[A-Z][A-Za-z0-9]*)+", package)
            and (x["namespace"] == package or x["namespace"].startswith(package + "."))
            and re.fullmatch(r"[A-Z]\w*(\.[A-Z]\w*)*", x["namespace"])
            and re.fullmatch("[A-Z][A-Za-z0-9]*", name),
            "Use the Maestro.Components namespace.",
        )
        check(
            re.fullmatch(r"(0|[1-9][0-9]{0,6})(\.(0|[1-9][0-9]{0,6})){2}", version)
            and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}", tag),
            "Use a numbered release and valid tag",
        )
        check(
            x["status"] in ("Active", "Deprecated", "Retired")
            and re.fullmatch(r"[a-f0-9]{64}", x["sha256"]),
            "Check status or package digest",
        )
        check(
            re.fullmatch(r"src/[A-Za-z0-9._/-]+", x["source"])
            and ".." not in x["source"],
            "Use a relative component source path",
        )
        deps = raw["dependencies"]
        check(
            isinstance(deps, list)
            and len(deps) <= 30
            and all(isinstance(i, str) and len(i) <= 150 for i in deps),
            "Check package dependencies",
        )
        key = (package, version, name)
        check(key not in seen, "Duplicate component version")
        check(
            all(
                (prev["tag"], prev["sha256"]) == (tag, x["sha256"])
                for prev in rows
                if prev["package"] == package and prev["version"] == version
            ),
            "Inconsistent package version.",
        )
        seen.add(key)
        if tag not in tags:
            rel = gh.api(BASE + "/releases/tags/" + tag)
            check(
                not rel["draft"] and not rel["prerelease"] and rel["tag_name"] == tag,
                "Choose a published release",
            )
            tags[tag] = (rel, gh.api(BASE + "/commits/" + tag)["sha"])
        rel, commit = tags[tag]
        asset = package + "." + version + ".nupkg"
        check(
            any(
                a["name"] == asset and a.get("digest") == "sha256:" + x["sha256"]
                for a in rel["assets"]
            ),
            "Package missing or SHA-256 mismatch",
        )
        x.update(commit=commit, dependencies=deps, asset=asset)
        rows.append(x)
    return head, rows


def sync(lib):
    try:
        head, rows = load_catalog()
    except (AttributeError, TypeError, KeyError, UnicodeError) as e:
        raise ValueError("Invalid MCL release metadata") from e
    with lib.tx(True) as db:
        previous = {(x["package"], x["version"], x["name"]) for x in releases(db)}
        check(
            previous <= {(x["package"], x["version"], x["name"]) for x in rows},
            "Keep previous releases in the catalog. Retire them explicitly.",
        )
        for x in rows:
            key = (x["package"], x["version"], x["name"])
            prior = db.execute(
                "SELECT data FROM mcl_releases WHERE package=? AND version=? AND name=?",
                key,
            ).fetchone()
            if prior:
                before = json.loads(prior[0])
                check(
                    all(
                        before[k] == x[k]
                        for k in ("sha256", "tag", "commit", "namespace")
                    ),
                    "Published versions are immutable. Create a new release.",
                )
            db.execute(
                "INSERT OR REPLACE INTO mcl_releases VALUES(?,?,?,?)",
                (*key, json.dumps(x)),
            )
        db.execute("INSERT OR REPLACE INTO mcl_head VALUES(1,?,?)", (head, time.time()))
    return dict(sha=head, count=len(rows))


def releases(db):
    return sorted(
        (json.loads(r[0]) for r in db.execute("SELECT data FROM mcl_releases")),
        key=lambda x: tuple(map(int, x["version"].split("."))),
        reverse=True,
    )


def candidates(db, s, entries):
    from .enrichment import current_map

    blobs = defaultdict(dict)
    signals = []
    names = {
        x["name"].casefold(): x["name"] for x in entries if x["status"] == "Active"
    }
    source = project(s)
    for p in s["projects"].values():
        if p["status"] == "archived" or not p.get("repo"):
            continue
        seen = set()
        for origin in ["github", *p["team"]]:
            for path, sha in current_map(db, p, origin).get("files", {}).items():
                if (path, sha) in seen:
                    continue
                seen.add((path, sha))
                leaf = PurePosixPath(path).stem.casefold()
                if leaf in (
                    "__init__",
                    "main",
                    "index",
                    "program",
                    "assemblyinfo",
                    "app",
                ):
                    continue
                blobs[sha][p["id"]] = path
                if p != source and leaf in names:
                    signals.append(
                        dict(
                            reason="Name matches " + names[leaf],
                            locations={p["id"]: path},
                        )
                    )
    exact = [
        dict(reason="Identical source blob", locations=paths)
        for paths in blobs.values()
        if len(paths) > 1
    ]
    return (exact + signals)[:50]


def call(lib, s, op, d):
    if op == "mclSync":
        return sync(lib)
    with lib.tx(op in ("mclPin", "mclDirector")) as db:
        if op == "mclDirector":
            from . import specialists, stewards

            check(lib.team, "Local review unavailable")
            check(
                not db.execute(
                    "SELECT 1 FROM mcl_reviews WHERE status IN ('Queued','Running')"
                ).fetchone(),
                "Director review already queued.",
            )
            entries = releases(db)
            opportunities = candidates(db, s, entries)
            check(
                opportunities,
                "No matching source observations yet. Review an individual file in Library instead.",
            )
            evidence = [
                dict(
                    reason=x["reason"],
                    paths=[
                        s["projects"][k]["name"] + "/" + v
                        for k, v in x["locations"].items()
                    ],
                )
                for x in opportunities[:10]
            ]
            packet = (
                "These are unverified reuse signals from source maps, not source bodies. Assess candidates and say what needs inspection.\n"
                + json.dumps(evidence)[:4100]
                + "\nMCL metadata\n"
                + json.dumps(entries)[:2100]
            )
            db.execute(
                "INSERT INTO mcl_reviews VALUES(?,?,?,?,?,?)",
                (
                    secrets.token_hex(12),
                    packet,
                    "Queued",
                    "",
                    time.time(),
                    specialists.engine(s, stewards.DIRECTOR),
                ),
            )
            lib.team.wake.set()
            return {}
        if op == "mclPin":
            p = require_entry(s["projects"], d["project"])
            check(
                p["status"] == "active" and p != project(s),
                "Choose an active consuming project",
            )
            key = (p["id"], field(d, "package", 200))
            old = db.execute(
                "SELECT version FROM mcl_pins WHERE project=? AND package=?", key
            ).fetchone()
            check(
                (old[0] if old else "") == d.get("previous"),
                "Version changed. Refresh the catalog.",
            )
            version = field(d, "version", 50, True)
            if version:
                check(
                    any(
                        x["package"] == key[1]
                        and x["version"] == version
                        and x["status"] == "Active"
                        for x in releases(db)
                    ),
                    "Choose an active release.",
                )
                db.execute(
                    "INSERT OR REPLACE INTO mcl_pins VALUES(?,?,?,?)",
                    (*key, version, time.time()),
                )
            else:
                check(old, "No version recorded")
                db.execute("DELETE FROM mcl_pins WHERE project=? AND package=?", key)
            db.execute(
                "INSERT INTO mcl_history VALUES(?,?,?,?)", (*key, version, time.time())
            )
            return {}
        head = db.execute("SELECT sha,checked FROM mcl_head").fetchone()
        entries = releases(db)
        p = project(s)
        owners = (
            {
                r["component"]: r["agent"]
                for r in db.execute(
                    "SELECT * FROM ownership WHERE project=?", (p["id"],)
                )
                if r["agent"] in p["team"]
            }
            if p
            else {}
        )
        return dict(
            repo=REPO,
            project=p["id"] if p else "",
            owners=owners,
            items=entries,
            pins=[dict(x) for x in db.execute("SELECT * FROM mcl_pins")],
            history=[
                dict(x)
                for x in db.execute(
                    "SELECT * FROM mcl_history ORDER BY at DESC LIMIT 50"
                )
            ],
            opportunities=candidates(db, s, entries),
            reviews=[
                dict(r)
                for r in db.execute(
                    "SELECT status,answer,at,model FROM mcl_reviews ORDER BY at DESC LIMIT 10"
                )
            ],
            local=bool(lib.team),
            head=dict(head) if head else None,
        )


def matches(db, text, pid=""):
    words = terms(re.sub(r"([a-z])([A-Z])", r"\1 \2", text)) | terms(text)
    pinned = {
        r[0]: r[1]
        for r in db.execute(
            "SELECT package,version FROM mcl_pins WHERE project=?", (pid,)
        )
    }
    hits = []
    found = set()
    for x in releases(db):
        key = (x["package"], x["name"])
        version = pinned.get(x["package"])
        if (
            key in found
            or (version and version != x["version"])
            or (not version and x["status"] != "Active")
        ):
            continue
        found.add(key)
        score = len(
            words & terms(x["summary"] + " " + x["namespace"] + " " + x["name"])
        )
        if (
            version
            or score >= 2
            or words & {"mcl", "components", x["name"].lower(), "reuse"}
            or ("wpf" in words and ".Wpf" in x["package"])
        ):
            hits.append(
                (
                    score,
                    dict(
                        type=x["namespace"] + "." + x["name"],
                        package=x["package"],
                        version=x["version"],
                        pinned=bool(version),
                        framework=x["framework"],
                        status=x["status"],
                        summary=x["summary"],
                        limitations=x["limitations"],
                        release="https://github.com/"
                        + REPO
                        + "/releases/tag/"
                        + x["tag"],
                    ),
                )
            )
    return [x for _, x in sorted(hits, key=lambda pair: -pair[0])[:3]]
