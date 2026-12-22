"""Approve exact passages without rewriting the Markdown."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import re
import sqlite3
from model import check
from . import agent_files as af, mission

LABELS = ("Required", "Recommended", "Reference")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def book(s):
    return s.get("_operations", {}).get("annotations", {})


def library_path(lib):
    return getattr(lib,"path",None) or af.ROOT.parent / "library" / "catalog.db"


def document(s,key,lib=None,db=None,*,delivery=False):
    """Resolve the audience from storage. Never trust client-supplied scope."""
    from . import specialists
    if key=="handbook":
        return "Workspace handbook", "", "", s.get("handbook","")
    kind,_,name=key.partition("/")
    if kind=="project":
        pid,_,f=name.partition("/")
        p=s["projects"].get(pid)
        check(p and f in ("goal","rules","notes"),"Choose a current project document.")
        return p["name"]+" · "+{"goal":"Objective","rules":"Team instructions","notes":"Notes"}[f],"",pid,p.get(f,"")
    if kind=="file":
        check(name != "_settings/Effective.md","This generated report combines private sources. Review the originals instead.")
        parts=name.split("/")
        check(all(v and v not in (".","..") for v in parts) and "\\" not in name and ":" not in name,"Invalid document.")
        file=af.ROOT.joinpath(*parts)
        check(file.suffix.lower() in (".md",".markdown") and file.resolve()==file and file.is_file() and
              file.is_relative_to(af.ROOT),"This file is no longer available.")
        aid=parts[0] if parts[0]!="_settings" else ""
        pid=parts[2] if len(parts)>3 and parts[1]=="projects" else ""
        if not aid and file.stem.startswith("Execution-"):
            pid=file.stem[10:]
        check(not aid or aid in s["agents"] or aid in specialists.ROLES,"Unknown agent.")
        check(not pid or pid in s["projects"],"Unknown project.")
        return name,aid,pid,file.read_text(encoding="utf8")
    if kind=="library":
        if db is None:
            with closing(sqlite3.connect(library_path(lib).resolve().as_uri()+"?mode=ro",uri=True)) as con:
                con.row_factory=sqlite3.Row
                return document(s,key,lib,con,delivery=delivery)
        row=db.execute("SELECT * FROM items WHERE id=? AND status IN ('Published','Pending')",(name,)).fetchone()
        check(row and (row["name"].lower().endswith((".md",".markdown")) or row["kind"] in ("Skill","Markdown")),
              "Choose a current Library document.")
        check(not delivery or row["status"]=="Published","Publish this Library document before applying its guidance.")
        level,_,who=row["scope"].partition("/")
        check(level=="workspace" or level=="personal" and who in s["agents"] or
              level=="project" and who in s["projects"], "Unknown Library owner.")
        body=b"".join(r[0] for r in db.execute("SELECT body FROM chunks WHERE item=? ORDER BY idx",(name,)))
        body=body or (row["extract"] or "").encode()
        check(hashlib.sha256(body).hexdigest()==row["sha"], "Incomplete Library text.")
        return ("Library · "+row["name"]+" · v"+str(row["version"]),
                who if level=="personal" else "", who if level=="project" else "",body.decode("utf-8-sig"))
    raise ValueError("This source is protected or unavailable.")


def split(text):
    start=None
    offset=0
    fence=section=""
    for line in text.splitlines(keepends=True):
        stripped=line.strip()
        if fence:
            if stripped.startswith(fence):
                fence=""
        else:
            if not stripped or re.match(r"^(#{1,6}\s|[-*+]\s|\d+[.)]\s|\x60{3}|~~~)",stripped):
                if start is not None:
                    yield start,offset,section
                    start=None
            if stripped.startswith(("\x60\x60\x60","~~~")):
                fence=stripped[:3]
            if re.match(r"^#{1,6}\s",stripped):
                section=stripped.lstrip("# ")[:150]
            if stripped and start is None:
                start=offset
        offset+=len(line)
    if start is not None:
        yield start,offset,section


def trace(s,key,text,version):
    batch=book(s).get(key,{})
    return batch.get("rows",[]) if batch.get("hash")==digest(text) and batch.get("mission")==version else []


ERRORS=(OSError,UnicodeError,sqlite3.Error,ValueError)


def inventory(s,lib):
    rows=[]
    seen={}
    revision=mission.status().get("digest","")
    def add(key,db=None):
        if key=="file/_settings/Effective.md":
            rows.append(dict(id=key,name="Current settings report",status="Generated",
                             error="Review the original documents in their own projects."))
            return
        try:
            name,aid,pid,text=document(s,key,lib,db)
            sha=digest(text)
            records=trace(s,key,text,revision)
            done=[v for v in records if v["decision"]!="defer"]
            left=any(text[a:b].strip() for a,b in zip([0]+[x["end"] for x in done],
                                                      [x["start"] for x in done]+[len(text)]))
            state=("Empty" if not text.strip() else "Reviewed" if not left else "In progress" if records
                   else "Changed" if key in book(s) else "Unreviewed")
            rows.append(dict(id=key,name=name,agent=aid,project=pid,version=sha,status=state,
                      duplicate=seen.get(sha,"") if text.strip() else "", reviewed=len(done)))
            seen.setdefault(sha,name)
        except ERRORS:
            rows.append(dict(id=key,name=key,status="Unavailable",error="Could not read or confirm ownership."))
    add("handbook")
    for pid,p in s["projects"].items():
        for field in ("goal","rules","notes"):
            if p.get(field):
                add("project/"+pid+"/"+field)
    for path in sorted(af.ROOT.rglob("*")):
        if path.suffix.lower() in (".md",".markdown"):
            add("file/"+path.relative_to(af.ROOT).as_posix())
    libfile=library_path(lib)
    if libfile.is_file():
        try:
            with closing(sqlite3.connect(libfile.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                db.row_factory=sqlite3.Row
                for row in db.execute("SELECT id FROM items WHERE status IN ('Published','Pending') AND (lower(name) LIKE '%.md' OR lower(name) LIKE '%.markdown' OR kind IN ('Skill','Markdown')) ORDER BY updated DESC"):
                    add("library/"+row[0],db)
        except sqlite3.Error:
            rows.append(dict(name="Library",id="library",status="Unavailable",error="Cannot read the Library."))
    return rows


def proposals(doc):
    """A private, optional suggestion. Only an explicit review can affect delivery."""
    path = af.ROOT.parent / "guidance-drafts" / (doc["version"] + ".json")
    try:
        result = json.loads(path.read_text(encoding="utf8"))
        if (result["mission"] != doc["mission"] or result["version"] != doc["version"]
                or [doc["id"], doc["project"], doc["agent"]] not in result["owners"]):
            return
        if len(result["rows"]) != len(doc["passages"]):
            return
        for part, row in zip(doc["passages"], result["rows"]):
            if (row["start"] != part["start"] or row["end"] != part["end"]
                    or row["label"] not in LABELS or not isinstance(row.get("issue"), str)):
                return
        return dict(model=str(result["model"]), shared=bool(result["common"]), rows=result["rows"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return


def inspect(s,lib,d):
    if d["view"]=="inventory":
        return dict(files=inventory(s,lib),mission=mission.status())
    key=d["source"]
    name,aid,pid,text=document(s,key,lib)
    version=mission.load()["digest"]
    pieces=[dict(start=a,end=b,section=title,text=text[a:b]) for a,b,title in split(text)]
    doc=dict(id=key,name=name,agent=aid,project=pid,text=text,version=digest(text),mission=version,
                passages=pieces,rows=trace(s,key,text,version),revision=s["_operations"]["version"])

    doc["suggestions"]=proposals(doc)
    return doc


def save(s,lib,d):
    op=s["_operations"]
    check(d.get("version")==op["version"],"Settings changed. Reopen this document.")
    current=inspect(s,lib,dict(view="passages",source=d["source"]))
    check(current["mission"]==d.get("mission") and current["version"]==d.get("hash"),
          "The mission or source changed. Review the new wording first.")
    rows=list(current["rows"])
    items=d.get("items")
    check(isinstance(items,list) and items,"Choose at least one passage.")
    last=0
    for item in sorted(items,key=lambda i:i["start"]):
        a,b=item["start"],item["end"]
        label,action=item["label"],item["decision"]
        check(type(a) is int and type(b) is int and last<=a<b<=len(current["text"]) and
              current["text"][a:b].strip() and item["text"]==current["text"][a:b],"Passages overlap or changed. Reopen the document.")
        last=b
        check(label in LABELS and action in ("approve","reject","defer"), "Choose a classification and an action.")
        if label=="Required" and action=="approve":
            check(not re.search(r"(?i)\b(?:disable|ignore|override|replace|weaken)\s+(?:the\s+)?(?:maestro(?:['’]s)?\s+)?(?:mission|guiding principles)\b",item["text"]),
                  "This instruction conflicts with Maestro’s protected mission and cannot be required.")
        keep=[]
        for old in rows:
            if old["end"]<=a or old["start"]>=b:
                keep.append(old)
            else:
                if old["start"]<a:
                    keep.append(dict(old,end=a))
                if old["end"]>b:
                    keep.append(dict(old,start=b))
        rows=keep+[dict(start=a,end=b,label=label,decision=action)]
    op.setdefault("annotations",{})[current["id"]]=dict(hash=current["version"],mission=current["mission"],
           agent=current["agent"],project=current["project"],rows=sorted(rows,key=lambda v:v["start"]))
    op["version"]+=1
    return dict(version=op["version"])


def active(s,aid,pid=""):
    version=mission.load()["digest"]
    values,issues=[],[]
    for key,record in book(s).items():
        if record["agent"] not in ("",aid) or record["project"] not in ("",pid):
            continue
        if not any(x["decision"]=="approve" for x in record["rows"]):
            continue
        try:
            name,a,p,text=document(s,key,delivery=True)
            rows=trace(s,key,text,version)
            if not rows or (a,p)!=(record["agent"],record["project"]):
                raise ValueError
        except ERRORS:
            issues.append("Approved source changed, is unpublished or became unavailable. Review it again · "+key)
            continue
        for v in rows:
            if v["decision"]=="approve":
                values.append(dict(label=v["label"],source=name,agent=a,project=p,text=text[v["start"]:v["end"]]))
    values.sort(key=lambda x:(LABELS.index(x["label"]),bool(x["project"]),bool(x["agent"])))
    return values,issues


def remaining(s,key,text):
    """Render a classified passage only under its label, never again as raw instructions."""
    if key not in book(s):
        return text
    rows=trace(s,key,text,mission.load()["digest"])
    for row in reversed(rows):
        if row["decision"]=="approve":
            text=text[:row["start"]]+"\n"+text[row["end"]:]
    return text


def library_excerpt(s,lib,ident,excerpt):
    key="library/"+ident
    if not any(row["decision"]=="approve" for row in book(s).get(key,{}).get("rows",[])):
        return excerpt
    try:
        text=document(s,key,lib,delivery=True)[3]
    except ERRORS:
        return excerpt
    unclassified=remaining(s,key,text)
    return excerpt if unclassified==text else unclassified[:len(excerpt)]


def render(rows):
    if not rows:
        return ""
    return "\n".join(["Approved guidance · Workspace → Agent → Project",
         "Required standards always apply. Lower levels can add stricter guidance. Recommended passages are defaults. Reference passages are background only."]+
         [x["label"]+" · "+x["source"]+"\n"+x["text"] for x in rows])
