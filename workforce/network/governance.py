"""Execute explicit work requests, maintain lineage and serialize conflicting writes."""

import re, time
import model
from . import (
    reliability,
    evidence as receipts,
)
from model import field, check, uid
from . import components, topics, handbooks, enrichment, github_link
from .operations import book, limits, log, enqueue, EFFORT
from . import settings_files


def engineer(s):
    p = components.project(s)
    check(p and p["status"] == "active", "No active MCL project.")
    existing = next((a for a in s["agents"].values() if a.get("mcl")), None)
    if existing:
        return dict(id=existing["id"])
    lead = s["agents"][p["lead"]]
    c = lead.get("control", {})
    check(lead.get("local") and c.get("route"), "Choose a local development runtime.")
    model.require_model(s, c["route"])
    model.validate_host(c, c["route"])
    a = model.dispatch(
        s,
        None,
        "agent",
        dict(
            name="MCL Engineer",
            role="MCL Engineer",
            skills=handbooks.ROLES["MCL Engineer"],
            parallel=2,
            runtime=lead["runtime"],
        ),
    )
    agent = s["agents"][a["id"]]
    model.controls(s, agent, "attach", {})
    agent.update(mcl=True, reports_to="dee", **c["route"])
    agent["control"].update(mode="running", route=dict(c["route"]))
    p["team"].append(agent["id"])
    log(
        s,
        "Reporting",
        "MCL Engineer attached to the component project under DEE",
        p["id"],
    )
    enqueue(s, "Ownership")
    return dict(id=a["id"])


def project_repo(p):
    return (
        github_link.repository(p["repo"]).casefold()
        if p.get("repo")
        else "project/" + p["id"]
    )


def protected(p):
    from .settings_files import options

    return p["id"] in options()["read_only_projects"]


def ownership(s, lib):
    if not lib:
        return
    b = book(s)
    with lib.tx() as db:
        for pid, p in s["projects"].items():
            if p["status"] != "active":
                continue
            entries = b["owners"].setdefault(pid, {})
            candidates = [
                aid
                for aid in p["team"]
                if topics.capable(s, aid) and model.can_execute(s["agents"][aid])
            ]
            if not candidates:
                continue
            layout = enrichment.familiarity(db, p, enrichment.structure(db, p))
            for part in layout["components"]:
                name = part["name"]
                prev = entries.get(name, {})
                if (
                    prev.get("manual")
                    and prev.get("primary") in candidates
                    and (not prev.get("secondary") or prev["secondary"] in candidates)
                ):
                    continue

                primary = part.get("owner")
                if primary not in candidates:
                    continue
                secondary = part.get("secondary")
                if secondary not in candidates or primary == secondary:
                    secondary = ""
                paths = [
                    v.strip().strip("/")
                    for v in re.split(r"[,;\n]", part.get("paths") or name)
                    if v.strip()
                ]
                if name == "Root":
                    paths = part["files"]
                entries[name] = dict(
                    primary=primary, secondary=secondary, paths=paths, manual=False
                )
                if primary != prev.get("primary"):
                    log(s, "Ownership", name + " · " + topics.label(s, primary), pid)


def visible(s):
    return {
        k: {
            **dict(
                usage_counts=reliability.counts(s, x),
                effective=x.get("disposition") or x["state"],
            ),
            **{
                i: (
                    {
                        key: v[key]
                        for key in (
                            "phase",
                            "outcome",
                            "effective",
                            "recommendation",
                            "judgment",
                            "first",
                            "issue_status",
                            "record",
                            "related",
                            "first_job",
                            "evaluation",
                        )
                        if key in v
                    }
                    if i == "case"
                    else {
                        key: value
                        for key, value in v.items()
                        if key not in ("target", "evidence")
                    }
                    if i == "dependency"
                    else v
                )
                for i, v in x.items()
                if i not in ("fingerprints", "outcomes", "pending")
            },
        }
        for k, x in book(s)["plans"].items()
    }


