"""Explicit project tools. Called inside the office transaction, without external I/O."""
import time

import model
from model import check, field
from network import acceptance, authority, governance as g, leader_session, operations
from network import conversations, issue_sync, topics


def _project(s, project, room, actor, tool=None, args=None):
    pid = project["id"] if isinstance(project, dict) else project
    kind, p, key = conversations.scope(s, room, True)
    check(p and p["id"] == pid and p["status"] == "active",
          "Choose an active project conversation.")
    if kind == "dm":
        from .team_tools import _validate

        check(room==f"dm.{pid}.{actor}" and actor in p["team"], "Choose your own project chat.")
        # Execution and review dispatch require a team channel. Validate the whole
        # batch before the first item can reach the scheduling transaction.
        check(tool in ("list_work", "schedule", "schedule_many", "defer", "start_sprint"),
              "Use a project channel for this action.")
        _validate(tool, args)
    elif kind == "group":
        check(actor in conversations.book(s)["groups"][key]["members"],
              "Choose a group you belong to.")
    else:
        check(kind == "channel", "Use this tool in a project conversation.")
    check(actor in topics.roster(s, p), "Project membership changed.")
    return p


def _room(x):
    return x.get("room") or x.get("origin_room") or conversations.project_room(x["project"])


def _plan(s, p, room, key):
    x = operations.book(s)["plans"].get(key)
    check(x and x["project"] == p["id"] and _room(x) == room,
          "Choose an assignment in this conversation.")
    return x


def _jobs(s, x):
    return leader_session.jobs(s, x)


def _commits(s, x):
    return list(dict.fromkeys([a["commit"] for a in leader_session.artifacts(s, x)] +
                              [j["revision"] for j in _jobs(s,x) if j.get("revision")]))


def _dispatch(agent, text, job=""):
    return dict(agent=agent, text=text, job=job)


def _start(j):
    j.update(v2_session=True, state="running", started=time.time(), attempt=j["attempt"] + 1)


def _finish(j, result, status="done"):
    j.update(state=status, result=result, ended=time.time(), returned_to_leader=True)


def _ready(s, aid):
    from .routing import participant
    from .runtime import available

    agent = participant(s, aid)
    check(available(agent), "Choose an agent with a running session host.")
    # A paired machine alone does not imply a live session host.
    if not agent.get("local"):
        from network import machines
        control=machines.auth(s,agent["host_id"])
        check(machines.execution_ready(control),"Connect the Windows Runtime.")
        model.validate_host(control, model.engine(agent))
    model.require_model(s, model.engine(agent))
    return agent


def fail_delivery(s, room, row, aid, reason):
    """Close only the failed dispatch. Leave a quiet notice, never a reply request."""
    key = row.get("job")
    if not key or (row.get("fabric_to") or row.get("target")) != aid:
        return
    plans = operations.book(s)["plans"]
    job = s["jobs"].get(key)
    x = plans.get(job.get("assignment") if job else key)
    if not x or x["state"] not in ("Active", "Reviewing", "Attention"):
        return
    attempt = job or x.get("session_review", {})
    if room != (attempt.get("handoff_room") or _room(x)):
        return
    p = s["projects"].get(x["project"])
    if not p or not room.startswith(("channel." + p["id"] + ".", "group." + p["id"] + ".",
                                     "dm." + p["id"] + ".")):
        return
    reason = str(reason or "The session could not receive this message.")
    if job:
        if not (job.get("v2_session") and job["agent"] == aid and job["state"] == "running"
                and job["id"] in x["jobs"] and job["project"] == p["id"]):
            return
        _finish(job, reason, "attention")
        label = s["agents"].get(aid, {}).get("name", "The worker")
    else:
        review = x.get("session_review", {})
        if (aid != review.get("reviewer", "reviewer") or not review.get("pending")
                or row.get("at", 0) < review["at"]):
            return
        review.update(pending=False, status="failed", summary=reason, ended=time.time())
        label = topics.label(s, aid)
    if not any(j["state"] == "running" for j in _jobs(s, x)):
        x["state"] = "Attention"
    elif not x.get("session_review", {}).get("pending"):
        x["state"] = "Active"
    x.update(reason="Private handoff failed." if room.startswith(("group.", "dm.")) else reason,
             progress=time.time())
    note = conversations.notice(s, p, f"{label} could not receive the task. {reason}", room=room)
    target = row["author"] if room.startswith(("group.", "dm.")) else p["lead"]
    note.update(followup=True, seen=True, fabric_to=target, assignment=x["id"],
                reply_to=row["id"], reply_requested=False)
    if target != aid:
        from .routing import queue
        queue(note,[target],"system")


