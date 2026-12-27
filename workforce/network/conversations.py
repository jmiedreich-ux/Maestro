"""Conversation, approval and assignment transitions share the workspace transaction."""

import re
import time

import model
from . import (
    specialists,
    project_chat,
    discussions,
    topics,
    operations,
    governance,
    handbooks,
    deferred,
    leadership,
    context as memory,
    enrichment,
)
from model import check, event, field, require_entry, uid

CHANNELS = (
    "general",
    "planning",
    "development",
    "infrastructure",
    "testing",
    "decisions",
    "standup",
)
from . import conversation_view as inbox


def scope(s, room, write=False):
    parts = room.split(".")
    check(len(parts) == 3, "Select a conversation")
    kind, pid, key = parts
    check(kind in ("dm", "plan", "channel", "group"), "Unknown conversation")
    p = (
        None
        if kind in ("dm", "group") and pid == "all"
        else require_entry(s["projects"], pid)
    )
    if write and p:
        check(p["status"] != "archived", "This project is archived")
    if kind == "group":
        group = require_entry(book(s).get("groups", {}), key)
        check(group["project"] == pid, "Wrong group context")
        if write and p:
            check(
                set(group["members"]) <= set(topics.roster(s,p)),
                "Membership changed. Start a new group.",
            )
    elif kind == "channel":
        check(key in CHANNELS or room in topics.index(s), "Unknown conversation")
    elif kind != "dm" or key not in specialists.ROLES:
        require_entry(s["agents"], key)
        if write and p:
            check(key in topics.roster(s,p), "Choose a current team member")
            if kind == "plan":
                check(key == p["lead"], "The project leader changed")
    return kind, p, key


def project_room(pid):
    return "channel." + pid + ".general"


def canonical(room):
    kind, pid, key = room.split(".")
    if kind == "plan":
        return "dm." + pid + "." + key
    return project_room(pid) if kind == "channel" and key in CHANNELS else room


def consolidate(s):
    data = book(s)
    if data.get("unified"):
        return
    rooms = data["rooms"]
    for old in list(rooms):
        dest = canonical(old)
        if old == dest:
            continue
        rows = rooms.pop(old)
        for m in rows:
            m["origin"] = old
        rooms.setdefault(dest, []).extend(rows)
        rooms[dest].sort(key=lambda m: m["at"])
    data["unified"] = True


def book(s):
    return s.setdefault("_talk", dict(rooms={}, plans={}, decisions={}, files={}))


def append(s, room, author, text, parent="", intent="Discuss"):
    rows = book(s)["rooms"].setdefault(room, [])
    if parent:
        check(
            any(m["id"] == parent and not m["parent"] for m in rows),
            "Select a thread in this conversation",
        )
    m = dict(
        id=uid(),
        author=author,
        text=text,
        parent=parent,
        intent=intent,
        at=time.time(),
        seen=author == "captain",
        mention=False,
    )
    rows.append(m)
    return m


def report_feedback(s, d):
    msg = deferred.source(s, d["room"], d["message"])
    check(msg.get("system") and msg.get("report_id"), "Choose a specialist report.")
    row = next(
        (
            x
            for x in specialists.records(s)
            if x["id"] == msg["report_id"] and x["project"] == d["room"].split(".")[1]
        ),
        None,
    )
    check(row and row.get("answer"), "Report unavailable.")
    old = msg.get("feedback", {})
    check(
        old.get("version", 0) == d["version"], "Report changed. Refresh and try again."
    )
    fb = dict(old, version=d["version"] + 1, at=time.time())
    action = d["action"]
    if action == "correct":
        fb["note"] = field(d, "note", 1200)
    elif action == "clear":
        fb.pop("note", None)
    elif action == "dismiss":
        check(not old.get("dismissed"), "Already acknowledged.")
        fb.update(
            dismissed=True,
            previous={k: msg.get(k, False) for k in ("mention", "routine", "seen")},
        )
        msg.update(mention=False, seen=True, routine=True)
    else:
        check(action == "restore" and old.get("dismissed"), "No dismissal to undo.")
        msg.update(fb.pop("previous"))
        fb.pop("dismissed")
    if old:
        row.setdefault("feedback_history", []).append(old)
    msg["feedback"] = row["feedback"] = fb
    for e in s["events"]:
        if e.get("report_id") == row["id"]:
            e["dismissed"] = bool(fb.get("dismissed"))
    return visible(msg)


def usage_failure(m):
    return m.get("status")=="failed" and m.get("v2_delivery") and bool(re.search(
        r"usageLimitExceeded|\busage limit\b", str(m.get("failure","")), re.I))


