"""Project-scoped decision records and recommendations. No execution authority."""

from .context import terms

SKILL = "Engineering Judgment and Product Improvement"
GUIDE = """# Engineering Judgment and Product Improvement

State the outcome people need. Trace the cause with direct evidence, distinguish observations from assumptions, and state what would change the assessment. Identify the purpose of any constraints. Consider separately whether the current behavior is correct and whether it serves the outcome.

Account for affected users, recurring work, alternative approaches, compatibility, safety, maintenance and cost. Compare doing nothing against the smallest useful change. A suggestion should identify a repeatable benefit and an observable success condition. A decision to leave the design alone should explain why. Do not inflate a one-off inconvenience into a requirement.

Keep delivery status distinct from future ideas. Record the reasoning, dissent, choices, outcome and conditions for revisiting. Cite relevant precedents and check whether their context still applies. Never infer permission to start work from a recommendation.

Assess real work for root cause analysis, systems thinking, product awareness, trade-offs, initiative and restraint. Evaluate each dimension from cited evidence. Record unfounded recommendations as false positives. Measure outcomes independently of the model used. Do not award proficiency for assigning a label."""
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
