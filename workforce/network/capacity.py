"""Project staffing and read-only dependencies. No worker or model calls here."""

import time
import model
from . import evidence
from .operations import book, limits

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
    team = []
    related = []
    for aid in p["team"]:
        pol = limits(s,pid,aid)
        a = s["agents"][aid]
        jobs = pending(s, aid, exclude)
        local = [j for j in jobs if j["project"] == pid]
        running = sum(j["state"] == "running" for j in local)
        backlog = sum(j["state"] == "queued" and bool(j.get("batch")) for j in local)
        other = [j for j in jobs if j["project"] != pid and j["state"] == "running"]
        cap = min(a["parallel"], pol["projects"] or a["parallel"])
        team.append(
            dict(
                agent=aid,
                name=a["name"],
                running=running,
                queued=backlog,
                other_running=len(other),
                project_limit=cap,
                capacity="waiting"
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