def usage_alerts(rows):
    """Only the newest outstanding limit per recipient. Old failures remain retryable."""
    recovered={}
    alerts={}
    for m in rows:
        if m.get("turn_id") and m.get("session_id"):
            recovered[m["author"]]=m["at"]
        if not usage_failure(m) or m.get("limit_cleared") or m.get("resolved"):
            continue
        aid=m.get("limit_agent") or m.get("target")
        at=m.get("limit_at",m["at"])
        if aid and (aid not in alerts or alerts[aid]["at"]<=at):
            alerts[aid]=dict(id=m["id"],at=at,reason=m["failure"])
    return {aid:v for aid,v in alerts.items() if recovered.get(aid,0)<=v["at"]}


def visible(m):
    result = {
        k: v
        for k, v in m.items()
        if k not in ("lease", "deadline", "revision", "route", "leader_offer", "work_offer", "work_receipts", "v2_delivery")
    }
    if usage_failure(m):
        result["usage_failure"]=True
        result.pop("failure",None)
    return result


def routine_ids(rows):
    return {m["id"] for m in rows if not project_chat.discussion(m)}


def summary(s):
    from . import closeout
    data = book(s)
    inbox.migrate(s)
    # Every project has one shared room, even before its first message.
    rooms = {project_room(pid): dict(last=0, unread=0) for pid in s["projects"]}
    for room, rows in data["rooms"].items():
        if not rows:
            continue
        raw = rows
        limits = usage_alerts(raw)
        rows = inbox.project(s, room, raw)
        counts = discussions.counts(rows) if discussions.general(room) else {}
        rows = discussions.current(rows)
        main = [m for m in rows if not inbox.quiet(m)]
        # One outstanding question can have multiple visible revisions.
        unseen = [m for m in main if inbox.unread(m)]
        latest = main[-1] if main else None
        rooms[room] = dict(
            leader_turns={m["id"]:s["jobs"][m["leader_job"]]["state"] for m in rows
                          if m.get("leader_job") in s["jobs"] and s["jobs"][m["leader_job"]]["state"] in ("queued","running")},
            **counts,
            tail=raw[-1]["id"],
            view_revision=data.get("view_revision", 0),
            team_unread=sum(inbox.unread(m) and inbox.quiet(m) for m in rows),
            preview=memory.clip(memory.effective(latest), 110) if latest else "",
            speaker=latest["author"] if latest else "",
            last=latest["at"] if latest else 0,
            version=topics.index(s).get(room, {}).get("version", 0),
            feedback=sum(m.get("feedback", {}).get("version", 0) for m in rows),
            cleared=sum(1 for m in raw if m.get("cleared") and project_chat.discussion(m)),
            answering=sum(m.get("status") == "answering" for m in rows),
            unread=len(unseen),
            mentions=sum(m["mention"] for m in unseen),
            pending=sum(m.get("status") in ("waiting", "answering") for m in rows),
            limits=limits,
            failed=len(limits)+sum(
                m.get("status") == "failed" and not m.get("resolved") and not usage_failure(m) for m in rows
            ),
        )
    return dict(
        chat_models=data.get("chat_models", {}),
        alerts=[dict(q, id=q["message"]) for q in inbox.requests(s)
                if q["state"] == "open" and q["alert"]],
        requests=list(inbox.requests(s, include_closed=True)),
        deferred=deferred.summary(s),
        trash={r:v["title"] for r,v in data.get("trash",{}).items()},
        signals=closeout.signals(s),rooms=rooms,
        groups=data.get("groups", {}),
        topics={r: topics.overview(s, r, item) for r, item in topics.index(s).items()},
        plans=data["plans"],
        decisions=data["decisions"],
        files={
            k: [{a: b for a, b in x.items() if a != "body"} for x in v]
            for k, v in data["files"].items()
        },
    )


def propose(s, p, text, author):
    item = dict(
        id=uid(),
        text=text,
        author=author,
        leader=p["lead"],
        status="Proposed",
        version=1,
        at=time.time(),
        history=[],
    )
    book(s)["plans"].setdefault(p["id"], []).append(item)
    event(
        s,
        "Milestone proposed",
        p["id"],
        "" if author == "captain" else author,
        "planning",
    )
    return item