def _leader_job(s, p, x, summary, actor):
    if actor==p["lead"]:
        j = leader_session.send(s, x, summary)
    else:
        j = model.new_job(s,p,actor,summary)
        j.update(leader_turn=True,delegated_signoff=True)
        g.register(s,x,j,0,[],{})
    _start(j)
    _finish(j, summary)
    return j


def reporting_job(s, project, room, actor, args):
    """Bind the report to the assigned job or the requested review in this room."""
    p = _project(s, project, room, actor)
    key = field(args, "assignment")
    check(args.get("status") in ("done", "partial", "blocked"), "Choose a report status.")
    field(args, "summary", 32000)
    job = s["jobs"].get(key)
    x = _plan(s, p, room, job["assignment"] if job and job.get("assignment") else key)
    check(x["state"] in ("Active", "Reviewing", "Attention"), "Assignment is not active.")
    review = x.get("session_review", {})
    if not job and review.get("pending") and actor == review.get("reviewer", "reviewer"):
        return dict(assignment=x["id"], review=True)
    check(actor in p["team"], "Only the assigned worker may report this job.")
    matches = [j for j in _jobs(s, x) if j["agent"] == actor and j.get("v2_session")
               and j["state"] == "running" and (not job or j["id"] == key)
               and (j.get("room") or _room(x)) == room and j["project"] == p["id"]]
    check(len(matches) == 1, "Choose one of your active jobs in this conversation.")
    return matches[0]


def _report(s, p, room, actor, args, *, actual_room=None):
    # Leaders can report the outcome of delegated work even after their own
    # dispatch job has ended. This does not finish or change a teammate's job.
    if actor == p["lead"] and args.get("status") in ("blocked", "partial"):
        x = operations.book(s)["plans"].get(args.get("assignment"))
        if x and x.get("source_issue"):
            x = _plan(s, p, room, x["id"])
            check(x["state"] in ("Active", "Reviewing", "Attention"), "Choose active work.")
            field(args, "summary", 32000)
            if not any(j["agent"] == actor and j["state"] == "running" for j in _jobs(s, x)):
                x.setdefault("leader_reports", []).append(dict(at=time.time(), status=args["status"],
                                                              summary=args["summary"]))
                issue_sync.queue(s, x, args["status"], args.get("issue_note"))
                return dict(assignment=x["id"], status=args["status"], dispatch=[])
    j = reporting_job(s, p, room, actor, args)
    x = _plan(s, p, room, j["assignment"])
    attempt = x["session_review"] if j.get("review") else j
    check((actual_room or room) == (attempt.get("handoff_room") or room),
          "Report in the conversation where you received the task.")
    status, summary = args["status"], field(args, "summary", 32000)
    if j.get("review"):
        review = x["session_review"]
        review.update(summary=summary, status=status, pending=False, at=time.time())
        x["state"] = "Active"
    else:
        # A submitted result ends this attempt. The assignment stays open for
        # the Leader, including when evidence is incomplete.
        revision=field(args,"revision",40,True).lower()
        check(not revision or issue_sync.SHA.fullmatch(revision),"Use the full published commit SHA.")
        if revision:
            j["revision"]=revision
        _finish(j, summary, "done" if status == "done" else "attention")
        j.setdefault("reports", []).append(dict(status=status, summary=summary, at=time.time()))
    x["progress"] = time.time()
    text = f"Assignment {x['id']} · {status}\n{summary}"
    if x.get("source_issue") and status in ("blocked", "partial"):
        if actor == p["lead"]:
            issue_sync.queue(s, x, status, args.get("issue_note"))
        else:
            text += ("\nThis report is private. If the linked issue is blocked or incomplete, "
                     "report that status on the assignment with a public issue_note.")
    return dict(assignment=x["id"], status=status,
                dispatch=[_dispatch(p["lead"], text)] if actor != p["lead"] else [])


