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
