"""Private per-agent, per-project source directories. No current-project global."""
import contextlib, hashlib, os, shutil, tempfile, time, uuid
from pathlib import Path
from model import check
import worker, relay
from . import agent_files, delivery, governance, operations, specialists


def path(aid,pid):
    return agent_files.folder(aid,"work",pid,"workspace")


def describe(s,aid,pid,assignment="",room=""):
    if not pid or pid=="all":
        return {}
    p=s["projects"].get(pid)
    check(p and (aid in p["team"] or aid in specialists.ROLES),"Project access changed.")
    repo=governance.project_repo(p) if p.get("repo") else ""
    plans=[x for x in operations.book(s)["plans"].values()
           if x["project"]==pid and x["state"] not in ("Completed","Cancelled","Backlog","Next sprint")]
    if assignment:
        plans=[x for x in plans if x["id"]==assignment]
    elif room and any(x.get("room")==room for x in plans):
        plans=[x for x in plans if x.get("room")==room]
    elif len(plans)>1:
        plans=[x for x in plans if any(s["jobs"][i]["agent"]==aid for i in x["jobs"])]
    tips={}
    for plan in plans:
        for i in plan["jobs"]:
            j=s["jobs"][i]
            art=j.get("artifact") or j.get("checkpoint_artifact")
            if art and art["repo"]==repo and j["project"]==pid:
                tips.pop(art["base"],None)
                tips[art["commit"]]=art
    rev=next(iter(tips)) if len(tips)==1 else ""
    return dict(agent=aid,project=pid,repo=repo,revision=rev,tips=list(tips))


def source_tree(spec):
    repo=spec["repo"]
    if not repo:
        return None,""
    rev=spec.get("revision")
    if rev:
        return delivery.cache(repo), rev
    base,head,branch=delivery.setup(repo)
    return base,head


def refresh(folder,tree,revision):
    from . import development
    if tree is None:
        return worker.project_tree(folder,revision,{})
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        root,files=development.prepare(tree,Path(scratch),revision)
        return worker.project_tree(folder,revision,{name:(root/name).read_bytes() for name in files})


@contextlib.contextmanager
def project(spec):
    if not spec:
        with tempfile.TemporaryDirectory() as tmp:
            yield Path(tmp),""
        return
    folder=path(spec["agent"],spec["project"])
    with worker.project_lock(folder):
        base,rev=source_tree(spec)
        if base:
            with delivery.checkout(base,rev) as tree:
                root=refresh(folder,tree,rev)
        else:
            root=refresh(folder,None,"")
        yield root,rev


def runtime(s,aid,pid):
    from . import machines
    a=s["agents"][aid]
    host=a.get("host_id")
    local=bool(a.get("local"))
    h=machines.index(s).get(host,{})
    cli=a["runtime"]
    toolset=h.get("catalog",{}) if host else a.get("control",{}).get("catalog",{})
    status=h.get("workspaces",{}).get(aid,{}).get(pid,{}) if host else {}
    if local:
        status=worker.project_status(path(aid,pid))
    return dict(agent=aid,name=a["name"],machine=a.get("machine"),os=a.get("os"),
        online=bool(a["enabled"] and time.time()-a.get("seen",0)<35 and
                    (not host or time.time()-h.get("seen",0)<35)),
        runtime=cli,model=a.get("model"),effort=a.get("level"),
        installed={k:v.get("version") for k,v in toolset.items()},
        options=machines.settings_for(s,aid,cli),
        git=h.get("git") if host else bool(shutil.which("git")) if local else None,
        dotnet=h.get("dotnet") if host else shutil.which("dotnet") if local else None,
        desktop=h.get("desktop") if host else bool(os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")),
        wpf=h.get("wpf",False),workspace=status,
        source=bool(local or host) and bool(s["projects"][pid].get("repo")),
        evidence="Host and checkout observations. Auto is a permission review mode, not proof that a command or GUI ran.")