def sprint(s, pid):
    return book(s)["sprints"].setdefault(
        pid,
        dict(
            current="",
            state="Idle",
            number=0,
            continuation=0,
            history=[],
            publish=False,
        ),
    )


def plan(s, p, task, when="Now", room="", paths=None, agent="", route=None):
    from .delivery import validate_paths

    b = book(s)
    pid = p["id"]
    check(
        p["status"] == "active" and when in ("Now", "Next sprint", "Backlog"),
        "Choose active project and queue.",
    )
    if room:
        check(
            room == topics.room(pid, "general")
            or (room in topics.index(s) and topics.index(s)[room]["project"] == pid),
            "Wrong conversation.",
        )
    paths = validate_paths(paths or [])
    check(
        not paths or (p.get("repo") and not protected(p)),
        "Development is restricted by the project rules.",
    )
    if paths:
        project_repo(p)
    check(
        not agent or agent == p["lead"],
        "New assignments must go to the project Leader.",
    )
    target = p["lead"]
    if route:
        allowed_route(s, s["agents"][target], route, limits(s, pid, target))
    check(
        target in p["team"] and topics.capable(s, target),
        "Choose an available team member.",
    )
    x = dict(
        id=uid(),
        project=pid,
        task=task,
        display_title=topics.conversation_title(task, work=True),
        room=room,
        paths=paths,
        agent=target,
        route=route or {},
        state=when,
        created=time.time(),
        jobs=[],
        failures=0,
        cycles=0,
        changes=0,
        calls=0,
        moves=0,
        extra=0,
        findings={},
        sprint="",
        reason="",
    )
    b["plans"][x["id"]] = x
    if when == "Now":
        launch(s, x)
    log(s, when, task[:180], pid)
    return x


def launch(s, x):
    pid = x["project"]
    p = s["projects"][pid]
    check(p["status"] == "active", "Project paused.")
    check(not x["paths"] or not protected(p), "Project prohibits source changes.")
    ss = sprint(s, pid)
    check(
        ss["state"] not in ("Paused", "Stopped", "Integrating", "Publishing", "Reviewing", "Leader review"),
        "Current sprint is finishing.",
    )
    check(
        not x["jobs"]
        or x["state"] in ("Next sprint", "Backlog")
        and x.get("deferrals"),
        "This assignment has started.",
    )
    if topics.index(s).get(x.get("room"),{}).get("state")=="Completed":
        x.setdefault("origin_room", x["room"])
        x["room"]=""
    if not x.get("room") and x.get("origin_room"):
        from .conversations import project_room

        origin = x["origin_room"]
        x["room"] = (
            origin
            if topics.index(s).get(origin, {}).get("state")
            in ("Active", "Waiting", "Deferred")
            else project_room(pid)
        )
    x.update(state="Active", sprint=ss["current"], progress=time.time())
    x["agent"] = p["lead"]
    from . import leader_session

    if ss["current"]:
        # Opening a sprint is one planning event, never N implementation jobs.
        from .conversations import project_room
        x.update(leader_session=True, started=time.time(), room=x.get("room") or project_room(pid))
        ss.pop("notified", None)
        return
    return leader_session.start(s, x)


def register(s, x, j, depth, paths, route):
    if route and depth:
        allowed_route(s, s["agents"][j["agent"]], route, limits(s, x["project"], j["agent"]))
    j.update(assignment=x["id"], depth=depth, paths=paths, temporary=route)
    x["jobs"].append(j["id"])
    if x.get("room"):
        j["room"] = x["room"]
    if paths:
        j["repository"] = project_repo(s["projects"][j["project"]])
    if route:
        x["changes"] += 1
    x["progress"] = time.time()


def planned(s, pid, stage="Next sprint"):
    rows = [x for x in book(s)["plans"].values()
            if x["project"] == pid and x["state"] == stage]
    return sorted(rows, key=lambda x: x.get("queue_rank", float("inf")))


