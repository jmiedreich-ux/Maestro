"""Conversation, approval and assignment transitions share the workspace transaction."""

import re
import secrets
import time

import model
from . import (
    specialists,
    project_chat,
    topics,
    operations,
    governance,
    handbooks,
    deferred,
    leadership,
    context as memory,
    stewards,
    enrichment,
    components,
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
GUIDE = """Write in plain English. Say what changed, what matters and what you need. Use one to three short sentences, up to 420 characters. Skip greetings, filler, repeated acknowledgments, technical jargon, logs, command lines, tool names and progress chatter. Use technical language only when asked privately. Never invent events or speak for another person."""
NOISE = re.compile(
    r"(?im)(^\s*(?:[\[{>$|]|PS>|Traceback|INFO[: ]|DEBUG[: ]|ERROR:|Running (?:tool|command)|Calling (?:tool|function)|tool[_ ](?:call|output)|(?:bash|powershell|cmd\.exe)\b)|```|\b(?:stdout|stderr|exit code|function_call|exec_command|tool_calls?)\b|(?:^|\s)(?:git (?:status|diff|commit)|npm run|python -m)\b|\|.*\||\*\*)"
)


def plain(text):
    return bool(
        text.strip()
        and len(text) <= 420
        and not NOISE.search(text)
        and not re.search(
            r"(?i)\b(?:tool running|running (?:a |the )?tool|executing (?:a |the )?command|tool invocation|tooling call|shell command|tokens? used|stack trace|subprocess|cmd\.exe)\b",
            text,
        )
        and len(text.splitlines()) <= 3
        and len(re.split(r"(?<=[.!?])\s+", text.strip())) <= 3
    )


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
                set(group["members"]) <= set(p["team"]),
                "Membership changed. Start a new group.",
            )
    elif kind == "channel":
        check(key in CHANNELS or room in topics.index(s), "Unknown conversation")
    elif kind == "dm" and key in specialists.ROLES:
        check(p is not None, "Select a project for this workspace agent.")
    else:
        require_entry(s["agents"], key)
        if write and p:
            check(key in p["team"], "Choose a current team member")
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
        mention=bool(re.search(r"(?i)@captain\b", text)),
    )
    rows.append(m)
    return m


def mentions(s, p, text):
    return [
        aid
        for aid in p["team"]
        if re.search(
            r"(?i)(?<!\w)@" + re.escape(s["agents"][aid]["name"]) + r"(?!\w)", text
        )
    ]


def team_post(s, job, actor, tag, text):
    if not project_chat.conversational(text):
        return False

    p = s["projects"][job["project"]]
    signal = (
        "job/" + job["id"]
        if tag == "topic"
        and re.search(
            r"(?i)\b(blocked|blocker|risk|conflict|decision|regression|cannot|failure|dependency)\b",
            text,
        )
        else ""
    )
    r = (
        topics.route(s, p, actor, text, job, signal)
        if signal or job.get("room")
        else project_room(p["id"])
    )
    post = append(s, r, actor, text)
    signal = signal or re.match(r"(?i)^(blocked|attention)\b", text)
    post.update(
        mention=bool(signal) or post["mention"],
        attention=bool(signal) or post["mention"],
    )
    topics.after_reply(s, r, {}, post, p, work_update=True)
    return True


def question(s, p, actor, text, post, members, room):
    targets = mentions(s, dict(team=members), text)
    if topics.requested(text) and len(targets)==1 and targets[0]!=actor:
        topics.dispatch_reply(s,room,p,post,targets[0])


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


def visible(m):
    return {
        k: v
        for k, v in m.items()
        if k not in ("lease", "deadline", "revision", "route", "leader_offer")
    }


def routine_ids(rows):
    return {m["id"] for m in rows if not project_chat.discussion(m)}


