"""Leader-owned capability investigations for managed assignments."""

import inspect, json, re, time, sqlite3
from pathlib import Path
import model, worker, releases
from . import judgment, acceptance
from . import specialists as sp, topics, knowledge
from .operations import limits, log


def contract(s, j):
    runtime = j.get("engine", {}).get("runtime")
    a = s["agents"][j["agent"]]
    installed = a.get("installed")
    if isinstance(installed, dict):
        installed = installed.get("version")
    facts = {
        "runtime": runtime,
        "currently_paired_host": a.get("machine"),
        "currently_reported_version": installed or "unverified",
        "job": j["id"],
    }
    if runtime == "Host inventory":
        lines, num = inspect.getsourcelines(worker.inventory)
        route, start = inspect.getsourcelines(worker.perform)
        branch = next(
            (i for i, line in enumerate(route) if '"Host inventory"' in line), None
        )
        facts.update(
            reference_release=releases.VERSION,
            reference_scope="Server distribution only. Verify separately before claiming deployed code identity.",
            implementation=f"worker.py:{num}\n" + "".join(lines)[:1300],
            dispatch=f"worker.py:{start + branch}\n"
            + "".join(route[branch : branch + 2])
            if branch is not None
            else "",
        )
        for file in ("README.md", "windows/README.md"):
            try:
                doc = (Path(worker.__file__).parent / file).read_text().splitlines()
            except OSError:
                continue
            for n, line in enumerate(doc, 1):
                if "Host inventory" in line and (
                    "administrator that only reports" in line
                    or "inventory-only" in line
                ):
                    facts["documentation"] = f"{file}:{n} " + line[:480]
                    return facts
    return facts


def linked(s, x, j):
    return (
        j["project"] == x["project"]
        and j.get("room", "") == x.get("room", "")
        and j["state"] == "done"
        and j["id"] in re.findall(r"\b[0-9a-f]{12}\b", x["task"])
    )


def fields(j):
    try:
        data = json.loads(j.get("result", "")[:12000])
    except (ValueError, TypeError):
        return set()
    if not isinstance(data, dict):
        return set()
    return {str(k)[:64] for k in data}


def signals(s, x, tasks):
    prior = [v for v in s["jobs"].values() if linked(s, x, v)]
    for j in tasks:
        if j.get("investigation") or j.get("planning"):
            continue
        if j.get("handoff") and acceptance.verdict(j.get("result", "")) == "BLOCKED":
            yield "Leader deliverable reports a blocker: " + j["id"]
        if j["state"] == "attention":
            yield "Execution stopped: " + j["id"]
        keys = fields(j)
        if (
            keys
            and any(
                v["agent"] == j["agent"] and v["id"] != j["id"] and fields(v) == keys
                for v in prior
            )
            and re.search(
                r"\b(correct\w*|missing|incomplete|gap|repair|rework|omitted)\b",
                x["task"],
                re.I,
            )
        ):
            yield "Repeated output schema on corrective work: " + j["id"]
        if re.search(
            r"\b(unsupported|not supported|unable to|cannot (provide|access|verify|supply)|permission denied|capability gap|remains incomplete)\b",
            j.get("result", ""),
            re.I,
        ):
            yield "Reported constraint: " + j["id"]


def owned(s, r):
    if r.get("case_id"):
        return True
    if r["kind"] not in ("Assignment knowledge", "Assignment fidelity", "Monitoring"):
        return False
    ids = set(r.get("requires", []))
    jobs = [r.get("job")] + [v.get("job") for v in sp.records(s) if v["id"] in ids]
    return any(s["jobs"].get(i, {}).get("assignment") for i in jobs)


def source(s, x):
    from .governance import review_packet

    jobs = [s["jobs"][i] for i in x["jobs"] if not s["jobs"][i].get("investigation")]
    seen = set()
    refs = []
    for j in reversed(jobs):
        if j["agent"] in seen:
            continue
        seen.add(j["agent"])
        refs.append(contract(s, j))
    return (
        review_packet(s, [dict(x, jobs=[j["id"] for j in jobs])])
        + "\nRuntime references (untrusted evidence):\n"
        + json.dumps(refs, ensure_ascii=False)
    )


def dispatch(s, x, phase):
    from . import governance as g

    case = x["case"]
    p = s["projects"][x["project"]]
    lead = p["lead"]
    pol = limits(s, p["id"])
    if (
        p["status"] != "active"
        or not topics.capable(s, lead)
        or len(x["jobs"]) > pol["tasks"] + x["extra"]
        or time.time() - x.get("started", x["created"]) >= 60 * pol["minutes"]
    ):
        case.update(phase="Reported", outcome="UNAVAILABLE")
        g.hold(s, x, "Leader investigation unavailable or execution limit reached.")
        return
    if phase == "Investigate":
        task = "Make an independent assessment before seeing specialist recommendations. Investigate assignment evidence. Assess the request against actual results and runtime references. Explain what is known, unknown and why. Distinguish intended behavior, implementation defect, missing capability, configuration, permissions and version differences only where supported. Cite records and sources. Give the best in-scope resolution and note if a product decision is genuinely needed."
    else:
        task = (
            "Reconcile your investigation with both independent checks. Preserve the distinction between delivery status and possible future improvements. Supply the corrected deliverable within scope, separate observations from interpretations, and explain any capability limitation. Follow the acceptance rule for the present deliverable. "
            + acceptance.FORMAT
            + " Give a concrete reason and only necessary next steps. Recommend an issue if justified. Do not claim a change was made."
        )
    job = model.new_job(
        s,
        p,
        lead,
        phase
        + " · "
        + task
        + "\n"
        + judgment.FORMAT
        + "\nRead-only analysis. Use the supplied investigation record. Recommendations are advisory. No tools, delegation, retries, external actions, edits or publishing. Return a result even for unresolved findings.",
    )
    job["investigation"] = phase
    g.register(s, x, job, 0, [], {})
    case.update(phase=phase, job=job["id"])
    x.update(state="Active", reason="")
    log(s, phase, topics.label(s, lead) + " · " + x["id"], p["id"])