def plan_version(s, pid):
    """Compare the scope the Captain saw with the work about to move or start."""
    import hashlib, json

    ss = book(s)["sprints"].get(pid, {})
    scope = [s["projects"][pid]["lead"], ss.get("current"), ss.get("number")]
    for stage in ("Next sprint", "Backlog"):
        scope.append([[x.get(k) for k in ("id", "task", "paths", "route", "room", "origin_room", "work_owner")]
                      for x in planned(s, pid, stage)])
    return hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()


def issue_objective(task, repo, number):
    ref = f"https://github.com/{repo}/issues/{number}"
    return task if task.casefold().endswith(ref.casefold()) else task + "\n" + ref


def organize(s, p, d):
    stage, ids = d.get("stage"), d.get("ids")
    check(stage in ("Next sprint", "Backlog") and isinstance(ids, list) and ids
          and all(isinstance(i, str) for i in ids), "Choose planned work.")
    rows = planned(s, p["id"], stage)
    indexed = {x["id"]: x for x in rows}
    check(len(set(ids)) == len(ids) and set(ids) <= indexed.keys(), "Refresh the plan.")
    target = d.get("target")
    if target == stage:
        check(len(ids) == len(rows), "Reorder the whole list.")
        for n, key in enumerate(ids):
            indexed[key]["queue_rank"] = n
    else:
        check(target in ("Backlog", "Next sprint"), "Choose a destination.")
        # Preserve relative order on both sides of the move.
        selected = set(ids)
        ordered = planned(s, p["id"], target)
        offset = len(ordered)
        if d.get("before") is not None:
            offset = next((i for i, x in enumerate(ordered) if x["id"] == d["before"]), -1)
            check(offset >= 0, "The destination changed. Refresh the plan.")
        ordered[offset:offset] = [x for x in rows if x["id"] in selected]
        for n, x in enumerate(ordered):
            if x["id"] in selected:
                x["work_updated"] = time.time()
            x.update(state=target, queue_rank=n)
    log(s, "Plan updated", str(len(ids)) + " · " + target, p["id"])
    return {}


def start(s, pid, count=1, publish=False, only=None):
    b = book(s)
    ss = sprint(s, pid)
    check(not ss["current"] and not b["paused"], "Resume or finish the active sprint.")
    rows = [x for x in planned(s, pid) if only is None or x["id"] == only]
    check(
        rows and type(count) == int and (count == -1 or count > 0),
        "Select next-sprint assignments and a valid run count.",
    )
    for key in ("report", "leader_job", "review_started", "limitations"):
        ss.pop(key, None)
    ss.update(
        current=uid(),
        leader_owned=True,
        state="Active",
        number=ss["number"] + 1,
        continuation=max(0, count - 1) if count > 0 else -1,
        publish=publish,
        started=time.time(),
    )
    for key in ("resumed","held_at","notified","follow_up","waiting_for"):
        ss.pop(key,None)
    for x in rows:
        launch(s, x)
    from v2.sprint_control import notify
    notify(s, s["projects"][pid], kickoff=True)
    log(s, "Sprint started", f"{len(rows)} approved deliverables", pid)


def hold(s, x, reason):
    if x.get("state") != "Attention" or x.get("reason") != reason:
        x.update(state="Attention", reason=reason)
        log(s, "Runtime unavailable", reason, x["project"])


def task_choices(s, a, policy):
    if not policy["routing"] or not model.model_allowed(
        s, a["runtime"], a.get("model")
    ):
        return {}
    choices = {}
    for runtime, entry in model.approved_catalog(
        s, a.get("control", {}).get("catalog", {})
    ).items():
        if runtime != a["runtime"] and not policy["escalate"]:
            continue
        available = {}
        for mid, levels in entry["models"].items():
            efforts = [
                v for v in levels if EFFORT.index(v) <= EFFORT.index(policy["effort"])
            ]
            if mid in policy["allowed"] and (efforts or runtime=="Qwen CLI" and not levels):
                available[mid] = efforts
        if available:
            choices[runtime] = dict(entry, models=available)
    return choices


