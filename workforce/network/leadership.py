"""Leader operating contract, scoped read model and Captain review transactions."""

import copy
import hashlib
import json
import time
from typing import Annotated, Literal
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

import model
from . import github_link as gh, sprints
from model import check, event, require_entry, uid


Name = Annotated[str, Field(min_length=1, max_length=80)]
Text = Annotated[str, Field(min_length=1, max_length=3000)]
Priority = Literal["Low", "Normal", "High"]
Engine = Literal["Codex CLI", "Claude Code CLI", "Qwen CLI", "Host inventory"]
Team = Annotated[list[Name], Field(max_length=32)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class NewProject(Strict):
    op: Literal["create_project"]
    name: Name
    goal: Text
    team: Team = []
    priority: Priority = "Normal"
    repo: str = Field("", max_length=400)
    rules: str = Field("", max_length=4000)
    notes: str = Field("", max_length=4000)


class EditProject(Strict):
    op: Literal["edit_project"]
    project: Name
    name: Name | None = None
    goal: Text | None = None
    team: Team | None = None
    priority: Priority | None = None
    repo: str | None = Field(None, max_length=400)
    rules: str | None = Field(None, max_length=4000)
    notes: str | None = Field(None, max_length=4000)


class Status(Strict):
    op: Literal["project_status"]
    project: Name
    status: Literal["active", "paused", "archived"]


class NewAgent(Strict):
    op: Literal["create_agent"]
    name: Name
    role: Literal[
        "Leader",
        "Developer",
        "System administrator",
        "Librarian",
        "Director of Engineering Excellence",
        "Code & Fidelity Reviewer",
    ]
    runtime: Engine
    skills: str = Field("", max_length=600)


class Runtime(Strict):
    op: Literal["runtime"]
    agent: Name
    action: Literal["apply", "start", "stop", "restart"]
    runtime: Literal["Codex CLI", "Claude Code CLI", "Qwen CLI"] | None = None
    model: str = Field("", max_length=120)
    level: Literal["", "low", "medium", "high", "xhigh", "max"] = ""


class Assignment(Strict):
    op: Literal["assign"]
    project: Name
    agent: Name
    task: Text


class Move(Strict):
    op: Literal["reassign"]
    project: Name
    job: Name
    agent: Name


class JobAction(Strict):
    op: Literal["retry", "close"]
    project: Name
    job: Name


class Plan(Strict):
    op: Literal["milestone", "decision", "note"]
    project: Name
    text: Annotated[str, Field(min_length=1, max_length=1200)]


class Learn(Strict):
    op: Literal["learn"]
    scope: Literal["practice", "preference", "project"]
    text: Annotated[str, Field(min_length=1, max_length=2000)]
    project: Name | None = None

    @model_validator(mode="after")
    def scope_matches(self):
        if (self.scope == "project") != bool(self.project):
            raise ValueError("Only project lessons take a project.")
        return self


Action = Annotated[
    NewProject
    | EditProject
    | Status
    | NewAgent
    | Runtime
    | Assignment
    | Move
    | JobAction
    | Plan
    | Learn
    | gh.IssueChange
    | sprints.Sprint,
    Field(discriminator="op"),
]


class Proposal(Strict):
    summary: Annotated[str, Field(min_length=1, max_length=180)]
    actions: list[Action] = Field(min_length=1, max_length=12)


class Draft(Strict):
    leader: Name
    proposal: Proposal


class Review(Strict):
    version: int = Field(ge=1)
    action: Literal["revise", "approve", "reject"]
    proposal: Proposal | None = None


@lru_cache
def catalog():
    """Use the same schema published in the Captain API's OpenAPI definition."""
    schema = Proposal.model_json_schema()
    ops = {}
    for op, path in schema["properties"]["actions"]["items"]["discriminator"][
        "mapping"
    ].items():
        item = schema["$defs"][path.rsplit("/", 1)[-1]]
        args = {}
        for key, shape in item["properties"].items():
            if key == "op":
                continue
            info = shape.get("anyOf", [shape])[0]
            args[key] = dict(required=key in item["required"], type=info["type"])
            for field in ("enum", "maxLength", "maxItems"):
                if field in info:
                    args[key][field] = info[field]
        ops[op] = args
    return ops


def book(s):
    return s.setdefault("_leadership", {"reviews": {}, "lessons": {}})


def leader(s, actor, scope=""):
    a = require_entry(s["agents"], actor)
    check(a["enabled"] and a["role"] == "Leader", "An enabled Leader is required.")
    if scope:
        p = require_entry(s["projects"], scope)
        check(
            p["lead"] == actor and p["status"] != "archived",
            "Project leadership changed.",
        )
    return a


def learned(s, project=""):
    return [
        dict(scope=x["scope"], text=x["text"])
        for x in s.get("_leadership", {}).get("lessons", {}).values()
        if not x.get("retired") and (not x["project"] or x["project"] == project)
    ]


def pick(obj, fields):
    return {k: obj[k] for k in fields.split() if k in obj}


def availability(a):
    c = a.get("control", {})
    return dict(
        **pick(a, "id name role skills runtime model level enabled"),
        online=time.time() - a.get("seen", 0) < 35,
        mode=c.get("mode", "unmanaged"),
        available_runtimes=list(c.get("catalog", {})),
        approved_models={k: v["models"] for k, v in c.get("catalog", {}).items()},
    )


def briefing(s, actor, project):
    """Fresh facts only. Never send the workspace, bindings or other conversations."""
    from . import settings_files,specialists
    pid = project["id"] if project else ""
    leader(s, actor, pid)
    projects = (
        [project]
        if project
        else [p for p in s["projects"].values() if p["lead"] == actor]
    )
    ids = {p["id"] for p in projects}
    jobs = [j for j in s["jobs"].values() if j["project"] in ids]
    facts = []
    for p in projects:
        row = pick(p, "id name priority status team")
        row["you_lead"] = True
        if project:
            row.update(pick(p, "goal rules notes repo"))
        row["assignments"] = {
            status: sum(j["state"] == status and j["project"] == p["id"] for j in jobs)
            for status in ("queued", "running", "attention", "done", "closed")
        }
        facts.append(row)

    def job(j):
        info = pick(j, "id project agent state attempt")
        if project:
            info["task"] = j["task"][:350]
            info["result"] = j.get("result", "")[:600]
        return info

    reviews = s.get("_leadership", {}).get("reviews", {}).values()
    ops = dict(catalog())
    if project or not gh.enabled:
        ops.pop("github_sprint", None)
    if not gh.enabled or (project and not project.get("repo")):
        ops.pop("github_issue", None)
    if project:
        for op in ("create_project", "create_agent", "runtime"):
            ops.pop(op)
    return dict(
        workspace_specialists=dict(specialists.ROLES),
        primary_leader=primary(s),
        advisory_roles=settings_files.options()["advisory_roles"],
        operations=ops,
        leader=actor,
        scope=pid or "workspace",
        projects=facts,
        agents=[
            availability(model.agent_choices(s, a))
            for a in s["agents"].values()
            if not project or a["id"] in project["team"]
        ],
        jobs=[
            job(j)
            for j in sorted(
                jobs, key=lambda j: (j["state"] in ("closed", "done"), -j["created"])
            )[:40]
        ],
        jobs_total=len(jobs),
        learned=learned(s, pid),
        recent_reviews=[
            pick(r, "id summary status")
            for r in reviews
            if r["leader"] == actor and r["scope"] == pid
        ][-8:],
    )


def find(table, value):
    if value in table:
        return table[value]
    matches = [r for r in table.values() if r["name"].casefold() == value.casefold()]
    check(len(matches) == 1, "Select one existing entry by exact name or ID.")
    return matches[0]


def resolve_project(s, actor, scope, ref):
    p = find(s["projects"], ref)
    check(
        (actor in p["team"] and scope==p["id"]) if scope else p["lead"]==actor,
        "Outside the proposal's project scope.",
    )
    check(p["status"] != "archived", "Archived projects cannot be changed here.")
    return p


def unique(table, name, skip=""):
    check(
        not any(
            i != skip and x["name"].casefold() == name.casefold()
            for i, x in table.items()
        ),
        "This name is already in use.",
    )


def runtime_state(a):
    c = a.get("control", {})
    return dict(
        **pick(a, "role name enabled runtime model level"),
        mode=c.get("mode", "unmanaged"),
        revision=c.get("revision", ""),
    )


def execute(s, actor, scope, actions):
    """Validate and apply inside one Store transaction or on a detached preview."""
    from . import conversations

    from v2.tool_policy import check_grant
    project = require_entry(s["projects"],scope) if scope else None
    check(s["agents"].get(actor,{}).get("enabled") and
          (not project or actor in project["team"] and project["status"]!="archived"),
          "Check the current proposal author and project.")
    check_grant(s,project,actor,"propose_change")
    A, P, J = s["agents"], s["projects"], s["jobs"]
    effects = []
    results = []
    fresh = {}

    def ref(x):
        return fresh.get(x, x)

    def record(op, target, before, after, warning="", binding=None):
        effects.append(
            dict(
                op=op,
                target=target,
                before=before,
                after=after,
                warning=warning,
                binding=binding,
            )
        )

    def member(value):
        a = find(A, value)
        check(a["enabled"], "Choose an enabled agent.")
        return a

    def project_fields(p):
        return dict(
            **pick(p, "name goal repo notes rules priority status"),
            team=[A[i]["name"] for i in p["team"]],
        )

    for raw in actions:
        d = raw.copy()
        op = d.pop("op")
        p = (
            resolve_project(s, actor, scope, d.pop("project"))
            if "project" in d
            else None
        )
        if op in ("create_project", "create_agent", "runtime"):
            check(not scope, "Use a general private conversation for workspace setup.")
        if op == "github_sprint":
            check(
                gh.enabled and not scope and len(actions) == 1,
                "Use a separate private workspace review for a sprint.",
            )
            record(
                op,
                sprints.REPO + " · " + sprints.BRANCH,
                dict(head=d["head"]),
                dict(
                    action="Restore source" if d["restore"] else "Publish sprint",
                    message=d["message"],
                    restore=d["restore"],
                    tree=d["tree"],
                ),
                "Public GitHub branch. This creates one commit and triggers a DEE review for linked active projects. Deployment is separate.",
            )
        elif op == "github_issue":
            check(
                gh.enabled and len(actions) == 1, "Review each GitHub write separately."
            )
            if scope:
                check(
                    gh.repository(s["projects"][scope]["repo"]).lower()
                    == d["repository"].lower(),
                    "Use the repository linked to this project.",
                )
            placement = {}
            if d.get("work_project"):
                from . import governance
                target_project = P.get(d["work_project"])
                check(target_project and target_project["status"] == "active"
                      and (not scope or scope == target_project["id"])
                      and target_project["lead"] == actor
                      and governance.project_repo(target_project) == d["repository"].casefold(),
                      "Check the selected project and its Leader.")
                if d["work_stage"] == "Current":
                    ss = governance.sprint(s, target_project["id"])
                    check(ss["current"] == d["work_sprint"] and ss["state"] in ("Idle", "Active")
                          and not governance.book(s)["paused"], "Check the current sprint before starting.")
                placement = dict(stage=d["work_stage"], project=target_project["name"])
                if d["work_stage"] == "Current":
                    placement["starts"] = "Add to this sprint now" if ss["current"] else "Start a sprint now"
            target = d["repository"] + (" #" + d["number"] if d["number"] else "")
            record(
                op,
                target,
                dict(updated=d["updated"]) if d["updated"] else {},
                dict(action=d["action"], **gh.payload(d), **placement),
                "This will be sent to GitHub under your connected account. Public repositories are visible to everyone.",
                target,
            )
        elif op == "create_agent":
            unique(A, d["name"])
            check(
                d["runtime"] != "Host inventory" or d["role"] == "System administrator",
                "Inventory requires an administrator.",
            )
            record(
                op,
                d["name"],
                {},
                d,
                "Creates an unpaired identity. Pairing remains a Captain action.",
            )
            aid = model.dispatch(s, None, "agent", d)["id"]
            fresh[aid] = "new agent " + d["name"]
            results.append(dict(agent=aid))
        elif op in ("create_project", "edit_project"):
            previous = project_fields(p) if p else {}
            if "name" in d:
                unique(P, d["name"], p["id"] if p else "")
            final = {**previous, **d}
            final.pop("status", None)
            if "team" in d:
                final["team"] = list(
                    dict.fromkeys([actor] + [member(v)["id"] for v in d["team"]])
                )
            else:
                final["team"] = p["team"]
            final.update(lead=actor, start=False)
            if p:
                final["id"] = p["id"]
            pid = model.dispatch(s, None, "edit" if p else "project", final)["id"]
            if not p:
                fresh[pid] = "new project " + P[pid]["name"]
            updated = project_fields(P[pid])
            changed = [k for k, v in updated.items() if previous.get(k) != v]
            check(changed, "No project fields would change.")
            record(
                op,
                P[pid]["name"],
                {k: previous[k] for k in changed if k in previous},
                {k: updated[k] for k in changed},
                "No work starts from this step." if not p else "",
                [ref(pid), [ref(i) for i in final["team"]]],
            )
            results.append(dict(project=pid))
        elif op == "project_status":
            check(d["status"] != p["status"], "The project already has this status.")
            record(
                op,
                p["name"],
                dict(status=p["status"]),
                d,
                "Previously queued work can start."
                if d["status"] == "active"
                else "Already running jobs can finish.",
                ref(p["id"]),
            )
            model.dispatch(s, None, "status", dict(project=p["id"], **d))
        elif op == "runtime":
            a = member(d.pop("agent"))
            check(
                a["runtime"] != "Host inventory" and a.get("control"),
                "Only managed CLI agents support runtime changes.",
            )
            if d["action"] != "apply":
                check(
                    not any(d.get(k) for k in ("model", "runtime", "level")),
                    "Use Apply for model changes.",
                )
            before = runtime_state(a)
            model.dispatch(s, None, "control", dict(id=a["id"], **d))
            after = runtime_state(a)
            for obj in (before, after):
                obj.pop("revision", None)
            record(
                op,
                a["name"],
                before,
                dict(action=d["action"], **after),
                "Changes the worker runtime. Starting or restarting may resume queued work and incur usage.",
                a["id"],
            )
        elif op in ("assign", "reassign", "retry", "close"):
            pid = p["id"]
            if op != "close":
                check(
                    p["status"] == "active",
                    "Resume the project before scheduling work.",
                )
            if op == "assign":
                a = member(d["agent"])
                check(
                    a["id"] == p["lead"],
                    "Create assignments through the project Leader.",
                )
                record(
                    op,
                    p["name"],
                    {},
                    dict(agent=a["name"], task=d["task"]),
                    "Queues work immediately. Model usage may apply.",
                    [ref(pid), ref(a["id"]), runtime_state(a)],
                )
                out = conversations.owner(
                    s, "direct", dict(project=pid, agent=a["id"], text=d["task"])
                )
                results.append(dict(job=out["id"]))
            else:
                j = require_entry(J, d["job"])
                check(j["project"] == pid, "Job belongs to another project.")
                conversations.governance.guard_job(s,op,dict(id=j["id"],agent=d.get("agent")))
                before = dict(
                    job=j["id"],
                    agent=A[j["agent"]]["name"],
                    task=j["task"],
                    state=j["state"],
                )
                if op == "reassign":
                    a = member(d["agent"])
                    model.dispatch(s, None, op, dict(id=j["id"], agent=a["id"]))
                else:
                    model.dispatch(s, None, op, dict(id=j["id"]))
                record(
                    op,
                    p["name"],
                    before,
                    dict(agent=A[j["agent"]]["name"], state=j["state"]),
                    "Queued work may start immediately." if op != "close" else "",
                    [ref(pid), j["attempt"], j["agent"]],
                )
        elif op in ("milestone", "decision", "note"):
            record(
                op,
                p["name"],
                {},
                d,
                "A milestone still needs separate Roadmap approval."
                if op == "milestone"
                else "Visible to this project.",
                ref(p["id"]),
            )
            if op == "milestone":
                conversations.propose(s, p, d["text"], actor)
            elif op == "decision":
                conversations.owner(s, "decision", dict(project=p["id"], **d))
            else:
                model.dispatch(s, None, "message", dict(project=p["id"], **d))
        elif op == "learn":
            lessons = book(s)["lessons"]
            check(
                bool(p) == (d["scope"] == "project"),
                "Specify the project for a project lesson.",
            )
            check(
                not scope or (p and p["id"] == scope),
                "A project conversation can only teach that project.",
            )
            pid = p["id"] if p else ""
            active = [
                x
                for x in lessons.values()
                if not x.get("retired") and x["project"] == pid
            ]
            check(len(active) < 30, "Retire an older lesson before adding another.")
            check(
                not any(x["text"].casefold() == d["text"].casefold() for x in active),
                "This lesson already exists.",
            )
            record(
                op,
                p["name"] if p else "All Leaders",
                {},
                d,
                "Saved guidance for future Leader conversations and assigned work.",
                ref(pid),
            )
            lid = uid()
            lessons[lid] = dict(id=lid, project=pid, leader=actor, at=time.time(), **d)
            results.append(dict(lesson=lid))
        else:
            raise ValueError("Unsupported operation.")
    return effects, results


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def preview(s, actor, scope, proposal):
    """Record the actual affected values, not volatile heartbeats or generated keys."""
    data = proposal.model_dump(exclude_none=True)
    check(
        len(json.dumps(data, ensure_ascii=False).encode()) <= 24000,
        "Split this request into smaller proposals.",
    )
    actions = data["actions"]
    runtime_targets = set()
    for d in actions:
        if d["op"] == "runtime":
            aid = find(s["agents"], d["agent"])["id"]
            check(
                aid not in runtime_targets,
                "Review one runtime change per agent at a time.",
            )
            runtime_targets.add(aid)
    if runtime_targets:
        check(
            not any(d["op"] in ("assign", "retry", "reassign") for d in actions),
            "Review runtime changes separately from scheduling.",
        )
    effects, _ = execute(copy.deepcopy(s), actor, scope, actions)
    # Include the pre-change role and routing revision in the approval precondition.
    context = [runtime_state(s["agents"][i]) for i in sorted({actor} | runtime_targets)]
    # Bind execution to the reviewed project configuration and the recipients that
    # can receive work. Ignore frequent heartbeats, which are not configuration.
    project_ids = {
        p["id"]
        for p in s["projects"].values()
        for d in actions
        if d.get("project")
        and d["project"].casefold() in (p["name"].casefold(), p["id"])
    }
    project_ids.update(d["work_project"] for d in actions if d.get("work_project"))
    if scope:
        project_ids.add(scope)
    project_state = [
        pick(
            s["projects"][pid],
            "id name lead team goal repo rules notes priority status",
        )
        for pid in sorted(project_ids)
    ]
    affected = {i for pid in project_ids for i in s["projects"][pid]["team"]}
    for d in actions:
        if "agent" in d:
            affected.update(
                a["id"]
                for a in s["agents"].values()
                if d["agent"].casefold() in (a["id"], a["name"].casefold())
            )
        for name in d.get("team", []):
            affected.update(
                a["id"]
                for a in s["agents"].values()
                if name.casefold() in (a["id"], a["name"].casefold())
            )
    recipients = {i: runtime_state(s["agents"][i]) for i in affected}
    queued = [
        pick(j, "id agent project state attempt")
        for j in s["jobs"].values()
        if j["state"] in ("queued", "running", "attention")
        and (j["project"] in project_ids or j["agent"] in runtime_targets)
    ]
    fingerprint = digest([data, effects, context, project_state, recipients, queued])
    for e in effects:
        e.pop("binding", None)
    check(
        len(json.dumps(effects).encode()) <= 110000,
        "Split this request into smaller proposals.",
    )
    return dict(**data, effects=effects, fingerprint=fingerprint)


def clean(r):
    return {k: v for k, v in r.items() if k not in ("fingerprint", "history")}


def short(r):
    return pick(r, "id summary leader scope source status version at updated")


def submit(s, actor, scope, source, proposal):
    reviews = book(s)["reviews"]
    check(
        sum(r["status"] == "Pending" for r in reviews.values()) < 60,
        "Review pending proposals first.",
    )
    result = preview(s, actor, scope, proposal)
    rid = uid()
    now = time.time()
    reviews[rid] = dict(
        id=rid,
        leader=actor,
        scope=scope,
        source=source,
        at=now,
        updated=now,
        version=1,
        status="Pending",
        history=[],
        **result,
    )
    event(s, "Leader proposal ready for Captain review", scope, actor, "planning")
    return rid


def from_chat(s, actor, room, p, request, raw):
    kind = room.split(".")[0]
    check(
        kind in ("dm", "plan") and request["author"] == "captain",
        "Use a private Captain conversation.",
    )
    check(
        request.get("leader_offer") is True,
        "This reply was not authorized to draft changes.",
    )
    try:
        proposal = Proposal.model_validate(raw)
    except ValidationError as exc:
        raise ValueError("Check the proposal fields and supported actions.") from exc
    return submit(s, actor, p["id"] if p else "", "Chat", proposal)


def primary(s):
    """Keep the default independent of project leadership and chat recency."""
    candidates = [
        a["id"] for a in s["agents"].values() if a["enabled"] and a["role"] == "Leader"
    ]
    saved = s.get("_leadership", {}).get("primary")
    return saved if saved in candidates else next(iter(candidates), "")


def dashboard(s):
    b = s.get("_leadership", {})
    records = list(b.get("reviews", {}).values())
    pending = [short(r) for r in records if r["status"] == "Pending"]
    recent = sorted(
        (short(r) for r in records if r["status"] != "Pending"),
        key=lambda r: r["updated"],
        reverse=True,
    )[:30]
    lessons = [
        dict(**pick(x, "id project scope leader at"), preview=x["text"][:150])
        for x in b.get("lessons", {}).values()
        if not x.get("retired")
    ]
    return dict(
        primary=primary(s), pending=pending[::-1], recent=recent, lessons=lessons
    )


def captain(s, op, d):
    b = book(s)
    if op == "leader_primary":
        selected = leader(s, d["id"])
        b["primary"] = selected["id"]
        return dict(primary=selected["id"])
    if op == "leader_draft":
        dto = Draft.model_validate(d)
        return clean(b["reviews"][submit(s, dto.leader, "", "Captain", dto.proposal)])
    if op == "leader_lesson":
        x = require_entry(b["lessons"], d["id"])
        check(not x.get("retired"), "Lesson already retired.")
        if d.get("retire"):
            x["retired"] = time.time()
            event(
                s,
                "Captain retired approved guidance",
                x["project"],
                x["leader"],
                "planning",
            )
        return x
    r = require_entry(b["reviews"], d["id"])
    if op == "leader_delivery":
        check(
            r["status"] == "Sending" and r["version"] == d["version"],
            "Delivery is no longer active.",
        )
        r.update(
            status="Applied" if d.get("receipt") else "Check GitHub",
            results=[d["receipt"]] if d.get("receipt") else [],
            updated=time.time(),
        )
        event(
            s,
            "GitHub delivery " + r["status"],
            r["scope"],
            r["leader"],
            "planning",
        )
        return clean(r)
    if op == "leader_read":
        return dict(
            **clean(r),
            revisions=[
                pick(x, "version summary updated actions") for x in r["history"]
            ],
        )
    if op != "leader_review":
        raise ValueError("Unknown operation.")
    review = Review.model_validate(d["review"])
    check(
        r["status"] == "Pending" and review.version == r["version"],
        "Already reviewed or changed. Reload the proposal.",
    )
    actor = r["leader"]
    scope = r["scope"]
    check(
        (review.action == "revise") == bool(review.proposal),
        "Save changes before approval.",
    )
    if review.action == "reject":
        r["status"] = "Rejected"
    elif review.action == "revise":
        check(len(r["history"]) < 30, "Reject this request and create a new one.")
        updated = preview(s, actor, scope, review.proposal)
        r["history"].append(pick(r, "version summary updated actions"))
        r.update(**updated, edited=True)
    else:
        proposal = Proposal.model_validate(pick(r, "summary actions"))
        check(
            preview(s, actor, scope, proposal)["fingerprint"] == r["fingerprint"],
            "Workspace changed. Use Modify and save to review current values.",
        )
        # Model.Store holds BEGIN IMMEDIATE through validation, effects, audit and receipt.
        _, results = execute(s, actor, scope, r["actions"])
        external = r["actions"][0]["op"] in ("github_issue", "github_sprint")
        check(
            not external or d.get("remote_checked") == digest(r["actions"]),
            "Review GitHub state before sending.",
        )
        r.update(status="Sending" if external else "Applied", results=results)
    r.update(version=r["version"] + 1, updated=time.time(), reviewed_by=d["owner"])
    verb = {
        "revise": "revised",
        "approve": "approved for GitHub"
        if r["status"] == "Sending"
        else "approved and applied",
        "reject": "rejected",
    }[review.action]
    event(s, "Captain " + verb + " proposal " + r["id"], scope, actor, "planning")
    return clean(r)


def mount(api, store, auth):
    from fastapi import Depends

    gh.mount(api)
    sprints.mount(api, store)

    @api.put("/leader/primary/{agent}")
    def set_primary(agent: str):
        return store.run("leader_primary", dict(id=agent))

    @api.get("/leader/catalog")
    def operations():
        return catalog()

    @api.post("/leader/reviews", status_code=201)
    def create(d: Draft):
        return store.run("leader_draft", d.model_dump(exclude_none=True))

    @api.get("/leader/reviews/{rid}")
    def read(rid: str):
        return store.run("leader_read", dict(id=rid))

    @api.put("/leader/reviews/{rid}")
    def decide(rid: str, d: Review, owner=Depends(auth)):
        req = dict(id=rid, review=d.model_dump(exclude_none=True), owner=owner)
        if d.action == "approve":
            row = store.run("leader_read", dict(id=rid))
            check(
                row["status"] == "Pending" and row["version"] == d.version,
                "Reload this review.",
            )
            action = row["actions"][0]
            if action["op"] in ("github_issue", "github_sprint"):
                if action["op"] == "github_sprint":
                    sprints.validate(action)
                else:
                    gh.validate_remote(action)
                req["remote_checked"] = digest(row["actions"])
        saved = store.run("leader_review", req)
        if saved["status"] != "Sending":
            return saved
        # Commit the reservation before contacting GitHub. Never replay an uncertain write.
        try:
            change = saved["actions"][0]
            receipt = (
                sprints.deliver(change)
                if change["op"] == "github_sprint"
                else gh.send(change)
            )
        except (ValueError, KeyError, TypeError):
            receipt = None
        result = store.run(
            "leader_delivery", dict(id=rid, version=saved["version"], receipt=receipt)
        )
        if receipt and change.get("work_stage") in ("Current", "Next sprint"):
            # The external write is final. A scheduling failure must never retry creation.
            from . import issue_work
            try:
                issue_work.place_created(store, saved["leader"], change, receipt)
            except (ValueError, KeyError, TypeError, OSError, TimeoutError):
                result["placement_error"] = "Issue created. Check Work before moving it. Do not create it again."
        return result

    @api.get("/leader/lessons/{lid}")
    def lesson(lid: str):
        return store.run("leader_lesson", dict(id=lid))

    @api.delete("/leader/lessons/{lid}")
    def retire(lid: str):
        return store.run("leader_lesson", dict(id=lid, retire=True))