def _schedule(s, p, room, actor, tool, args, owner_message, *, batch=False):
    mid = owner_message.get("id") if isinstance(owner_message, dict) else owner_message
    owner = next((m for m in conversations.book(s)["rooms"].get(room, []) if m["id"] == mid), None)
    check(owner and not owner.get("informational"), "Choose a current work conversation.")
    request = {"op": tool}
    if tool != "start_sprint":
        when = args.get("when")
        if tool == "schedule":
            request["objective"] = field(args, "objective", 6000)
        else:
            request["assignment"] = field(args, "assignment")
        if when == "now" and tool == "schedule":
            request["op"] = "begin"
        else:
            check(when in ("next_sprint", "backlog"), "Choose Next sprint or Backlog.")
            request["when"] = "Next sprint" if when == "next_sprint" else "Backlog"
    before = set(s["jobs"])
    if tool == "defer":
        x = operations.book(s)["plans"].get(request["assignment"])
        check(x and x["project"] == p["id"] and (room.startswith(("dm.", "group.")) or _room(x) == room),
              "Choose an assignment in this conversation.")
        check(not x.get("session_review", {}).get("pending"), "A review is still running.")
        for job in _jobs(s, x):
            if (job["agent"] == actor and job.get("leader_turn") and job.get("v2_session")
                    and job["state"] == "running"):
                _finish(job, "Work deferred.")
    grant = "schedule_many" if batch else tool
    authority.offer(s, p, room, owner, actor, {}, grant=grant)
    receipt = authority.apply(s, p, room, owner, actor, request, grant=grant)
    dispatch = []
    for key, job in s["jobs"].items():
        if key in before or not job.get("leader_turn"):
            continue
        _start(job)
        origin = job.get("room") or conversations.project_room(p["id"])
        dispatch.append(dict(_dispatch(job["agent"], f"Assignment {job['assignment']}\n{job['task']}", key),
                             room=origin))
    result = dict(assignment=receipt["assignment"], receipt=receipt, dispatch=dispatch)
    if room.startswith(("dm.", "group.")) and request["op"] == "begin":
        result["execution_room"] = conversations.project_room(p["id"])
        result["handoff"] = "Continue assignment and review in General. Do not start a second copy."
    return result


def _schedule_many(s, p, room, actor, args, owner):
    """Validate the whole request before publishing any plan or dispatch."""
    from .team_tools import _validate
    from copy import deepcopy

    _validate("schedule_many", args)
    items = args["items"]
    titles = [" ".join(field(item, "objective", 6000).split()).casefold() for item in items]
    check(len(set(titles)) == len(items) and all(titles), "Use a distinct objective for each assignment.")
    trial = {**s, **{key: deepcopy(s[key]) for key in ("_operations", "jobs", "events")}}
    trial["_talk"] = dict(s["_talk"], rooms=dict(s["_talk"]["rooms"]))
    trial["_talk"]["rooms"][room] = deepcopy(s["_talk"]["rooms"][room])
    # Sprint kickoff can post in General, including when the request came from a DM.
    general = conversations.project_room(p["id"])
    if general != room:
        trial["_talk"]["rooms"][general] = list(s["_talk"]["rooms"].get(general, []))
    responses, dispatch = [], []
    for index, item in enumerate(items, 1):
        try:
            result = _schedule(trial, p, room, actor, "schedule", item, owner, batch=True)
        except ValueError as exc:
            raise ValueError(f"Item {index}: {exc} No new assignments were saved.") from exc
        dispatch.extend(result.pop("dispatch"))
        responses.append(dict(index=index, objective=item["objective"], **result))
    for key in ("_operations", "jobs", "events"):
        s[key] = trial[key]
    original = next(m for m in s["_talk"]["rooms"][room] if m["id"] ==
                    (owner["id"] if isinstance(owner, dict) else owner))
    changed = next(m for m in trial["_talk"]["rooms"][room] if m["id"] == original["id"])
    original.update({key: changed[key] for key in ("work_offer", "work_receipt", "work_receipts") if key in changed})
    current = s["_talk"]["rooms"].get(general, [])
    added = trial["_talk"]["rooms"][general][len(current):]
    if added:
        s["_talk"]["rooms"].setdefault(general, []).extend(added)
    return dict(results=responses, dispatch=dispatch)


