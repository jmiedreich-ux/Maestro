"""Read-only, real-record checks. Run from workforce with python -m network.verify_evidence OFFICE_DB ASSIGNMENT."""

import argparse
import copy
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from . import (
    governance as g,
    specialists as sp,
    evidence as ev,
    investigation,
    library,
    operations as ops,
)
from model import check


def verify_dependency(s, ident):
    """Replay the referenced job's lifecycle in memory, never dispatch a worker."""
    from . import capacity
    import re

    saved = ops.book(s)["plans"][ident]
    if not saved.get("criteria") or saved["paths"]:
        return
    base = next(
        (
            s["jobs"][k]
            for k in re.findall(r"\b[0-9a-f]{12}\b", saved["task"])
            if k in s["jobs"]
            and s["jobs"][k].get("batch")
            and ev.accepted(s["jobs"][k])
            and s["jobs"][k]["state"] == "done"
            and s["jobs"][k].get("assignment")
            and s["jobs"][k]["project"] == saved["project"]
            and s["jobs"][k].get("room", "") == saved.get("room", "")
            and not s["jobs"][k].get("paths")
            and s["jobs"][k]["ended"] < saved["created"]
        ),
        None,
    )
    if not base:
        return
    shadow = copy.deepcopy(s)
    b = ops.book(shadow)
    x = b["plans"][ident]
    x.update(state="Active", jobs=x["jobs"][:2])
    x.pop("case", None)
    x.pop("dependency", None)
    src = shadow["jobs"][base["id"]]
    b["plans"][src["assignment"]]["state"] = "Active"
    src.update(state="queued", attempt=base["attempt"] - 1, result="")
    for k in ("ended", "started", "lease", "receipt"):
        src.pop(k, None)
    leader = shadow["jobs"][x["jobs"][1]]
    out = dict(leader_instructions="")
    capacity.packet(shadow, x, leader, out)
    req = dict(agent=base["agent"], link=base["id"], task=saved["task"][:950])
    dep, error = capacity.validate(shadow, leader, [req])
    check(not error and dep, "The scope-matched source was not offered.")
    race = copy.deepcopy(shadow)
    race["jobs"][base["id"]] = copy.deepcopy(base)
    recovered, problem = capacity.validate(race, leader, [req])
    check(
        not problem and recovered["expected"] == base["attempt"],
        "Receipt during routing was lost.",
    )
    check(
        capacity.validate(shadow, leader, [dict(agent=src["agent"], task=src["task"])])[
            1
        ],
        "Duplicate work accepted.",
    )
    capacity.record(shadow, x, leader, dict(_dependency=dep))
    check(
        capacity.resolve(shadow, x) and dep["status"] == "Waiting", "Premature handoff."
    )
    failed = copy.deepcopy(shadow)
    failed["jobs"].pop(base["id"])
    failed_plan = ops.book(failed)["plans"][ident]
    capacity.resolve(failed, failed_plan)
    check(
        failed_plan["state"] == "Attention" and len(failed_plan["jobs"]) == 2,
        "Lost source did not block.",
    )
    changed = copy.deepcopy(shadow)
    changed["jobs"][base["id"]]["agent"] = leader["agent"]
    changed_plan = ops.book(changed)["plans"][ident]
    capacity.resolve(changed, changed_plan)
    check(changed_plan["state"] == "Attention", "Changed ownership did not block.")
    shadow["jobs"][base["id"]] = copy.deepcopy(base)
    check(
        capacity.resolve(shadow, x) and not capacity.resolve(shadow, x),
        "Duplicated handoff.",
    )
    follow = shadow["jobs"][x["jobs"][-1]]
    check(
        len(x["jobs"]) == 3
        and follow.get("linked_review")
        and follow["agent"] == leader["agent"],
        "Wrong linked reviewer.",
    )
    check(
        shadow["jobs"][base["id"]] == base
        and ev.safe(base["result"]) in ev.packet(shadow, [x]),
        "Lost or modified source evidence.",
    )
    print(
        "Linked evidence wait, missing source, immutable receipt and single Leader review passed."
    )


