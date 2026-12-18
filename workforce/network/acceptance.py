"""Scope-based disposition for managed work. No override of execution guards."""

import re

RULE = """Judge the current approved deliverable against its stated acceptance criteria. Distinguish what was requested, what was delivered, what evidence supports it and what remains unknown. If a qualification is part of an accurate deliverable, document it. A limitation is acceptable only when the result remains usable for the stated purpose and no required criterion is missing. If the requested outcome itself requires proof that is unavailable, name the unmet criterion and why it prevents acceptance. Do not add unstated requirements or downgrade explicit ones. Honor all constraints. Separate future improvements from present obligations. Give the latest corrected result precedence over earlier superseded claims."""
FORMAT = """Begin with exactly one status followed by a dash and a substantive explanation on the same line. ACCEPTED means fully supported. LIMITED means completed with documented limitations. Explain the limitation and why it does not invalidate the deliverable. BLOCKED means an essential requirement, safety condition or authorization is missing. Identify it and its impact. Cite supporting evidence. Never issue conflicting statuses."""
APPROVED = {"ACCEPTED", "LIMITED"}
STOP = {"BLOCKED", "ATTENTION", "DECISION"}


def verdict(answer):
    lines = answer.strip().replace("**", "").splitlines()
    if not lines:
        return "UNCLEAR"
    match = re.match(
        r"^[\s#>*_!-]*(ACCEPTED|LIMITED|BLOCKED|ATTENTION|DECISION|RESOLVED)\b(.*)$",
        lines[0],
        re.I,
    )
    if not match:
        return "UNCLEAR"
    tag = match[1].upper()
    if tag in STOP:
        return "BLOCKED"
    if not match[2].strip(" \t.:-—–·*") or re.search(
        r"(?im)^[#>*_ \t]*(BLOCKED|ATTENTION|DECISION)\s*[-—–:·]", answer
    ):
        return "UNCLEAR"
    return tag


def combine(values):
    values = list(values)
    if not values or any(v not in APPROVED for v in values):
        return "BLOCKED"
    return "LIMITED" if "LIMITED" in values else "ACCEPTED"


def remember(target, status, text):
    if status != "LIMITED":
        return
    line = text.strip().splitlines()[0][:580]
    notes = target.setdefault("limitations", [])
    if line and line not in notes:
        notes.append(line)


PLANNING = """Establish purpose and acceptance criteria before work. Planning only. Read the Captain's original objective in planning_objective and applicable project constraints. Do not execute, delegate, edit, consult tools, or report a verdict. Identify the outcome and who needs it. Distinguish required deliverables and their verification from optional improvements. Preserve every explicit requirement and restriction. Do not invent stronger requirements or excuse a mandatory one. If a material ambiguity prevents safe planning, return ok=false with the question. Otherwise return a result string with exactly these three labeled sections, under 2500 characters:
Purpose: the intended use and decision this supports
Required: one numbered line per independently testable claim with its evidence source. Separate independent comparisons, submission, content and restrictions. Check routing_summary before using limited actions. Preserve authorized feasible tasks even when a required proof is unavailable.
Limitations: what may remain unknown without defeating that purpose and what would actually block acceptance
Only the plan is due on this turn. No assignments or actions."""
REVIEW = """Use the Leader's pre-work plan and the original objective together. Check the plan for omissions, extra conditions and weakened requirements. The Captain's objective controls. For each required criterion cite the evidence and state met, unmet or pending. Use pending only during work in progress. Distinguish the plan from proof of execution. Never change criteria after seeing results."""


def parse_plan(text):
    if not isinstance(text, str) or len(text) > 4500:
        return None
    cleaned = text.replace("**", "").strip()
    headings = list(
        re.finditer(
            r"(?im)^[ \t#>*-]*(Purpose|Required|Limitations)[ \t]*:[ \t]*", cleaned
        )
    )
    if [m[1].lower() for m in headings] != ["purpose", "required", "limitations"]:
        return None
    parts = {
        m[1].lower(): cleaned[
            m.end() : headings[i + 1].start() if i + 1 < len(headings) else None
        ].strip()
        for i, m in enumerate(headings)
    }
    if any(len(v) < 10 or not re.search(r"[a-zA-Z]", v) for v in parts.values()):
        return None
    if not re.search(r"(?m)^\s*(?:1[.)]|[-*])\s+\S", parts["required"]):
        return None
    return parts