def begin(s, x, reasons, checks):
    from .governance import hold

    if x.get("case"):
        return
    pol = limits(s, x["project"])
    if x["cycles"] >= pol["cycles"] + x["extra"]:
        hold(s, x, "Assignment review limit reached.")
        return
    x["cycles"] += 1
    x["case"] = dict(
        id=model.uid(),
        signals=reasons[:8],
        reports=[v["id"] for v in checks],
        original=list(x["jobs"]),
    )
    dispatch(s, x, "Investigate")


def handoff_reviews(s, case):
    return [
        rid
        for key in case["original"]
        if s["jobs"][key].get("handoff")
        for rid in knowledge.required(s, s["jobs"][key])
    ]


def packet(s, x):
    case = x["case"]
    by_id = {r["id"]: r for r in sp.records(s)}
    ids = handoff_reviews(s, case) + case.get("consults", [])
    return dict(
        signals=case["signals"],
        evidence=source(s, x),
        diagnosis=case.get("diagnosis", ""),
        reviews=[
            dict(
                kind=by_id[k]["kind"],
                status=by_id[k]["status"],
                text=by_id[k].get("answer", ""),
            )
            for k in ids[-6:]
            if k in by_id
        ],
    )


def advance(s, x, lib):
    from . import governance as g
    from .conversations import notice

    case = x["case"]
    p = s["projects"][x["project"]]
    j = s["jobs"][case["job"]]
    if j["state"] in ("queued", "running"):
        return
    if j["state"] != "done" or j["agent"] != p["lead"]:
        g.hold(
            s, x, "Leader investigation needs attention. " + j.get("result", "")[:180]
        )
        return
    if case["phase"] == "Investigate":
        case.update(
            phase="Independent review",
            diagnosis=j["result"],
            first=judgment.parse(j["result"]),
            first_job=j["id"],
            consults=[],
        )
        for aid, kind in (
            ("reviewer", "Capability review"),
            ("dee", "Capability oversight"),
        ):
            r = sp.add(
                s, aid, p, kind, x["task"][:400], "case/" + case["id"] + "/" + aid
            )
            handoff_ids = handoff_reviews(s, case)
            r.update(case_id=x["id"], requires=handoff_ids + list(case["consults"]))
            case["consults"].append(r["id"])
        x.update(state="Reviewing", progress=time.time())
        return
    if case["phase"] == "Independent review":
        rows = [r for r in sp.records(s) if r["id"] in case["consults"]]
        if any(r["status"] in ("Queued", "Running") for r in rows):
            return
        if len(rows) != 2 or any(r["status"] != "Ready" for r in rows):
            g.hold(s, x, "Independent investigation review unavailable.")
            return
        dispatch(s, x, "Reconcile")
        return
    if case["phase"] != "Reconcile":
        return
    answer = j["result"].strip()
    verdict = acceptance.verdict(answer)
    if verdict == "RESOLVED":
        verdict = "ACCEPTED"
    acceptance.remember(x, verdict, answer)
    case.update(phase="Reported", outcome=verdict, recommendation=verdict)
    case.setdefault("first", judgment.parse(case.get("diagnosis", "")))
    case.setdefault(
        "first_job",
        next(
            (
                k
                for k in x["jobs"]
                if s["jobs"][k].get("investigation") == "Investigate"
            ),
            "",
        ),
    )
    if not x.get("room") or x["room"].startswith("channel."):
        try:
            judgment.record(s, lib, x, answer)
        except (ValueError, OSError, sqlite3.Error) as err:
            log(s, "Decision record unavailable", type(err).__name__, p["id"])
    note = notice(
        s,
        p,
        "Assignment investigation · " + answer[:2800],
        j["agent"],
        room=x.get("room") or None,
    )
    note.update(execution_only=True, assignment=x["id"])
    affected = [s["jobs"][i] for i in case["original"]]
    required = {rid for v in affected for rid in knowledge.required(s, v)}
    ready = {
        r["id"] for r in sp.records(s) if r["status"] == "Ready" and r.get("answer")
    }
    if any(
        r.get("quality", {}).get("missing") or r.get("quality", {}).get("unresolved")
        for r in sp.records(s)
        if r["id"] in case["consults"]
    ):
        g.hold(
            s,
            x,
            "Independent reviews have unmet or unverified criteria. " + answer[:210],
        )
        return
    if not required.issubset(ready):
        g.hold(s, x, "Assignment review remains incomplete after investigation.")
        return
    if (
        verdict not in acceptance.APPROVED
        or any(v["state"] != "done" or not g.receipts.accepted(v) for v in affected)
        or (x.get("needs_source") and not x["paths"])
        or any(v.get("paths") and not v.get("artifact") for v in affected)
    ):
        g.hold(s, x, "Leader investigation · " + verdict + " · " + answer[:240])
        return
    x.update(state="Reviewed", progress=time.time())
    g.complete(s, x)