def _assign(s, p, room, args):
    recipient = field(args, "to").casefold()
    matches = [key for key in p["team"] if recipient in (key.casefold(), s["agents"][key]["name"].casefold())]
    check(len(matches) == 1, "Choose one project worker by name or ID.")
    aid = matches[0]
    task = field(args, "task", 6000)
    paths = g.file_notes(args.get("paths", []))
    agent = _ready(s, aid)
    check(agent and aid in p["team"] and agent["enabled"] and model.can_execute(agent)
          and agent["runtime"] in ("Codex CLI", "Claude Code CLI","Qwen CLI"), "Choose an enabled project worker.")
    if "assignment" in args:
        x = _plan(s, p, room, field(args, "assignment"))
        if x["state"] == "Reviewed" and x.get("merge_conflict"):
            # The Leader can ask for a revised commit after a real Git conflict.
            x.pop("leader_signoff", None)
            x.pop("signed_commits", None)
            x.pop("merge_conflict")
        else:
            check(x["state"] in ("Active", "Attention"), "Choose an active assignment.")
    else:
        plans = [x for x in operations.book(s)["plans"].values() if x["project"] == p["id"]
                 and _room(x) == room and x["state"] in ("Active", "Attention")]
        check(len(plans) <= 1, "More than one assignment matches. Specify its ID.")
        x = plans[0] if plans else g.plan(s, p, task, room=room)
    for j in _jobs(s, x):
        if j.get("leader_turn") and j["agent"] == p["lead"] and j["state"] in ("running", "queued"):
            _finish(j, "Delegated to " + agent["name"])
    job = model.new_job(s, p, aid, task)
    job["room"] = room
    job["leader_task"] = True
    g.register(s, x, job, 1, paths, {})
    x.update(state="Active", reason="")
    check(g.eligible(s, job), "Check the worker's model and availability.")
    _start(job)
    text = f"Assignment {x['id']} · Job {job['id']}\n{task}"
    if paths:
        text += "\nSuggested files: " + ", ".join(paths)
    return dict(assignment=x["id"], job=job["id"], dispatch=[_dispatch(aid, text, job["id"])])


def _review(s, p, room, actor, args):
    x = _plan(s, p, room, field(args, "assignment"))
    recipient = field(args, "reviewer").casefold()
    matches = [aid for aid in topics.roster(s, p)
               if recipient in (aid.casefold(), topics.label(s, aid).casefold())]
    check(len(matches) == 1, "Choose one project reviewer by name or ID.")
    aid = matches[0]
    check(aid not in (actor, p["lead"]) and not any(j["agent"] == aid for j in _jobs(s, x)),
          "Choose a reviewer independent of this assignment.")
    _ready(s, aid)
    check(x["state"] in ("Active", "Attention", "Reviewing") and not x.get("report_pending")
          and not x.get("session_review", {}).get("pending"), "Review unavailable or already requested.")
    focus = field(args, "focus", 6000, True)
    commits = _commits(s, x)
    record = dict(reviewer=aid, pending=True, focus=focus, commits=commits, at=time.time())
    if x.get("session_review"):
        x.setdefault("past_reviews", []).append(x["session_review"])
    x.update(session_review=record, state="Reviewing", progress=time.time(), reason="")
    evidence = [j["result"] for j in _jobs(s, x) if j.get("result")
                and not j.get("leader_turn") and not j.get("handoff_room")]
    text = "\n".join(filter(None, [f"Review assignment {x['id']}", x["task"], focus,
                                  *commits, *evidence]))
    return dict(assignment=x["id"], reviewer=aid, dispatch=[_dispatch(aid, text, x["id"])])


