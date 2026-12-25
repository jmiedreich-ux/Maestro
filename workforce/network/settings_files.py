"""Owner-editable, versioned Markdown and explicit machine-readable settings."""

import hashlib
import json
from model import check
from . import agent_files as files


ACTIONS = ["schedule", "defer", "begin", "resume", "relay", "start_sprint", "close"]
DEFAULTS = dict(
    leader_actions=ACTIONS,
    read_only_projects=[],
    advisory_roles=["Director of Engineering Excellence"],
    review_seconds=480,
    assignments_per_project=1,
    automatic_ownership=False,
)
FENCE = chr(96) * 3
SYSTEM = """# System settings

The JSON block below controls the next request. Edit the values or use the controls in Settings. The remaining text is for people.

- **leader_actions** lists operations available to the project Leader in Captain conversations. Removing one disables that operation. Closing a conversation never closes the assignment.
- **read_only_projects** lists project IDs that cannot receive source changes. Project and Leader instructions remain available to agents verbatim.
- **advisory_roles** are excluded from execution assignments. Independent reviews and chat remain available.
- **assignments_per_project** is a legacy scheduler setting. Session workers can take separate assignments in parallel. Each agent has one working directory per project.
- **automatic_ownership** belongs to the previous scheduler. The Leader decides ownership.
- **review_seconds** sets the timeout for independent specialist reviews and skill tests. It does not limit live conversations.
- Project read-only settings, approved model lists and machine settings still apply. Open the current settings report to see their values.

"""


def encode(options):
    return (
        FENCE
        + "json\n"
        + json.dumps(options, indent=2, ensure_ascii=False)
        + "\n"
        + FENCE
        + "\n"
    )


# Remove only product-supplied lines. Keep the owner's surrounding Markdown.
_RETIRED = {"chat_seconds", "chat_context_bytes", "allow_parallel_chat"}
_OLD_GUIDANCE = {
    "- **automatic_ownership** syncs recorded component owners from the architecture map. Existing owners are preserved.\n": "- **automatic_ownership** belongs to the previous scheduler. The Leader decides ownership.\n",
    "- **allow_parallel_chat** lets a busy agent answer outside its occupied checkout. This does not permit a second writer.\n": "",
    "- **chat_context_bytes** limits serialized chat context in UTF-8 bytes. Zero uses the model and transport limits. The supporting DEE report is omitted before the addressed note or project decisions. The complete record remains in history.\n": "",
    "- **chat_seconds** and **review_seconds** set response timeouts in seconds. See Execution limits for work sessions.\n": "- **review_seconds** sets the timeout for independent specialist reviews and skill tests. It does not limit live conversations.\n",
}


def _system(body):
    parts = body.split(FENCE)
    check(
        len(parts) == 3 and parts[1].startswith("json\n"),
        "Keep one fenced JSON settings block.",
    )
    try:
        cfg = json.loads(parts[1][5:])
    except ValueError:
        raise ValueError("Invalid settings JSON.")
    check(isinstance(cfg, dict), "Keep all supported settings.")
    retired = cfg.keys() & _RETIRED
    for key in retired:
        del cfg[key]
    check(
        cfg.keys() == DEFAULTS.keys(),
        "Keep all supported settings.",
    )
    for k, v in DEFAULTS.items():
        value = cfg[k]
        check(type(value) == type(v), "Wrong type for " + k)
        if type(v) == int:
            check(value >= (0 if k == "assignments_per_project" else 1), "Check " + k)
        if isinstance(v, list):
            check(
                all(type(i) == str and i for i in value)
                and len(set(value)) == len(value),
                "Check " + k,
            )
    check(set(cfg["leader_actions"]) <= set(ACTIONS), "Unknown Leader operation.")
    if retired:
        prefix = "".join(_OLD_GUIDANCE.get(line, line) for line in parts[0].splitlines(True))
        body = prefix + encode(cfg).rstrip("\n") + parts[2]
    return cfg, body


def parse(body):
    return _system(body)[0]


def execution(s, pid):
    from . import operations

    scope = s["projects"][pid]["name"] if pid else "Workspace"
    cfg = operations.book(s)["policies"].get(pid, {})
    return (
        "# "
        + scope
        + " assignment settings\n\nOnly explicit choices are listed. Values follow Workspace → Agent → Project within the workspace standards. Zero removes an assignment capacity limit. The previous scheduler’s minutes and prefer_local values do not control live conversations.\n\n"
        + encode({k: v for k, v in cfg.items() if k in operations.DEFAULTS})
    )


def sync_execution(s, pid):
    files.put(path("Execution" + ("-" + pid if pid else "")), execution(s, pid))


def path(name):
    return files.folder("_settings") / (name + ".md")


def _read_system():
    target = path("System")
    body = files.read(target, SYSTEM + encode(DEFAULTS))
    config, updated = _system(body)
    if updated != body:
        files.put(target, updated)
    return config, updated


