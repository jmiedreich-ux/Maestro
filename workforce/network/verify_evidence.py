"""Read-only, real-record checks. Run from workforce with python -m network.verify_evidence OFFICE_DB ASSIGNMENT."""

import argparse
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from . import evidence as ev, operations as ops
from model import check


def verify(path, ident):
    """Check real lineage and transport without simulating a verdict or invoking a model."""
    import worker

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        s = json.loads(db.execute("SELECT data FROM state").fetchone()[0])
    plan = ops.book(s)["plans"][ident]
    project = s["projects"][plan["project"]]
    jobs = [s["jobs"][k] for k in plan["jobs"]]
    check(jobs and len(set(plan["jobs"])) == len(jobs), "Missing or duplicate jobs")
    check(
        all(j["project"] == project["id"] and j["assignment"] == ident for j in jobs),
        "Incorrect project or assignment",
    )
    record = ev.packet(s, [plan])
    check(ev.safe(plan["task"]) in record, "Objective missing")
    for k in ("purpose", "required", "limitations"):
        if plan.get("criteria", {}).get(k):
            check(
                ev.safe(plan["criteria"][k]) in record,
                "Recorded criteria missing from the evidence",
            )
    for j in jobs:
        if j.get("result"):
            if j.get("started") and j.get("ended"):
                check(
                    j["id"] + "/" + str(j["attempt"]) in record
                    and ev.utc(j["started"]) in record
                    and ev.utc(j["ended"]) in record,
                    "Attempt timeline missing",
                )
            if j["state"] == "done" and j.get("receipt"):
                check(ev.accepted(j), "Worker receipt does not match its attempt")
            body = j["result"]
            envelope = {"ok": j["state"] == "done", "result": body}
            check(
                worker.parse_result(json.dumps(envelope)) == envelope,
                "Altered worker result",
            )
            check(ev.safe(body) in record, "Missing execution evidence for " + j["id"])
    if plan.get("leader_session") and plan["state"] == "Completed":
        check(plan.get("leader_signoff") in plan["jobs"], "Missing Leader sign-off")
    notes = plan.get("fabric", [])
    check(len({v["id"] for v in notes}) == len(notes), "Duplicate message delivery")
    for note in notes:
        check(not note.get("job") or note["job"] in plan["jobs"], "Wrong Fabric scope")
        check(note["sender"] != note["to"], "Invalid addressee")
        if note.get("message"):
            matches = [
                m
                for r, rows in s["_talk"]["rooms"].items()
                if r.startswith("channel." + project["id"] + ".")
                for m in rows
                if m["id"] == note["message"]
            ]
            if matches:
                check(
                    len(matches) == 1
                    and matches[0].get("fabric_to") == note["to"]
                    and matches[0]["author"] == note["sender"],
                    "Fabric recipient or sender changed",
                )
    print(
        len(jobs),
        "jobs,",
        len(notes),
        "Fabric messages. Assignment evidence and explicit outcomes preserved.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("office", type=Path)
    parser.add_argument("assignment")
    args = parser.parse_args()
    verify(args.office, args.assignment)
