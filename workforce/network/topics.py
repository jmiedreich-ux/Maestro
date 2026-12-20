"""Shared, project-scoped work conversations. Private rooms never enter this index."""

import json
import time
from model import check, field, uid
from . import context as memory, specialists as sp, conversation_view as inbox


def index(s):
    return s.get("_talk", {}).get("topics", {})


def room(pid, key):
    return f"channel.{pid}.{key}"


def label(s, aid):
    if aid == "captain":
        return "Captain"
    return sp.NAMES.get(aid, s["agents"].get(aid, {}).get("name", "Former member"))


def roster(s, p):
    return [a for a in p["team"] if s["agents"][a]["enabled"]] + list(sp.ROLES)


def capable(s, a):
    return a in sp.ROLES or (
        a in s["agents"]
        and s["agents"][a]["enabled"]
        and s["agents"][a]["runtime"] in ("Codex CLI", "Claude Code CLI", "Qwen CLI")
    )


def title(text):
    return memory.clip(" ".join(text.split()), 84)


def display_title(item):
    return item["title"]


def create(s, p, text, agents, author="captain"):
    key = uid()
    r = room(p["id"], key)
    info = dict(
        id=key,
        project=p["id"],
        title=title(text),
        objective=memory.clip(text, 550),
        members=list(dict.fromkeys(agents)),
        created=time.time(),
        creator=author,
        state="Active",
        version=1,
    )
    s["_talk"].setdefault("topics", {})[r] = info
    return r


def route(s,p,actor,text,job=None,signal=""):
    """Route by conversation or correlation ID only."""
    from . import conversations as c
    default=c.project_room(p["id"])
    r=(job or {}).get("room")
    if r==default or index(s).get(r,{}).get("project")==p["id"]:
        return r
    if signal:
        for r,item in index(s).items():
            if item["project"]==p["id"] and signal in item.get("signals",[]):
                return r
    return default


def jobs(s, r):
    return [j for j in s["jobs"].values() if j.get("room") == r]


def outstanding(m):
    return (
        not m.get("resolved")
        and not m.get("feedback", {}).get("dismissed")
        and (m.get("attention") or m.get("status") == "failed")
    )


def overview(s, r, item):
    from .project_chat import displayed

    rows = displayed(s["_talk"]["rooms"].get(r, []))
    linked = jobs(s, r)
    alerts = [m for m in rows if m.get("request", {}).get("state") == "open"]
    working = [
        label(s, m["target"])
        + (" is responding" if m["status"] == "answering" else " · reply queued")
        for m in rows
        if m.get("status") in ("waiting", "answering")
    ]
    working.extend(
        label(s, j["agent"])
        + " · "
        + ("working" if j["state"] == "running" else "queued")
        for j in linked
        if j["state"] in ("running", "queued")
    )
    job_ids = {j["id"] for j in linked}
    for x in sp.records(s):
        if x.get("job") in job_ids and x["status"] in ("Queued", "Running"):
            working.append(label(s, x["agent"]) + " · " + x["status"].lower())
    state = item["state"]
    status = (
        state
        if state in ("Completed", "Deferred")
        else "Needs you"
        if alerts
        else "Working"
        if working
        else state
    )
    return dict(
        **{k: v for k, v in item.items() if k not in ("signals", "title")},
        title=display_title(item),
        status=status,
        close_reason=close_reason(s,r,working),
        working=list(dict.fromkeys(working)),
        attention=len(alerts),
        last=rows[-1]["at"] if rows else item["created"],
        jobs=[j["id"] for j in linked],
    )


def brief(s, r, until=None):
    item = index(s)[r]
    rows = s["_talk"]["rooms"].get(r, [])
    if until:
        rows = rows[
            : next((i for i, m in enumerate(rows) if m["id"] == until), len(rows))
        ]
    from .project_chat import displayed

    rows = [m for m in displayed(rows) if not m.get("feedback", {}).get("dismissed")]

    def excerpt(m):
        return dict(
            id=m["id"],
            speaker=label(s, m["author"]),
            text=memory.clip(memory.effective(m), 250),
        )

    return dict(
        objective=item["objective"],
        participants=[label(s, a) for a in item["members"]],
        decisions=[excerpt(m) for m in rows if m.get("decision")][-8:],
        open=[
            excerpt(m)
            for m in rows
            if outstanding(m) or m.get("status") in ("waiting","answering")
        ][-8:],
        latest=[excerpt(m) for m in rows if not m.get("routine")][-3:],
        work=[
            dict(
                id=j["id"],
                objective=j["task"][:130],
                agent=label(s, j["agent"]),
                state=j["state"],
            )
            for j in jobs(s, r)
        ][-8:],
    )


