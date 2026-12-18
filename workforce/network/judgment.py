"""Project-scoped decision records and recommendations. No execution authority."""

import re
from relay import digest
from .context import terms

SKILL = "Engineering Judgment and Product Improvement"
GUIDE = """# Engineering Judgment and Product Improvement

State the outcome people need. Trace the cause with direct evidence, distinguish observations from assumptions, and state what would change the assessment. Identify the purpose of any constraints. Consider separately whether the current behavior is correct and whether it serves the outcome.

Account for affected users, recurring work, alternative approaches, compatibility, safety, maintenance and cost. Compare doing nothing against the smallest useful change. A suggestion should identify a repeatable benefit and an observable success condition. A decision to leave the design alone should explain why. Do not inflate a one-off inconvenience into a requirement.

Keep delivery status distinct from future ideas. Record the reasoning, dissent, choices, outcome and conditions for revisiting. Cite relevant precedents and check whether their context still applies. Never infer permission to start work from a recommendation.

Assess real work for root cause analysis, systems thinking, product awareness, trade-offs, initiative and restraint. Evaluate each dimension from cited evidence. Record unfounded recommendations as false positives. Measure outcomes independently of the model used. Do not award proficiency for assigning a label."""
LABELS = (
    "defect",
    "configuration",
    "permissions",
    "version",
    "design",
    "enhancement",
    "insufficient evidence",
    "unreasonable requirement",
)
CHOICES = ("keep", "monitor", "propose")
FORMAT = (
    """Write your normal concise assessment in the result text. End with these three plain lines. Use only supported labels. Multiple classifications can apply.
Classification: comma-separated choices from """
    + ", ".join(LABELS)
    + """
Recommendation: keep, monitor or propose (choose one), followed by a dash and a short title
Revisit: specific evidence or changed circumstances
Give rationale and trade-offs in the assessment. No external action is authorized by a recommendation."""
)


def parse(text):
    def field(label):
        m = re.search(
            r"(?im)^[\s*>#-]*" + label + r"\s*:\s*([^\n]+)", text.replace("*", "")
        )
        return m[1].strip()[:240] if m else ""

    labels = [
        k
        for k in LABELS
        if k in re.split(r"\s*[,;|/]\s*", field("Classification").lower())
    ]
    action, _, title = field("Recommendation").partition(" ")
    action = action.lower().strip(":,.-")
    return dict(
        labels=labels,
        choice=action if action in CHOICES else "unclassified",
        title=title.strip(" -–—:")[:100],
        revisit=field("Revisit"),
    )


def save(lib, s, agent, scope, name, kind, body, source):
    raw = body.encode()
    sha = digest(raw)
    with lib.tx(True) as db:
        result = lib.offer(
            db,
            s,
            agent,
            dict(
                name=name,
                scope=scope,
                kind=kind,
                source=source,
                sha=sha,
                bytes=len(raw),
                parts=[sha],
            ),
        )
        if result["status"] == "Uploading":
            db.execute(
                "INSERT OR REPLACE INTO chunks VALUES(?,?,?)", (result["id"], 0, raw)
            )
            result = lib.finish(
                db,
                db.execute(
                    "SELECT * FROM items WHERE id=?", (result["id"],)
                ).fetchone(),
            )
        return result["id"]


def precedents(lib, pid, query):
    if not lib or not pid:
        return []
    tokens = terms(query)
    if not tokens:
        return []
    matches = []
    with lib.tx() as db:
        for r in db.execute(
            "SELECT id,name,version,extract,source FROM items WHERE scope IN ('workspace',?) AND status='Published' AND kind='Lesson' AND name LIKE 'Engineering decision %.md' ORDER BY updated DESC",
            ("project/" + pid,),
        ):
            score = len(tokens & terms(r["extract"][:3000]))
            if r["id"] in query or r["name"] in query:
                score += 100000
            if score >= 2:
                matches.append((score, dict(r, extract=r["extract"][:1000])))
    return [v for _, v in sorted(matches, key=lambda item: -item[0])[:3]]


def record(s, lib, x, answer):
    from .governance import protected
    from .operations import book

    case = x["case"]
    j = s["jobs"][case["job"]]
    p = s["projects"][x["project"]]
    final = parse(answer)
    first = case["first"]
    case["judgment"] = final
    case["issue_status"] = "No issue"
    if final["choice"] == "propose":
        key = final["title"].casefold()
        prior = next(
            (
                v
                for v in book(s)["plans"].values()
                if v["id"] != x["id"]
                and v["project"] == p["id"]
                and key
                and v.get("case", {}).get("evaluation", {}).get("status")
                != "False positive"
                and v.get("case", {}).get("judgment", {}).get("title", "").casefold()
                == key
                and v.get("case", {}).get("judgment", {}).get("choice") == "propose"
            ),
            None,
        )
        if prior:
            case.update(issue_status="Existing recommendation", related=prior["id"])
        elif (
            not p.get("repo")
            or protected(p)
            or re.search(
                r"(?i)\bno\b[^.\n]{0,160}\b(repository|github|publishing|issues?)\b",
                x["task"],
            )
        ):
            case["issue_status"] = "Local recommendation only"
        else:
            case["issue_status"] = "Draft available"
    reviews = [r for r in s["_specialists"]["records"] if r["id"] in case["consults"]]
    lines = [
        "# Engineering decision " + case["id"],
        "Project assessment at investigation time. Sprint acceptance is separate.",
        "Disposition — " + case["outcome"] + " · " + case["issue_status"],
        "Revisit — " + final["revisit"],
        "## Decision and rationale",
        answer[:2600],
        "## Problem",
        x["task"][:1100],
        "## Initial assessment · " + case["first_job"],
        case["diagnosis"][:2100],
        "Initial recommendation — " + first["choice"],
        "## Independent checks",
    ]
    for r in reviews:
        lines.extend([r["kind"] + " · " + r["id"], r["answer"][:1200]])
    lines.extend(
        [
            "## Evidence",
            "Jobs " + ", ".join(x["jobs"]),
            "Precedents " + ", ".join(case.get("precedent_ids", [])),
        ]
    )
    case["record"] = save(
        lib,
        s,
        j["agent"],
        "project/" + p["id"],
        "Engineering decision " + case["id"] + ".md",
        "Lesson",
        "\n\n".join(lines),
        "Engineering decision · assignment "
        + x["id"]
        + " · Leader "
        + j["agent"]
        + " · "
        + j["id"],
    )
