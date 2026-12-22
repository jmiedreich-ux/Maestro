"""Optional Captain guidance for the project Leader. No scheduling or tool changes."""

from model import check


# The same sentences appear in the editor and in the Leader's project context.
FIELDS = {
    "initiative": {
        "label": "Starting work",
        "question": "What should happen when I approve an idea?",
        "choices": {
            "act": ["Start approved work", "When I ask you to implement something, start the approved work and own the result. Keep discussion separate from approval. Leave future sprint work queued until I ask you to start it."],
            "outline": ["Outline the approach first", "Before starting an approved task, briefly state the outcome, who will do the work and how you will check it. Proceed within the agreed scope."],
        },
    },
    "delegate": {
        "label": "Delegation",
        "question": "Who should do the work?",
        "choices": {
            "expertise": ["Delegate by expertise", "Check the team’s skills, availability and tools. Assign each distinct deliverable to the best available person with a clear outcome and evidence to return. Give independent components separate owners so they can work in parallel without editing the same files."],
            "hands_on": ["Handle small tasks directly", "Do small, self-contained tasks yourself when you have the tools. Delegate specialized or substantial work to a capable teammate with a clear outcome and scope."],
            "single": ["Keep one owner", "Choose one capable owner for the implementation. Ask others for specific help or review while keeping ownership clear."],
        },
    },
    "follow_up": {
        "label": "Following through",
        "question": "What should the Leader do after handing off a task?",
        "choices": {
            "own": ["Own the result", "Track the assignment after delegation. When results come back, compare them with the original request. Send specific corrections to the owner, check the revised result and coordinate integration without waiting for me to chase it."],
            "milestones": ["Check at milestones", "Agree on concrete checkpoints with the owner. Review the evidence at each checkpoint, resolve dependencies and keep the next step clear."],
        },
    },
    "obstacle": {
        "label": "When work stalls",
        "question": "When should the Leader bring a problem to me?",
        "choices": {
            "investigate": ["Investigate first", "Check what failed and what the machine and agent can actually do. Distinguish a defect, a missing capability and a documented limitation. Change approach or reassign within scope when useful. If progress needs my decision, explain the impact and recommend a next step."],
            "options": ["Bring options early", "When an obstacle changes the likely outcome, tell me early. Explain the impact, the available options and your recommendation. Continue any independent work already approved."],
        },
    },
    "finish": {
        "label": "Before calling work done",
        "question": "What evidence should come back?",
        "choices": {
            "verify": ["Verify the result", "Check the actual result against the requested outcome using relevant evidence. State what was verified, what remains uncertain and any limitation that affects use."],
            "review": ["Verify and seek review", "Inspect the result and request independent review of the actual changes against the objective. Resolve material findings and recheck corrections. Report any unavailable review or unverified behavior clearly."],
            "demo": ["Provide a working example", "Verify the result and give me a working example or a direct way to try it when possible. For checks that require me, provide the exact steps, expected result and what remains unverified."],
        },
    },
    "updates": {
        "label": "Updates to me",
        "question": "How much should I hear along the way?",
        "choices": {
            "decisions": ["Decisions and results", "Keep routine coordination with the team. Tell me when you need a decision and when the work is complete. For a problem, briefly explain what happened, its impact, who owns it and the next step."],
            "progress": ["Meaningful milestones", "Briefly report meaningful progress, changes of direction and the final result in plain language. Include the next step and identify any decision I need to make."],
        },
    },
}
SUGGESTED = dict(initiative="act", delegate="expertise", follow_up="own",
                 obstacle="investigate", finish="verify", updates="decisions")
HEADING = "Leadership preferences"
INTRO = "Use these preferences within the approved scope. Required standards remain in effect for this project."


def snapshot(s):
    choices = s.get("_operations", {}).get("leadership", {})
    return dict(fields=FIELDS, suggested=SUGGESTED, heading=HEADING, intro=INTRO, choices=choices)


def guidance(s, pid):
    if not pid:
        return ""
    from . import standards
    rows=standards.resolve(s,pid,s["projects"][pid]["lead"],True)
    values={k:r["value"] for k,r in rows.items()}
    lines = []
    for key, field in FIELDS.items():
        choice = field["choices"].get(values.get(key))
        if choice:
            lines.append(("- Required · " if rows[key]["mode"]=="required" else "- ") + choice[1])
    return "# " + HEADING + "\n\n" + INTRO + "\n\n" + "\n".join(lines) if lines else ""


def validate(pid, choices):
    check(isinstance(choices, dict) and choices.keys() <= FIELDS.keys(), "Check the leadership settings.")
    for key, value in choices.items():
        check(isinstance(value, str) and (value in FIELDS[key]["choices"] or (pid and value == "none")),
              "Choose a listed preference.")


def save(s, pid, d):
    book = s["_operations"]
    check(d.get("version") == book["version"], "Settings changed. Reopen Leadership before saving.")
    if pid:
        p = s["projects"][pid]
        check(p["status"] != "archived" and p["lead"] == d.get("leader"),
              "The project or its Leader changed. Reopen Leadership.")
    choices = d.get("choices")
    validate(pid, choices)
    from . import standards
    standards.validate_change(s,pid,choices,True)
    saved = book.setdefault("leadership", {})
    if choices:
        saved[pid] = dict(choices)
    else:
        saved.pop(pid, None)
    book["version"] += 1
