"""One permission resolver for discovery, both transports and the settings editor."""
from model import check
from . import team_tools

# Defaults only. No check of an agent name or job title at invocation.
LEAD = set("""propose_change change_options change_status pause_sprint stop_sprint resume_sprint close_conversation
stop_assignment resume_assignment interrupt_developer edit_work schedule schedule_many start_sprint defer sign_off assign request_review complete_sprint schedule_reminder list_reminders reschedule_reminder cancel_reminder
component_owner propose_design""".split())
READ = set("""get_projects get_agents get_assignments get_projects_project_sprint
get_projects_project_execution_kind_ident get_projects_project_files_item
get_conversations_room_messages get_conversations_room_entry_message get_conversations_room_before_message
get_conversations_room_feed_view get_conversations_room_feed_view_before
get_github_repos_repo get_github_repos_repo_issues_state_page get_github_repos_repo_issues_number
get_specialists_models get_specialists_catalog get_session get_leader_catalog""".split())
PROJECT_WORK = set("""organize revise work_owner work_complete work_defer evaluation plan start stopAfter owner
resumeDelegation extend scope move delegate""".split())
MANAGE = set("""post_projects_project_sprint post_projects_project_milestones put_projects_project_milestones_item
post_projects_project_notes post_conversations_topics post_conversations_groups post_conversations_room_messages
get_projects_project_tools_agent post_operations_issues post_operations_issues_undo""".split())
MANAGE.update("post_operations_action_"+x for x in PROJECT_WORK)
# Preserve existing defaults for legacy file notes and manual completion.
MANAGE.difference_update({"post_operations_action_scope","post_operations_action_work_complete"})
# Owner requests survive switching transports.
REQUEST = {"put_projects_project","put_projects_project_status","post_projects_project_decisions",
           "post_projects_project_directions","put_projects_project_tools_agent","post_operations_action_scope"}
# Opt-in reads without workspace records. Never grant implicitly via READ.
SESSION_READ = {"get_system_health"}
BOUND = {"post_machines_providers","post_subscribe","post_iphone","delete_sessions_current"}
LINKS = {"get_projects_project_sprint":"sprint_status","post_operations_action_start":"start_sprint",
         "post_operations_action_revise":"edit_work","post_operations_action_delegate":"assign",
         "post_operations_action_work_defer":"defer","post_operations_action_plan":"schedule",
         "post_conversations_room_messages":"send_message","post_projects_project_assignments":"assign",
         "post_operations_action_work_complete":"sign_off","get_assignments":"list_work"}
# Filled once at API construction. The CLI receives this exact schema, including on paired hosts.
API = {}
CATALOG = {t["name"]:t for t in team_tools.TOOLS}


def bind(routes):
    entries={k:v[0] for k,v in routes.items()}
    check(not entries.keys() & team_tools._SCHEMAS.keys(),"Duplicate operation name.")
    check(not API or entries==API,"The API tool schema changed during startup.")
    API.update(entries)
    CATALOG.update(entries)


def kind(name):
    if name not in API or name in SESSION_READ:
        return "Session"
    if name in BOUND:
        return "Console"
    if name in READ | MANAGE or name.removeprefix("post_operations_action_") in PROJECT_WORK or name.startswith(("put_projects_project","post_projects_project",
          "post_assignments_job","put_assignments_job","post_rooms_room","get_rooms_room",
          "post_conversations_room","put_conversations_room","delete_conversations_room")):
        return "Project"
    return "Workspace"


def default(s,p,aid,name):
    leader = bool(p and p["lead"]==aid) if p else s["agents"].get(aid,{}).get("role")=="Leader"
    if name == "machine_maintenance":
        from network import maintenance
        return maintenance.authorized(s,aid)
    developer = bool(p and aid in p["team"] and s["agents"][aid].get("role") in ("Developer","MCL Engineer"))
    if name in API:
        return name in READ or (leader or developer) and name in MANAGE
    if name=="ask_owner" and p:
        return leader
    return name not in LEAD or leader or developer


def layers(s,p,aid):
    table=s.get("_tool_policy",{})
    yield "Workspace",table.get("defaults",{})
    yield "Agent",table.get("agents",{}).get(aid,{})
    if p:
        old=p.get("tool_exclusions",{}).get(aid,[])
        yield "Project",{**dict.fromkeys(old,False),**p.get("tool_preferences",{}).get(aid,{})}


def decision(s,p,aid,name):
    allowed,source=default(s,p,aid,name),"Default"
    for label,values in layers(s,p,aid):
        if name in values:
            allowed,source=values[name],label
    return allowed,source


def check_grant(s,p,aid,name):
    check(name in CATALOG,"Unknown tool.")
    allowed,_=decision(s,p,aid,name)
    check(allowed,"This tool is disabled in Tool access.")
    if name in LINKS:
        check_link(s,p,aid,LINKS[name])


def check_link(s,p,aid,name):
    # An explicit denial also blocks alternative routes to the same operation.
    linked,source=decision(s,p,aid,name)
    check(linked or source=="Default","The linked work permission is disabled.")


def settings(s,p,aid,data=None):
    from network import topics, specialists, operations
    check((p and aid in topics.roster(s,p)) or (not p and (aid=="_all" or aid in s["agents"]
          or aid in specialists.ROLES)),"Choose a current participant.")
    table=s.setdefault("_tool_policy",{})
    revision=table.get("version",0)
    if p:
        revision=p.get("tool_revision",0)
    def selected():
        return list(layers(s,p,aid))[-1 if aid!="_all" else 0][1]
    if data is not None:
        check(data.get("version")==revision and data.get("base",table.get("version",0))==table.get("version",0),
              "Tool access changed. Refresh first.")
        if "choices" in data:
            values=data["choices"]
            check(isinstance(values,dict) and all(k in CATALOG and type(v) is bool for k,v in values.items()),
                  "Choose Allow, Block or Inherit.")
        else:
            disabled=data.get("disabled")
            check(p and type(disabled) is list and all(k in CATALOG for k in disabled),"Choose supported tools.")
            values={k:v for k,v in selected().items() if v or k in API}
            values.update(dict.fromkeys(disabled,False))
        check(all(not value or kind(k)!="Console" or (not p and aid!="_all") for k,value in values.items()),
              "Connect console actions from the individual agent's settings.")
        check(not p or all(not value or kind(k)!="Workspace" or decision(s,None,aid,k)[0]
                           for k,value in values.items()),"Grant workspace access in the workspace or agent profile first.")
        revision+=1
        if p:
            p.setdefault("tool_preferences",{})[aid]=values
            p.setdefault("tool_exclusions",{})[aid]=[k for k,v in values.items() if not v]
            p["tool_revision"]=revision
        else:
            if aid=="_all":
                table["defaults"]=values
            else:
                table.setdefault("agents",{})[aid]=values
            table["version"]=revision
        operations.log(s,"Tool access updated",aid,p["id"] if p else "")
    chosen=selected()
    items=[]
    for name,item in CATALOG.items():
        allowed,source=decision(s,p,aid,name)
        items.append(dict(name=name,description=item["description"],scope=kind(name),
                          parent=decision(s,None,aid,name)[0],allowed=allowed,source=source,choice=chosen.get(name),
                          request=name in REQUEST or kind(name) in ("Workspace","Console") and not name.startswith("get_")))
    return dict(version=revision,base=table.get("version",0),items=items,tools=list(CATALOG),
                disabled=[k for k,v in chosen.items() if not v],effective=[i["name"] for i in items if i["allowed"]])
