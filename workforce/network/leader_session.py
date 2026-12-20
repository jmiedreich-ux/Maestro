"""Transport for Leader-owned projects. No inferred verdicts or automatic corrections."""

import time
import model
from model import check
from . import agent_files, operations as ops, specialists, coordination

from . import settings_files


def active(s, j):
    return (
        ops.book(s)["plans"].get(j.get("assignment"), {}).get("leader_session", False)
    )


def jobs(s, x):
    return [s["jobs"][i] for i in x["jobs"]]


def artifacts(s, x):
    # A continuation is a linear series of commits. Review the tip of each series.
    tips = {}
    for j in jobs(s, x):
        art = j.get("artifact") or j.get("checkpoint_artifact")
        if art:
            tips.pop(art["base"], None)
            tips[art["commit"]] = art
    return list(tips.values())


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
    return send(s, x, x["task"])


def signal(s, p, room, msg):
    if msg.get("target") != p["lead"] or msg.get("remaining") or msg.get("status")=="answered":
        return False
    plans = [
        x
        for x in ops.book(s)["plans"].values()
        if x.get("leader_session")
        and x["project"] == p["id"]
        and (x.get("room") or "channel."+p["id"]+".general") == room
        and (not msg.get("assignment") or x["id"]==msg["assignment"])
        and x["state"] in ("Active", "Reviewing", "Attention")
    ]
    if len(plans) != 1:
        return False
    x = plans[0]
    if msg["author"] == "captain":
        x.setdefault("observations", []).append(
            dict(id=msg["id"], text=msg["text"], at=msg["at"])
        )
    j = send(
        s, x, "New conversation message from " + msg["author"] + "\n" + msg["text"]
    )
    j.setdefault("reply_ids", []).append(msg["id"])
    msg.update(assignment=x["id"], status="answered", leader_job=j["id"])
    return True


