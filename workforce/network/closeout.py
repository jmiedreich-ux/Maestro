"""Project delivery cards and Captain-facing conversation states."""
import re
from model import check
from . import conversation_view as inbox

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
    # The board owns the sprint. Assignment rooms retain their own history.
    room=c.project_room(pid)
    rows=c.book(s)["rooms"].setdefault(room,[])
    if entry.get("cards") or any(m.get("completion",{}).get("id")==sid for m in rows):
        return
    lead=project["lead"]
    plans=[x for x in s["_operations"]["plans"].values() if x["project"]==pid]
    completed=[x for x in plans if x.get("sprint")==sid or x.get("completed_sprint")==sid]
    if not completed or any(x["state"]!="Completed" for x in completed):
        return
    approvals=[s["jobs"].get(x.get("leader_signoff"),{}) for x in completed]
    signed=all(j.get("agent")==lead and j.get("state")=="done" for j in approvals)
    deferred=sum(any(h.get("sprint")==sid for h in x.get("deferrals",[]))
                 for x in plans if x not in completed)
    contributors=list(dict.fromkeys(topics.label(s,j["agent"]) for x in completed for i in x["jobs"]
                      if (j:=s["jobs"].get(i)) and j["state"]=="done" and j["agent"]!=lead))
    count=len(completed)
    summary=f"{count} assignment{'s' if count!=1 else ''} completed."
    if deferred:
        summary+=f" {deferred} deferred."
    if entry.get("limitations") or entry.get("disposition")=="LIMITED":
        summary+=" See the sprint report for remaining limitations."
    delivery=(("Merged and published" if publication.get("merged") else "Published to GitHub")
              if published else "Integrated locally" if commit else "Review complete")
    card=dict(id=sid,number=number,title=project["name"],summary=summary,delivery=delivery,url=url,
              branch=branch.removeprefix("refs/heads/"),commit=commit,signed=signed,
              team=contributors,notes=[],at=entry["at"],closed=True,sprint_summary=True)
    post=c.append(s,room,lead,f"Sprint {number} completed. {summary} {delivery}.")
    post.update(completion=card,attention=False,mention=False,resolved=True)
    entry["cards"]={room:post["id"]}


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
        check(not any(inbox.pending(m) for m in rows),"Respond to the Leader first.")
        check(not any(m.get("completion") and m["at"]>msg["at"] for m in rows),"Open the latest completion.")
        topic.update(state="Completed",version=topic["version"]+1)
        for m in rows:
            if m.get("completion"):
                m["completion"]["closed"]=True
    msg.update(seen=True,resolved=True)
    msg["completion"]["closed"]=True
    return {}


def decision(p,m):
    return (m.get("author") == p["lead"] and m.get("request", {}).get("state") == "open"
            and not m.get("cleared") and not m.get("resolved") and not m.get("feedback", {}).get("dismissed"))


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
        asks = [m for m in rows if decision(p, m)]
        board=s.get("_operations",{}).get("sprints",{}).get(pid,{})
        if asks:
            label,m="Needs you",asks[-1]
        elif info.get("state")=="Completed":
            label,m="Closed",card
        elif board.get("current") and board["state"] in ("Paused","Stopped") and (
                room.endswith(".general") or any(v.get("sprint")==board["current"] for v in work)):
            label,m=board["state"],None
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
        result[room]=dict(label=label, requests=len(asks),id=m["id"] if m else "",at=m["at"] if m else 0,
                          parent=m.get("parent","") if m else "",project=pid)
    return result