def close_reason(s,r,working):
    if any(inbox.pending(m) for m in s["_talk"]["rooms"].get(r, [])):
        return "Review open requests first"
    if any(x.get("room") == r and x["state"] != "Completed"
           for x in s.get("_operations", {}).get("plans", {}).values()):
        return "Work still uses this conversation"
    return "Work or reply pending" if working else ""


def operation(s, d):
    from . import conversations as c

    p = s["projects"].get(d["project"])
    check(p and p["status"] != "archived", "Choose an open project.")
    action = d["action"]
    if action == "close_many":
        items=d["selected"]
        check(items and len({i["id"] for i in items})==len(items),"Choose distinct conversations.")
        # Validate the entire selection in the workspace transaction before closing any.
        for i in items:
            r=room(p["id"],i["id"])
            item=index(s).get(r)
            rows=c.book(s)["rooms"].get(r,[])
            check(item and item["project"]==p["id"] and item["state"]!="Completed"
                  and i["version"]==item["version"] and i["tail"]==(rows[-1]["id"] if rows else ""),
                  "A conversation changed. Nothing was closed. Reopen Select to refresh.")
            reason=overview(s,r,item)["close_reason"]
            check(not reason,reason+". Nothing was closed.")
        for i in items:
            operation(s,dict(project=p["id"],action="state",state="Completed",id=i["id"],version=i["version"]))
        return dict(closed=len(items))
    if action == "work":
        from . import governance as g
        check(p["status"]=="active","Resume this project to start work.")
        r = room(p["id"], d["id"])
        item = index(s).get(r)
        check(r == c.project_room(p["id"]) or (item and item["state"] != "Completed"
              and item["version"] == d["version"]), "Conversation changed. Reopen it first.")
        check(d["state"] in ("Now","Next sprint"), "Choose when to begin.")
        source = c.deferred.source(s,r,d["message"]) if d.get("message") else None
        x = g.chat_plan(s,p,r,field(d,"text",6000),d["state"],d.get("paths",[]))
        if source and x["jobs"]:
            source.update(linked_job=x["jobs"][0])
        if item:
            item.update(state="Active",version=item["version"]+1)
        return dict(room=r,assignment=x["id"])
    if action == "create":
        text = field(d, "text", 3000)
        ids = list(dict.fromkeys(d.get("members") or [p["lead"]]))
        check(
            all(a in roster(s, p) and capable(s, a) for a in ids),
            "Choose available chat agents.",
        )
        r = create(s, p, text, ids)
        post(s, p, r, dict(text=text), None, ids)
        return dict(room=r)
    r = room(p["id"], d["id"])
    item = index(s).get(r)
    check(item, "Conversation unavailable.")
    if action == "summary":
        return brief(s, r)
    check(d["version"] == item["version"], "Conversation changed. Refresh and retry.")
    if action == "edit":
        item["title"] = field(d, "title", 84)
        item["custom_title"] = True
        item["objective"] = field(d, "objective", 550)
        members = list(dict.fromkeys(d["members"]))
        check(
            members and all(a in roster(s, p) and capable(s, a) for a in members),
            "Choose at least one chat agent.",
        )
        item["members"] = members
    elif action == "state":
        state = d["state"]
        check(
            state in ("Active", "Completed", "Waiting", "Deferred"), "Select a state."
        )
        if state == "Completed":
            reason = overview(s, r, item)["close_reason"]
            check(not reason, reason)
            for m in c.book(s)["rooms"].get(r, []):
                if m.get("completion"):
                    m["completion"]["closed"]=True
        item["state"] = state
    else:
        m = next((m for m in c.book(s)["rooms"][r] if m["id"] == d["message"]), None)
        check(m, "Message unavailable.")
        if action == "decision":
            m["decision"] = not m.get("decision")
        else:
            check(action == "resolve" and not m.get("request"), "Use Review requests.")
            m.update(resolved=True, attention=False)
    item["version"] += 1
    return dict(room=r)


def post(s, p, r, d, quoted, initial=None):
    from . import conversations as c

    item = index(s).get(r)
    check(not item or item["state"] != "Completed", "Reopen this conversation first.")
    text = field(d, "text", 3000)
    targets=list(dict.fromkeys(d.get("targets",[])))
    if not targets:
        if initial:
            targets = initial
        elif d.get("target"):
            targets = [d["target"]]
        elif quoted and not quoted.get("system") and quoted["author"] != "captain":
            targets = [p["lead"] if inbox.pending(quoted) else quoted["author"]]
        elif item or r==c.project_room(p["id"]):
            targets=[p["lead"]]
        else:
            targets = []
    check(
        all(a in roster(s, p) and capable(s, a) for a in targets),
        "Choose a current agent with a chat runtime.",
    )
    msg = c.append(
        s, r, "captain", text, d.get("parent", ""), d.get("intent", "Discuss")
    )
    if quoted:
        msg["reply_to"] = quoted["id"]
        # A follow-up question is not an answer or approval.
    if item:
        item["state"] = "Active"
        for a in targets:
            if a not in item["members"]:
                item["members"].append(a)
        item["version"] += 1
    if targets:
        msg.update(
            target=targets[0],
            remaining=targets[1:],
            asked=targets,
            status="waiting",
            queued=time.time(),
        )
    return c.visible(msg)