def _sign(s, p, room, actor, args):
    x = _plan(s, p, room, field(args, "assignment"))
    disposition = field(args, "disposition").upper()
    summary = field(args, "summary", 6000)
    revision = field(args, "revision", 40, True).lower()
    check(not revision or issue_sync.SHA.fullmatch(revision), "Use the full published commit SHA.")
    notes = args.get("deferred", [])
    check(disposition in ("ACCEPTED", "LIMITED") and isinstance(notes, list)
          and all(isinstance(n, str) and n.strip() for n in notes), "Check sign-off and deferred work.")
    check(x["state"] in ("Active", "Attention", "Reviewing") and not x.get("report_pending")
          and not x.get("session_review", {}).get("pending"), "Finish pending reviews before sign-off.")
    for j in _jobs(s, x):
        if j.get("leader_turn") and j["agent"] == actor and j["state"] in ("queued", "running"):
            _finish(j, summary)
        check(j["state"] not in ("queued", "running"), "Work is still running.")
    job = _leader_job(s, p, x, summary,actor)
    acceptance.signoff(x, job, dict(disposition=disposition, summary=summary, deferred="\n".join(notes)))
    x["revision"] = revision
    if x.get("source_issue"):
        proof = field(args, "verification", 4000, True)
        x["issue_signoff"] = dict(job=job["id"], verification=proof, revision=revision,
                                 note=issue_sync.public_note(args.get("issue_note")))
        if disposition == "LIMITED" or notes:
            issue_sync.queue(s, x, "limited", x["issue_signoff"]["note"])
    if not x["sprint"]:
        g.complete(s, x)
    answer = dict(assignment=x["id"], state=x["state"], disposition=disposition, dispatch=[])
    if x["sprint"] and all(row["state"] == "Reviewed" for row in operations.book(s)["plans"].values()
                           if row["sprint"] == x["sprint"] and row["project"] == p["id"]):
        answer.update(sprint=x["sprint"], ready_for="complete_sprint")
    if x.get("source_issue"):
        answer["github"] = x.get("issue_sync", {}).get("status", "Waiting for completion")
    return answer


def apply(s, project, room, actor, tool, args, owner_message=None, *, actual_room=None):
    """Return messages for the caller to send after commit."""
    p = _project(s, project, room, actor, tool, args)
    work = operations.book(s)
    if tool == "list_work":
        rows = [dict(id=x["id"], task=x["task"], state=x["state"], sprint=x["sprint"],
                     **(dict(issue=x["source_issue"], github=x.get("issue_sync", {}).get("status", ""))
                        if x.get("source_issue") else {}),
                     paths=x["paths"], jobs=[dict(id=j["id"], agent=j["agent"], state=j["state"])
                                             for j in _jobs(s, x)])
                for x in work["plans"].values() if x["project"] == p["id"]]
        from . import sprint_control
        versions = g.plan_version(s, p["id"])
        for row in rows:
            plan = work["plans"][row["id"]]
            row.update(room=_room(plan), reason=plan.get("reason",""), owner=plan.get("work_owner",""),
                       review_pending=bool(plan.get("session_review",{}).get("pending")))
        return dict(assignments=rows, sprint=sprint_control.status(s,p), version=versions, dispatch=[])
    if tool == "report":
        return _report(s, p, room, actor, args, actual_room=actual_room)
    from .tool_policy import check_grant
    check_grant(s,p,actor,tool)
    check(not work["paused"], "Resume the workspace before starting work.")
    if tool == "schedule_many":
        return _schedule_many(s, p, room, actor, args, owner_message)
    if tool in ("schedule", "defer", "start_sprint"):
        return _schedule(s, p, room, actor, tool, args, owner_message)
    if tool == "assign":
        result = _assign(s, p, room, args)
    elif tool == "request_review":
        result = _review(s, p, room, actor, args)
    elif tool == "sign_off":
        result = _sign(s, p, room, actor, args)
    else:
        raise ValueError("Unknown assignment action.")
    operations.log(s, tool, result.get("assignment", room), p["id"])
    return result
