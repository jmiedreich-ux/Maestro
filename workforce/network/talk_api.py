from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Tidy(BaseModel):
    action: Literal["clear", "restore", "resolve", "trash", "recover"]
    message: str = ""


class CloseItem(BaseModel):
    id: str = Field(pattern=r"^[a-f0-9]{12}$")
    version: int
    tail: str


class Topic(BaseModel):
    selected: list[CloseItem] = Field(default_factory=list)

    paths: list[str] = Field(default_factory=list, max_length=24)
    action: Literal["close_many", "create", "work", "edit", "summary", "state", "flag", "resolve", "decision"]
    project: str
    id: str = ""
    message: str = ""
    state: str = ""
    text: str = ""
    title: str = ""
    objective: str = ""
    members: list[str] = Field(default_factory=list, max_length=24)
    version: int = 0


class Group(BaseModel):
    name: str
    project: str = "all"
    members: list[str] = Field(min_length=2, max_length=24)


class ReportFeedback(BaseModel):
    room: str
    message: str
    action: Literal["dismiss", "correct", "restore", "clear"]
    note: str = Field("", max_length=1200)
    version: int = Field(ge=0)


class Reminder(BaseModel):
    folder: str = ""
    action: Literal["save", "now", "done"]
    id: str = ""
    version: int = 0
    room: str = ""
    message: str = ""
    leader: str = ""
    when: str = ""
    due: float = 0
    share: bool = False


class Post(BaseModel):
    informational: bool = False
    client_id: str = Field("", pattern=r"^(?:[a-f0-9]{32})?$")
    answer_version: int | None = Field(None, strict=True, ge=1)
    text: str
    parent: str = ""
    reply_to: str = ""
    target: str = ""
    targets: list[str] = Field(default_factory=list)
    intent: Literal["Discuss", "Suggest"] = "Discuss"


class Inbox(BaseModel):
    action: Literal["read", "undo", "close", "reopen", "follow", "record", "resolve_discussion", "resume_discussion"]
    scope: Literal["room", "project", "projects", "private"] = "room"
    room: str = ""
    project: str = ""
    operation: str = Field("", max_length=64)
    tails: dict[str, str] = Field(default_factory=dict)
    selected: dict[str, int] = Field(default_factory=dict)
    message: str = ""
    follow: bool = False
    record: bool = True


FoldKey = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Fold = Annotated[list[FoldKey], Field(min_length=1, max_length=60)]


class FoldGroups(BaseModel):
    groups: list[Fold] = Field(min_length=1, max_length=12)


class Summary(BaseModel):
    scope: Literal["room", "project"]
    room: str = ""
    project: str = ""
    window: Literal["day", "week", "since", "unread"]
    since: float = 0
    operation: str = Field(min_length=12, max_length=64)


class Read(BaseModel):
    ids: list[str] = Field(max_length=1000)


class Text(BaseModel):
    text: str


class Decision(Text):
    component: str = Field("",max_length=240)
    status: Literal["Accepted","Proposed","Disputed"] = "Accepted"
    prior: str = ""
    reason: str = ""


class Revision(BaseModel):
    action: Literal["Approve", "Override", "Revise", "Withdraw", "Complete"]
    version: int
    text: str = ""
    reason: str = ""


class Direction(Text):
    agent: str = ""


class File(BaseModel):
    name: str
    body: str


