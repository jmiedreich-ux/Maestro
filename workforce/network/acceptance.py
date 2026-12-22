"""Record explicit Leader sign-off. Reports and findings are evidence only."""


def signoff(x, job, decision):
    """The Leader session has already validated the current job and delivery scope."""
    if (not isinstance(decision,dict) or decision.get("disposition") not in ("ACCEPTED","LIMITED")
            or not isinstance(decision.get("summary"),str) or not decision["summary"].strip()
            or job.get("leader_turn") is not True):
        raise ValueError("An explicit Leader sign-off is required.")
    x.update(state="Reviewed", leader_signoff=job["id"], disposition=decision["disposition"])
    for key, field in (("summary", "outcome"), ("deferred", "deferred_note")):
        value = decision.get(key)
        if isinstance(value, str):
            x[field] = value