def dispatch_reply(s, r, p, msg, target):
    from . import leader_session
    if msg.get("status") or not target or target == msg["author"]:
        return
    msg.update(reply_requested=True, target=target, asked=[target])
    if (p and (p["status"] != "active" or target not in roster(s,p))) or not capable(s,target):
        msg.update(status="failed", failure="Participant unavailable for replies.")
        return
    item=index(s).get(r)
    if item and target not in item["members"]:
        item["members"].append(target)
    msg.update(status="waiting",queued=time.time())
    if p and r.startswith("channel.") and target==p["lead"] and not msg.get("oversight"):
        leader_session.signal(s,p,r,msg)


def after_reply(s, r, m, msg, p, work_update=False):
    item = index(s).get(r)
    if item:
        if msg["author"] not in item["members"] and capable(s, msg["author"]):
            item["members"].append(msg["author"])
        item["version"] += 1
        if msg.get("attention"):
            msg["mention"]=True
    if m.get("remaining"):
        m.update(target=m["remaining"].pop(0), queued=time.time(), status="waiting")
        m.pop("lease", None)
    recipient=msg.get("reply_agent")
    if recipient in roster(s,p):
        dispatch_reply(s,r,p,msg,recipient)
    if m.get("fabric_to")==msg["author"] and m.get("assignment"):
        from . import coordination
        coordination.return_reply(s,r,p,m,msg)


def scoped_project(s, p, r, m):
    result = memory.project(s, p, m["text"])
    if r in index(s):
        for k in (
            "directions",
            "latest",
            "blockers",
            "totals",
            "milestones",
            "objective",
        ):
            result.pop(k, None)
        result["conversation"] = brief(s, r, m["id"])
    result["can_reply"] = [label(s, a) for a in roster(s, p) if capable(s, a)]
    return result


def claim_specialist(s, lib):
    from . import conversations as c

    for r, m in c.pending(s):
        a = m["target"]
        if a not in sp.ROLES or m["status"] != "waiting":
            continue
        kind, p, key = c.scope(s, r)
        private = kind == "dm" and key == a and p is not None
        if (kind != "channel" and not private) or p["status"] == "archived":
            m["status"] = "failed"
            continue
        cfg = sp.context(s, lib, a)
        from . import workspaces, settings_files
        cfg["_workspace_spec"]=workspaces.describe(s,a,p["id"],room=r)
        m.update(
            status="answering",
            deadline=time.time() + settings_files.options()["review_seconds"],
            lease=uid(),
            revision=cfg["version"],
        )
        rows = c.book(s)["rooms"][r]
        ref = next((x for x in rows if x["id"] == m.get("reply_to")), None)
        ctx = dict(
            message=m["text"],
            speaker=label(s, m["author"]),
            audience="Private with Captain" if private else "Shared project",
            participants_by_id={} if private else {i:label(s,i) for i in roster(s,p) if capable(s,i)},
            may_consult=not private,
            reply_requested=m.get("reply_requested",False),
            quoted=memory.effective(ref)[:900] if ref else "",
            history=memory.recall(s, rows, m),
            project=scoped_project(s, p, r, m),
        )
        return dict(
            id=m["id"],
            attempt=m["lease"],
            source=json.dumps(ctx, ensure_ascii=False),
            kind="Project conversation",
            role=sp.ROLES[a],
            cfg=cfg,
        )
    return {}


def special_reply(s, d):
    from . import conversations as c

    for r, m in c.pending(s):
        a = m["target"]
        if (
            a in sp.ROLES
            and m["id"] == d["id"]
            and m.get("lease") == d["attempt"]
            and m["status"] == "answering"
        ):
            _, p, _ = c.scope(s, r)
            text = d.get("answer", "").strip()
            if not text or p["status"] == "archived":
                m["status"] = "failed"
                return True
            m["status"] = "answered"
            reply = c.append(s, r, a, text[:3000], m["parent"])
            reply.update(reply_to=m["id"], mention=m["author"]=="captain" or not r.startswith("channel."))
            if r.startswith("channel."):
                target=d.get("agent_data",{}).get("reply_agent")
                if isinstance(target,str) and target in roster(s,p):
                    reply["reply_agent"]=target
                after_reply(s, r, m, reply, p)
            return True
    return False