def read(name):
    if name == "System":
        return _read_system()[1]
    body=files.read(path(name), defaults()[name])
    if name=="Source check":
        parts=body.split(FENCE)
        if len(parts)==3 and parts[1].startswith("json\n"):
            cfg=json.loads(parts[1][5:])
            if isinstance(cfg,dict) and "cli_output_bytes" in cfg:
                cfg.pop("cli_output_bytes")
                text=parts[0].replace("- **cli_output_bytes** limits the local CLI session output.\n","")
                body=text+encode(cfg).rstrip("\n")+parts[2]
                source_options(body)
                files.put(path(name),body)
    return body


def options():
    return _read_system()[0]


SOURCE_OPTIONS = dict(
    files=0,
    file_bytes=250000,
    verification_seconds=180,
    syntax_checks=True,
    repository_hook=True,
)
SOURCE = """# Source and runtime

Edit the JSON values for source handoffs and server checks.

- **files** is a limit on changed files. Zero removes the count limit.
- **file_bytes** is the maximum size of an individual text change.
- **verification_seconds** limits the wall time of each isolated verification command.
- **syntax_checks** enables structural checks for supported files.
- **repository_hook** runs the repository verification script if present.

Checkout, transport, privacy and integrity checks still apply. See Effective settings for their scope.

"""


def source_options(body=None):
    parts = (read("Source check") if body is None else body).split(FENCE)
    check(
        len(parts) == 3 and parts[1].startswith("json\n"),
        "Keep one JSON settings block.",
    )
    cfg = json.loads(parts[1][5:])
    check(
        type(cfg) == dict and cfg.keys() == SOURCE_OPTIONS.keys(),
        "Check the source settings.",
    )
    for k, v in SOURCE_OPTIONS.items():
        check(
            type(cfg[k]) == type(v)
            and (type(v) == bool or cfg[k] >= (0 if k == "files" else 1)),
            "Invalid " + k,
        )
    return cfg


def defaults():
    from . import handbooks, knowledge, context
    from . import judgment

    return dict(
        **{
            "Context policy": context.POLICY,
            "Engineering judgment": judgment.GUIDE,
            "Second opinion": knowledge.SECOND,
            "Source check": SOURCE + encode(SOURCE_OPTIONS),
        },
        System=SYSTEM + encode(DEFAULTS),
        Common=handbooks.COMMON,
        Review="""# Independent review

Give the Leader the evidence for your assessment. State what changed, what can be verified, limitations and any specific risk. Keep the Captain summary concise. Findings are advisory. The Leader decides what needs a Captain decision. Compare actual changes with the stated objective. Identify coverage gaps, accessibility risks and specific reuse opportunities. For code evidence cite exact file, line, effect and check. Distinguish an unverified reference from an observed problem.
For a sprint evaluation reconcile independent reports and state what remains unknown. Send the Leader a leader_note when their decision is needed. Leave that field empty for routine reports.""",
    )


def effective(s):
    """A point-in-time summary. Resolve the same policy and CLI values as a new run."""
    from . import machines, operations as ops, specialists

    system = options()
    policy = ops.book(s)["policies"]
    lines = [
        "# Current settings",
        "Workforce Server " + ops.VERSION + " · Created when you open this report.",
        "Project work settings and machine tool settings are separate. Agent instructions add context without granting permissions.",
        "## Workspace",
        "- Assignments per project · " + str(system["assignments_per_project"] or "No limit"),
        "- Review timeout · " + str(system["review_seconds"]) + " seconds",
        "- Advisory roles · " + (", ".join(system["advisory_roles"]) or "None"),
        "- Leader commands · " + (", ".join(system["leader_actions"]) or "None"),
    ]
    labels = dict(projects="Projects per agent", parallel="Workers per assignment",
                  assignments="Concurrent assignments", routing="Temporary models",
                  allowed="Task models", escalate="Provider changes", effort="Maximum effort")

    def display(value):
        if isinstance(value, bool):
            return "On" if value else "Off"
        if isinstance(value, list):
            return ", ".join(value) or "None"
        return str(value or ("No limit" if value == 0 else "Default"))

    for pid in ["", *s["projects"]]:
        if pid:
            p = s["projects"][pid]
            lines.extend(["## " + p["name"], "Leader · " + s["agents"][p["lead"]]["name"],
                          "Source access · " + ("Read only" if pid in system["read_only_projects"]
                                                else "Project permissions")])
        values = ops.limits(s, pid)
        for key, label in labels.items():
            origin = ("Project override" if pid and key in policy.get(pid, {}) else
                      "Workspace" if key in policy.get("", {}) else "Built-in default")
            lines.append("- **" + label + "** · " + display(values[key]) + " · " + origin)
    lines += ["## Approved models"] + ["- " + m for m in s.get("_specialists", {}).get("allowed", [])]
    lines += ["## Agents and tools",
              "A machine supplies tool defaults. An agent can replace individual values. Omitted options use the tool or session default."]
    hosts = machines.hosts(s)
    for aid in [*s["agents"], *specialists.NAMES]:
        agent = s["agents"].get(aid) or specialists.profile(s, aid)
        name = specialists.NAMES.get(aid) or agent["name"]
        lines.append("### " + name)
        for key in ("role", "model", "level", "reasoning", "sprint_model", "sprint_reasoning",
                    "escalation_model", "escalation_effort", "daily_limit", "cooldown"):
            if agent.get(key) is not None and agent[key] != "":
                lines.append("- " + key.replace("_", " ").capitalize() + " · " + str(agent[key]))
        host = next((h for h in hosts if aid in h["cli_agents"]), None)
        if not host:
            continue
        cfg = host["runtime_settings"]
        lines.append("- Machine · " + host["name"])
        minutes = machines.idle_minutes(s, host["id"], aid)
        timeout = "Always running" if minutes == 0 else f"Sleep after {minutes} min"
        origin = "Agent override" if aid in cfg.get("idle_minutes", {}) else "Machine"
        lines.append(f"- Session timeout · {timeout} · {origin}")
        own = cfg["agents"].get(aid, {})
        for tool in sorted(set(cfg["defaults"]) | set(own)):
            settings = machines.resolved(cfg, aid, tool)
            for key in sorted(set(settings) | set(own.get(tool, {}))):
                origin = "Agent override" if key in own.get(tool, {}) else "Machine"
                lines.append("- " + tool + " · " + key + " · " + str(settings.get(key, "Built-in default")) + " · " + origin)
    return "\n\n".join(lines) + "\n"


