"""Project staffing and read-only dependencies. No worker or model calls here."""

import re, time
import model
from . import evidence
from .operations import book, limits, log

GUIDE = """Use staffing before routing. Compare running, queued and other-project load, project priority and the per-project queue limit. A worker handles one task per project at a time. Preserve commitments. Never promise an ETA without evidence. Explain the impact on timing and what can proceed now. Distinguish missing capacity from membership, permissions, runtime limitations and missing expertise. A ready worker, title or component ownership alone does not establish a specialty. If the gap actually prevents delivery, provide the useful portion with ok=false, plus two lines 'Staffing: <specific recommendation>' and 'Impact: <blocked outcome and available alternative>'. Recommend a qualified named candidate when supported, otherwise describe a recruit or training need and the proof required. No unilateral recruitment or team changes."""

ROUTE = """For a compatible already scheduled read-only job in staffing.related, request its future evidence instead of repeating the work. Return ok=true with exactly one assignments entry {"agent":"listed worker ID","link":"listed job ID","task":"why its evidence applies, identifying the outstanding requirement"}. Never use reassign to link. This waits for the source, then returns its result to you to review. It does not change its owner, prove freshness or mark either assignment accepted. Only link if project, purpose, host and authorization fit. Use ordinary assignments for distinct work within queue limits. For a distinct task behind existing work give the reason for scheduling and explain the cost of waiting. Do not repeat a fixed operation to obtain fields it cannot return."""


def active(s, j):
    owner = book(s)["plans"].get(j.get("assignment"))
    return (
        not j.get("assignment") or bool(owner and owner["state"] == "Active")
    ) and s["projects"][j["project"]]["status"] == "active"


def pending(s, aid, exclude=""):
    return sorted(
        (
            j
            for j in s["jobs"].values()
            if j["agent"] == aid
            and j["id"] != exclude
            and j["state"] in ("running", "queued")
            and active(s, j)
        ),
        key=lambda j: (j["state"] != "running", j["created"], j["id"]),
    )


def signature(t):
    from .reliability import digest

    return digest(
        [
            t["project"],
            t.get("room", ""),
            t.get("assignment"),
            t["batch"],
            t["agent"],
            t["source"],
            t["task"],
            t["attempt"] + (t["state"] == "queued"),
        ]
    )


def available(s, x, t, offered=False):
    if not t or x["paths"] or t.get("paths") or not t.get("batch"):
        return False
    p = s["projects"][x["project"]]
    return (
        t["project"] == p["id"]
        and t.get("room", "") == x.get("room", "")
        and t["source"] == p["lead"]
        and t["agent"] in p["team"]
        and t["agent"] != p["lead"]
        and t.get("assignment") != x["id"]
        and t["created"] < x["created"]
        and (
            (t["state"] in ("queued", "running") and active(s, t))
            or (offered and t["state"] == "done" and evidence.accepted(t))
        )
    )


def overview(s, x, exclude=""):
    pid = x["project"]
    p = s["projects"][pid]
    pol = limits(s, pid)
    team = []
    related = []
    for aid in p["team"]:
        a = s["agents"][aid]
        jobs = pending(s, aid, exclude)
        local = [j for j in jobs if j["project"] == pid]
        running = sum(j["state"] == "running" for j in local)
        backlog = sum(j["state"] == "queued" and bool(j.get("batch")) for j in local)
        other = [j for j in jobs if j["project"] != pid and j["state"] == "running"]
        cap = min(a["parallel"], pol["projects"])
        team.append(
            dict(
                agent=aid,
                name=a["name"],
                running=running,
                queued=backlog,
                other_running=len(other),
                project_limit=cap,
                queue_limit=pol["backlog"],
                capacity="full"
                if backlog >= pol["backlog"]
                else "waiting"
                if local or len(other) >= cap
                else "free",
                ready=a["enabled"]
                and a.get("matched", False)
                and pid in a["ready"]
                and time.time() - a["seen"] < 35
                and model.model_allowed(s, a["runtime"], a.get("model"))
                and a.get("control", {}).get("mode") != "stopped",
            )
        )
        for j in local:
            if available(s, x, j):
                related.append(
                    dict(
                        id=j["id"],
                        agent=aid,
                        task=j["task"][:900],
                        state=j["state"],
                        since=j["created"],
                        started=j.get("started"),
                    )
                )
    return dict(
        team=team,
        related=related[:20],
        omitted=max(0, len(related) - 20),
        priority=p.get("priority", "Normal"),
    )


def packet(s, x, j, out):
    if (
        j["agent"] != s["projects"][x["project"]]["lead"]
        or j.get("review_of")
        or j.get("investigation")
    ):
        return
    data = overview(s, x, j["id"])
    out["staffing"] = data
    j["offered_links"] = {
        r["id"]: signature(s["jobs"][r["id"]]) for r in data["related"]
    }
    if j.get("planning"):
        out["leader_instructions"] += (
            " Planning is the only deliverable for this turn. Include queue and qualification risks within Limitations. Capacity, missing specialists and unknown proof affect later execution, not the ability to define a plan. Use ok=true when the purpose and boundaries are clear. No assignments, link or staffing action during planning."
        )
        return
    out["leader_instructions"] += " " + GUIDE
    if not j.get("handoff") and not x["paths"]:
        out["leader_instructions"] += " " + ROUTE