def mount(api, store):
    def change(op, **d):
        return store.run(op, d)

    from .recap import Headlines, Summaries
    summaries = Summaries(store)
    headlines = Headlines(store)

    @api.post("/conversations/{room}/headlines")
    def team_headlines(room: str, d: FoldGroups):
        return headlines.read(room, d.groups)

    @api.post("/conversations/{room}/topics/{view}")
    def group_topics(room: str, view: Literal["general", "history"]):
        return headlines.topics(room, view == "history")

    @api.post("/conversations/inbox")
    def inbox(d: Inbox):
        return change("inbox", **d.model_dump())

    @api.post("/conversations/summaries")
    def summarize(d: Summary):
        return summaries.start(d.model_dump())

    @api.get("/conversations/summaries/{key}")
    def summary(key: str):
        return summaries.read(key)

    @api.delete("/conversations/summaries/{key}")
    def cancel_summary(key: str):
        return summaries.read(key, cancel=True)

    @api.post("/projects/{project}/catchup/{leader}", status_code=201)
    def catchup(project: str, leader: str):
        return change("catchup", project=project, leader=leader)

    @api.post("/report-feedback")
    def report_feedback(d: ReportFeedback):
        return change("report_feedback", **d.model_dump())

    @api.post("/deferred")
    def reminder(d: Reminder):
        return change("defer", **d.model_dump())

    @api.get("/conversations/{room}/entry/{message}")
    def entry(room: str, message: str):
        return change("entry", room=room, message=message)

    @api.get("/projects/{project}/execution/{kind}/{ident}")
    def execution(
        project: str, kind: Literal["sprint", "assignment", "review"], ident: str
    ):
        return change("execution_history", project=project, kind=kind, id=ident)

    @api.post("/conversations/{room}/tidy")
    def tidy(room: str, d: Tidy):
        return change("tidy_chat", room=room, **d.model_dump())

    @api.post("/conversations/topics")
    async def topic(d: Topic):
        result = change("topic", **d.model_dump())
        if getattr(store,"sessions",None):
            store.sessions.spawn(store.sessions.wake())
        return result

    @api.post("/conversations/groups", status_code=201)
    def group(d: Group):
        return change("group", **d.model_dump())

    @api.get("/conversations/{room}/messages")
    def messages(room: str):
        return change("history", room=room)

    @api.get("/conversations/{room}/before/{message}")
    def older(room: str, message: str):
        return change("history", room=room, before=message)

    @api.get("/conversations/{room}/feed/{view}")
    @api.get("/conversations/{room}/feed/{view}/{before}")
    def project_feed(room: str, view: Literal["discussion", "history"], before: str = ""):
        return change("history", room=room, view=view, before=before)

    @api.post("/conversations/{room}/messages", status_code=201)
    async def post(room: str, d: Post):
        import asyncio
        result = await asyncio.to_thread(change, "post", room=room, **d.model_dump())
        if getattr(store, "sessions", None) and result.get("target"):
            store.sessions.spawn(store.sessions.wake())
        return result

    @api.put("/conversations/{room}/seen")
    def seen(room: str, d: Read):
        return change("seen", room=room, **d.model_dump())

    @api.post("/conversations/{room}/messages/{message}/retry")
    async def retry(room: str, message: str):
        result = change("resend", room=room, id=message)
        if getattr(store, "sessions", None):
            store.sessions.spawn(store.sessions.wake())
        return result

    @api.delete("/conversations/{room}/messages/{message}/request")
    def cancel(room: str, message: str):
        return change("cancelReply", room=room, id=message)

    @api.post("/projects/{project}/milestones", status_code=201)
    def propose(project: str, d: Text):
        return change("proposal", project=project, text=d.text)

    @api.put("/projects/{project}/milestones/{item}")
    def revise(project: str, item: str, d: Revision):
        return change("milestone", project=project, id=item, **d.model_dump())

    @api.post("/projects/{project}/decisions", status_code=201)
    def decision(project: str, d: Decision):
        return change("decision", project=project, **d.model_dump())

    @api.post("/projects/{project}/directions", status_code=201)
    def direct(project: str, d: Direction):
        return change("direct", project=project, **d.model_dump())

    @api.post("/projects/{project}/files", status_code=201)
    def share(project: str, d: File):
        return change("share", project=project, **d.model_dump())

    @api.get("/projects/{project}/files/{item}")
    def document(project: str, item: str):
        return change("file", project=project, id=item)
