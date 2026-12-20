"""Record explicit Leader sign-off. Reports and findings are evidence only."""


def signoff(x, job, decision):
    """The Leader session has already validated the current job and delivery scope."""
    x.update(state="Reviewed", leader_signoff=job["id"])
    for key, field in (("summary", "outcome"), ("deferred", "deferred_note")):
        value = decision.get(key)
        if isinstance(value, str):
            x[field] = value
    if decision.get("disposition") in ("ACCEPTED", "LIMITED"):
        x["disposition"] = decision["disposition"]
    else:
        x.pop("disposition", None)
