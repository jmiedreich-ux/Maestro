"""Plan existing GitHub issues. GitHub reads happen outside the workspace transaction."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import re
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from model import check, field, uid
from . import github_link as gh, governance as work, leader_session, topics

QUEUES = ("Backlog", "Next sprint")
CURRENT = "Current sprint"


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Selection(Request):
    number: int = Field(gt=0, lt=10**10)
    updated: str = Field(min_length=1, max_length=40)
    assignment: str = Field("", max_length=100)


class Customize(Request):
    task: str = Field(min_length=1, max_length=5000)
    room: str = Field(max_length=240)
    paths: list[str] = Field(default_factory=list)
    route: dict = Field(default_factory=dict)


class Schedule(Request):
    project: str
    repository: str = Field(max_length=200)
    plan_version: str
    page: int = Field(default=0, ge=0, le=10000)
    issues: list[Selection] = Field(min_length=1, max_length=50)
    when: Literal["Backlog", "Next sprint", "Current sprint", "Start now", "Independent"]
    custom: Customize | None = None
    work_owner: str | None = Field(default=None, max_length=100)


class Undo(Request):
    project: str
    token: str


def linked(s, pid, repo, number):
    link = re.compile(re.escape(f"github.com/{repo}/issues/{number}") + r"(?=$|[\s#?)])", re.I)
    candidates = [x for x in work.book(s)["plans"].values() if x["project"] == pid
                  and x["state"] != "Completed" and (
                      (x.get("source_issue") == number and x.get("source_repo") == repo)
                      or (not x.get("source_issue") and link.search(x["task"])))]
    check(len(candidates) <= 1, f"More than one assignment links to #{number}. Check Work first.")
    return candidates[0] if candidates else None


def validate(s, d):
    p = s["projects"].get(d["project"])
    check(p and p["status"] == "active" and p.get("repo"), "Choose an active project with a repository.")
    pid, repo = p["id"], work.project_repo(p)
    check(repo == gh.repository(d["repository"]).casefold(), "The project repository changed. Refresh Issues.")
    check(d["plan_version"] == work.plan_version(s, pid), "Work changed. Refresh and choose the issues again.")
    if "expected_leader" in d:
        check(p["lead"] == d["expected_leader"] and (d["when"] in QUEUES or
              work.sprint(s, pid)["current"] == d["expected_sprint"]), "The sprint or Leader changed.")
    items, dest = d["issues"], d["when"]
    check(len({x["number"] for x in items}) == len(items), "Choose each issue once.")
    check(len(items) == 1 or (d["page"] and not d["custom"]), "Select issues on the same page.")

    assigned = [v["assignment"] for v in items if v["assignment"]]
    check(len(set(assigned)) == len(assigned), "These issues share an assignment. Review it in Work first.")
    ss = work.book(s)["sprints"].get(pid, {})
    if dest == CURRENT:
        check(ss.get("current") and ss["state"] == "Active", "No open sprint can take work. Choose Next sprint.")
    if dest == "Independent":
        check(ss.get("current") and ss["state"] in ("Paused","Stopped"),"Sprint changed. Refresh Work.")
    if dest == "Start now":
        check(d["custom"] and not ss.get("current"), "Check the current sprint first.")
    if dest not in QUEUES:
        check(not work.book(s)["paused"], "Resume the workspace before starting work.")
    for item in items:
        n = item["number"]
        x = linked(s, pid, repo, n)
        check((x["id"] if x else "") == item["assignment"], f"Work for #{n} changed. Refresh Issues.")
        check(not x or x["state"] in QUEUES, f"#{n} has started. Open it in Work.")
    return repo


def references(repo, item):
    """Retain attributable GitHub material separately from Captain instructions."""
    n = item["number"]
    url = f"https://github.com/{repo}/issues/{n}"
    parts = [item.get("body") or ""]
    count = item.get("comments", 0)
    if count:
        comments = gh.api(f"repos/{repo}/issues/{n}/comments?per_page=100")
        check(len(comments) == min(count, 100), f"Comments on #{n} changed. Refresh Issues.")
        for c in comments:
            user = (c.get("user") or {}).get("login") or "Former contributor"
            parts.append(f"Comment by @{user}\n{c.get('body') or ''}")
    text = "\n\n".join(filter(None, parts))
    if len(text) > 16000 or count > 100:
        text = text[:16000] + "\n\nFull discussion continues on GitHub · " + url
    from .issue_sync import scope
    return dict(number=n, title=item["title"], text=text, updated=item["updated_at"],
                github_id=item["id"], scope=scope(item))


def read_issues(repo, d):
    meta = gh.api("repos/" + repo)
    check(meta["full_name"].casefold() == repo and meta["has_issues"] and not meta["archived"],
          "Check that GitHub Issues is available for this project.")
    if d["page"]:
        rows = gh.issue_page(repo, "open", d["page"])
    else:
        rows = [gh.api("repos/" + repo + "/issues/" + str(d["issues"][0]["number"]))]
    available = {i["number"]: i for i in rows if "pull_request" not in i and i["state"] == "open"
                 and i["repository_url"].casefold() == "https://api.github.com/repos/" + repo}
    chosen = []
    for item in d["issues"]:
        n = item["number"]
        check(n in available and available[n]["updated_at"] == item["updated"],
              f"#{n} moved, changed or closed on GitHub. Refresh Issues. Nothing was scheduled.")
        chosen.append(available[n])
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda issue: references(repo, issue), chosen))


def signature(x):
    return sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()


def schedule(s, d, issues):
    repo = validate(s, d)
    pid, dest, custom = d["project"], d["when"], d["custom"]
    p, b = s["projects"][pid], work.book(s)
    before, jobs = {}, set(s["jobs"])
    order = [x["id"] for x in work.planned(s, pid, dest)] if dest in QUEUES else []
    ranks = {k: b["plans"][k].get("queue_rank") for k in order}
    for item, src in zip(d["issues"], issues, strict=True):
        n = item["number"]
        check(n == src["number"] and item["updated"] == src["updated"], "Refresh the GitHub selection.")
        x = b["plans"].get(item["assignment"])
        if x and x["state"] == dest and not custom:
            continue
        if x:
            # Keep the original ID, conversation, overrides, objective and attempt history.
            before[x["id"]] = {k: x[k] for k in EDITABLE if k in x}
        else:
            x = work.plan(s, p, work.issue_objective(src["title"], repo, n),
                          dest if dest in QUEUES else "Next sprint", topics.room(pid, "general"))
            before[x["id"]] = None
        if custom:
            room = custom["room"]
            topic = topics.index(s).get(room)
            check(room == topics.room(pid, "general") or
                  (topic and topic["project"] == pid and topic["state"] != "Completed"),
                  "Choose an open conversation in this project.")
            paths = work.file_notes(custom.get("paths", []))
            if custom["route"]:
                work.allowed_route(s, s["agents"][p["lead"]], custom["route"], work.limits(s, pid))
            x.update(room=room, paths=paths, route=custom["route"],
                     task=work.issue_objective(field(custom, "task", 5000), repo, n))
        x.update(source_repo=repo, source_issue=n, issue_reference=src)
        if d.get("work_owner") is not None:
            work.set_work_owner(s, p, x, d["work_owner"])
        x["work_updated"] = time.time()
        if dest in QUEUES:
            if x["id"] not in ranks:
                order.append(x["id"])
            x["state"] = dest
        elif dest == "Start now":
            x["state"] = "Next sprint"
            work.start(s, pid, only=x["id"])
        else:
            work.launch(s, x, independent=dest=="Independent")
    check(before, "These issues are already there.")
    leader_session.dispatch_new(s, jobs)
    token = ""
    if dest in QUEUES:
        for rank, key in enumerate(order):
            b["plans"][key]["queue_rank"] = rank
        token = uid()
        b.setdefault("issue_undo", {})[pid] = dict(
            token=token, at=time.time(), ranks=ranks, version=work.plan_version(s, pid), repo=repo, before=before,
            after={key: signature(b["plans"][key]) for key in before})
    else:
        b.get("issue_undo", {}).pop(pid, None)
    work.log(s, "Issues scheduled", dest + " · " + ", ".join(
        "#" + str(b["plans"][i]["source_issue"]) for i in before), pid)
    return dict(ids=list(before), token=token, version=work.plan_version(s, pid))


EDITABLE = ("work_updated", "work_owner", "state", "queue_rank", "source_repo", "source_issue", "issue_reference",
            "room", "paths", "task", "route")


def undo(s, d):
    pid = d["project"]
    b = work.book(s)
    change = b.get("issue_undo", {}).get(pid)
    p = s["projects"].get(pid)
    check(change and change["token"] == d["token"] and time.time() - change["at"] <= 600
          and p and p["status"] == "active" and work.project_repo(p) == change["repo"]
          and work.plan_version(s, pid) == change["version"],
          "The plan changed or Undo expired. Check Work before moving these issues.")
    plans = b["plans"]
    for key, expected in change["after"].items():
        x = plans.get(key)
        check(x and x["state"] in QUEUES and not x["sprint"] and signature(x) == expected,
              "This assignment changed. Open it in Work.")
    for key, saved in change["before"].items():
        if saved is None:
            del plans[key]
        else:
            for name in EDITABLE:
                plans[key].pop(name, None)
            plans[key].update(saved)
    for key, value in change["ranks"].items():
        if value is None:
            plans[key].pop("queue_rank", None)
        else:
            plans[key]["queue_rank"] = value
    del b["issue_undo"][pid]
    work.log(s, "Issue scheduling undone", str(len(change["before"])) + " restored", pid)
    return {}


def place_created(store, actor, change, receipt):
    """Re-read and validate the newly created issue through the same scheduling path."""
    pid = change["work_project"]
    start = change["work_stage"] == "Current" and not change["work_sprint"]
    dest = ("Start now" if start else CURRENT) if change["work_stage"] == "Current" else "Next sprint"
    if change["work_stage"]=="Independent":
        dest="Independent"
    d = dict(project=pid, repository=change["repository"], page=0, when=dest,
             plan_version=store.run("ops_snapshot", {})["plan_versions"][pid],
             issues=[dict(number=receipt["number"], updated=receipt["updated"], assignment="")],
             expected_leader=actor, expected_sprint=change["work_sprint"],
             custom=dict(task=change["title"], room="channel."+pid+".general", paths=[], route={}) if start else None)
    repo = store.run("ops_issue_check", d)
    items = read_issues(repo, d)
    return store.run("ops_issue_move", dict(request=d, issues=items))


def mount(api, hub):
    @api.post("/operations/issues")
    def move(request: Schedule):
        d = request.model_dump()
        repo = hub.store.run("ops_issue_check", d)
        start = time.monotonic()
        data = read_issues(repo, d)
        # Do not submit a late change after the console's 20-second request window.
        check(time.monotonic() - start < 16, "GitHub took too long. Try a smaller selection.")
        return hub.store.run("ops_issue_move", dict(request=d, issues=data))

    @api.post("/operations/issues/undo")
    def revert(request: Undo):
        return hub.store.run("ops_issue_undo", request.model_dump())