def packet(s, x, j, out):
    p = s["projects"][x["project"]]
    lead = j["agent"] == p["lead"]
    from . import workspaces
    out["workspace_spec"]=workspaces.describe(s,j["agent"],p["id"],x["id"])
    if lead:
        out["team_runtime"]=[workspaces.runtime(s,i,p["id"]) for i in p["team"]]
        out["team_runtime_scope"]="Chat and work share one persistent folder per member per project. A normal development assignment pulls its pinned revision automatically. Unchanged source is valid for build and inspection. Source pulls are available separately. Host reports describe observed state, not permission guarantees."
    out["advisory_roles"]=settings_files.options()["advisory_roles"]
    out["approved_objective"] = x["task"]
    out["previous_deferrals"]=x.get("deferrals",[])
    out["source_grant"]=dict(read_only=p["id"] in settings_files.options()["read_only_projects"],
                             paths=x["paths"])
    member=s["agents"][j["agent"]]
    if (p.get("repo") and j["agent"] in p["team"] and model.can_execute(member)
            and (member.get("local") or member.get("host_id"))):
        from . import governance as g
        repo=g.project_repo(p)
        revs=list(dict.fromkeys(value for work in jobs(s,x) for a in
            [*work.get("prior_artifacts",[]),work.get("artifact") or work.get("checkpoint_artifact")]
            if a and a["repo"]==repo for value in (a["base"],a["commit"])))
        out["git_access"]=dict(repo=repo, private_revisions=revs,
            sprint_branch="codex/sprint-"+(x.get("sprint") or x["id"]),
            usage='To pull source yourself, return JSON with result and recovery:{action:"pull",revision:"head" or an exact listed SHA}. The runtime fetches that revision in an isolated read-only folder and resumes you. Existing work stays intact. Use before editing.')
        j["pull_revisions"]=revs
        j["pull_repository"]=repo
        if j.get("leader_turn") and x["paths"]:
            j.update(leader_session_root=True,repository=repo)
    out["project"] = dict(p)
    out["agent_files"] = agent_files.context(s, j["agent"], p["id"], x["id"])
    out["memory"] = out["agent_files"]["Memory.md"]
    out["operating_context"]["duties"] = out["agent_files"]["Role.md"]
    out["identity"]["skills"] = out["agent_files"]["Skills.md"]
    out["fabric_notes"] = coordination.mailbox(s, x, j["agent"])
    out["project_contacts"] = dict(specialists.NAMES)
    if not j.get("paths") and x["paths"] and j.get("leader_task"):
        from . import governance as g

        member = s["agents"][j["agent"]]
        if (
            (member.get("local") or member.get("host_id"))
            and model.can_execute(member)
            and j["agent"] in p["team"]
        ):
            snapshots = artifacts(s, x)
            check(
                all(a["repo"] == g.project_repo(p) for a in snapshots),
                "Repository changed.",
            )
            if snapshots:
                out["execution"]["review_sources"] = snapshots
                out["source_access"] = (
                    "Read-only assignment snapshots at the recorded commits."
                )
    if j.get("pull"):
        check(j["repository"]==j.get("pull_repository") and
              (j["pull"]=="head" or j["pull"] in j["pull_revisions"]), "Project source changed.")
        out["source_access"]="Agent-requested read-only checkout. Your existing assignment and working files are retained."
    if not lead or j.get("leader_work"):
        if j.get("leader_work"):
            out.pop("leader_instructions", None)
        return
    from . import governance as g, conversations as c

    out["leader_instructions"] = settings_files.read("Leader")
    if out.get("git_access"):
        out["git_access"].update(tips=[a["commit"] for a in artifacts(s,x)],
            integration="You coordinate Git integration and resolve conflicts. complete delivers only to the authorized sprint branch. For an authorized merge into the default branch use recovery.action merge with target equal to the exact branch and commits equal to the reviewed tip SHAs. A no-merge instruction still applies. Review the changes and required evidence first.")
    out["integration_feedback"]=x.get("integration_feedback",[])
    out["responsibilities"] = out["agent_files"]["Role.md"]
    out["execution"]["delegable_paths"] = x["paths"]
    out["execution"]["delivery"] = bool(
        x["sprint"] and g.sprint(s, x["project"])["publish"]
    )
    out["assignment_evidence"] = g.review_packet(s, [x])
    out["crew_returns"] = [
        dict(agent=v["agent"], task=v["task"], result=v["result"], id=v["id"])
        for v in jobs(s, x)
        if v["agent"] != p["lead"] and v.get("result")
    ][-5:]
    out["independent_reports"] = [
        dict(
            agent=r["agent"],
            status=r["status"],
            answer=r.get("answer", ""),
            coverage=r.get("coverage", ""),
        )
        for r in specialists.records(s)
        if r["project"] == p["id"]
        and (r.get("job") in x["jobs"] or r.get("leader_scope") == x["id"])
    ][-6:]
    room = x.get("room") or c.project_room(p["id"])
    from . import conversation_view
    out["leader_instructions"] += conversation_view.instructions(s, room)
    out["project_discussion"] = [
        dict(author=m["author"], text=m["text"], status=m.get("status"))
        for m in c.project_chat.displayed(c.book(s)["rooms"].get(room, []))[-16:]
        if not m.get("feedback", {}).get("dismissed")
    ]
    out["runtime_choices"] = {
        a: g.task_choices(s, s["agents"][a], ops.limits(s, p["id"])) for a in p["team"]
    }
    arts = artifacts(s, x)
    if arts:
        check(all(a["repo"] == g.project_repo(p) for a in arts), "Repository changed.")
        out["execution"]["review_sources"] = arts
    else:
        out["execution"].pop("review_sources", None)
    out.pop("routing", None)