def allowed_route(s, a, r, policy):
    permanent = model.engine(a)
    model.require_model(s, permanent)
    if not r:
        return permanent
    check(
        isinstance(r, dict)
        and policy["routing"]
        and (a.get("local") or a.get("host_id")),
        "Task routing unavailable on this host.",
    )
    spec = model.engines.validate(r)
    model.require_model(s, spec)
    model.validate_host(a["control"], spec)
    name = spec["model"]
    check(name and name in policy["allowed"], "Task model outside allowed list.")
    check(
        policy["escalate"] or spec["runtime"] == a["runtime"],
        "Cross-provider escalation is disabled.",
    )
    check(
        EFFORT.index(spec["level"]) <= EFFORT.index(policy["effort"]),
        "Effort exceeds the configured maximum.",
    )
    return spec


def overlap(a, b):
    a, b = a.casefold().rstrip("/"), b.casefold().rstrip("/")
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def scoped_writer(s, x, j):
    from .delivery import validate_paths

    p = s["projects"][x["project"]]
    agent = s["agents"].get(j["agent"])
    if not (
        agent
        and agent["enabled"]
        and j["agent"] in p["team"]
        and j["project"] == x["project"]
        and j["assignment"] == x["id"]
        and j["id"] in x["jobs"]
        and j.get("paths")
        and model.can_execute(agent)
    ):
        return False
    try:
        paths = validate_paths(j["paths"])
        roots = validate_paths(x["paths"])
    except ValueError:
        return False
    return all(
        any(path == root or path.startswith(root + "/") for root in roots)
        for path in paths
    )


def eligible(s, j):
    b = book(s)
    if b["paused"]:
        return False
    x = b["plans"].get(j.get("assignment"))
    if not x:
        return not j.get("paths")
    if x["state"] != "Active":
        return False
    if j.get("leader_turn") and j["agent"] != s["projects"][x["project"]]["lead"]:
        return False
    pol = limits(s, x["project"], j["agent"])
    a = s["agents"][j["agent"]]
    runs = [t for t in s["jobs"].values() if t["state"] == "running"]
    same = [v for v in runs if v["project"] == j["project"]]
    # Native teams use worker availability and overlapping source paths. The
    # old scheduler's global single-assignment lock is not a CLI resource.
    cap = 0 if j.get("leader_task") else settings_files.options()["assignments_per_project"]
    if any(v["agent"] == j["agent"] for v in same):
        return False
    if cap and len({v.get("assignment", v["id"]) for v in same} | {x["id"]}) > cap:
        return False
    if (
        pol["parallel"]
        and sum(v.get("assignment") == x["id"] for v in runs) >= pol["parallel"]
    ):
        return False
    if (
        not j.get("leader_task") and pol["assignments"]
        and len({v.get("assignment", v["id"]) for v in runs} | {x["id"]})
        > pol["assignments"]
    ):
        return False
    if pol["projects"] and sum(v["agent"] == a["id"] for v in runs) >= pol["projects"]:
        return False
    if j.get("paths"):
        p = s["projects"][x["project"]]
        if (
            protected(p)
            or project_repo(p) != j["repository"]
            or not (a.get("local") or a.get("host_id"))
        ):
            hold(
                s,
                x,
                "Repository changed or host is not authorized for isolated development.",
            )
            return False
        j.pop("delegate_only", None)
        for other in runs:
            if j["repository"] == other.get("repository") and any(
                overlap(v, w) for v in j["paths"] for w in other.get("paths", [])
            ):
                return False
        # Authority follows the scoped task, never the union of matching map entries.
        # Recheck roster and path containment even for a valid, previously queued task.
        if not scoped_writer(s, x, j):
            hold(s, x, "Team membership or approved write scope changed.")
            return False
    try:
        allowed_route(s, a, j.get("temporary"), pol)
    except ValueError as err:
        hold(s, x, str(err))
        return False
    return True


