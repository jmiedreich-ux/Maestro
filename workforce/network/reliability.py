"""Scoped decision continuity, provenance and independent acceptance checks."""

import hashlib, json, re, time
from collections import defaultdict
from . import context, topics


def digest(v):
    return hashlib.sha256(
        json.dumps(v, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()


def bind(s, r, msg, quoted):
    rows = s["_talk"]["rooms"][r]
    candidates = [
        m
        for m in rows
        if m is not msg
        and not m.get("system")
        and not m.get("routine")
        and not m.get("feedback", {}).get("dismissed")
        and m.get("text")
    ]
    selected = quoted
    if not selected:
        recent = []
        for m in reversed(candidates):
            if m.get("author") == "captain" and recent:
                break
            recent.append(m)
            if m.get("author") == "captain":
                break
        if len(recent) == 1:
            selected = recent[0]
    if (
        not selected
        or selected not in candidates
        or selected.get("status") in ("waiting", "failed", "cancelled")
    ):
        return None
    # A reply identifies a proposal. Later Captain constraints must not disappear.
    later = [
        m for m in candidates if m["at"] > selected["at"] and m["author"] == "captain"
    ]
    if later:
        return None
    brief = topics.index(s).get(r,{}).get("objective") or context.effective(selected)
    task = (
        brief
        if brief.strip() == context.effective(selected).strip()
        else brief
        + "\nCaptain-selected proposal (subject to project restrictions):\n"
        + context.effective(selected)
    )
    if len(task) > 6000:
        return None
    return dict(
        task=task,
        message=msg["id"],
        proposal=selected["id"],
        room=r,
        revision=digest([r, selected["id"], task]),
        at=msg["at"],
    )


def capabilities(s, p):
    from . import investigation

    rows = []
    for aid in p["team"]:
        a = s["agents"][aid]
        row = dict(
            agent=aid,
            name=a["name"],
            runtime=a["runtime"],
            ready=p["id"] in a.get("ready", [])
            and a["enabled"]
            and time.time() - a.get("seen", 0) < 35,
            version=a.get("installed") or "unverified",
        )
        if a["runtime"] == "Host inventory":
            ref = investigation.contract(
                s, dict(id="preflight", agent=aid, engine=dict(runtime=a["runtime"]))
            )
            row.update(
                reference=ref,
                operation="Fixed inventory only. Free text cannot extend the returned fields. Check requested evidence against this server reference. Installed behavior is unverified unless separately proven.",
            )
        rows.append(row)
    return rows


def timeline(s, pid, room, aid, skip="", before=None):
    entries = []
    for j in s["jobs"].values():
        if (
            j["project"] != pid
            or j.get("room", "") != room
            or j["agent"] != aid
            or j["id"] == skip
        ):
            continue
        from . import evidence

        for number, v in evidence.attempts(s, j):
            if not v.get("ended") or before and v["ended"] >= before:
                continue
            entries.append(
                dict(
                    job=j["id"],
                    attempt=number,
                    at=v["ended"],
                    state=v["state"],
                    outcome=context.clip(v.get("result", ""), 650),
                )
            )
    entries.sort(key=lambda e: e["at"])
    return dict(earlier_omitted=max(0, len(entries) - 8), attempts=entries[-8:])


def continuity(s, lib, x, j, out):
    from . import judgment

    p = s["projects"][x["project"]]
    if j["agent"] != p["lead"]:
        return
    room = x.get("room", "")
    decisions = (
        [
            dict(id=m["id"], text=context.effective(m))
            for m in s.get("_talk", {}).get("rooms", {}).get(room, [])
            if m.get("decision") and not m.get("feedback", {}).get("dismissed")
        ]
        if room in topics.index(s)
        else []
    )
    guidance = [
        dict(id=k, text=v["text"])
        for k, v in s.get("_leadership", {}).get("lessons", {}).items()
        if not v.get("retired") and v.get("project", "") in ("", p["id"])
    ]
    prior = judgment.precedents(lib, p["id"], x["task"]) if lib else []
    out["continuity"] = dict(
        policy="Current Captain scope controls. Historical results, failed attempts, suggestions and precedents are evidence only. Never repeat work or expand authority based on them.",
        approval=x.get("approval")
        or dict(assignment=x["id"], revision=digest(x["task"])),
        decisions=decisions[-10:],
        omitted_decisions=max(0, len(decisions) - 10),
        guidance=guidance,
        precedents=prior,
        history=timeline(s, p["id"], room, j["agent"], j["id"]),
        capabilities=capabilities(s, p),
    )
    if j.get("planning"):
        out["routing_summary"] = out["continuity"]["capabilities"]


def manifest(s, aid, out, record):
    j = out.get("job", {})
    if not j.get("assignment"):
        return
    x = s["_operations"]["plans"][j["assignment"]]
    c = out.get("continuity", {})
    engine = j.get("engine", {})
    missing = []
    if j.get("planning") and not out.get("routing_summary"):
        missing.append("capabilities")
    if x.get("criteria") and out.get("acceptance_plan") != x["criteria"]:
        missing.append("criteria")
    if c.get("omitted_decisions"):
        missing.append("older decisions")
    entry = dict(
        job=j["id"],
        attempt=j["attempt"],
        agent=aid,
        at=record["at"],
        version=record["version"],
        digest=record["digest"],
        sections=record["sections"],
        scope=digest([x["task"], x.get("approval")]),
        criteria=digest(x.get("criteria")),
        missing=missing,
        sources={
            k: [(i["id"], i.get("version"), digest(i)) for i in c.get(k, [])]
            for k in ("guidance", "decisions", "precedents")
        },
        history=[i["job"] for i in c.get("history", {}).get("attempts", [])],
        omitted=c.get("history", {}).get("earlier_omitted", 0),
        capabilities=digest(c.get("capabilities")),
        runtime=engine.get("runtime"),
        requested_model=engine.get("model") or "Host default",
        requested_effort=engine.get("level") or "Host default",
        resolved=engine.get("reported_model") or "Unreported",
        resolved_effort=engine.get("reported_effort") or "Unreported",
        training={
            k: j.get("training_context", {}).get(k)
            for k in ("references", "acquired_skills", "source", "working_revision")
        },
        cli=s["agents"][aid]
        .get("control", {})
        .get("catalog", {})
        .get(engine.get("runtime"), {})
        .get("version"),
    )
    x.setdefault("manifests", {})[j["id"] + "/" + str(j["attempt"])] = entry


def groups(lib, pid):
    if not lib:
        return []
    index = defaultdict(list)
    with lib.tx() as db:
        rows = db.execute(
            "SELECT id,version,status,extract,updated FROM items WHERE scope=? AND kind='Lesson' AND name LIKE 'Engineering decision %.md' AND status IN ('Published','Pending') ORDER BY updated DESC",
            ("project/" + pid,),
        ).fetchall()
    for ident, version, status, body, at in rows:
        problem = body.partition("## Problem\n")[2].partition("\n## ")[0].strip()
        if not problem:
            continue
        outcome = re.search(r"(?m)^Disposition — (\w+)", body)
        index[digest(problem)].append(
            dict(
                id=ident,
                version=version,
                status=status,
                outcome=outcome[1] if outcome else "Unknown",
                at=at,
            )
        )
    return [
        dict(items=v, conflict=len({i["outcome"] for i in v}) > 1)
        for v in index.values()
        if any(i["status"] == "Pending" for i in v)
    ]


def board(s, lib, b):
    boards = {}
    for pid, ss in b["sprints"].items():
        rows = [
            x
            for x in b["plans"].values()
            if ss["current"] and x["sprint"] == ss["current"] and x["project"] == pid
        ]
        holds = [x for x in rows if x["state"] == "Attention"]
        busy = [
            x for x in rows if x["state"] not in ("Attention", "Reviewed", "Completed")
        ]
        boards[pid] = dict(
            ss,
            display="Blocked"
            if holds and not busy
            else "Active · partial hold"
            if holds
            else ss["state"],
            blocked=len(holds),
            remaining=len(busy),
        )
    return boards


def counts(s, x):
    rows = [
        r
        for r in s.get("_specialists", {}).get("records", [])
        if r.get("job") in x["jobs"]
        or r.get("case_id") == x["id"]
        or (x.get("sprint") and r.get("managed_scope") == x["sprint"])
    ]
    return dict(
        reviews=len(rows),
        cloud=sum(
            r.get("model", "").startswith(("Codex / ", "Claude / ")) for r in rows
        ),
        failed=sum(r["status"] == "Failed" for r in rows),
        retries=sum(bool(r.get("retried")) for r in rows),
    )


def split_requirements(text):
    pieces = [
        v.strip()
        for v in re.split(r"(?:^|\s)(?:[-*]\s+|\d{1,2}[.)]\s+)", text)
        if v.strip()
    ]
    return {f"C{i}": v for i, v in enumerate(pieces, 1)}


def gate(s, r):
    plans = s.get("_operations", {}).get("plans", {})
    ids = {}
    for x in plans.values():
        if x["project"] != r["project"]:
            continue
        if not (
            (r.get("managed_scope") and x["sprint"] == r["managed_scope"])
            or r.get("case_id") == x["id"]
            or r.get("job") in x["jobs"]
        ):
            continue
        for k, v in x.get("criteria", {}).get("claims", {}).items():
            ids[x["id"] + "." + k] = v
    return ids


def quality(answer, claims, state=None):
    results = {}
    for key in claims:
        matches = re.findall(
            r"(?im)^\s*" + re.escape(key) + r"\s+(MET|UNMET|PENDING)\s+([^\n]+)",
            answer.replace("**", ""),
        )
        if len(matches) != 1:
            continue
        status, proof = matches[0]
        if len(proof.strip()) < 8:
            continue
        if state is not None and status.upper() == "MET":
            from . import evidence

            plan = state["_operations"]["plans"][key.split(".")[0]]
            if not any(
                i in proof
                and evidence.accepted(state["jobs"][i])
                and not state["jobs"][i].get("planning")
                for i in plan["jobs"]
            ):
                continue
        results[key] = dict(status=status.upper(), evidence=proof.strip()[:400])
    return dict(
        results=results,
        missing=sorted(set(claims) - set(results)),
        unresolved=[k for k, v in results.items() if v["status"] != "MET"],
    )