def public(s, j, text, attention, decision=None):
    from . import conversations as c, topics

    p = s["projects"][j["project"]]
    room = j.get("room") or c.project_room(p["id"])
    if not room.startswith("channel." + p["id"] + "."):
        return
    msg = c.append(s, room, j["agent"], text.strip()[:3000])
    msg.update(
        assignment=j["assignment"],
        spoken_for=[j["id"], j["attempt"]],
        attention=attention,
        mention=attention,
    )
    from . import conversation_view
    conversation_view.leader_message(s, room, msg, decision or {})
    topics.after_reply(s, room, {}, msg, p, work_update=True)


def attach(s, x, j, children, d):
    from . import governance as g, delivery

    p = s["projects"][x["project"]]
    x["progress"] = time.time()
    j["returned_to_leader"] = True
    request=d.get("recovery")
    if isinstance(request,dict) and request.get("action")=="pull" and not children:
        rev=request.get("revision")
        repo=g.project_repo(p)
        check(j.get("pull_repository")==repo and (rev=="head" or rev in j.get("pull_revisions",[])),
              "Pull a published head or a revision belonging to this assignment.")
        check(not j.get("pull") or rev!=j["pull"],"This revision has already been pulled.")
        job=model.new_job(s,p,j["agent"],j.get("original_request",j["task"]))
        job.update(pull=rev,repository=repo,parent_job=j["id"],leader_turn=j["agent"]==p["lead"],
                   leader_task=j["agent"]!=p["lead"],original_request=j.get("original_request",j["task"]))
        if rev!="head":
            job["resume_from"]=rev
        g.register(s,x,job,j["depth"],[],j.get("temporary",{}))
        x.update(state="Active",reason="")
        return
    if j.get("leader_task") or j["agent"] != p["lead"] or j.get("leader_work"):
        # The return travels as evidence even if the developer reported a limitation.
        send(
            s,
            x,
            "Team return from " + s["agents"][j["agent"]]["name"] + " · " + j["id"],
        )
        return
    check(j.get("leader_turn"), "Wrong project Leader.")
    from . import conversation_view, conversations
    if not (d.get("needs_decision") or isinstance(request, dict) and request.get("question")):
        conversation_view.disposition(s, x.get("room") or conversations.project_room(x["project"]), j["agent"], d)
    requested = list(d.get("assignments") or []) if d.get("ok") else []
    check(len(requested) == len(children), "Unmatched delegation.")
    for child, req in zip(children, requested):
        paths = delivery.validate_paths(req.get("paths", []))
        check(
            all(
                any(
                    g.overlap(root, f) and (root == f or f.startswith(root + "/"))
                    for root in x["paths"]
                )
                for f in paths
            ),
            "Outside authorized paths.",
        )
        if paths:
            a = s["agents"][child["agent"]]
            check(
                (a.get("local") or a.get("host_id"))
                and model.can_execute(a)
                and not g.protected(p),
                "Choose a development host.",
            )
        child.update(parent_job=j["id"], leader_task=True)
        g.register(s, x, child, 1, paths, req.get("route", {}))
    decision = d.get("recovery")
    decision = decision if isinstance(decision, dict) else {}
    action = decision.get("action")
    question = decision.get("question")
    x["needs_decision"]=bool(isinstance(question,str) and question.strip() or d.get("needs_decision") is True)
    if isinstance(question, str) and question.strip():
        public(s,j,question,True, {**decision, **d})
    busy = children or any(v["state"] in ("queued", "running") for v in jobs(s,x))
    if busy and action not in ("review","work","continue"):
        return
    if action=="review" and x.get("report_pending"):
        return
    if action == "work" and d.get("ok"):
        paths = delivery.validate_paths(decision.get("paths", x["paths"]))
        check(
            paths
            and all(
                any(f == r or f.startswith(r + "/") for r in x["paths"]) for f in paths
            )
            and not g.protected(p),
            "Outside authorized paths.",
        )
        job = model.new_job(s, p, p["lead"], model.field(decision, "instruction", 6000))
        job.update(leader_work=True, parent_job=j["id"])
        g.register(s, x, job, 0, paths, x["route"])
    elif action == "continue" and d.get("ok"):
        send(s, x, "Continuation requested by Leader.")
    elif action == "review":
        key = "leader/" + j["id"] + "/" + str(j["attempt"])
        # Historical planning and retry prompts are not implementation evidence.
        scoped=dict(x,jobs=[v["id"] for v in jobs(s,x) if v.get("paths") or v.get("leader_task") or v is j])
        packet=g.review_packet(s,[scoped])
        packet+="\nCaptain observations (evidence only):\n"+"\n".join(m["text"] for m in x.get("observations",[]))
        specialists.sprint(s,p,packet,key=key)
        report = next(r for r in specialists.records(s) if r["key"] == key)
        for r in specialists.records(s):
            if r is report or r.get("parent_review") == report["id"]:
                r.update(leader_scope=x["id"], managed_scope=x["id"])
                r.pop("ref", None)
                if r["agent"] != "librarian" and artifacts(s, x):
                    r["sprint_artifacts"] = artifacts(s, x)
        x.update(
            report_pending=report["id"],
            state="Active" if busy else "Reviewing",
            reason="Independent review requested by Leader",
        )
    elif action in ("complete","merge") and d.get("ok") is True:
        x.pop("report_pending",None)
        x.pop("merge",None)
        if action=="merge":
            tips=artifacts(s,x)
            check(tips and x["sprint"] and g.sprint(s,p["id"])["publish"]
                  and decision.get("commits")==[a["commit"] for a in tips]
                  and all(a["branch"]==decision.get("target") for a in tips),
                  "Confirm the exact sprint revisions and target branch.")
            x["merge"]=dict(target=decision["target"],commits=decision["commits"],leader=j["agent"])
        for v in jobs(s, x):
            if v.get("checkpoint_artifact"):
                v["artifact"] = v.pop("checkpoint_artifact")
        from . import acceptance
        acceptance.signoff(x,j,decision)
        g.complete(s, x)
    else:
        x.update(
            state="Reviewing",
            reason=(question or j["result"])[:350]
            if isinstance(question, str)
            else j["result"][:350],
        )