def owner(s, op, d):
    data = book(s)
    if op=="post" and d.get("client_id"):
        # The workspace transaction serializes retries, even when the first receipt was lost.
        token=d["client_id"]
        check(isinstance(token,str) and re.fullmatch(r"[0-9a-f]{32}",token),"Invalid message ID.")
        r=canonical(field(d,"room"))
        scope(s,r)
        rows=data["rooms"].setdefault(r,[])
        previous=next((v for v in reversed(rows) if v.get("client_id")==token),None)
        if previous:
            check(previous["author"]=="captain" and previous["text"]==d["text"]
                  and previous["parent"]==d.get("parent","") and previous["intent"]==d.get("intent","Discuss")
                  and previous.get("client_reply","")==d.get("reply_to","")
                  and previous.get("answer_version")==d.get("answer_version")
                  and previous.get("client_targets",[])==d.get("targets",[]) and previous.get("client_target","")==d.get("target",""),"Message ID already used.")
            return visible(previous)
        check(not any(v.get("client_id")==token for v in data.get("trash",{}).get(r,{}).get("rows",[])),
              "This chat was deleted. Restore it before retrying.")
        result=owner(s,op,dict(d,client_id=""))
        saved=next(v for v in reversed(rows) if v["id"]==result["id"])
        saved.update(client_id=token,client_targets=d.get("targets",[]),client_reply=d.get("reply_to",""),client_target=d.get("target",""))
        return dict(result,client_id=token)
    if op == "catchup":
        raise ValueError("Project catch-up is unavailable. Message the Leader directly.")
    if op == "group":
        pid = d["project"] or "all"
        project = None if pid == "all" else require_entry(s["projects"], pid)
        members = list(dict.fromkeys(d["members"]))
        check(2 <= len(members), "Choose at least two different agents.")
        check(
            not project
            or (
                project["status"] != "archived" and set(members) <= set(topics.roster(s,project))
            ),
            "Choose current project members.",
        )
        check(
            all(topics.capable(s,x) and (project or x in s["agents"]) for x in members),
            "Choose enabled agents.",
        )
        gid = uid()
        group = dict(id=gid, project=pid, name=field(d, "name", 70), members=members)
        data.setdefault("groups", {})[gid] = group
        return group
    if op in ("history", "post", "seen", "resend", "cancelReply"):
        room = field(d, "room")
        kind, p, key = scope(s, room, op in ("post", "resend"))
        room = canonical(room)
        rows = data["rooms"].setdefault(room, [])
        members = (
            data["groups"][key]["members"]
            if kind == "group"
            else (topics.roster(s, p) if kind == "channel" else p["team"] if p else [])
        )
        shared = kind in ("channel", "group")
        if op == "history":
            rows = inbox.project(s, room, rows)
            if d.get("view") == "history":
                check(discussions.general(room), "Choose General.")
            else:
                rows = discussions.current(rows)
            end = len(rows)
            if d.get("before"):
                end = next(
                    (i for i, m in enumerate(rows) if m["id"] == d["before"]), -1
                )
                check(end >= 0, "Message no longer available")
            view = d.get("view")
            selected = rows[:end]
            if kind == "channel":
                check(
                    view in (None, "discussion", "activity", "history"),
                    "Choose project discussion",
                )
                routine = routine_ids(data["rooms"][room])
                selected = (
                    project_chat.displayed(selected) if view != "activity" else []
                )
            elif view:
                raise ValueError("Choose project discussion")
            page = [visible(m) for m in selected[-60:]]
            if view == "discussion":
                quoted = {m.get("reply_to") for m in page} & routine
                excerpts = {
                    m["id"]: memory.clip(m["text"], 100)
                    for m in rows
                    if m["id"] in quoted
                }
                for m in page:
                    if m.get("reply_to") in excerpts:
                        m["activity_quote"] = excerpts[m["reply_to"]]
            if view in ("discussion", "history") and room == project_room(p["id"]):
                from . import recap
                for m in page:
                    source = recap.fold_source(room, m)
                    if source:
                        m["fold_key"] = source[0]
            result = dict(messages=page, more=len(selected) > len(page), total=len(rows))
            if view == "discussion" and discussions.general(room) and not d.get("before"):
                # Preserve older exceptions without loading every intervening page.
                result["kept"] = [visible(m) for m in selected[:-60]
                                  if m.get("following") or m.get("discussion_protected")]
            return result
        if op == "seen":
            ids = set(d["ids"])
            for m in rows:
                if m["id"] in ids:
                    m["seen"] = True
                    m.pop("read_by", None)
            return {}
        if op in ("resend", "cancelReply"):
            m = require_entry({x["id"]: x for x in rows}, d["id"])
            if op == "cancelReply":
                check(
                    m.get("status") in ("waiting", "answering", "failed"),
                    "This reply is no longer pending",
                )
                m["status"] = "cancelled"
                if "deliveries" in m:
                    m["deliveries"]={k:("cancelled" if v!="answered" else v) for k,v in m["deliveries"].items()}
                m.pop("remaining", None)
            else:
                check(m.get("status") == "failed", "This request is not awaiting retry")
                scope(s, room, True)
                check(
                    not shared or m["target"] in members, "Agent left this conversation"
                )
                check(
                    not p or m["target"] in topics.roster(s, p),
                    "Agent left this project",
                )
                check(topics.capable(s, m["target"]), "Enable the agent first")
                m["status"] = "waiting"
                m["queued"] = time.time()
            return {}
        text = d["text"]
        check(isinstance(text, str) and text.strip(), "Enter a message.")
        ref = d.get("reply_to") or d.get("parent")
        quoted = next((x for x in rows if x["id"] == ref), None) if ref else None
        if ref:
            check(
                quoted
                and (quoted["parent"] == d.get("parent", "") or ref == d.get("parent")),
                "Reply in the original conversation",
            )
        version = d.get("answer_version")
        if version is not None:
            check(quoted and d.get("reply_to") == quoted["id"] and quoted.get("v2_question")
                  and quoted["request"]["state"] == "open"
                  and type(version) is int and version == quoted["request"]["version"],
                  "This question changed or was already answered. Check the latest message.")
            inbox.change_state(quoted, "answered")
            d = dict(d, targets=[quoted["author"]])
        if kind == "channel":
            result = topics.post(s,p,room,d,quoted)
            if version is not None:
                rows[-1]["answer_version"] = result["answer_version"] = version
            return result
        targets=list(dict.fromkeys(d.get("targets",[]))) if shared else [key]
        if shared:
            if not targets and d.get("target"):
                targets=[d["target"]]
            if not targets and quoted and quoted.get("author") in members:
                targets=[quoted["author"]]
            check(all(i in members for i in targets),"Choose a participant.")
        if shared and not targets:
            targets=[p["lead"] if p and p["lead"] in members else members[0]]
        for selected in targets:
            check(topics.capable(s,selected) and (not p or selected in topics.roster(s,p)),
                  "Choose a current chat participant.")
        target=targets[0] if targets else ""
        m = append(
            s, room, "captain", text, d.get("parent", ""), d.get("intent", "Discuss")
        )
        if ref:
            m["reply_to"] = ref
        if version is not None:
            m["answer_version"] = version
        if target:
            from v2.routing import queue
            queue(m,targets)
            m["remaining"]=targets[1:]
        return visible(m)
    p = require_entry(s["projects"], d["project"])
    pid = p["id"]
    if op == "file":
        return require_entry({x["id"]: x for x in data["files"].get(pid, [])}, d["id"])
    check(p["status"] != "archived", "This project is archived")
    if op == "share":
        name = field(d, "name", 100)
        check(
            not re.search(r"[/\\\x00-\x1f]", name)
            and name.lower().endswith((".txt", ".md", ".csv", ".json")),
            "Choose a plain text document",
        )
        body = field(d, "body", 32000)
        check("\0" not in body, "Select a text file")
        data["files"].setdefault(pid, []).append(
            dict(id=uid(), name=name, at=time.time(), body=d["body"])
        )
        event(s, "Project file added", pid, kind="planning")
        return {}
    if op == "proposal":
        return propose(s, p, field(d, "text", 1200), "captain")
    if op == "milestone":
        item = require_entry({x["id"]: x for x in data["plans"].get(pid, [])}, d["id"])
        check(
            item["version"] == d["version"], "This milestone changed. Review it again."
        )
        action = d["action"]
        check(
            (item["status"], action)
            in {
                ("Proposed", "Revise"),
                ("Proposed", "Approve"),
                ("Approved", "Complete"),
                ("Approved", "Override"),
                ("Proposed", "Withdraw"),
            },
            "Review this milestone's current status",
        )
        item["history"].append({k: v for k, v in item.items() if k != "history"})
        if action == "Revise":
            item.update(text=field(d, "text", 1200), author="captain")
        else:
            item["status"] = {
                "Approve": "Approved",
                "Complete": "Completed",
                "Override": "Overridden",
                "Withdraw": "Withdrawn",
            }[action]
            record(
                s,
                p,
                item["status"],
                item["text"],
                field(d, "reason", 600, action != "Override"),
                item["id"],
            )
        item.update(version=item["version"] + 1, at=time.time())
        if action in ("Approve", "Complete", "Override"):
            notice(
                s,
                p,
                "Milestone " + item["status"].lower() + " · " + item["text"],
                routine=True,
            )
        event(
            s,
            "Milestone "
            + ("revised" if action == "Revise" else item["status"].lower()),
            pid,
            kind="planning",
        )
        return item
    if op == "decision":
        prior = d.get("prior", "")
        if prior:
            previous = require_entry(
                {x["id"]: x for x in data["decisions"].get(pid, [])}, prior
            )
            check(
                not previous.get("superseded") and not previous.get("milestone"),
                "Choose a current decision",
            )
        decision = record(
            s,
            p,
            "Override" if prior else "Decision",
            field(d, "text", 1200),
            field(d, "reason", 600, not prior),
        )
        decision.update(component=field(d,"component",240,True),status=d.get("status","Accepted"))
        if prior:
            check(decision["status"]=="Accepted","Only an accepted decision can replace an earlier one.")
            previous["superseded"] = decision["id"]
        event(
            s,
            "Decision replaced" if prior else "Decision recorded",
            pid,
            kind="planning",
        )
        notice(
            s,
            p,
            ("Decision updated" if prior else "Decision") + " · " + decision["text"],
            routine=True,
        )
        return decision
    if op == "direct":
        check(p["status"] == "active", "Resume the project before assigning work")
        a = model.assignment_leader(s, p, d)
        job = model.new_job(s, p, a["id"], field(d, "text", 3000))
        event(s, "Captain assigned work to " + a["name"], pid, kind="direction")
        return {"id": job["id"]}
    raise ValueError("Unknown action")