def catalog(s):
    from . import specialists as sp

    result = {k: (path(k), k, v) for k, v in defaults().items()}
    for pid in ["", *s["projects"]]:
        filename = "Execution" + ("-" + pid if pid else "")
        result["execution." + pid] = (
            path(filename),
            (s["projects"][pid]["name"] if pid else "Workspace") + " · Execution",
            execution(s, pid),
        )
    for aid in [*s["agents"], *sp.ROLES]:
        profile = files.personal(s, aid)
        name = sp.NAMES.get(aid) or s["agents"][aid]["name"]
        result["role." + aid] = (
            files.folder(aid) / "Role.md",
            name + " · Role",
            profile["Role"],
        )
    for pid, p in s["projects"].items():
        result["project." + pid] = (
            files.folder(p["lead"], "projects", pid) / "Leader Rules.md",
            p["name"] + " · Leader Rules",
            files.rules(s, pid)["text"],
        )
    return result


def document(s, d):
    docs = catalog(s)
    key = d.get("key", "System")
    check(key in docs or key == "Effective", "Unknown settings file.")
    if key == "Effective":
        target = path(key)
        files.put(target, effective(s))
        body = files.read(target)
    else:
        target, _, fallback = docs[key]
        if key.startswith("execution."):
            files.put(target, fallback)
        body = read(key) if key in ("System","Source check") else files.read(target, fallback)

    def version(value):
        return hashlib.sha256((str(target) + "\n" + value).encode()).hexdigest()

    if d["action"] == "save_document":
        check(
            key != "Effective" and d.get("version") == version(body),
            "This file changed. Open the latest version.",
        )
        value = d["body"]
        check(
            isinstance(value, str) and len(value) <= 32000 and "\x00" not in value,
            "Use at most 32000 characters.",
        )
        if key == "Source check":
            source_options(value)
        if key == "System":
            cfg, value = _system(value)
            check(
                set(cfg["read_only_projects"]) <= set(s["projects"]),
                "Check project IDs.",
            )
        if key.startswith("execution."):
            from . import operations

            parts = value.split(FENCE)
            check(
                len(parts) == 3 and parts[1].startswith("json\n"),
                "Keep one JSON settings block.",
            )
            prefix, suffix = body.split(FENCE)[::2]
            check(
                parts[0] == prefix and parts[2] == suffix,
                "Edit the execution values inside the JSON block.",
            )
            operations.transition(
                s,
                None,
                "ops_action",
                dict(
                    action="policy",
                    project=key.split(".")[1],
                    version=operations.book(s)["version"],
                    settings=json.loads(parts[1][5:]),
                ),
            )
        elif key.startswith("project."):
            pid = key.split(".")[1]
            record = files.rules(s, pid)
            files.save(s, pid, {**record, "text": value})
        else:
            files.put(target, value)
        body = files.read(target)
    return dict(
        key=key,
        body=body,
        path=str(target),
        version=version(body),
        names={**{k: v[1] for k, v in docs.items()}, "Effective": "Effective settings"},
        projects={k: v["name"] for k, v in s["projects"].items()},
        actions=ACTIONS,
    )