def validate(s, j, items):
    """Return a validated link or a queue conflict. No mutations during validation."""
    x = book(s)["plans"].get(j.get("assignment"))
    if not x:
        model.check(
            not any("link" in i for i in items), "Only managed work can link evidence."
        )
        return None, ""
    pid = x["project"]
    p = s["projects"][pid]
    if any("link" in i for i in items):
        model.check(
            len(items) == 1
            and not j.get("handoff")
            and not x.get("dependency")
            and not j.get("batch"),
            "One read-only dependency per assignment.",
        )
        item = items[0]
        key = model.field(item, "link", 12)
        t = s["jobs"].get(key)
        model.check(
            set(item) == {"agent", "link", "task"}
            and available(s, x, t, True)
            and j.get("offered_links", {}).get(key) == signature(t)
            and t["agent"] == item["agent"]
            and s["agents"][t["agent"]]["enabled"],
            "Related work changed or is outside this approval. Check scope before proceeding.",
        )
        model.check(p["budget"] > 0, "Leader follow-up allowance exhausted.")
        return dict(
            job=key,
            agent=t["agent"],
            source=t.get("assignment"),
            owner=p["lead"],
            why=model.field(item, "task", 1000),
            signature=signature(t),
            since=time.time(),
            status="Waiting",
            expected=t["attempt"] + (t["state"] == "queued"),
        ), ""
    counts = {}
    for item in items:
        aid = item["agent"]
        if aid not in p["team"]:
            continue
        rows = [r for r in pending(s, aid) if r["project"] == pid]
        counts[aid] = counts.get(aid, 0) + 1
        name = s["agents"][aid]["name"]
        if any(r["task"].strip() == item["task"].strip() for r in rows) or (
            s["agents"][aid]["runtime"] == "Host inventory"
            and (counts[aid] > 1 or any(available(s, x, r) for r in rows))
        ):
            return (
                None,
                name
                + " already has overlapping work. Check whether its evidence can be linked. No duplicate dispatched.",
            )
        if (
            sum(t["state"] == "queued" and bool(t.get("batch")) for t in rows)
            + counts[aid]
            > limits(s, pid)["backlog"]
        ):
            return (
                None,
                name
                + " has reached the project queue limit. Work remains unassigned. Review timing or qualified alternatives.",
            )
    return None, ""


def record(s, x, j, d):
    dep = d.get("_dependency")
    if dep and j["state"] == "done":
        x["dependency"] = dep
        s["projects"][x["project"]]["budget"] -= 1
        log(s, "Waiting for evidence", x["id"] + " · " + dep["job"], x["project"])
    if j["agent"] == s["projects"][x["project"]]["lead"] and j["state"] == "attention":
        lines = {}
        for k in ("Staffing", "Impact"):
            m = re.search(
                r"(?im)^\s*" + k + r"\s*:\s*([^\n]+)", j["result"].replace("**", "")
            )
            if m:
                lines[k] = m[1][:500]
        if lines:
            x["staffing_note"] = lines


def resolve(s, x):
    """Only the exact approved worker attempt may release the waiting Leader."""
    from . import governance as g

    dep = x.get("dependency")
    if not dep:
        return False
    if dep["status"] == "Blocked":
        g.hold(s, x, "Evidence link needs review. No repeat execution.")
        return True
    if dep["status"] != "Waiting":
        return False
    p = s["projects"][x["project"]]
    t = s["jobs"].get(dep["job"])

    def stop(reason):
        dep["status"] = "Blocked"
        g.hold(s, x, reason)
        return True

    if (
        not t
        or not t.get("batch")
        or t.get("assignment") != dep["source"]
        or t["project"] != x["project"]
        or t.get("room", "") != x.get("room", "")
        or t["agent"] != dep["agent"]
        or t["agent"] not in p["team"]
        or t["source"] != dep["owner"]
        or p["lead"] != dep["owner"]
        or signature(t) != dep["signature"]
        or t.get("paths")
        or x["paths"]
    ):
        return stop("Linked work changed. Verify scope and ownership.")
    if t["attempt"] + (t["state"] == "queued") != dep["expected"]:
        return stop("Linked attempt changed. No automatic retry.")
    if t["state"] in ("running", "queued"):
        if not active(s, t):
            return stop("Linked work is paused. Review staffing.")
        return True
    if t["state"] != "done" or not evidence.accepted(t):
        return stop(
            "Linked work did not return verified evidence. No duplicate scheduled."
        )
    if len(x["jobs"]) > limits(s, p["id"])["tasks"] + x["extra"]:
        return stop("Leader follow-up limit reached.")
    follow = model.new_job(
        s,
        p,
        p["lead"],
        "Assess linked job "
        + t["id"]
        + " against the approved purpose, freshness, scope and every criterion. Provide the actual deliverable, including known gaps, for independent review. No new delegation or repeat execution. Do not claim the earlier assignment fulfilled a new dispatch requirement.",
    )
    follow["handoff"] = t["batch"]
    follow["linked_review"] = True
    g.register(s, x, follow, 0, [], {})
    dep.update(
        status="Received",
        followup=follow["id"],
        received=time.time(),
        evidence=evidence.render_job(s, t, "Linked evidence only"),
    )
    x["progress"] = time.time()
    log(s, "Evidence received", x["id"] + " · " + t["id"], p["id"])
    return True


def ahead(s, j):
    return [
        v
        for v in pending(s, j["agent"], j["id"])
        if v["project"] == j["project"]
        and (
            v["state"] == "running"
            or (v.get("batch") and (v["created"], v["id"]) < (j["created"], j["id"]))
        )
    ]


def waiting(s, x):
    if x.get("dependency", {}).get("status") == "Waiting":
        return True
    jobs = [s["jobs"][i] for i in x["jobs"]]
    if any(j["state"] in ("running", "attention", "closed") for j in jobs):
        return False
    queue = [j for j in jobs if j["state"] == "queued"]
    return bool(queue) and all(
        (j.get("batch") and ahead(s, j))
        or any(
            t["state"] == "running"
            and t["project"] == j["project"]
            and t.get("assignment") != x["id"]
            and not j.get("planning")
            for t in s["jobs"].values()
        )
        for j in queue
    )