def record(s, p, kind, text, reason, milestone=""):
    row = dict(
        id=uid(),
        at=time.time(),
        kind=kind,
        text=text,
        reason=reason,
        milestone=milestone,
    )
    book(s)["decisions"].setdefault(p["id"], []).append(row)
    return row


def pending(s):
    for room, rows in book(s)["rooms"].items():
        for m in rows:
            if m.get("status") in ("waiting", "answering"):
                yield room, m


def public_context(s, p, query=""):
    return memory.project(s, p, query)


def notice(s, p, text, author="captain", *, routine=False, room=None):
    msg = append(s, room or project_room(p["id"]), author, text)
    msg.update(system=True, routine=routine, seen=routine and not msg["mention"])
    return msg


def progress(s):
    """Status transitions only. Never post private prompts, logs or raw results."""
    data = book(s)
    first = "published" not in data
    published = data.setdefault("published", {})
    labels = {
        "queued": "Assigned",
        "running": "Started",
        "done": "Completed",
        "attention": "Returned",
        "closed": "Closed",
    }
    changed = set()
    for j in s["jobs"].values():
        signature = [j["state"], j["agent"], j["attempt"]]
        if published.get(j["id"]) == signature:
            continue
        published[j["id"]] = signature
        p = s["projects"][j["project"]]
        name = s["agents"][j["agent"]]["name"]
        caption = (
            labels.get(j["state"], j["state"])
            + " · "
            + name
            + " · "
            + memory.clip(j["task"].splitlines()[0], 110)
        )
        dest = j.get("room")
        investigating = bool(
            j.get("assignment")
            and not j.get("review_of")
            and not j.get("investigation")
            and j["state"] == "attention"
        )
        msg = notice(
            s,
            p,
            caption,
            j["agent"],
            room=dest,
            routine=j["state"] in ("queued", "running", "done", "closed"),
        )
        msg["job"] = j["id"]
        if investigating:
            msg.update(routine=True, seen=True, mention=False)
            continue
        if dest in topics.index(s):
            for old in data["rooms"][dest]:
                if old.get("job") == j["id"] and old != msg:
                    old["resolved"] = True
            topics.index(s)[dest]["version"] += 1
        if first:
            msg.update(at=j.get("ended", j.get("started", j["created"])), seen=True)
            changed.add(p["id"])
    for pid in changed:
        data["rooms"][project_room(pid)].sort(key=lambda x: x["at"])


