"""GitHub is authoritative. The AI Box uses its own authenticated gh session."""

import json
import re
import subprocess
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from model import check

OWNER = "jmiedreich-ux"
enabled = False


def repository(value):
    name = (
        value.strip()
        .rstrip("/")
        .removeprefix("https://github.com/")
        .removesuffix(".git")
    )
    if "/" in name:
        account, name = name.split("/", 1)
        check(
            account.casefold() == OWNER.casefold(), "Choose an owned GitHub repository."
        )
    check(
        re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name) and name not in (".", ".."),
        "Use a GitHub repository name.",
    )
    return OWNER + "/" + name


def api(path, method="GET", data=None):
    check(enabled, "GitHub is unavailable on this hub.")
    cmd = ["/usr/bin/gh", "api", "--hostname", "github.com", "--method", method, path]
    if data is not None:
        cmd += ["--input", "-"]
    try:
        r = subprocess.run(
            cmd,
            input=json.dumps(data).encode() if data is not None else b"",
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=9,
            cwd="/",
        )
        if r.returncode:
            raise ValueError(
                "GitHub could not complete the request. Refresh and check access."
            )
        return json.loads(r.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        raise ValueError(
            "GitHub did not confirm the request. Check GitHub before retrying."
        ) from e


def repos():
    rows = api("user/repos?affiliation=owner&per_page=100&sort=pushed")
    return [
        dict(
            name=r["name"],
            branch=r["default_branch"],
            private=r["private"],
            issues=r["has_issues"],
            archived=r["archived"],
            pushed=r["pushed_at"],
        )
        for r in rows
        if r["owner"]["login"].casefold() == OWNER.casefold()
    ]


def info(repo):
    path = "repos/" + repository(repo)
    r = api(path)
    check(
        r["full_name"].casefold() == repository(repo).casefold(),
        "Repository moved. Refresh the repository list.",
    )
    commit = None
    if r["size"] or r["pushed_at"]:
        try:
            items = api(path + "/commits?per_page=1")
            if items:
                commit = dict(
                    sha=items[0]["sha"],
                    title=items[0]["commit"]["message"].split("\n")[0][:240],
                    at=items[0]["commit"]["committer"]["date"],
                )
        except ValueError:
            pass
    return dict(
        name=r["name"],
        branch=r["default_branch"],
        private=r["private"],
        archived=r["archived"],
        issues=r["has_issues"],
        commit=commit,
    )


def issue(x, detail=False):
    check("pull_request" not in x, "This number belongs to a pull request.")
    return dict(
        number=x["number"],
        title=x["title"],
        state=x["state"],
        updated=x["updated_at"],
        labels=[v["name"] for v in x["labels"]],
        assignees=[user["login"] for user in x.get("assignees", [])],
        **(dict(body=x.get("body") or "") if detail else {}),
    )


def issue_page(repo, state, page):
    check(
        state in ("open", "closed") and 1 <= page <= 10000, "Select a valid issue page."
    )
    return api(
        "repos/"
        + repository(repo)
        + f"/issues?state={state}&sort=updated&per_page=50&page={page}"
    )


def issues(repo, state="open", page=1):
    rows = issue_page(repo, state, page)
    return dict(
        items=[issue(x) for x in rows if "pull_request" not in x], more=len(rows) == 50
    )


def detail(repo, number):
    check(
        str(number).isascii() and str(number).isdigit() and 0 < int(number) < 10**10,
        "Use an issue number.",
    )
    return issue(api("repos/" + repository(repo) + "/issues/" + str(number)), True)


class IssueChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal["github_issue"]
    work_project: str | None = Field(default=None, max_length=100)
    work_stage: Literal["Backlog", "Next sprint", "Current"] | None = None
    work_sprint: str | None = Field(default=None, max_length=100)
    repository: str = Field(min_length=1, max_length=160)
    action: Literal["create", "edit", "close", "reopen"]
    number: str = Field("", pattern=r"^(?:[1-9][0-9]{0,9})?$")
    title: str = Field("", max_length=256)
    body: str = Field("", max_length=12000)
    updated: str = Field("", max_length=32)

    @model_validator(mode="after")
    def valid(self):
        self.repository = repository(self.repository)
        if any(v is not None for v in (self.work_project, self.work_stage, self.work_sprint)):
            check(self.action == "create" and self.work_project and self.work_stage
                  and self.work_sprint is not None, "Choose an issue stage and project.")
        if self.action == "create":
            check(
                not self.number and not self.updated and self.title.strip(),
                "Provide a new title.",
            )
        else:
            check(self.number and self.updated, "Select a current GitHub issue.")
            if self.action == "edit":
                check(
                    self.title.strip() or self.body.strip(),
                    "Specify the title or description to update.",
                )
            else:
                check(
                    not self.title and not self.body, "Review state changes separately."
                )
        return self


def payload(d):
    if d["action"] in ("close", "reopen"):
        return {"state": "closed" if d["action"] == "close" else "open"}
    return {k: d[k] for k in ("title", "body") if d[k].strip()}


def validate_remote(d):
    repo = repository(d["repository"])
    check(
        api("user")["login"].casefold() == OWNER.casefold(),
        "Connected account changed.",
    )
    meta = api("repos/" + repo)
    check(
        meta["full_name"].casefold() == repo.casefold()
        and not meta["archived"]
        and meta["has_issues"],
        "Check repository name and issue settings.",
    )
    if d["number"]:
        current = detail(repo, d["number"])
        check(
            current["updated"] == d["updated"],
            "Issue changed on GitHub. Refresh it before trying again.",
        )
        check(
            any(current[k] != v for k, v in payload(d).items()),
            "GitHub already has these values.",
        )


def send(d):
    repo = repository(d["repository"])
    path = "repos/" + repo + "/issues"
    number = d["number"]
    values = payload(d)
    result = issue(
        api(
            path + ("/" + number if number else ""),
            "PATCH" if number else "POST",
            values,
        ),
        True,
    )
    check(
        all(result[k] == v for k, v in values.items())
        and (not number or str(result["number"]) == number),
        "Check the resulting issue on GitHub.",
    )
    return dict(
        repository=repo,
        number=result["number"],
        state=result["state"],
        updated=result["updated"],
    )


def enrich(context, request):
    """Resolve an explicit read from an agent with an existing private API grant."""
    m=context.get("maestro")
    if not enabled or not m or "github_issue" not in m["operations"] or not isinstance(request,dict):
        return
    try:
        names=repos()
        if m["scope"]!="workspace":
            linked=repository(m["projects"][0]["repo"])
            names=[r for r in names if repository(r["name"]).casefold()==linked.casefold()]
        result=m["github"]=dict(repositories=[r["name"] for r in names])
        target=request.get("repository","")
        if not target and m["scope"]!="workspace" and len(names)==1:
            target=names[0]["name"]
        repo=next((r["name"] for r in names if isinstance(target,str) and r["name"].casefold()==target.casefold()),None)
        if not repo:
            return
        result["repository"]=info(repo)
        if request.get("sprint") is True and repo.casefold()=="maestro" and "github_sprint" in m["operations"]:
            from . import sprints
            result["network_sprint"]=dict(**sprints.plan(),branch=sprints.BRANCH)
        number=request.get("issue")
        if type(number)==int and number>0:
            row=detail(repo,str(number))
            result["issue"]=dict(row,body=row["body"][:3000])
        elif request.get("state") in ("open","closed"):
            result.update(issues(repo,request["state"]))
    except ValueError as exc:
        m["github"]=dict(unavailable=str(exc))


def mount(api_router):
    @api_router.get("/github/repos")
    def listing():
        return repos()

    @api_router.get("/github/repos/{repo}")
    def metadata(repo: str):
        return info(repo)

    @api_router.get("/github/repos/{repo}/issues/{state}/{page}")
    def page_of_issues(repo: str, state: str, page: int):
        return issues(repo, state, page)

    @api_router.get("/github/repos/{repo}/issues/{number}")
    def one(repo: str, number: int):
        return detail(repo, number)