def guard_job(s, op, d):
    job = s["jobs"].get(d.get("id"), {})
    plan = book(s)["plans"].get(job.get("assignment"))
    if not plan:
        return
    if job.get("state") == "attention":
        receipts.capture(s, job)
    if op == "retry":
        check(
            plan["state"] not in ("Completed", "Integrating", "Publishing"),
            "Work already delivered or delivering.",
        )
        plan.update(state="Active", leader_session=True, reason="")
        job["leader_turn"] = job["agent"] == s["projects"][job["project"]]["lead"]
        job["leader_task"] = not job["leader_turn"]
        job.pop("returned_to_leader", None)
    elif op == "reassign":
        plan["moves"] += 1


def review_packet(s, cohort):
    return receipts.packet(s, cohort)


def watchdog(s):
    if not book(s)["paused"]:
        for x in list(book(s)["plans"].values()):
            reconcile(s, None, x)


def reconcile(s, lib, x):
    """Return a pending independent report through the existing conversation."""
    from . import leader_session, specialists
    key = x.get("report_pending")
    if not key or x["state"] not in ("Active", "Reviewing") or book(s)["paused"]:
        return
    if s["projects"][x["project"]]["status"] != "active":
        return
    rows = [r for r in specialists.records(s)
            if r["id"] == key or r.get("parent_review") == key]
    if rows and all(r["status"] not in ("Queued", "Running") for r in rows):
        x.pop("report_pending")
        job = leader_session.send(s, x, "Independent reports returned · " + key)
        leader_session.dispatch(s, job, automatic=True)


def complete(s, x):
    b = book(s)
    ss = sprint(s, x["project"])
    cohort = (
        [v for v in b["plans"].values() if v["sprint"] == x["sprint"]]
        if x["sprint"]
        else [x]
    )
    if not all(v["state"] == "Reviewed" for v in cohort):
        return
    ref = x["sprint"] or x["id"]
    if not all(v.get("leader_signoff") for v in cohort):
        return
    if x["sprint"]:
        ss["state"] = "Cleared"
    if any(s["jobs"][i].get("artifact") for v in cohort for i in v["jobs"]):
        if x["sprint"]:
            ss["state"] = "Integrating"
        for v in cohort:
            v["state"] = "Integrating"
        enqueue(s, "Integrate", ref)
    else:
        finish(s, cohort, "Reviewed · no source delivery")


def finish(s, cohort, message):
    from . import issue_sync
    from .conversations import notice

    pid = cohort[0]["project"]
    p = s["projects"][pid]
    ss = sprint(s, pid)
    shared = ss.get("limitations", []) if cohort[0]["sprint"] else []
    for item in cohort:
        note = item.get("deferred_note")
        if note and note not in item.setdefault("limitations", []):
            item["limitations"].append(note)
    notes = list(
        dict.fromkeys(shared + [n for v in cohort for n in v.get("limitations", [])])
    )
    disposition = (
        "LIMITED"
        if any(v.get("disposition") == "LIMITED" for v in cohort)
        else "ACCEPTED"
        if all(v.get("disposition") == "ACCEPTED" for v in cohort)
        else "Completed"
    )
    for v in cohort:
        limits_here = list(dict.fromkeys(v.get("limitations", []) + shared))
        v.update(
            state="Completed",
            disposition=v.get("disposition", "Completed"),
            limitations=limits_here,
            ended=time.time(),
            reason="",
            receipt=message,
        )
        issue_sync.completed(s, v)
    if cohort[0]["sprint"]:
        title = "Sprint " + str(ss["number"]) + " complete"
        ss["history"].append(
            dict(
                id=ss["current"],
                number=ss["number"],
                at=time.time(),
                source_start=ss.get("source_start","") if ss.get("source_sprint")==ss["current"] else "",
                source_end=next((v["publication"]["revision"] for v in cohort if v.get("publication",{}).get("published") and v["publication"].get("revision")), ""),
                count=len(cohort) + sum(v.get("completed_sprint") == ss["current"]
                                        for v in book(s)["plans"].values()),
                message=message,
                disposition=disposition,
                limitations=notes,
            )
        )
        from . import closeout

        closeout.publish(s, cohort, message)
        count = ss["continuation"]
        ss.update(state="Idle", current="", continuation=0)
        if (
            count
            and not book(s)["paused"]
            and any(
                v["project"] == pid and v["state"] == "Next sprint"
                for v in book(s)["plans"].values()
            )
        ):
            from . import leader_session
            previous = set(s["jobs"])
            start(s, pid, count, ss["publish"])
            leader_session.dispatch_new(s, previous, automatic=True)
    else:
        title = "Assignment complete"
    notice(
        s,
        p,
        title
        + (" with documented limitations" if notes else "")
        + " · "
        + message
        + ("\n" + notes[-1] if notes else "")
        + "\n"
        + "\n".join("• " + v["task"][:110] for v in cohort[:10]),
        routine=True,
        room=cohort[0].get("room") if len(cohort) == 1 else None,
    )
    log(s, title, message, pid)