from . import agent_files, leader_session


class Workspace(model.Store):
    def transition(self, s, actor, op, d):
        report = d.pop("_session_catalog", None) if not actor else None
        if report is None:
            if op in ("v2_tool","ops_action","ops_issue_move") and getattr(self,"library",None):
                from . import architecture
                current={k:v.get("current") for k,v in s.get("_operations",{}).get("sprints",{}).items()}
                result=self._transition(s, actor, op, d)
                architecture.capture_start(self.library,s,current)
                return result
            return self._transition(s, actor, op, d)

        # The session host validates installed tools directly. Its report is for
        # this request only. Never replace a worker heartbeat or a saved route.
        catalog, checked_at = report
        projected = []
        for agent in s["agents"].values():
            if not agent.get("local") or not agent.get("control"):
                continue
            control = agent["control"]
            previous = dict(control)
            control.update(catalog=catalog, tools={key: key for key in catalog})
            if op == "state":
                control["session_host"] = True
            if op == "control":
                control["seen"] = checked_at
            projected.append((control, previous))
        try:
            return self._transition(s, actor, op, d)
        finally:
            for control, previous in projected:
                for key in ("seen", "session_host", "catalog", "tools"):
                    if key in previous:
                        control[key] = previous[key]
                    else:
                        control.pop(key, None)

    def _transition(self, s, actor, op, d):
        if actor and op in ("send","receive","ack"):
            raise ValueError("Use the session’s team tools for project messages.")
        if op.startswith("v2_"):
            if actor:
                raise PermissionError
            if op == "v2_provider_hosts":
                from . import machines
                return machines.hosts(s)
            if op == "v2_provider_fallback":
                from .provider_access import set_fallback
                return set_fallback(s, d)
            if op == "v2_input":
                d = dict(d, provider_states=getattr(getattr(self, "access", None), "states", {}))
            if op=="v2_api_authorize":
                from .delegation import authorize
                return authorize(s,d)
            if op=="v2_receipt_access":
                from v2 import commands,routing
                p,members=routing.roster(s,d["room"])
                check(d["agent"] in members and d["project"]==(p["id"] if p else ""),
                      "Session membership changed.")
                return commands.check_access(s,p,d["room"],d["agent"],d["tool"])
            if op=="v2_tool":
                from v2.routing import tool
                return tool(s, getattr(self,"library",None), d)
            if op in ("v2_permissions","v2_sprint_read","v2_sprint_control"):
                from v2 import commands, sprint_control
                project=s["projects"].get(d["project"])
                if op=="v2_permissions" and d["project"]=="_workspace":
                    return commands.settings(s,None,d)
                check(project,"Choose a project.")
                if op=="v2_sprint_control":
                    if d["command"] in ("stop_assignment","resume_assignment"):
                        check(d["actor"].startswith("captain:"),"Use the assigned Leader tool.")
                        return sprint_control.assignment(s,project,d.get("assignment"),d["command"]=="stop_assignment",d["actor"])
                    return sprint_control.control(s,project,d["command"],d["sprint"],actor=d["actor"])
                if op=="v2_permissions":
                    return commands.settings(s,project,d)
                return sprint_control.status(s,project)
            from v2.runtime import transition
            return transition(s, op, d, getattr(self,"library",None))
        s.setdefault("_specialists", {})
        data = book(s)
        if not data.get("legacy_replies_retired"):
            # Never replay an old prompt automatically when upgrading an office.
            for _, msg in pending(s):
                if not msg.get("v2_delivery"):
                    msg.update(status="failed", failure="The previous chat session ended. Send a new direct message.")
            data["legacy_replies_retired"] = True
        inbox.migrate(s)
        if op in ("inbox", "recap_snapshot", "fold_snapshot", "topic_snapshot"):
            if actor:
                raise PermissionError
            if op != "inbox":
                from . import recap
                if op == "topic_snapshot":
                    return recap.topic_snapshot(s, d["room"], d["past"])
                return recap.fold_snapshot(s, d) if op == "fold_snapshot" else recap.snapshot(s, d)
            result = inbox.operate(s, d)
            book(s)["view_revision"] = book(s).get("view_revision", 0) + 1
            return result
        if op in ("machine_call", "machine_register", "machine_developer"):
            from . import machines

            if op == "machine_call" and actor:
                return machines.route(self, s, actor, d["request"], d.get("artifact"))
            if actor:
                raise PermissionError
            if op == "machine_register":
                return machines.register(s, d["agent"], d["name"])
            if op == "machine_developer":
                return machines.provision(s, d)
            raise PermissionError
        if op.startswith("ops_"):
            if actor:
                raise PermissionError
            result = operations.transition(s, getattr(self, "library", None), op, d)
            if op in ("ops_tick", "ops_final", "ops_action", "ops_issue_move"):
                progress(s)
            return result
        if op == "fabric":
            if not actor or not getattr(self, "library", None):
                raise PermissionError
            return self.library.call(s, actor, d["action"], d["payload"])
        if op.startswith("special_"):
            if actor:
                raise PermissionError
            if op == "special_config":
                return specialists.context(s, self.library, d["agent"])
            result = specialists.run(s, self.library, op, d)
            if op == "special_claim" and result:
                aid = next(
                    (k for k, v in specialists.ROLES.items() if v == result["role"]),
                    None,
                )
                if aid:
                    handbooks.record(
                        s,
                        aid,
                        result["kind"],
                        dict(result["cfg"], source=result["source"]),
                    )
            if op == "special_result" and not getattr(self.library, "services", None):
                for x in operations.book(s)["plans"].values():
                    if x["state"] in ("Active", "Reviewing"):
                        operations.enqueue(s, "Reconcile", x["id"])
            return result
        if not actor and op in ("control", "leader_review"):
            for member in s["agents"].values():
                if member.get("control"):
                    member["control"].setdefault("catalog", {})
        consolidate(s)
        progress(s)
        old_keys = set(s["jobs"])
        changes={}
        if op=="profile" and not actor:
            old = s["agents"].get(d.get("id"),{})
            if "expected_guide" in d and old and d.get("role") != old["role"]:
                current = agent_files.personal(s, old["id"], preview=True)["Role"]
                model.check(d["expected_guide"] == current, "The role guide changed. Review it before replacing it.")
            changes={k:old.get(k) for k in ("name","role","memory","skills")}
        result = self.handle(s, actor, op, d)
        if changes and d.get("id") in s["agents"]:
            aid=d["id"]
            agent_files.sync_profile(s,aid,[k for k in changes if changes[k]!=s["agents"][aid].get(k)])
        for key in s["jobs"].keys() - old_keys:
            item = s["jobs"][key]
            if item["state"] == "queued" and not item.get("assignment"):
                governance.adopt(s, item)
        progress(s)
        if specialists.active(getattr(self, "library", None)) and not getattr(self.library.team, "advisory", False):
            if op in ("decision", "milestone", "edit") and not actor:
                pid = d.get("project") or d.get("id")
                p = s["projects"].get(pid)
                if p and p["status"] == "active":
                    specialists.add(s, "dee", p, "Monitoring")
            if (
                op == "leader_delivery"
                and d.get("receipt")
                and d["receipt"].get("commit")
            ):
                receipt = d["receipt"]
                for p in s["projects"].values():
                    repo = (
                        p.get("repo", "")
                        .lower()
                        .removeprefix("https://github.com/")
                        .rstrip("/")
                        .removesuffix(".git")
                    )
                    if p["status"] == "active" and repo in (
                        receipt["repository"].lower(),
                        receipt["repository"].split("/")[-1].lower(),
                    ):
                        specialists.sprint(
                            s,
                            p,
                            "Published " + receipt["commit"],
                            receipt["commit"] + p["id"],
                            base=s.get("_specialists", {}).get("head", ""),
                            head=receipt["commit"],
                        )
            if op in ("finish", "decision", "milestone", "edit", "leader_delivery"):
                self.library.team.wake.set()
        return result

    def handle(self, s, actor, op, d):
        if not actor and op=="close_sprint_chat":
            from . import closeout
            return closeout.acknowledge(s,d["room"],d["id"])
        if not actor and op == "execution_history":
            return project_chat.history(s, d["project"], d["kind"], d["id"])
        if not actor and op == "tidy_chat":
            return project_chat.tidy(s, d["room"], d["action"], d["message"])
        if not actor and op == "topic":
            previous = set(s["jobs"])
            result = topics.operation(s, d)
            if d["action"] == "work":
                leader_session.dispatch_new(s, previous)
            return result
        if not actor and op == "report_feedback":
            return report_feedback(s, d)
        if not actor and op == "defer":
            return deferred.change(s, d)
        if not actor and op == "entry":
            m = deferred.source(s, d["room"], d["message"])
            if discussions.general(d["room"]):
                projected = inbox.project(s, d["room"], book(s)["rooms"][d["room"]])
                m = next((item for item in projected if item["id"] == m["id"]), m)
            return dict(
                **visible(
                    (project_chat.discussion(m) or m)
                    if d["room"].startswith("channel.")
                    else m
                ),
                activity=d["room"].startswith("channel.")
                and not project_chat.discussion(m),
            )
        if not actor and op in (
            "history",
            "group",
            "catchup",
            "post",
            "seen",
            "resend",
            "cancelReply",
            "proposal",
            "decision",
            "milestone",
            "direct",
            "share",
            "file",
        ):
            result = owner(s, op, d)
            if getattr(self, "sessions", None) and op in ("post", "resend"):
                mid = result["id"] if op == "post" else d["id"]
                row = next(m for m in book(s)["rooms"][canonical(d["room"])] if m["id"] == mid)
                if op=="post" and d.get("informational"):
                    row["informational"]=True
                if row.get("status") == "waiting":
                    if op=="resend" and row.get("deliveries"):
                        row["deliveries"]={a:("waiting" if st=="failed" else st) for a,st in row["deliveries"].items()}
                    row.setdefault("v2_delivery", "initial")
                    if op == "resend":
                        row["v2_delivery"] = "retry"
            return result
        if op.startswith("leader_"):
            if actor:
                raise PermissionError
            return leadership.captain(s, op, d)
        # Only inventory uses the host polling protocol. Session agents report
        # through authenticated tools, never by returning a worker envelope.
        if actor and op in ("beat", "finish"):
            check(s["agents"][actor]["runtime"] == "Host inventory", "Use the live assignment session.")
            d = {k: v for k, v in d.items() if k in ("id", "lease", "ok", "result")}
        before = len(s["events"])
        if actor and op == "sync" and s["agents"][actor].get("host_id") == actor:
            # The paired service owns transport. Only its separate session
            # host can advertise CLI tools for the administrator.
            from . import machines
            m = machines.auth(s, actor)
            check(d.get("service") == m["service"], "The paired service changed.")
            catalog = m.get("catalog", {}) if machines.execution_ready(m) and time.time()-m.get("seen",0)<30 else {}
            d = dict(d, catalog=catalog, tools={key:key for key in catalog})
        if op in ("retry", "reassign", "close") and not actor:
            governance.guard_job(s, op, d)
        out = model.dispatch(
            s, actor, op, d, eligible=lambda job: (
                s["agents"][job["agent"]]["runtime"] == "Host inventory"
                and governance.eligible(s, job)
            )
        )
        if op == "task" and d.get("room"):
            r = d["room"]
            _, project, _ = scope(s, r, True)
            check(
                r in topics.index(s)
                and project["id"] == d["project"]
                and topics.index(s)[r]["state"] != "Completed",
                "Choose an open project conversation.",
            )
            msg = deferred.source(s, r, d["message"])
            s["jobs"][out["id"]]["room"] = r
            msg.update(linked_job=out["id"])
            topics.index(s)[r]["version"] += 1
        if op == "task" and not actor:
            governance.adopt(s, s["jobs"][out["id"]])
        if not actor and op in ("retry", "reassign"):
            leader_session.dispatch(s, s["jobs"][d["id"]])
        if op == "identity":
            for project in out["projects"]:
                project["mapped"] = bool(
                    s["projects"][project["id"]].get("repo", "").strip()
                )
        if op == "state":
            from . import machines

            out.pop("_machines", None)
            out["agents"] = {k: model.agent_choices(s, a) for k, a in s["agents"].items()}
            out["machines"] = machines.hosts(s)
            out["providerFallbacks"] = s["_specialists"].get("fallbacks", {})
            out.pop("_operations", None)
            out["operations"] = operations.overview(s, getattr(self, "library", None))
            out.pop("_specialists", None)
            out["skillTests"] = specialists.test_summary(s)
            out["specialists"] = specialists.dashboard(
                s, getattr(self, "library", None)
            )
            out.pop("_talk", None)
            out["talk"] = summary(s)
            out.pop("_leadership", None)
            out["leadership"] = leadership.dashboard(s)
        if actor and op == "sync":
            control = s["agents"][actor]["control"]
            control["catalog"] = model.worker_catalog(
                control["tools"], d.get("catalog")
            )
            if out.get("mode") == "running":
                try:
                    model.require_model(s, out["route"])
                    model.validate_host(control, out["route"])
                    control.pop("blocked", None)
                except ValueError as err:
                    control["blocked"] = str(err)
                    out["mode"] = "stopped"
                    out.pop("route", None)
        if actor and op == "finish" and len(s["events"]) > before:
            job = s["jobs"][d["id"]]
            enrichment.capture(s, job, "")
            for e in s["events"][before:]:
                if e["kind"] in ("result", "alert"):
                    e.update(job=job["id"], attempt=job["attempt"])
        return out

    def run(self, op, d, key=None, *, local=None):
        if op == "fabric" and key and d.get("action") == "machine":
            from . import machines

            return machines.exchange(self, super().run, key, d["payload"])
        if local and op == "sync":
            d = dict(d, catalog=specialists.providers.host_catalog(d["tools"]))
        if "_session_catalog" in d:
            d = {k: v for k, v in d.items() if k != "_session_catalog"}
        if (key is None and getattr(getattr(self, "sessions", None), "native", False)
                and (op in ("state", "control", "machine_developer", "v2_chat_model", "v2_provider_fallback")
                     or op == "ops_action" and d.get("action") in ("policy", "runtime_settings"))):
            tools = ["Codex CLI", "Claude Code CLI", "Qwen CLI"]
            report = specialists.providers.host_catalog(tools)
            d = dict(d, _session_catalog=(report, time.time()))
        out = super().run(op, d, key, local=local)
        if (op in ("ops_final", "ops_action")
                or op == "v2_tool" and d.get("tool") in ("sign_off", "report", "defer")):
            sync = getattr(self, "issue_worker", None)
            if sync:
                sync.wake()
        if local and op == "finish":
            self.notify()
        return out

    def notify(self):
        pass
