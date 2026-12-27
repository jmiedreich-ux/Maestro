"""One idle barrier and verified release per paired Windows machine."""
import functools
import time
import releases
from model import check, uid

ACTIVE={"waiting","preparing","prepared","installing","checking","restoring"}


@functools.lru_cache(maxsize=1)
def available():
    return releases.paired_meta()


def members(s,host):
    if host == "server":
        return {i for i,a in s["agents"].items() if a.get("local")} | {"dee","reviewer","librarian"}
    return {i for i,a in s["agents"].items() if i==host or a.get("host_id")==host}


def held(s,aid):
    a=s["agents"].get(aid,{})
    host="server" if a.get("local") or aid in ("dee","reviewer","librarian") else a.get("host_id") or aid
    from .maintenance import changing_tools
    if changing_tools(s,host):
        return True
    return s.get("_machines",{}).get(host,{}).get("rollout",{}).get("status") in (
        "prepared","installing","checking","restoring")


def busy(s,host):
    aids=members(s,host)
    if any(j["state"]=="running" and j["agent"] in aids for j in s["jobs"].values()):
        return True
    from v2.sprint_control import blocked_message
    for room,rows in s.get("_talk",{}).get("rooms",{}).items():
        for msg in rows:
            if msg.get("v2_delivery") and not blocked_message(s,room,msg) and any(k in aids and v in ("delivering","answering")
                for k,v in msg.get("deliveries",{msg.get("target"):msg.get("status")}).items()):
                return True
    return False


def available_host(m):
    from .machines import execution_ready
    return execution_ready(m)


def view(s,host):
    m=s["_machines"][host]
    r=m.get("rollout",{})
    current=s["agents"][host].get("installed",{})
    try:
        meta=available()
    except (OSError,ValueError,KeyError):
        return {"status":"unavailable","detail":"The published package did not pass its integrity check."}
    ready=m.get("updater")==1 and m.get("desktop_updater")==1
    target=meta["target"]
    version=target["version"]
    state=r.get("status","")
    detail=r.get("detail","")
    if state in ("waiting","preparing","prepared"):
        if not available_host(m) or time.time()-m.get("seen",0)>35:
            detail="Waiting for the session host."
        elif busy(s,host) or m.get("busy"):
            detail="Waiting for active work on this machine."
        elif not ready:
            detail="Install the matching service and companion once to enable coordinated updates."
    if not ready and state not in ACTIVE:
        detail="This installer predates coordinated updates. Install the matching Windows upgrade and companion once."
    installed=current==target and all(v==version for v in (m.get("service_version"),m.get("companion")))
    if state=="verified" and (not installed or r.get("digest")!=meta["digest"]):
        state=""
        detail="The last verification was for a different release."
    return dict(status=state or ("Current" if installed else "Available"), detail=detail,
        version=version, service=m.get("service_version","Unreported"), digest=meta["digest"],
        request=r.get("id","") if state else "", verified=r.get("verified") if state else None, active=state in ACTIVE,
        can_update=bool(ready and state not in ACTIVE and not installed and current and
            tuple(map(int,current["version"].split(".")))<=tuple(map(int,version.split(".")))))


def request(s,d):
    from .machines import auth
    host=d["host"]
    m=auth(s,host)
    state=view(s,host)
    if d.get("cancel"):
        r=m.get("rollout",{})
        check(d.get("cancel")==r.get("id") and r.get("status") in ("waiting","preparing"),"Installation already started.")
        r.update(status="cancelled",detail="Cancelled before installation.")
        return {}
    from .maintenance import changing_tools
    check(not changing_tools(s,host),"Wait for tool maintenance to finish.")
    check(state.get("can_update") and d.get("digest")==available()["digest"],
          "Check the installed update support and refresh Machines.")
    a=s["agents"][host]
    check(a.get("update",{}).get("status") not in ("waiting","applying"),"A worker update is in progress.")
    r=dict(id=uid(),status="waiting",detail="Waiting for all agents to be idle.",at=time.time(),
           old=a["installed"],old_companion=m.get("companion"),**available())
    m["rollout"]=r
    return {"id":r["id"]}


def restore(r,detail):
    r.update(status="restoring",detail=detail+" Restoring previous versions.",at=time.time())


def connected(s,host,data,since):
    # Original-mode workers stay out of poll during an update. The authenticated
    # sync heartbeat still proves the worker reconnected, including on that path.
    m=s["_machines"][host]
    now=time.time()
    cutoff=max(since,now-35)
    return bool(available_host(m) and data.get("ready") and m.get("catalog")
        and m.get("service_seen",0)>=cutoff
        and all(not s["agents"][k].get("enabled") or
                s["agents"][k].get("control",{}).get("seen",0)>=cutoff
                for k in members(s,host)))