def consume(s, lib, name, ref):
    if name == "Reconcile" and ref in book(s)["plans"]:
        reconcile(s, lib, book(s)["plans"][ref])


def action(s, lib, d):
    from . import leader_session
    previous = set(s["jobs"])
    result = _owner_action(s, lib, d)
    leader_session.dispatch_new(s, previous)
    return result


def set_work_owner(s, p, x, owner):
    check(isinstance(owner, str) and (not owner or
          (owner in p["team"] and s["agents"].get(owner, {}).get("enabled"))),
          "Choose an enabled project member.")
    x["work_owner"] = owner


def _owner_action(s, lib, d):
    b = book(s)
    act = d["action"]
    pid = d["project"]
    p = s["projects"][pid]
    check(p["status"] != "archived", "Archived project.")
    if act in ("organize", "revise") or "plan_version" in d:
        check(d.get("plan_version") == plan_version(s, pid),
              "The plan changed. Close and reopen it to review the latest work.")
    if act in ("work_owner", "work_complete", "work_defer"):
        x = b["plans"].get(d.get("id"))
        check(p["status"] == "active" and x and x["project"] == pid
              and d.get("plan_version") == plan_version(s, pid)
              and x["state"] == d.get("expected") and x["sprint"] == d.get("expected_sprint")
              and x["state"] in ("Next sprint", "Backlog", "Attention", "Active", "Reviewing"),
              "Work changed. Reopen the item.")
        if act == "work_owner":
            set_work_owner(s, p, x, d["owner"])
        else:
            from . import authority
            previous = x["sprint"]
            if x["state"] not in ("Next sprint", "Backlog"):
                check(not previous or (previous == sprint(s, pid)["current"]
                      and sprint(s, pid)["state"] == "Active"), "This sprint is finishing.")
            if act == "work_defer":
                check(x["state"] not in ("Next sprint", "Backlog"), "Choose current work.")
                authority.defer_work(s, p, x, d["when"], x.get("room") or x.get("origin_room", ""), "Work")
            else:
                # A manual completion is never verification or a request to close an issue.
                check(not x.get("report_pending") and not any(
                    s["jobs"][key]["state"] in ("running", "queued") for key in x["jobs"]
                ), "Work is still running. Its history has been preserved.")
                x.update(state="Completed", disposition="Manual", completed_sprint=previous, sprint="",
                         receipt="Marked complete by the Captain.", ended=time.time(), reason="")
                x.pop("needs_decision", None)
                if previous:
                    authority.settle_sprint(s, p, x, previous)
        x["work_updated"] = time.time()
        log(s, {"work_owner":"Work owner changed", "work_defer":"Work deferred",
                "work_complete":"Work marked complete"}[act], x["display_title"] if x.get("display_title") else x["task"][:160], pid)
        return dict(id=x["id"])
    if act == "organize":
        return organize(s, p, d)
    if act == "revise":
        x = b["plans"].get(d.get("id"))
        check(x and x["project"] == pid and x["state"] in ("Next sprint", "Backlog"),
              "Choose work that has not started.")
        task = field(d, "task", 5000 if x.get("source_issue") else 6000)
        x["task"] = (issue_objective(task, x["source_repo"], x["source_issue"])
                     if x.get("source_issue") else task)
        x["display_title"] = topics.conversation_title(x["task"], work=True)
        x["work_updated"] = time.time()
        log(s, "Objective updated", x["task"][:180], pid)
        return {}
    if act == "evaluation":
        x = b["plans"].get(d.get("id"))
        check(
            x and x["project"] == pid and x.get("case", {}).get("judgment"),
            "Select a reviewed investigation.",
        )
        status = d.get("status")
        check(
            status
            in ("Useful", "False positive", "Missed opportunity", "Inconclusive"),
            "Select a supported outcome.",
        )
        case = x["case"]
        if case.get("evaluation"):
            case.setdefault("evaluations", []).append(case["evaluation"])
        case["evaluation"] = dict(
            status=status, note=field(d, "note", 900), at=time.time()
        )
        log(s, "Judgment feedback", x["id"] + " · " + status, pid)
        return {}
    if act == "plan":
        room = d.get("room", "")
        if room and room != topics.room(pid, "general"):
            item = topics.index(s).get(room)
            check(item and item["state"] != "Completed", "Choose an open conversation.")
        issue = d.get("issue")
        task = field(d, "task", 5000)
        if issue is not None:
            check(type(issue) is int and 0 < issue < 10**10 and p.get("repo")
                  and project_repo(p) == github_link.repository(d.get("repository", "")).casefold(),
                  "Check the issue and linked repository.")
            check(not any(x["project"] == pid and x.get("source_issue") == issue
                          and x.get("source_repo") == project_repo(p) and x["state"] != "Completed"
                          for x in b["plans"].values()), "This issue is already in Work.")
            task = issue_objective(task, github_link.repository(p["repo"]), issue)
        # Starting one item from the board follows the conversation path. It
        # must not pull the other planned items into a newly opened sprint.
        single = room and d["when"] == "Now" and not sprint(s, pid)["current"]
        x = plan(
            s,
            p,
            task,
            "Next sprint" if single else d["when"],
            room,
            d.get("paths", []),
            d.get("agent", ""),
            d.get("route", {}),
        )
        if d.get("work_source") == "form":
            x["work_source"] = "form"
        if issue is not None:
            x.update(source_issue=issue, source_repo=project_repo(p))
        if single:
            start(s, pid, only=x["id"])
        return dict(id=x["id"])
    if act == "start":
        start(s, pid, d.get("count", 1), d.get("publish") is True)
    elif act == "stopAfter":
        sprint(s, pid)["continuation"] = 0
    elif act == "owner":
        name = field(d, "component", 240)
        row = b["owners"].get(pid, {}).get(name)
        check(row, "Refresh the architecture map.")
        primary, secondary = d["primary"], d.get("secondary", "")
        check(
            primary in p["team"]
            and (not secondary or secondary in p["team"] and primary != secondary),
            "Choose distinct team members.",
        )
        check(
            all(topics.capable(s, i) for i in (primary, secondary) if i),
            "Choose enabled developers.",
        )
        row.update(primary=primary, secondary=secondary, manual=True)
        with lib.tx(True) as db:
            db.execute(
                "INSERT OR REPLACE INTO ownership VALUES(?,?,?,?)",
                (pid, name, primary, ",".join(row["paths"])),
            )
            db.execute(
                "INSERT INTO component_notes VALUES(?,?,?,?,?) ON CONFLICT(project,component) DO UPDATE SET secondary=excluded.secondary",
                (pid, name, "", secondary, "[]"),
            )
        log(s, "Captain ownership", name + " · " + topics.label(s, primary), pid)
    else:
        x = b["plans"].get(d.get("id"))
        check(x and x["project"] == pid, "Choose a deliverable.")
        if act in ("resumeDelegation", "extend"):
            from . import leader_session

            check(
                x["state"] in ("Active", "Reviewing", "Attention"),
                "Select current work.",
            )
            x["leader_session"] = True
            leader_session.send(s, x, x["task"])
        elif act == "scope":
            from .delivery import validate_paths

            paths = validate_paths(d["paths"])
            check(
                paths
                and p.get("repo")
                and not protected(p)
                and not x["paths"]
                and x["state"]
                in ("Next sprint", "Backlog", "Active", "Attention", "Reviewing"),
                "Check project rules and assignment state.",
            )
            project_repo(p)
            x["paths"] = paths
            if x["jobs"] and x["state"] not in ("Next sprint", "Backlog"):
                from . import leader_session

                x["leader_session"] = True
                leader_session.send(s, x, "Source paths approved: " + ", ".join(paths))
        elif act == "move":
            check(
                x["state"] in ("Next sprint", "Backlog")
                and d["when"] in ("Now", "Next sprint", "Backlog"),
                "Work already started.",
            )
            if d["when"] == "Now":
                if not sprint(s, pid)["current"] and (
                    x.get("room") or x.get("origin_room") or "plan_version" in d
                ):
                    x["state"] = "Next sprint"
                    start(s, pid, only=x["id"])
                else:
                    launch(s, x)
            else:
                x["state"] = d["when"]
                x["work_updated"] = time.time()
                x.pop("queue_rank", None)
        elif act == "delegate":
            j = s["jobs"].get(d["job"])
            check(
                j
                and not j.get("verification")
                and j["id"] in x["jobs"]
                and j["state"] in ("queued", "attention"),
                "Choose an idle task.",
            )
            pol = limits(s, pid)
            target = d.get("agent") or j["agent"]
            check(
                target in p["team"] and topics.capable(s, target),
                "Select a project contributor.",
            )
            check(
                model.can_execute(s["agents"][target])
                and (not j.get("leader_turn") or target == p["lead"]),
                "Check the agent role and project Leader.",
            )
            if j["agent"] != target:
                if j["state"] == "attention":
                    receipts.capture(s, j)
                x["moves"] += 1
                j["agent"] = target
            if "route" in d:
                allowed_route(s, s["agents"][target], d["route"], pol)
                j["temporary"] = d["route"]
                x["changes"] += 1
        else:
            raise ValueError("Unknown assignment action.")
        log(s, act, x["task"], pid)
    return {}


def chat_plan(s, p, r, task, mode, paths=None):
    if mode != "Now" or sprint(s, p["id"])["current"]:
        return plan(s, p, task, mode, r, paths)
    x = plan(s, p, task, "Next sprint", r, paths)
    start(s, p["id"], only=x["id"])
    return x


def adopt(s, j):
    b = book(s)
    if j.get("assignment"):
        return
    pid = j["project"]
    ss = sprint(s, pid)
    x = dict(
        id=uid(),
        project=pid,
        task=j["task"],
        room=j.get("room", ""),
        paths=[],
        agent=j["agent"],
        route={},
        state="Active",
        created=time.time(),
        jobs=[],
        failures=0,
        cycles=0,
        changes=0,
        calls=0,
        moves=0,
        extra=0,
        findings={},
        sprint=ss["current"] if ss["state"] == "Active" else "",
        reason="",
    )
    b["plans"][x["id"]] = x
    x.update(leader_session=True, started=time.time())
    if j["agent"] == s["projects"][pid]["lead"]:
        j["leader_turn"] = True
    else:
        j["leader_task"] = True
    register(s, x, j, 0, [], {})
    from . import leader_session
    leader_session.dispatch(s, j)
    log(s, "Immediate assignment", j["task"][:160], pid)
