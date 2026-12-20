"""Project delivery cards and Captain-facing conversation states."""
import re
from model import check

def publish(s, cohort, receipt):
    from . import conversations as c, topics
    sid=cohort[0]["sprint"]
    pid=cohort[0]["project"]
    project=s["projects"][pid]
    board=s["_operations"]["sprints"][pid]
    entry=next((v for v in board["history"] if v["id"]==sid and v["message"]==receipt),None)
    if not entry or not sid or not all(v.get("state")=="Completed" and v.get("receipt")==receipt for v in cohort):
        return
    number=entry.get("number",board["history"].index(entry)+1)
    publication=cohort[0].get("publication",{})
    commit=publication.get("revision","")
    branch=publication.get("branch","")
    published=publication.get("published") and re.fullmatch("[a-f0-9]{40}",commit)
    repo=re.sub(r"^https://github\.com/|\.git$","",project.get("repo") or "").strip("/")
    url=""
    if published and re.fullmatch(r"[\w.-]+/[\w.-]+",repo):
        url="https://github.com/"+repo + "/commit/"+commit
    default=c.project_room(pid)
    grouped={}
    for x in cohort:
        room=x.get("room") or default
        if room!=default and topics.index(s).get(room,{}).get("project")!=pid:
            room=default
        grouped.setdefault(room,[]).append(x)
    for room,items in grouped.items():
        rows=c.book(s)["rooms"].setdefault(room,[])
        if any(m.get("completion",{}).get("id")==sid for m in rows):
            continue
        topic=topics.index(s).get(room)
        lead=project["lead"]
        title=topics.display_title(topic) if topic else topics.title(items[0]["task"]) if len(items)==1 else project["name"]
        approvals=[s["jobs"].get(x.get("leader_signoff"),{}) for x in items]
        signed=all(j.get("agent")==lead and j.get("state")=="done" for j in approvals)
        contributors=list(dict.fromkeys(topics.label(s,j["agent"]) for x in items for i in x["jobs"]
                    if (j:=s["jobs"][i])["state"]=="done" and j["agent"]!=lead))
        notes=list(dict.fromkeys(str(n)[:350] for x in items for n in x.get("limitations",[]) if n))
        summaries=[]
        for x in items:
            if x.get("outcome"):
                summaries.append(x["outcome"])
            if x.get("deferred_note") and x["deferred_note"] not in notes:
                notes.append(x["deferred_note"])
        summary=" ".join(summaries)[:600] or ("I approved the completed work." if signed else "The sprint is complete.")
        delivery=(("Merged and published" if publication.get("merged") else "Published to GitHub")
                  if published else "Integrated locally" if commit else "Review complete")
        card=dict(id=sid,number=number,title=title,summary=summary,delivery=delivery,url=url,
                  branch=branch.removeprefix("refs/heads/"),commit=commit,signed=signed,
                  team=contributors,notes=notes,at=entry["at"],closed=False)
        text=f"Sprint {number} completed · {title}. {summary} {delivery}. "+("Deferred or limited: "+" ".join(notes) if notes else "")
        for m in rows:
            if m.get("assignment") in {v["id"] for v in items} and m.get("attention"):
                m["resolved"]=True
        post=c.append(s,room,lead,text[:3000])
        post.update(completion=card,assignment=items[0]["id"],attention=False,mention=False)
        if topic:
            topic.update(version=topic["version"]+1,state="Active")
        entry.setdefault("cards",{})[room]=post["id"]


def acknowledge(s,room,mid):
    from . import conversations as c, topics, operations
    kind,p,key=c.scope(s,room)
    check(kind=="channel","Choose a project conversation.")
    rows=c.book(s)["rooms"].get(room,[])
    msg=next((m for m in rows if m["id"]==mid and m.get("completion")),None)
    check(msg,"Completion unavailable.")
    if msg["completion"]["closed"]:
        return {}
    topic=topics.index(s).get(room)
    if topic:
        check(not any(x.get("room")==room and x["state"]!="Completed" for x in operations.book(s)["plans"].values()),"Finish related work first.")
        check(not topics.overview(s,room,topic)["working"],"Wait for the team to finish replying.")
        check(not any(decision(p,m) and m["at"]>msg["at"] for m in rows),"Respond to the Leader first.")
        check(not any(m.get("completion") and m["at"]>msg["at"] for m in rows),"Open the latest completion.")
        topic.update(state="Completed",version=topic["version"]+1)
        for m in rows:
            m.update(seen=True,resolved=True)
            if m.get("completion"):
                m["completion"]["closed"]=True
    msg.update(seen=True,resolved=True)
    msg["completion"]["closed"]=True
    return {}


def decision(p,m):
    return (m["author"]==p["lead"] and not m.get("system") and not m.get("resolved")
            and not m.get("feedback",{}).get("dismissed") and not m.get("cleared")
            and m.get("attention"))


def signals(s):
    from . import topics
    result={}
    plans=s.get("_operations",{}).get("plans",{})
    for room,rows in s["_talk"]["rooms"].items():
        if not room.startswith("channel."):
            continue
        pid=room.split(".")[1]
        p=s["projects"].get(pid)
        if not p or p["status"]=="archived":
            continue
        info=topics.index(s).get(room,{})
        work=[v for v in plans.values() if v["project"]==pid and (v.get("room") or "channel."+pid+".general")==room]
        active=any(v["state"] in ("Active","Reviewing","Reviewed","Integrating","Publishing") for v in work)
        card=next((m for m in reversed(rows) if m.get("completion") and not m.get("cleared")),None)
        ask=next((m for m in reversed(rows) if decision(p,m) and (not card or m["at"]>card["at"])
                  and plans.get(m.get("assignment"),{}).get("state")!="Completed"),None)
        if info.get("state")=="Completed":
            label,m="Closed",card
        elif ask:
            label,m="Needs you",ask
        elif active and card and any(v["state"] in ("Active","Reviewing","Integrating","Publishing") and v.get("started",v["created"])>card["at"] for v in work):
            label,m="Working",None
        elif card and not card["completion"]["closed"]:
            label,m="Completed",card
        elif active:
            label,m="Working",None
        elif card and not info:
            label,m="Closed",card
        else:
            continue
        result[room]=dict(label=label,id=m["id"] if m else "",at=m["at"] if m else 0,
                          parent=m.get("parent","") if m else "",project=pid)
    return result
