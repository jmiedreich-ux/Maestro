"""Read-only replay against a stopped project with a real review and developer messages.

Run from workforce with python -m v2.tests.evidence_replay OFFICE_DB PROJECT_ID.
Only the in-memory copy is exercised. No runtime, agent or provider is started.
"""
import copy
import json
import sqlite3
import sys
from pathlib import Path
from contextlib import closing

from network import conversations
from v2 import routing, sprint_control


def verify(path, project):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        s=json.loads(db.execute("select data from state where id=1").fetchone()[0])
    p=s["projects"][project]
    board=s["_operations"]["sprints"][project]
    assert board["state"]=="Stopped"
    room=conversations.project_room(project)
    rows=conversations.book(s)["rooms"][room]
    plans=sprint_control.members(s,project,board["current"])
    x=next(x for x in plans if x.get("session_review") and x.get("jobs"))
    developer=next(s["jobs"][j]["agent"] for j in x["jobs"] if not s["jobs"][j].get("leader_turn"))
    original=copy.deepcopy((board,plans,rows,s["jobs"]))
    prior=copy.deepcopy(x.get("evidence_log"))

    def call(agent,tool,**args):
        return routing.tool(s,None,dict(project=project,room=room,tool=tool,args=args,agent=agent,ids=[]))

    for actor in (developer,x["session_review"]["reviewer"]):
        messages=[m for m in rows if m["author"]==actor and m["text"].strip()
                  and board["started"]<=m["at"]<=board["held_at"]]
        assert len(messages)>=2
        args=dict(assignment=x["id"])
        for msg in (messages[0],messages[-1]):
            args.update(note=msg["text"],message=msg["id"])
            receipt=call(actor,"attach_evidence",**args)
            assert call(actor,"attach_evidence",**args)==receipt
            args["corrects"]=receipt["evidence"]["id"]
    visible=call(p["lead"],"work_details",assignment=x["id"])["evidence"]
    assert len(visible)==len(prior or [])+4
    assert visible[-1]["author"]==actor and visible[-3]["author"]==developer
    assert all(visible[i]["corrects"]==visible[i-1]["id"] for i in (-1,-3))
    if prior is None:
        x.pop("evidence_log")
    else:
        x["evidence_log"]=prior
    assert original==(board,plans,rows,s["jobs"])
    print("Verified corrections, retries, authorship and unchanged work on the in-memory copy.")

    # Replay a real handoff in both delivery paths. Neither may escape a stopped sprint.
    handoff=next(m for m in rows if m.get("target")==developer and
                 sprint_control.related(s,m)==x["id"] and m["author"]==p["lead"])
    sprint_control.control(s,p,"resume",board["current"])  # disconnected, in memory only
    queued=[]
    for op,to in (("send_message",developer),("send_team",[developer])):
        args=dict(to=to,text=handoff["text"],expect_reply=True)
        receipt=routing.tool(s,None,dict(project=project,room=room,tool=op,args=args,
                                         agent=p["lead"],ids=[handoff["id"]]))
        sent=next(m for m in rows if m["id"]==receipt["message"])
        assert sent["assignment"]==x["id"] and sent["work_sprint"]==board["current"]
        queued.append(sent)
    sprint_control.control(s,p,"stop",board["current"])
    assert all(m["cancelled_work"] and sprint_control.blocked_message(s,room,m) for m in queued)
    print("Verified direct and team messages retain the stopped assignment and sprint.")


if __name__=="__main__":
    verify(Path(sys.argv[1]),sys.argv[2])
