"""Transport for Leader-owned projects. No inferred verdicts or automatic corrections."""

import time
import model
from model import check


def jobs(s, x):
    return [s["jobs"][i] for i in x["jobs"]]


def artifacts(s, x):
    """Read the saved tips of pre-upgrade changes for reviews and issue history."""
    tips = {}
    for j in jobs(s, x):
        art = j.get("artifact") or j.get("checkpoint_artifact")
        if art:
            tips.pop(art["base"], None)
            tips[art["commit"]] = art
    from .delivery import latest_artifacts
    return latest_artifacts(tips.values())


def send(s, x, event):
    from . import governance as g

    p = s["projects"][x["project"]]
    check(p["lead"] in p["team"], "Select the project Leader.")
    x.pop("waiting_since", None)
    x.pop("needs_decision",None)
    x.update(state="Active", progress=time.time(), reason="")
    for j in jobs(s, x):
        if j.get("leader_turn") and j["state"] == "queued" and j["agent"] == p["lead"]:
            j["task"] = (j["task"] + "\n" + event)[-5800:]
            return j
    j = model.new_job(s, p, p["lead"], event)
    j["leader_turn"] = True
    g.register(s, x, j, 0, [], x.get("route", {}))
    return j


def start(s, x):
    x.update(leader_session=True, started=time.time())
    owner = x.get("work_owner")
    p = s["projects"][x["project"]]
    label = s["agents"][owner]["name"] if owner in p["team"] and s["agents"][owner]["enabled"] else ""
    return send(s, x, ("Work owner: " + label + "\n" if label else "") + x["task"])


def dispatch(s, job, *, automatic=False):
    """Queue an owner action in its actual conversation, once per attempt."""
    from . import conversations as c
    from v2.routing import queue

    if job["state"] != "queued" or s["agents"][job["agent"]]["runtime"] == "Host inventory":
        return
    p = s["projects"][job["project"]]
    target = job["agent"]
    check(target in p["team"] and s["agents"][target]["enabled"], "Choose an enabled project member.")
    if job.get("leader_turn"):
        check(target == p["lead"], "The project Leader changed.")
    room = job.get("room") or c.project_room(p["id"])
    kind, project, _ = c.scope(s, room, True)
    check(kind == "channel" and project["id"] == p["id"], "Choose a conversation in this project.")
    msg = c.append(s, room, "captain", job["task"])
    if automatic:
        # A scheduled continuation or review result cannot confer owner authority.
        msg.update(system=True, followup=True)
    msg.update(job=job["id"], assignment=job["assignment"], fabric_to=target)
    queue(msg, [target], "assignment")
    job.update(room=room, state="running", v2_session=True, started=time.time(),
               attempt=job["attempt"] + 1, dispatch_message=msg["id"])


def dispatch_new(s, previous, *, automatic=False):
    for key, job in s["jobs"].items():
        if key not in previous and job.get("leader_turn"):
            dispatch(s, job, automatic=automatic)