def verify(path, ident):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        s = json.loads(db.execute("SELECT data FROM state").fetchone()[0])
    from . import knowledge

    verify_dependency(s, ident)
    rows = sp.records(s)
    for key in ops.book(s)["plans"][ident]["jobs"]:
        job = s["jobs"][key]
        required = knowledge.required(s, job)
        for row in rows:
            if row["id"] in job.get("review_ids", []):
                check(
                    (row["id"] in required) != knowledge.advisory(row),
                    "Review authority mismatch.",
                )
    print("Knowledge reports advisory. Engineering reviews preserved.")
    lib = library.Library.__new__(library.Library)
    lib.root = path.parent / "library"
    lib.path = lib.root / "catalog.db"
    lib.team = None
    b = ops.book(s)
    x = b["plans"][ident]
    p = s["projects"][x["project"]]
    tasks = [s["jobs"][k] for k in x["jobs"]]
    delegated = [
        j
        for j in tasks
        if j.get("batch")
        and j.get("source") == p["lead"]
        and ev.accepted(j)
        and j["state"] == "done"
    ]
    check(delegated, "Choose an assignment with a completed delegated return.")
    packet = g.review_packet(s, [x])
    if x.get("planning_job"):
        planner = s["jobs"][x["planning_job"]]
        criteria = x["criteria"]
        check(
            ev.accepted(planner)
            and planner["state"] == "done"
            and planner["agent"] == criteria["leader"]
            and planner["ended"] == criteria["at"]
            and planner["id"] == criteria["job"],
            "Missing Leader plan receipt.",
        )
        check(
            all(j["started"] >= criteria["at"] for j in tasks if not j.get("planning")),
            "Work started before planning.",
        )
        print("Leader criteria accepted before execution.")

    if (
        x["state"] == "Attention"
        and tasks[-1].get("review_of")
        and tasks[-1]["state"] == "attention"
        and x.get("case", {}).get("phase") == "Reported"
    ):
        detached = copy.deepcopy(s)
        last = detached["jobs"][tasks[-1]["id"]]
        try:
            g.guard_job(detached, "retry", dict(id=last["id"]))
        except ValueError:
            pass
        else:
            raise AssertionError("Bypassed hold")
        detached = copy.deepcopy(s)
        g.action(
            detached, None, dict(action="extend", id=ident, project=p["id"], extra=1)
        )
        check(
            all(detached["jobs"][j["id"]] == j for j in tasks[:-1]),
            "Unrelated work changed",
        )
        check(
            detached["jobs"][last["id"]]["state"] == "queued"
            and ev.safe(last["result"])
            in ev.packet(detached, [ops.book(detached)["plans"][ident]]),
            "Lost prior return",
        )
        print("Held closeout and earlier results verified in memory")

    def verify_text(text, jobs):
        check(ev.safe(x["task"]) in text, "Objective missing.")
        if x.get("criteria"):
            check(
                all(
                    ev.safe(x["criteria"][key]) in text
                    for key in ("purpose", "required", "limitations")
                ),
                "Pre-work plan incomplete.",
            )
        for j in jobs:
            check(
                (j.get("planning") or ev.safe(j["task"]) in text)
                and ev.safe(j["result"]) in text,
                "Missing full task or returned result.",
            )
            check(
                j["id"] + "/" + str(j["attempt"]) in text
                and ev.utc(j["started"]) in text
                and ev.utc(j["ended"]) in text,
                "Attempt timeline incomplete.",
            )
        for j in delegated:
            check(
                j["source"] in text
                and j["batch"] in text
                and '"accepted_return": true' in text,
                "Receipt or delegation missing.",
            )
        check(
            not any(
                '"' + k + '":' in text
                for k in ("lease", "receipt", "keys", "local", "tickets")
            ),
            "Unexpected private metadata.",
        )
        check(
            not any(
                " job " + j["id"] + " |" in text
                for j in s["jobs"].values()
                if j["project"] != p["id"]
            ),
            "Cross-project job included.",
        )

    verify_text(packet, tasks)
    print(
        "Assignment, response and receipt checks passed for",
        len(tasks),
        "jobs and",
        len(delegated),
        "delegated returns.",
    )
    if x.get("case"):
        verify_text(investigation.source(s, x), delegated)
        verify_text(investigation.packet(s, x)["evidence"], delegated)
        print("Investigation and reconciliation evidence passed.")
    # Only construct inputs in memory. No poll, worker dispatch, network or queue processing.
    earlier = [
        r
        for r in sp.records(s)
        if r.get("managed_scope") == x["sprint"] and r["project"] == p["id"]
    ]
    reviews = [
        r
        for r in sp.records(s)
        if r.get("job") in x["jobs"]
        or r.get("case_id") == ident
        or r.get("assignment") == ident
    ]
    for original in earlier + reviews:
        row = dict(original)
        if row in earlier:
            row["question"] = packet
        source = sp.evidence(s, lib, row)
        delivered = ev.review_input(source, row["kind"], False)
        verify_text(delivered, delegated)
        if row in earlier:
            verify_text(delivered, tasks)
        if row in earlier:
            for finding in sp.findings(s, row):
                check(finding in source, "Lost specialist findings.")
    print(
        "Role inputs checked:",
        len(earlier + reviews),
        ", ".join(sorted({r["kind"] for r in earlier + reviews})),
    )
    old = [r for r in earlier if r["kind"] == "Sprint review"]
    if old:
        parent = old[-1]
        rows = [
            dict(r)
            for r in earlier
            if r is parent or r.get("parent_review") == parent["id"]
        ]
        for r in rows:
            r.pop("leader_job", None)
            r["question"] = packet
        scratch = copy.deepcopy(s)
        plan = ops.book(scratch)["plans"][ident]
        # Exercise rendering independently of elapsed live budgets and side effects.
        for r in rows:
            if r["id"] == parent["id"]:
                envelope = g.leader_inputs(scratch, [plan], r, rows)
                verify_text(envelope["review_evidence"], tasks)
                check(
                    all(
                        ev.safe(t["answer"]) in envelope["independent_reports"]
                        for t in rows
                    ),
                    "Leader review truncated.",
                )
        print("Leader envelope and full specialist responses verified.")
    # Real completed jobs often arrive while another oversight report is queued.
    scratch = copy.deepcopy(s)
    scratch["_specialists"]["records"] = []
    subset = [
        j
        for j in tasks
        if j.get("state") == "done"
        and not j.get("planning")
        and not j.get("investigation")
        and not j.get("review_of")
    ]
    for origin in tasks:
        parent = s["jobs"].get(origin.get("parent_job"))
        if not parent or not parent.get("batch") or not x.get("criteria"):
            continue
        child = copy.deepcopy(origin)
        g.prepare_handoff(scratch, x, parent, child)
        check(child.get("handoff") == parent["batch"], "Missing Leader follow-up.")
        sp.completed(scratch, child)
        sp.completed(scratch, child)
        rows = [r for r in sp.records(scratch) if r.get("job") == child["id"]]
        check(
            len(rows) == 3
            and {r["agent"] for r in rows} == {"librarian", "reviewer", "dee"}
            and set(child["review_ids"]) == {r["id"] for r in rows},
            "Incomplete handoff routing.",
        )
        watch = next(r for r in rows if r["agent"] == "dee")
        check(
            set(watch["requires"])
            == {r["id"] for r in rows if r["agent"] == "reviewer"}
            and set(watch["advisory"])
            == {r["id"] for r in rows if r["agent"] == "librarian"}
            and set(child["required_reviews"])
            == {r["id"] for r in rows if r["agent"] != "librarian"},
            "Missing review dependency.",
        )
        check(
            child["state"] == origin["state"] and child["result"] == origin["result"],
            "Routing altered outcome.",
        )
        if origin.get("handoff"):
            for rid in origin.get("required_reviews", origin["review_ids"]):
                actual = s["_specialists"]["inputs"][rid]["source"]
                check(
                    ev.safe(origin["result"]) in actual
                    and all(k in actual for k in origin["review_ids"]),
                    "Incomplete saved Leader submission.",
                )
        print(
            "Leader return routed once to three reviewers without changing disposition."
        )
    scratch["_specialists"]["records"] = []
    for j in subset:
        sp.completed(scratch, j)
        sp.completed(scratch, j)
    watches = [r for r in sp.records(scratch) if r["kind"] == "Monitoring"]
    check(
        len(watches) == len(subset)
        and {r["job"] for r in watches} == {j["id"] for j in subset},
        "Duplicate or missing oversight.",
    )
    for j in delegated:
        check(
            any(
                r["kind"] == "Assignment fidelity" and r.get("job") == j["id"]
                for r in sp.records(scratch)
            ),
            "Missing delegated fidelity review",
        )
    print(
        "One oversight per finished job attempt and delegated fidelity check. Duplicate deliveries ignored."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("office", type=Path)
    parser.add_argument("assignment")
    args = parser.parse_args()
    verify(args.office, args.assignment)