def presence(s,host,data):
    m=s["_machines"][host]
    m.update(desktop_updater=int(data.get("updater")==1),busy=data.get("busy",True) is not False)
    r=m.get("rollout",{})
    if r.get("status") not in ACTIVE:
        return {}
    a=s["agents"][host]
    now=time.time()
    idle=not m["busy"] and available_host(m) and not busy(s,host)
    if data.get("failed")==r["id"] and r["status"]!="restoring":
        if r["status"] in ("preparing","waiting"):
            r.update(status="failed",detail="Session host staging failed. Existing software was retained.")
        else:
            restore(r,"Session host checks failed.")
    if r["status"]=="restoring":
        if (a.get("installed")==r["old"] and m.get("companion")==r["old_companion"] and
            data.get("active")!=r["id"] and connected(s,host,data,r["at"])):
            r.update(status="rolled back",detail="Previous worker and session host reconnected.",verified=now)
        elif data.get("active")==r["id"] and not m["busy"]:
            return dict(action="rollback",id=r["id"])
        return {}
    if r["status"] in ("waiting","preparing") and idle and data.get("ready") and m.get("updater")==m["desktop_updater"]==1:
        if r["digest"]!=available()["digest"]:
            r.update(status="failed",detail="The available release changed. Review it again.")
        elif data.get("prepared")==r["id"]:
            r.update(status="prepared",detail="Session host staged. Waiting for the service.",at=now)
        else:
            r.update(status="preparing",detail="Checking the session host and its dependencies.")
            return dict(action="prepare",id=r["id"],files=releases.paired_payload(),target=r["target"],digest=r["digest"])
    if r["status"]=="checking" and idle:
        if data.get("active")!=r["id"]:
            return dict(action="activate",id=r["id"],digest=r["digest"])
        if (m["companion"]==r["target"]["version"] and a.get("installed")==r["target"] and
                m["service_version"]==m["companion"] and connected(s,host,data,r["at"])):
            r.update(status="verified",detail="Runtime connected. All enabled workers checked in. Ready for work.",verified=now)
    return {}


def runtime(s,a,op,d):
    host=a["id"]
    m=s["_machines"][host]
    r=m.get("rollout",{})
    now=time.time()
    if op=="runtime_report":
        m.update(updater=int(d.get("updater_version")==1),service_version=str(d.get("service_version","Unreported"))[:40],
                 service_seen=now)
    if r.get("status") not in ACTIVE:
        return None
    if op=="fetch_release":
        check(r["status"]=="installing" and d.get("request")==r["id"] and not busy(s,host)
              and not m["busy"] and available_host(m) and now-m["seen"]<35
              and available()["digest"]==r["digest"],"Recheck machine availability.")
        return dict(pair_files=releases.paired_payload())
    if op!="runtime_report":
        raise ValueError("Manage this update under Machines.")
    check(releases.valid(d.get("installed")),"Invalid service version.")
    a.update(installed=d["installed"],update_seen=now)
    if r["status"]=="prepared" and (now-m["seen"]>=35 or not available_host(m)):
        r.update(status="waiting", detail="Waiting for the session host.")
    if r["status"]=="prepared" and available_host(m) and not m["busy"] and now-m["seen"]<30 and not busy(s,host):
        r.update(status="installing",at=now,detail="Verifying the new service and worker.")
    if r["status"]=="installing":
        if d.get("request")!=r["id"]:
            if now-r["at"]>180:
                restore(r,"Service activation timed out.")
            elif available_host(m) and now-m["seen"]<30 and not busy(s,host):
                return dict(request=r["id"],target=r["target"],pair=r["digest"])
        elif d.get("outcome")=="installed" and d["installed"]==r["target"] and d.get("pair_digest")==r["digest"]:
            r.update(status="checking",detail="Checking session and worker connections.",at=now)
        else:
            restore(r,"Service verification failed.")
    if r["status"]=="checking" and (now-r["at"]>180 or d.get("outcome")=="rolled back"):
        restore(r,"The new combination did not reconnect.")
    if r["status"]=="restoring" and (a["installed"]!=r["old"] or
        d.get("request")==r["id"] and d.get("outcome")=="installed") and not busy(s,host):
        return dict(request=r["id"],target=r["old"],rollback=True)
    return {}