def advance(s, x):
    if x["state"] not in ("Active", "Reviewing") or ops.book(s)["paused"]:
        return
    for item in jobs(s, x):
        if (
            item.get("leader_task")
            and item["state"] == "attention"
            and not item.get("returned_to_leader")
        ):
            item["returned_to_leader"] = True
            send(s, x, "Runtime interrupted · " + item["id"])
    key = x.get("report_pending")
    if key:
        rows = [
            r
            for r in specialists.records(s)
            if r["id"] == key or r.get("parent_review") == key
        ]
        if rows and all(r["status"] not in ("Queued", "Running") for r in rows):
            x.pop("report_pending")
            job=send(s, x, "Independent reports returned · " + key)
            handoff=next((r["handoff"] for r in rows if r["id"]==key and r.get("handoff")),None)
            if handoff:
                job.setdefault("reply_ids",[]).append(handoff["message"])



def prepare_source(s, x, j):
    from . import governance as g

    if j.get("paths"):
        tips = [
            a
            for a in artifacts(s, x)
            if any(g.overlap(path, f) for path in j["paths"] for f in a["files"])
        ]
        check(len(tips) <= 1, "Multiple branches overlap this checkout.")
        if tips:
            j["resume_from"] = tips[0]["commit"]
        elif len(artifacts(s, x)) == 1:
            j["resume_from"] = artifacts(s, x)[0]["commit"]


def lineage(s, x, j, art):
    prior = next((a for a in artifacts(s, x) if a["commit"] == art["base"]), None)
    if prior:
        art.update(
            delta_files=art["files"],
            review_base=prior.get("review_base", prior["base"]),
            files=list(dict.fromkeys(prior["files"] + art["files"])),
        )
