"""Resolve saved values without copying them down or rewriting existing settings."""
from model import check
from . import leader_preferences as lp

MODES = {"required": "Required", "tighten": "Can tighten", "default": "Default"}
LABELS = dict(projects="Projects per agent", parallel="Workers per assignment",
              assignments="Concurrent assignments", minutes="Task time in minutes",
              routing="Temporary model changes", allowed="Temporary models",
              escalate="Switch providers", effort="Maximum reasoning effort",
              prefer_local="Prefer local models")
# Stay compatible with old snapshots without offering retired controls.
RETIRED={"minutes","prefer_local"}
DEFAULT = dict(mode="default", agent=True, project=True)


def config(s):
    return s.get("_operations", {}).get("standards", {})


def rules(s, key):
    return config(s).get("rules", {}).get(key, DEFAULT)


def tighter(key, value, parent):
    from .operations import EFFORT
    if value == parent:
        return True
    if key in ("routing", "escalate"):
        return not value
    if key == "allowed":
        return set(value) <= set(parent)
    if key == "effort":
        return bool(value) and bool(parent) and EFFORT.index(value) <= EFFORT.index(parent)
    if type(value) is int:
        return not parent or 0 < value <= parent
    return False


def allowed(rule, level, key, value, parent):
    if rule["mode"] == "required":
        return False
    if rule["mode"] == "tighten":
        return tighter(key, value, parent)
    return rule[level]


def resolve(s, pid="", aid="", leadership=False):
    from .operations import DEFAULTS
    book = s.get("_operations", {})
    table = book.get("leadership" if leadership else "policies", {})
    workspace = table.get("", {})
    exceptions = config(s).get("agents", {}).get(aid, {}) if aid else {}
    project = table.get(pid, {}) if pid else {}
    result = {}
    for key in (lp.FIELDS if leadership else DEFAULTS):
        rule = rules(s, key)
        current = workspace.get(key, "" if leadership else DEFAULTS.get(key))
        record = dict(key=key, label=lp.FIELDS[key]["label"] if leadership else LABELS[key],
                      mode=rule["mode"], agent=rule["agent"], project=rule["project"],
                      workspace=current, value=current, owner="Workspace", conflicts=[])
        for level, source in (("agent", exceptions), ("project", project)):
            record[level+"_parent"] = current
            if key in source:
                if allowed(rule, level, key, source[key], current):
                    current = source[key]
                    record.update(value=current, owner=level.title())
                else:
                    record["conflicts"].append(level.title()+" exception is saved but cannot replace this "+MODES[rule["mode"]].lower()+" setting.")
        result[key] = record
    return result


def validate_change(s, pid, proposed, leadership=False):
    if not pid:
        return
    old = s["_operations"].get("leadership" if leadership else "policies", {}).get(pid, {})
    team = s["projects"][pid]
    for aid in ([team["lead"]] if leadership else team["team"] or [""]):
        rows = resolve(s, "", aid, leadership)
        for k,v in proposed.items():
            if k in old and old[k] == v:
                continue
            check(allowed(rules(s,k),"project",k,v,rows[k]["value"]),
                  rows[k]["label"]+" would override a protected setting. Clear this exception or use a stricter value.")


def save(s,d):
    from . import operations, specialists
    b = operations.book(s)
    check(d.get("version")==b["version"], "Settings have changed. Refresh before saving.")
    key = d.get("key")
    check(key in lp.FIELDS or key in LABELS and key not in RETIRED, "Unknown setting.")
    data = b.setdefault("standards", {})
    if d["action"]=="inheritance":
        mode=d.get("mode")
        check(mode in MODES and not (mode=="tighten" and (key in lp.FIELDS or key=="prefer_local")),
              "Only an ordered limit can be tightened.")
        for level in ("agent","project"):
            check(type(d.get("allow_"+level)) is bool, "Choose who can override this setting.")
        data.setdefault("rules", {})[key] = dict(mode=mode,agent=d["allow_agent"],project=d["allow_project"])
    else:
        who = d.get("agent")
        check(who in s["agents"] or who in specialists.ROLES, "Select a current agent.")
        settings = data.setdefault("agents",{}).setdefault(who,{})
        if d.get("clear") is True:
            settings.pop(key, None)
        else:
            val=d.get("value")
            if key in lp.FIELDS:
                check(s["agents"].get(who,{}).get("role")=="Leader", "Select a Leader.")
                lp.validate("agent",{key:val})
            elif key in operations.CAPS:
                check(type(val) is int and val >= 0, "Choose a non-negative whole number.")
            elif key=="effort":
                check(val in operations.EFFORT, "Choose a reasoning effort.")
            elif key=="allowed":
                from model import approved_catalog
                available={item for e in approved_catalog(s,s["agents"].get(who,{}).get("control",{}).get("catalog",{})).values()
                           for item in e["models"]}
                check(isinstance(val,list) and all(isinstance(x,str) and x in available for x in val),
                      "Only use approved models available to this agent.")
            else:
                check(type(val) is bool, "Choose on or off.")
            base=resolve(s,leadership=key in lp.FIELDS)[key]["value"]
            check(allowed(rules(s,key),"agent",key,val,base), "This would override a protected setting.")
            settings[key]=val
    b["version"]+=1
    return dict(version=b["version"])


def overview(s):
    # The project editor shows the value for the current Leader and indicates
    # where individual team members inherit different values.
    projects={}
    for pid,p in s["projects"].items():
        rows=resolve(s,pid,p["lead"])
        members=[resolve(s,pid,a) for a in p["team"] if a!=p["lead"]]
        projects[pid]={k:dict(parent=v["project_parent"],value=v["value"],owner=v["owner"],
                            conflicts=v["conflicts"],varies=any(
                              x[k]["value"]!=v["value"] or x[k]["project_parent"]!=v["project_parent"] for x in members))
                       for k,v in rows.items()}
    return dict(projects=projects,rules=config(s).get("rules",{}), agents=config(s).get("agents",{}),
                labels={k:v for k,v in LABELS.items() if k not in RETIRED}, modes=MODES)


def preview(s, pid, aid):
    rows=[v for k,v in resolve(s,pid,aid).items() if k not in RETIRED]
    if pid and s["agents"].get(aid,{}).get("role")=="Leader" and s["projects"][pid]["lead"]==aid:
        rows+=list(resolve(s,pid,aid,True).values())
    return rows