def summary(s):
    from . import closeout
    data = book(s)
    # Every project has one shared room, even before its first message.
    rooms = {project_room(pid): dict(last=0, unread=0) for pid in s["projects"]}
    for room, rows in data["rooms"].items():
        if not rows:
            continue
        raw = rows
        if room.startswith("channel."):
            rows = project_chat.displayed(raw)
        unseen = [m for m in rows if not m["seen"]]
        latest = rows[-1] if rows else None
        rooms[room] = dict(
            leader_turns={m["id"]:s["jobs"][m["leader_job"]]["state"] for m in rows
                          if m.get("leader_job") in s["jobs"] and s["jobs"][m["leader_job"]]["state"] in ("queued","running")},
            tail=raw[-1]["id"],
            preview=memory.clip(memory.effective(latest), 110) if latest else "",
            speaker=latest["author"] if latest else "",
            last=rows[-1]["at"] if rows else 0,
            version=topics.index(s).get(room, {}).get("version", 0),
            feedback=sum(m.get("feedback", {}).get("version", 0) for m in rows),
            cleared=sum(bool(m.get("cleared")) for m in raw),
            answering=sum(m.get("status") == "answering" for m in rows),
            unread=len(unseen),
            mentions=sum(m["mention"] for m in unseen),
            pending=sum(m.get("status") in ("waiting", "answering") for m in rows),
            failed=sum(
                m.get("status") == "failed" and not m.get("resolved") for m in rows
            ),
        )
    return dict(
        alerts=sorted(
            [
                dict(
                    room=r,
                    id=m["id"],
                    author=m["author"],
                    parent=m["parent"],
                    at=m["at"],
                )
                for r, rows in data["rooms"].items()
                for m in rows
                if not m["seen"]
                and m["mention"]
                and (
                    not r.startswith("channel.")
                    or project_chat.discussion(m)
                    and not m.get("cleared")
                )
            ],
            key=lambda x: x["at"],
            reverse=True,
        )[:30],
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
            check(previous["author"]=="captain" and previous["text"]==field(d,"text",3000)
                  and previous["parent"]==d.get("parent","") and previous["intent"]==d.get("intent","Discuss")
                  and previous.get("client_reply","")==d.get("reply_to","")
                  and previous.get("client_target","")==d.get("target",""),"Message ID already used.")
            return visible(previous)
        check(not any(v.get("client_id")==token for v in data.get("trash",{}).get(r,{}).get("rows",[])),
              "This chat was deleted. Restore it before retrying.")
        result=owner(s,op,dict(d,client_id=""))
        saved=next(v for v in reversed(rows) if v["id"]==result["id"])
        saved.update(client_id=token,client_reply=d.get("reply_to",""),client_target=d.get("target",""))
        return dict(result,client_id=token)
    if op == "catchup":
        p = require_entry(s["projects"], d["project"])
        lead = p["lead"]
        check(
            lead == d["leader"], "The project Leader changed. Reopen the conversation."
        )
        r = "dm." + p["id"] + "." + lead
        rows = data["rooms"].get(r, [])
        check(
            not any(
                m.get("catchup") and m.get("status") in ("waiting", "answering")
                for m in rows
            ),
            "A catch-up is already pending.",
        )
        owner(
            s,
            "post",
            dict(
                room=r,
                text="Summarize recent project progress, decisions, outstanding blockers and next steps using only shared work.",
            ),
        )
        data["rooms"][r][-1]["catchup"] = True
        return dict(leader=lead)
    if op == "group":
        pid = d["project"] or "all"
        project = None if pid == "all" else require_entry(s["projects"], pid)
        members = list(dict.fromkeys(d["members"]))
        check(2 <= len(members) <= 24, "Choose at least two different agents.")
        check(
            not project
            or (
                project["status"] != "archived" and set(members) <= set(project["team"])
            ),
            "Choose current project members.",
        )
        check(
            all(require_entry(s["agents"], x)["enabled"] for x in members),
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
                    view in (None, "discussion", "activity"),
                    "Choose project discussion",
                )
                routine = routine_ids(rows)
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
            return dict(messages=page, more=len(selected) > 60)
        if op == "seen":
            ids = set(d["ids"])
            for m in rows:
                if m["id"] in ids:
                    m["seen"] = True
            return {}
        if op in ("resend", "cancelReply"):
            m = require_entry({x["id"]: x for x in rows}, d["id"])
            if op == "cancelReply":
                check(
                    m.get("status") in ("waiting", "answering", "failed"),
                    "This reply is no longer pending",
                )
                m["status"] = "cancelled"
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
                check(
                    sum(x["target"] == m["target"] for _, x in pending(s)) < 12,
                    "This agent has twelve pending replies",
                )
                m["status"] = "waiting"
                m["queued"] = time.time()
            return {}
        text = field(d, "text", 3000)
        ref = d.get("reply_to") or d.get("parent")
        quoted = next((x for x in rows if x["id"] == ref), None) if ref else None
        if ref:
            check(
                quoted
                and (quoted["parent"] == d.get("parent", "") or ref == d.get("parent")),
                "Reply in the original conversation",
            )
        if (kind == "channel" and quoted and quoted.get("verification_job")
                and not leader_session.active(s,s["jobs"].get(quoted["verification_job"],{}))):
            from . import coordination
            response = coordination.reply(s, room, quoted, text, d.get("parent", ""))
            if response:
                return response
        if kind == "channel" and (
            room in topics.index(s)
            or (room==project_room(p["id"]) and (governance.chat_instruction(text)
                or any(x.get("room")==room and x["state"] in ("Active","Reviewing","Attention")
                       for x in operations.book(s)["plans"].values())))
            or topics.names(s, p, text)
            or (quoted and quoted["author"] in specialists.ROLES)
        ):
            if (not quoted and not d.get("parent")) or (
                quoted
                and re.search(
                    r"(?i)\b(?:implement|backlog|add (?:this|that) to the next sprint)\b",
                    text,
                )
            ):
                msg = append(s, room, "captain", text, d.get("parent", ""))
                if quoted:
                    msg["reply_to"] = quoted["id"]
                response = governance.command(s, p, room, text, msg, quoted)
                if response:
                    return dict(visible(msg), confirmation=response)
                rows.pop()
            return topics.post(s, p, room, d, quoted)
        target = d.get("target", "") if shared else key
        if shared:
            if kind == "channel":
                members = p["team"]
            names = mentions(s, dict(team=members), text)
            check(not target or target in members, "Choose a participant")
            check(target or len(names) <= 1, "Choose one participant to answer")
            if not target and names:
                target = names[0]
            if not target and not re.search(r"(?<!\w)@\w", text):
                eligible = [
                    i
                    for i in members
                    if s["agents"][i]["enabled"]
                    and s["agents"][i]["runtime"] in model.engines.TOOLS
                ]
                addressed = [
                    i
                    for i in members
                    if re.match(
                        re.escape(s["agents"][i]["name"]) + r"(?=[,:!?.\s]|$)",
                        text,
                        re.I,
                    )
                ]
                if len(addressed) == 1:
                    target = addressed[0]
                elif (
                    quoted and quoted["author"] in eligible and not quoted.get("system")
                ):
                    target = quoted["author"]
                elif "?" in text or re.match(
                    r"(?i)^(who|what|where|why|when|how|can you|could you|please)\b",
                    text,
                ):
                    lead = p["lead"] if p else leadership.primary(s)
                    if lead in eligible:
                        target = lead
        if kind == "dm" and key in specialists.ROLES:
            check(sum(x["target"] == key for _, x in pending(s)) < 12,
                  "This agent has twelve pending replies")
        elif target:
            a = require_entry(s["agents"], target)
            check(not p or target in p["team"], "Choose a member of this project")
            check(
                a["enabled"] and a["runtime"] in model.engines.TOOLS,
                "This agent needs an enabled, supported CLI to reply.",
            )
            check(
                sum(
                    x.get("target") == target
                    and x.get("status") in ("waiting", "answering")
                    for msgs in data["rooms"].values()
                    for x in msgs
                )
                < 12,
                "This agent has twelve pending replies",
            )
        m = append(
            s, room, "captain", text, d.get("parent", ""), d.get("intent", "Discuss")
        )
        if ref:
            m["reply_to"] = ref
        if target:
            m.update(target=target, status="waiting", queued=time.time())
            if kind=="dm" and quick_question(s,m,room):
                m["quick"]=True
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
        if prior:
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


def expire(s):
    for room, m in pending(s):
        try:
            _, p, _ = scope(s, room, True)
            if m.get("catchup") and m["target"] != p["lead"]:
                raise ValueError
            if m["target"] in specialists.ROLES:
                limit = (
                    m.get("deadline", 0)
                    if m["status"] == "answering"
                    else m["queued"] + 3600
                )
                if time.time() > limit:
                    raise ValueError
                continue
            if p and m["target"] not in p["team"]:
                raise ValueError
            a = s["agents"][m["target"]]
            if not a["enabled"]:
                raise ValueError
            if m["status"] == "answering":
                if m["deadline"] < time.time() or m["revision"] != a.get(
                    "control", {}
                ).get("revision"):
                    raise ValueError
            elif m["queued"] + 3600 < time.time() and not (
                m.get("reply_requested") and p and any(j["agent"]==m["target"] and j["state"]=="running"
                    and j["project"]==p["id"] for j in s["jobs"].values())
            ):
                raise ValueError
        except ValueError:
            m["failure"]="Conversation delivery expired or the runtime changed."
            m["status"] = "failed"


def public_context(s, p, query=""):
    return memory.project(s, p, query)


# Standing duties apply across conversations. Project authority depends on the
# actual lead of the selected project, which can change independently of role.
RESPONSIBILITIES = {
    "Code & Fidelity Reviewer": stewards.REVIEW_DUTY,
    "Librarian": "Maintain the Maestro Component Library catalog, versions, usage notes and discoverability. Catalog authorized references, check sources, find duplicate lessons and flag conflicts. Never change identity or permissions or disclose private records.",
    "Director of Engineering Excellence": components.DIRECTOR,
    "Leader": (
        "Plan the work and advise the Captain. On projects you lead, define team "
        "responsibilities and communication rules, coordinate the team, delegate "
        "approved work to project members, review results and report blockers. "
        + components.RULES
    ),
    "MCL Engineer": handbooks.ROLES["MCL Engineer"],
    "Developer": (
        "Implement and test assigned changes, coordinate with the project lead, "
        "and report evidence, risks and blockers. " + components.RULES
    ),
    "System administrator": (
        "Assess and maintain assigned systems within the approved scope, "
        "diagnose problems and report findings to the project lead."
    ),
}


# Match the whole message. A question mark is not evidence of read-only intent.
_STATUS_QUERY = re.compile(
    r"(?:status(?: update)?|(?:any|what(?:'s| is) the latest) updates?"
    r"|(?:what(?:'s| is) (?:the |our |my )?(?:current )?|)(?:project |sprint |assignment |work )?(?:progress|status)"
    r"|what(?:'s| is) (?:left|next|remaining|pending|blocked|in progress|the latest)"
    r"|(?:where are we|how (?:are we doing|is it going|is the (?:sprint|project) going))"
    r"|how much (?:more )?work (?:is left|remains|is needed)"
    r"|who(?:'s| is) (?:working|leading|handling this|working on (?:it|this))"
    r"|(?:is|are) (?:it|we|the sprint|the project) (?:done|finished|blocked|complete|on track)"
    r"|(?:project |delegation )?budget)"
)


def quick_question(s,m,room):
    a=s["agents"].get(m.get("target"),{})
    kind,pid,_=room.split(".")
    if not (kind in ("channel","dm") and a.get("local") and a.get("role")=="Leader"
            and a.get("control",{}).get("route",{}).get("runtime") in ("Codex CLI","Claude Code CLI")
            and m["author"]=="captain" and m.get("intent","Discuss")=="Discuss"
            and not any(m.get(k) for k in ("remaining","system","catchup","reply_to","parent","followup"))):
        return False
    if pid!="all" and s["projects"].get(pid,{}).get("lead")!=m["target"]:
        return False
    text=m["text"].strip().casefold().replace("’","'")
    if len(text)>140 or "\n" in text:
        return False
    text=re.sub("^@"+re.escape(a["name"].casefold())+r"[,:]?\s+","",text)
    return bool(_STATUS_QUERY.fullmatch(text.rstrip("?. ").strip()))


def quick_facts(s,room,actor,p):
    """Keep workspace DMs at overview level and project conversations inside their room."""
    private=room.startswith("dm.")
    projects=[p] if p else [v for v in s["projects"].values() if v["lead"]==actor and v["status"]!="archived"]
    b=operations.book(s)
    result=[]
    for project in projects:
        pid=project["id"]
        sprint=b["sprints"].get(pid,{})
        plans=[x for x in b["plans"].values() if x["project"]==pid and
               (private or (x.get("room") or project_room(pid))==room)]
        def by_recency(x):
            return (x["state"] in ("Active","Reviewing","Attention","Integrating","Reviewed"),
                    x.get("ended") or x.get("progress") or x["created"])
        jobs=[j for j in s["jobs"].values() if j["project"]==pid and
              (private or (j.get("room") or project_room(pid))==room)]
        row=dict(name=project["name"],status=project["status"],leader=topics.label(s,project["lead"]),
                 sprint_state=sprint.get("state","Idle"),sprint_number=sprint.get("number",0),
                 assignments={k:sum(x["state"]==k for x in plans) for k in sorted({x["state"] for x in plans})},
                 active=[dict(agent=topics.label(s,j["agent"]),state=j["state"]) for j in jobs
                         if j["state"] in ("running","queued")][:8])
        if p:
            row["work"]=[]
            for x in sorted(plans,key=by_recency,reverse=True)[:5]:
                source=x.get("room") or project_room(pid)
                messages=project_chat.displayed(book(s)["rooms"].get(source,[])) if source.startswith("channel."+pid+".") else []
                update=next((memory.effective(v)[:420] for v in reversed(messages)
                             if v.get("assignment")==x["id"] and v["author"]==actor and not v.get("system")
                             and not v.get("feedback",{}).get("dismissed")),"")
                row["work"].append(dict(state=x["state"],objective=x["task"][:250],
                    reason=x.get("reason","")[:280],delivery=x.get("receipt","")[:350],
                    limitations=x.get("limitations",[])[:3],earlier_leader_update=update))
        result.append(row)
    return result


def quick_turn(s,room,m,actor,control,p):
    route=dict(control["route"])
    levels=control.get("catalog",{}).get(route["runtime"],{}).get("models",{}).get(route["model"],[])
    if "low" in levels and route["level"] in ("medium","high","xhigh","max"):
        route["level"]="low"
    rows=book(s)["rooms"][room]
    if room.startswith("channel."):
        rows=project_chat.displayed(rows)
    recent=[v for v in rows if v["at"]<m["at"] and not v.get("system")
            and not v.get("feedback",{}).get("dismissed") and
            (v.get("parent")==m.get("parent") or v["id"] in (m.get("reply_to"),m.get("parent")))]
    context=dict(name=topics.label(s,actor),scope=room.split(".")[0],
        project=p["name"] if p else "",live_projects=quick_facts(s,room,actor,p),
        discussion=[dict(name=topics.label(s,v["author"]),text=memory.effective(v)[:500]) for v in recent[-6:]],
        question=m["text"])
    m["reply_effort"]=route.get("level","")
    m["reply_provider"]=route["runtime"]
    m["reply_model"]=route["model"]
    return dict(id=m["id"],lease=m["lease"],route=route,quick=True,context=context)


def claim(s, actor, out):
    if out.get("mode") != "running":
        return
    c = s["agents"][actor]["control"]
    model.require_model(s, c["route"])
    if c["route"]["runtime"] not in c["tools"]:
        return
    requests = [(r, m) for r, m in pending(s) if m["target"] == actor]
    if not requests or any(m["status"] == "answering" for _, m in requests):
        return
    # Recheck before dispatch if the configured provider or project Leader changed.
    for room,msg in requests:
        if msg.get("quick") and not quick_question(s,msg,room):
            msg.pop("quick",None)
    # Keep an explicit request queued until the worker is free in this project.
    busy={j["project"] for j in s["jobs"].values() if j["agent"]==actor and j["state"]=="running"}
    requests=[(r,m) for r,m in requests if m.get("quick") or r.split(".")[1] not in busy]
    if not requests:
        return
    room, m = min(requests, key=lambda x: x[1]["queued"])
    kind, p, key = scope(s, room, True)
    m.update(
        status="answering",
        deadline=time.time() + 120,
        revision=c["revision"],
        lease=model.token(),
    )
    if m.get("quick"):
        out["conversation"]=quick_turn(s,room,m,actor,c,p)
        return
    rows = book(s)["rooms"][room]
    recalled = (
        {}
        if m.get("catchup")
        else memory.recall(
            s,
            project_chat.displayed(rows)
            if kind == "channel" and not m.get("system")
            else rows,
            m,
        )
    )
    if m.get("reply_to"):
        ref = next((x for x in rows if x["id"] == m["reply_to"]), None)
        if ref:
            recalled["reply_to"] = dict(
                author="Captain"
                if ref["author"] == "captain"
                else topics.label(s, ref["author"]),
                text=memory.clip(memory.effective(ref), 1000),
            )
    agent = s["agents"][actor]
    project = public_context(s, p, m["text"]) if p else {}
    if p:
        project["leader"] = s["agents"][p["lead"]]["name"]
        project["can_reply"] = [
            s["agents"][i]["name"]
            for i in p["team"]
            if s["agents"][i]["enabled"]
            and s["agents"][i]["runtime"] in model.engines.TOOLS
        ]
        project["you_lead"] = p["lead"] == actor
    if kind == "channel":
        project = topics.scoped_project(s, p, room, m)
        project.update(leader=topics.label(s, p["lead"]), you_lead=p["lead"] == actor)
    if kind == "group":
        group_ids = book(s)["groups"][key]["members"]
        project["can_reply"] = [
            s["agents"][i]["name"]
            for i in group_ids
            if s["agents"][i]["enabled"]
            and s["agents"][i]["runtime"] in model.engines.TOOLS
        ]
        recalled["participants"] = [
            s["agents"][i]["name"] for i in book(s)["groups"][key]["members"]
        ]
    if p and kind in ("dm", "plan") and p["lead"] == actor:
        updates = [
            x
            for x in book(s)["rooms"].get(project_room(p["id"]), [])
            if not x.get("feedback", {}).get("dismissed")
        ]
        project["conversation_oversight"] = [
            dict(
                title=topics.display_title(v),
                state=topics.overview(s, r, v)["status"],
                summary=topics.brief(s, r)["latest"][-1:],
            )
            for r, v in topics.index(s).items()
            if v["project"] == p["id"] and v["state"] != "Completed"
        ]
        project["conversation_oversight"].sort(
            key=lambda x: x["state"] != "Needs attention"
        )
        project["recent_public_updates"] = [
            dict(
                speaker="Workspace"
                if x.get("system")
                else topics.label(s, x["author"]),
                text=memory.clip(memory.effective(x), 260),
                at=x["at"],
            )
            for x in updates[-10:]
        ]
        project["proposals"] = [
            x["text"]
            for x in book(s)["plans"].get(p["id"], [])
            if x["status"] == "Proposed" and x.get("leader") == actor
        ][-12:]
    if m.get("catchup"):
        project.pop("proposals", None)
        previous = max(
            (
                x["at"]
                for x in rows
                if x.get("catchup") and x["status"] == "answered" and x["at"] < m["at"]
            ),
            default=0,
        )
        recent = [x for x in updates if x["at"] > previous]
        project["recent_public_updates"] = [
            dict(
                speaker="Workspace"
                if x.get("system")
                else s["agents"].get(x["author"], {}).get("name", "Captain"),
                text=memory.clip(memory.effective(x), 300),
                at=x["at"],
            )
            for x in recent[-18:]
        ]
        project["updates_since_last_summary"] = len(recent)
        project["previous_summary_at"] = previous
    out["conversation"] = dict(
        id=m["id"],
        lease=m["lease"],
        route=c["route"],
        context=dict(
            name=agent["name"],
            role=agent["role"],
            responsibilities=RESPONSIBILITIES[agent["role"]],
            skills=agent.get("skills", ""),
            room=kind,
            project=project,
            **recalled,
            boundary=room,
            context_policy=memory.POLICY,
            workspace=dict(handbook=memory.clip(s.get("handbook", ""), 1800)),
            intent=m["intent"],
            speaker="Workspace"
            if m.get("system")
            else "Captain"
            if m["author"] == "captain"
            else topics.label(s, m["author"]),
            message=m["text"],
            reply_requested=m.get("reply_requested",False),
            may_consult=kind in ("channel", "group")
            and m["author"] == "captain"
            and not m.get("system"),
            catchup=m.get("catchup", False),
            coordination=m.get("coordination", False),
            coordinates_topic=bool(
                kind == "channel" and room in topics.index(s) and actor == p["lead"]
            ),
        ),
    )
    if p:
        from . import workspaces
        spec=workspaces.describe(s,actor,p["id"],m.get("assignment",""),room)
        out["conversation"]["workspace_spec"]=spec
        out["conversation"]["context"]["runtime_status"]=workspaces.runtime(s,actor,p["id"])
        if actor==p["lead"]:
            out["conversation"]["context"]["team_runtime"]=[workspaces.runtime(s,i,p["id"]) for i in p["team"]]
    if kind=="channel" and m.get("oversight") and actor==p["lead"]:
        row=next((r for r in specialists.records(s) if r["id"]==m["oversight"] and r["project"]==p["id"]
                  and r.get("handoff",{}).get("message")==m["id"]),None)
        if row:
            out["conversation"]["context"]["oversight_report"]=row["answer"][:3800]
    # Never expose private operating context to channels or unassigned Leaders.
    if (
        agent["role"] == "Leader"
        and not m.get("system")
        and not m.get("catchup")
        and m["author"] == "captain"
        and kind in ("dm", "plan")
        and (not p or p["lead"] == actor)
    ):
        m["leader_offer"] = True
        out["conversation"]["context"]["maestro"] = leadership.briefing(s, actor, p)


def answer(s, actor, d):
    room, m = next(
        (
            (r, x)
            for r, x in pending(s)
            if x["id"] == d.get("id")
            and x["target"] == actor
            and x["status"] == "answering"
        ),
        ("", None),
    )
    if not m or not secrets.compare_digest(m["lease"], field(d, "lease")):
        raise PermissionError
    kind, p, key = scope(s, room, True)
    text = field(d, "text", 3000, True)
    if m.get("quick") and m.get("reply_provider") in ("Codex CLI","Claude Code CLI"):
        specialists.run(s,None,"special_usage",dict(model=m["reply_provider"]+" / "+m["reply_model"]+" · quick chat",success=bool(text),usage={}))
    if not text:
        m["failure"]="The runtime returned no message."
        m["status"] = "failed"
        return {}
    rid = None
    if m.get("leader_offer") and d.get("proposal") is not None:
        try:
            rid = leadership.from_chat(s, actor, room, p, m, d["proposal"])
        except ValueError as exc:
            text = (
                "No changes were made. I couldn’t create the proposal. "
                + str(exc)[:180]
            )
    elif kind == "plan" and d.get("milestone"):
        propose(s, p, field(d, "milestone", 1200), actor)
    m["status"] = "answered"
    msg = append(
        s,
        room,
        actor,
        text,
        m["parent"],
    )
    msg["reply_to"] = m["id"]
    if m.get("oversight"):
        msg["attention"]=bool(p and actor==p["lead"] and re.match(r"(?i)^@captain\b",text.strip()))
        msg["mention"]=msg["attention"]
        m["resolved"]=True
    if m.get("followup"):
        msg["mention"] = True
    if m["author"] == "captain" and not m.get("system"):
        msg["mention"] = True
        if kind == "group":
            question(
                s,
                p,
                actor,
                text,
                msg,
                book(s)["groups"][key]["members"],room,
            )
    if m.get("quick"):
        m["reply_seconds"]=round(time.time()-m["queued"],2)
    elif m.get("oversight"):
        topic=topics.index(s).get(room)
        if topic:
            topic["version"]+=1
    elif kind == "channel":
        topics.after_reply(s, room, m, msg, p)
    if rid:
        msg["review"] = rid
    return {}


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
        "attention": "Blocked",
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
            if j["state"] == "attention":
                msg.update(attention=True, mention=True, seen=False)
            topics.index(s)[dest]["version"] += 1
        if first:
            msg.update(at=j.get("ended", j.get("started", j["created"])), seen=True)
            changed.add(p["id"])
        elif (
            j["state"] == "attention"
            and p["lead"] != j["agent"]
            and p["status"] == "active"
        ):
            lead = s["agents"][p["lead"]]
            if (
                lead["enabled"]
                and lead.get("control", {}).get("mode") == "running"
                and sum(m["target"] == p["lead"] for _, m in pending(s)) < 12
            ):
                msg.update(
                    target=p["lead"],
                    queued=time.time(),
                    status="waiting",
                    coordination=True,
                )
    for pid in changed:
        data["rooms"][project_room(pid)].sort(key=lambda x: x["at"])


from . import agent_files, leader_session


class Workspace(model.Store):
    def transition(self, s, actor, op, d):
        s.setdefault("_specialists", {})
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
            if op in ("ops_tick", "ops_final", "ops_action"):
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
            if op == "special_result":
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
        if specialists.active(getattr(self, "library", None)):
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
            if op in ("finish", "decision", "milestone", "edit", "leader_delivery") or (
                op in ("post", "topic", "answer", "resend")
                and any(msg["target"] in specialists.ROLES for _, msg in pending(s))
            ):
                self.library.team.wake.set()
        return result

    def handle(self, s, actor, op, d):
        expire(s)
        if not actor and op=="close_sprint_chat":
            from . import closeout
            return closeout.acknowledge(s,d["room"],d["id"])
        if not actor and op == "execution_history":
            return project_chat.history(s, d["project"], d["kind"], d["id"])
        if not actor and op == "tidy_chat":
            return project_chat.tidy(s, d["room"], d["action"], d["message"])
        if not actor and op == "topic":
            return topics.operation(s, d)
        if not actor and op == "report_feedback":
            return report_feedback(s, d)
        if not actor and op == "defer":
            result = deferred.change(s, d)
            if d["action"] == "save" and d.get("room") in topics.index(s):
                deferred.source(s, d["room"], d["message"])["resolved"] = True
                topics.index(s)[d["room"]]["version"] += 1
            return result
        if not actor and op == "entry":
            m = deferred.source(s, d["room"], d["message"])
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
            return owner(s, op, d)
        if actor and op == "answer":
            return answer(s, actor, d)
        if op.startswith("leader_"):
            if actor:
                raise PermissionError
            return leadership.captain(s, op, d)
        before = len(s["events"])
        proposals = []
        lesson = (
            d.get("lesson", "")
            if actor and op == "finish" and d.get("ok") is True
            else ""
        )
        if actor and op == "finish":
            d = dict(d)
            d.pop("_dependency", None)
            # A retry of a completed lease must never duplicate its proposal.
            j = s["jobs"].get(d.get("id"))
            p = s["projects"][j["project"]] if j else None
            if (
                j
                and j.get("planning")
                and j["state"] == "running"
                and d.get("ok") is True
            ):
                check(actor == p["lead"], "The project Leader changed.")
                check(
                    not any(
                        d.get(k)
                        for k in (
                            "assignments",
                            "rules",
                            "lesson",
                            "reassign",
                            "artifact",
                            "edits",
                        )
                    ),
                    "Planning cannot initiate work.",
                )
                check(
                    governance.acceptance.parse_plan(d.get("result", "")),
                    "Purpose, required evidence and limitations must be stated before work.",
                )
            if (
                j
                and j["state"] == "running"
                and p["lead"] == actor
                and d.get("ok") is True
            ):
                d = dict(d)
                if j.get("recovery_for"):
                    check(
                        not any(
                            d.get(k)
                            for k in (
                                "assignments",
                                "reassign",
                                "artifact",
                                "rules",
                                "lesson",
                                "edits",
                            )
                        ),
                        "Recovery accepts only a scoped decision.",
                    )
                if j.get("review_of") and j.get("acceptance_gate"):
                    if (
                        governance.acceptance.verdict(d.get("result", ""))
                        not in governance.acceptance.APPROVED
                    ):
                        d["ok"] = False
                if (
                    j.get("review_of")
                    or j.get("investigation")
                    or j.get("linked_review")
                ):
                    check(
                        not any(
                            d.get(k)
                            for k in (
                                "assignments",
                                "rules",
                                "reassign",
                                "lesson",
                                "artifact",
                            )
                        ),
                        "Leader review must be read-only.",
                    )
                    if (
                        d.get("result", "")
                        .lstrip("*# ")
                        .upper()
                        .startswith("ATTENTION")
                    ):
                        d["ok"] = False
                assignments = d.get("assignments", [])
                if leader_session.active(s,j):
                    assignments = []  # Transport validated by model.dispatch and Leader session scope checks.
                if isinstance(assignments, list) and assignments:
                    from . import capacity

                    dep = None
                    linking = any(
                        isinstance(item, dict) and "link" in item
                        for item in assignments
                    )
                    if linking:
                        check(
                            len(assignments) == 1 and isinstance(assignments[0], dict),
                            "Link only one related job at a time.",
                        )
                    problem = (
                        ""
                        if linking
                        else specialists.invalid_delegation(
                            s, p, assignments, getattr(self, "library", None)
                        )
                    )
                    if not problem:
                        dep, problem = capacity.validate(s, j, assignments)
                    if dep:
                        check(
                            not any(
                                d.get(k)
                                for k in (
                                    "edits",
                                    "artifact",
                                    "reassign",
                                    "rules",
                                    "lesson",
                                )
                            ),
                            "Link evidence separately.",
                        )
                        d["_dependency"] = dep
                        d["assignments"] = assignments = []
                    if problem:
                        d.update(
                            ok=False,
                            assignments=[],
                            result="Delegation blocked. "
                            + problem
                            + " Review available capacity, scope and qualifications.\n"
                            + str(d.get("result", ""))[:28000],
                        )
                        assignments = []
                        d.pop("rules", None)
                        d.pop("lesson", None)
                        lesson = ""
                    local = [
                        x
                        for x in assignments
                        if isinstance(x, dict) and x.get("agent") in specialists.ROLES
                    ]
                    if local:
                        check(
                            len(assignments) == 1 and local[0]["agent"] != "dee",
                            "Request one independent review at a time. DEE cannot be assigned.",
                        )
                        check(
                            specialists.active(getattr(self, "library", None)),
                            "Local review unavailable.",
                        )
                        referral = specialists.add(
                            s,
                            local[0]["agent"],
                            p,
                            "Leader review",
                            field(local[0], "task", 3000),
                            leader=actor,
                        )
                        referral["job"] = j["id"]
                        d["assignments"] = []
                if "rules" in d:
                    rules = field(d, "rules", 4000, True)
                    d.pop("rules")
                    if rules != p.get("rules", ""):
                        proposals.append(
                            dict(op="edit_project", project=p["id"], rules=rules)
                        )
                if d.get("lesson"):
                    proposals.append(
                        dict(
                            op="learn",
                            scope="project",
                            project=p["id"],
                            text=field(d, "lesson", 2000),
                        )
                    )
                    d.pop("lesson")
        previous_jobs = set(s["jobs"]) if op in ("task", "finish") else None
        if op == "finish" and actor:
            prior = s["jobs"].get(d["id"], {})
            managed = operations.book(s)["plans"].get(prior.get("assignment"))
            if (
                managed
                and prior.get("state") == "running"
                and d.get("ok")
                and d.get("reassign")
            ):
                moves = d["reassign"]
                check(
                    isinstance(moves, list)
                    and all(
                        isinstance(v, dict) and v.get("id") in managed["jobs"]
                        for v in moves
                    ),
                    "Reassignment outside the current scope.",
                )
                check(
                    managed["moves"] + len(moves)
                    <= operations.limits(s, managed["project"])["reassignments"]
                    + managed["extra"],
                    "Reassignment limit reached.",
                )
                managed["moves"] += len(moves)
            if prior.get("deadline") and time.time() > prior["deadline"]:
                d = dict(
                    id=d["id"],
                    lease=d["lease"],
                    ok=False,
                    result="Execution time exhausted. Review before retrying.",
                )
        if op in ("retry", "reassign", "close") and not actor:
            governance.guard_job(s, op, d)
        chatting={r.split(".")[1] for r,m in pending(s) if m["target"]==actor and m["status"]=="answering" and not m.get("quick")} if op=="poll" else set()
        out = model.dispatch(
            s, actor, op, d, eligible=lambda job: job["project"] not in chatting and governance.eligible(s, job)
        )
        if actor and op == "beat" and ("crew_mail" in d or "crew_progress" in d):
            from . import coordination

            coordination.beat(s, actor, s["jobs"][d["id"]], d, out)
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
            msg.update(resolved=True, linked_job=out["id"])
            topics.index(s)[r]["version"] += 1
        if actor and op == "finish":
            origin = s["jobs"][d["id"]].get("room")
            if origin:
                for jid in set(s["jobs"]) - previous_jobs:
                    child = s["jobs"][jid]
                    if child["project"] == s["jobs"][d["id"]]["project"]:
                        child["room"] = origin
        if op == "task" and not actor:
            governance.adopt(s, s["jobs"][out["id"]])
        if actor and op == "finish" and len(s["events"]) > before:
            job = s["jobs"][d["id"]]
            if d.get("artifact") and job["state"] in ("done", "attention"):
                check(
                    job.get("paths")
                    and (
                        s["agents"][actor].get("local")
                        or s["agents"][actor].get("host_id")
                    ),
                    "Untrusted artifact.",
                )
                art = d["artifact"]
                plan=operations.book(s)["plans"].get(job.get("assignment"))
                if plan and plan.get("leader_session"):
                    leader_session.lineage(s,plan,job,art)
                if job.get("checkpoint_artifact"):
                    prior = job.pop("checkpoint_artifact")
                    check(art["base"] == prior["commit"], "Correction lost its prior revision.")
                    job.setdefault("prior_artifacts", []).append(prior)
                    art["delta_files"] = art["files"]
                    art["review_base"] = prior.get("review_base", prior["base"])
                    art["files"] = list(dict.fromkeys(prior["files"] + art["files"]))
                if job["state"] == "done":
                    job["artifact"] = art
                else:
                    # Unaccepted work is visible to the Leader, never deliverable.
                    job.update(checkpoint_artifact=art, resume_from=art["commit"])
            governance.attach(
                s,
                job,
                [child for key, child in s["jobs"].items() if key not in previous_jobs],
                d,
            )
            if (
                d.get("fabric_return")
                and job.get("assignment")
                and (
                    s["agents"][actor].get("local") or s["agents"][actor].get("host_id")
                )
            ):
                from . import coordination

                coordination.beat(
                    s,
                    actor,
                    job,
                    dict(crew_mail=d["fabric_return"]),
                    {},
                    returning=True,
                )
        if proposals:
            try:
                leadership.submit(
                    s,
                    actor,
                    p["id"],
                    "Assignment",
                    leadership.Proposal(
                        summary="Review guidance from completed work", actions=proposals
                    ),
                )
            except ValueError:
                # Keep the work result even if the review queue is full or a lesson is redundant.
                event(
                    s,
                    "Suggested guidance could not be queued. Check existing guidance and pending reviews.",
                    p["id"],
                    actor,
                    "alert",
                )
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
            if out.get("mode") == "running":
                deferred.deliver(s, actor)
            claim(s, actor, out)
            if "conversation" in out:
                from . import machines
                turn=out["conversation"]
                turn["cli_options"]=machines.settings_for(s,actor,turn["route"]["runtime"])
            if "conversation" in out and not out["conversation"].get("quick"):
                ctx=out["conversation"]["context"]
                scope=ctx["boundary"]
                if scope.startswith("channel."):
                    ctx["confirmed_deliveries"]=[dict(receipt=x["receipt"][:400],outcome=x.get("outcome",""),deferred=x.get("deferred_note",""))
                        for x in operations.book(s)["plans"].values() if x.get("room")==scope and x.get("receipt")][-3:]
            if "conversation" in out and not out["conversation"].get("quick") and getattr(self, "library", None):
                ctx = out["conversation"]["context"]
                ctx["operations"] = handbooks.core(s, actor)
                if not ctx.get("catchup"):
                    pid = ctx["project"].get("id", "")
                    refs = self.library.references(
                        s, actor, pid, ctx["message"], ctx["room"] == "dm" and not pid
                    )
                    if refs:
                        ctx["library"] = refs
                    if pid and ctx["room"] == "dm":
                        ctx["architecture"] = enrichment.briefing(
                            self.library, s, actor, pid, ctx["message"]
                        )
                        memory.fit(ctx)
                if (
                    not ctx.get("catchup")
                    and ctx.get("project", {}).get("you_lead")
                    and ctx["room"] == "channel"
                ):
                    from . import reliability

                    boundary = ctx["boundary"]
                    matching = [
                        x
                        for x in operations.book(s)["plans"].values()
                        if x.get("room") == boundary
                        and x["project"] == ctx["project"].get("id")
                    ]
                    if matching:
                        ctx["assignment_continuity"] = [
                            dict(
                                id=x["id"],
                                state=x["state"],
                                scope=memory.clip(x["task"], 650),
                                delivery=x.get("receipt","")[:350],
                                deferred=x.get("deferred_note","")[:420],
                                reason=x.get("reason", "")[:350],
                            )
                            for x in matching[-4:]
                        ]
                        memory.fit(ctx)
                pid=ctx.get("project",{}).get("id","")
                ctx["agent_files"]=agent_files.context(s,actor,pid)
                ctx["responsibilities"]=ctx["agent_files"]["Role.md"]
                if pid:
                    ctx["recent_work"]=[dict(task=t["task"][:400],result=t["result"][:1200])
                        for t in s["jobs"].values() if t["project"]==pid and t["agent"]==actor
                        and t.get("room")==ctx["boundary"] and t.get("result")][-2:]
                handbooks.record(s, actor, "Conversation", ctx)
        if actor and op == "poll" and out:
            p = out["project"]
            out["job"].pop("training_context", None)
            item = operations.book(s)["plans"].get(out["job"].get("assignment"))
            query = (
                item["task"]
                if item and (out["job"].get("planning") or out["job"].get("handoff"))
                else out["job"]["task"]
            )
            out["briefing"] = public_context(s, p, query)
            out["context_policy"] = memory.POLICY
            if (
                getattr(self, "library", None)
                and out["identity"]["runtime"] != "Host inventory"
            ):
                out["library"] = self.library.references(
                    s, actor, p["id"], query, False
                )
                out["architecture"] = enrichment.briefing(
                    self.library, s, actor, p["id"], query
                )
                out["responsibilities"] = RESPONSIBILITIES[s["agents"][actor]["role"]]
                out["job"]["training_context"] = dict(
                    skills=s["agents"][actor].get("skills", ""),
                    role=s["agents"][actor]["role"],
                    acquired_skills=[
                        (x["id"], x["version"])
                        for x in out["library"].get("acquired_skills", [])
                    ],
                    references=[
                        (x["id"], x["version"])
                        for x in out["library"].get("references", [])
                    ],
                    source=out["architecture"].get("commit", ""),
                    working_revision=out["architecture"].get("revision", ""),
                    tools=sorted(
                        s["agents"][actor].get("control", {}).get("tools", {})
                    ),
                )
            out["operating_context"] = handbooks.core(s, actor)
            out["assignment_scope"] = dict(
                project=p["id"], job=out["job"]["id"], agent=actor
            )
            out["session"] = dict(
                out["session"],
                recent=memory.ranked(out["session"]["recent"], query, 5),
            )
            linked_id = out["job"].get("room")
            out["messages"] = memory.ranked(
                [
                    msg
                    for msg in out["messages"]
                    if s["jobs"].get(msg.get("job"), {}).get("room") == linked_id
                ],
                out["job"]["task"],
                4,
            )
            if p["lead"] == actor:
                out["routing"] = specialists.routing(
                    s, p, getattr(self, "library", None)
                )
                out["team"].extend(
                    dict(
                        x,
                        name=specialists.NAMES[x["id"]],
                        scope="Independent review only",
                        runtime="Local Ollama",
                    )
                    for x in out["routing"]["independent_text_reviews"]
                )
                out["approved_guidance"] = memory.ranked(
                    leadership.learned(s, p["id"]), out["job"]["task"], 5
                )
                out["leader_instructions"] = (
                    "Follow approved guidance within your assignment and permissions. "
                    "State your routing decision and evidence. Assess skills, demonstrated proficiency, model and tool capabilities, workload, project familiarity and component ownership separately. "
                    "Personally execute work within your competence or delegate bounded parts to qualified available project members. Review their results. Never assign the Director. "
                    "Use one available specialist ID alone in assignments for a scoped text review, including evidence under 3000 characters. It returns to you for follow-up. "
                    "If expertise is missing report a specific gap with ok=false and recommend bringing in a suitable outside agent, training or recruiting. Never silently guess, create agents or change membership. "
                    "Rules and lessons are proposals until reviewed by the Captain."
                )
            linked = out["job"].get("room")
            if linked in topics.index(s):
                out["briefing"] = topics.scoped_project(
                    s, p, linked, dict(text=out["job"]["task"], id="")
                )
                ids = {j["id"] for j in topics.jobs(s, linked)}
                out["messages"] = [x for x in out["messages"] if x.get("job") in ids]
                out["queued"] = [j for j in out["queued"] if j["id"] in ids]
                out["project"] = dict(p, goal=topics.index(s)[linked]["objective"])
                if "routing" in out:
                    out["routing"]["oversight"] = []
                    out["routing"]["assignment_reviews"] = []
            out["conversation_rules"] = GUIDE + " " + project_chat.GUIDE
            rows = [
                dict(
                    channel=r.split(".")[-1],
                    author=x["author"],
                    text=memory.effective(x),
                    at=x["at"],
                )
                for r, messages in book(s)["rooms"].items()
                if r == (out["job"].get("room") or project_room(p["id"]))
                for x in project_chat.displayed(messages)[-12:]
                if not x.get("feedback", {}).get("dismissed")
            ]
            out["project_discussion"] = memory.ranked(
                sorted(rows, key=lambda x: x["at"]), out["job"]["task"], 6
            )
            governance.claim(s, out)
            if "execution" in out:
                from . import machines
                runtime=out["execution"]["route"]["runtime"]
                out["cli_options"]=machines.settings_for(s,actor,runtime)
                out["job"]["cli_options"]=out["cli_options"]
                if not out.get("workspace_spec"):
                    from . import workspaces
                    out["workspace_spec"]=workspaces.describe(s,actor,p["id"],out["job"].get("assignment",""))
            from . import reliability

            managed = operations.book(s)["plans"].get(out["job"].get("assignment"))
            if managed:
                reliability.continuity(
                    s, getattr(self, "library", None), managed, out["job"], out
                )
            if out.get("investigation_record") is not None:
                from . import judgment

                assignment_plan = operations.book(s)["plans"][out["job"]["assignment"]]
                prior = judgment.precedents(
                    self.library, p["id"], assignment_plan["task"]
                )
                assignment_plan["case"]["precedent_ids"] = [v["id"] for v in prior]
                out["investigation_record"]["published_precedents"] = prior
            handbooks.record(s, actor, "Assignment", out)
        if actor and op == "finish" and len(s["events"]) > before:
            j = s["jobs"][d["id"]]
            enrichment.capture(s, j, lesson)
            if leader_session.active(s,j):
                checkpoint=d.get("checkpoint")
                agent_files.handoff(s,j,checkpoint if isinstance(checkpoint,str) and checkpoint else j["result"])
            if (
                specialists.active(getattr(self, "library", None))
                and not j.get("recovery_for")
                and not leader_session.active(s,j)
                and not (j.get("paths") and j["state"] == "attention")
            ):
                specialists.completed(s, j)
            for e in s["events"][before:]:
                if e["kind"] in ("result", "alert"):
                    e["job"] = j["id"]
                    e["attempt"] = j["attempt"]
            if j["state"] in ("done", "attention") and j.get("result"):
                first = j["result"].splitlines()[0]
                if (
                    not j.get("planning")
                    and s["agents"][actor]["runtime"] in model.engines.TOOLS
                ):
                    project_chat.share(s, j)
                tag, _, text = first.partition(" ")
                if (
                    not j.get("planning")
                    and tag.startswith("#")
                    and tag[1:] in (*CHANNELS, "topic")
                    and tag != "#decisions"
                    and team_post(s, j, actor, tag[1:], text)
                ):
                    for e in s["events"][before:]:
                        if e["kind"] == "result":
                            e["summary"] = text
        return out

    def run(self, op, d, key=None, *, local=None):
        if op == "fabric" and key and d.get("action") == "machine":
            from . import machines

            return machines.exchange(self, super().run, key, d["payload"])
        if local and op == "sync":
            d = dict(d, catalog=specialists.providers.host_catalog(d["tools"]))
        out = super().run(op, d, key, local=local)
        if local and op == "sync" and "conversation" in out:
            from .dialogue import respond

            respond(
                out.pop("conversation"),
                d["tools"],
                lambda **reply: self.run("answer", reply, local=local),
            )
        if op == "answer" or (local and op == "finish"):
            self.notify()
        return out

    def perform_scope(self, cfg, root, bundle, beat):
        from . import delivery

        return delivery.run(cfg, root, bundle, beat)

    def notify(self):
        pass
