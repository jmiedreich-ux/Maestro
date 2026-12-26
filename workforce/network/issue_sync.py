"""Publish only the project Leader's issue outcomes. Never infer decisions from chat."""

import asyncio
import hashlib
import logging
import re
import time
import uuid

from . import github_link as gh, governance, operations, leader_session

PENDING = "Updating GitHub"
RETRY = "GitHub unavailable. Retrying automatically"
SHA = re.compile(r"[0-9a-f]{40}")
MESSAGES = {
    "verified": "The project Leader verified the completed work.",
    "limited": "Part of the requested work remains. The issue stays open for follow-up.",
    "blocked": "Work is blocked. The remaining checks cannot be completed yet.",
    "partial": "Work is in progress. Verification is still outstanding.",
    "unverified": "The work was reviewed. Verification is still outstanding.",
    "local": "The changes were checked locally. Publication is still outstanding.",
    "delivery": "Delivery could not be confirmed. The changes still need to reach the repository.",
}


def scope(item):
    """Comments and label edits do not change the requested work."""
    text = item["title"] + "\0" + (item.get("body") or "")
    return hashlib.sha256(text.encode()).hexdigest()


def public_note(value):
    # This is the only free text allowed out. Never fall back to a private report.
    if not isinstance(value, str):
        return ""
    line = " ".join(value.split())
    if (len(line) > 420 or re.search(
            r"(?i)https?://|www\.|[/\\]users[/\\]|/home/|[a-z]:\\|\.ts\.net|"
            r"credential|password|secret|bearer |api[_ -]?key|token|private[_ -]?key|ssh-|localhost|"
            r"gh[pousr]_|github_pat_|\bsk-|[a-z0-9_-]{30,}|(?:\d{1,3}\.){3}\d{1,3}|"
            r"[@<>#\[\]\x00-\x1f]|(?:^|\s)/\S|[\u202a-\u202e\u2066-\u2069]", line)):
        return ""
    return line


def queue(s, x, outcome, note="", revision=""):
    if not x.get("source_issue") or not x.get("source_repo"):
        return
    b = operations.book(s)
    p = s["projects"][x["project"]]
    # Never infer a target from text, a pasted URL, or an agent-supplied number.
    if x.get("agent") != p["lead"]:
        return
    safe = public_note(note)
    prev = x.get("issue_sync", {})
    if (prev.get("outcome"), prev.get("note"), prev.get("revision")) == (outcome, safe, revision):
        return
    event = dict(key=uuid.uuid4().hex, leader=p["lead"], repo=x["source_repo"],
                 number=x["source_issue"], outcome=outcome, note=safe, revision=revision,
                 attempts=0, due=time.time(), queued=time.time())
    b.setdefault("issue_outbox", {})[x["id"]] = event
    x["issue_sync"] = dict(status=PENDING, outcome=outcome, note=safe, revision=revision,
                           changed=time.time(), pending=True)


def eligible(s, x):
    p = s["projects"][x["project"]]
    sign = s["jobs"].get(x.get("leader_signoff"), {})
    return (x["state"] == "Completed" and sign.get("state") == "done"
            and sign.get("leader_turn") and sign.get("agent") == p["lead"]
            and sign.get("assignment") == x["id"] and sign.get("project") == p["id"]
            and x["leader_signoff"] in x["jobs"])


def outcome(s, x):
    if x.get("disposition") != "ACCEPTED" or x.get("limitations") or x.get("deferred_note"):
        return "limited", ""
    signed = x.get("issue_signoff", {})
    review = x.get("session_review", {})
    if (signed.get("job") != x.get("leader_signoff") or not signed.get("verification")
            or review.get("pending") or review.get("status") in ("blocked", "failed", "partial", "unreported")):
        return "unverified", ""
    revision = signed.get("revision", "")
    if "revision" in x:
        if x["revision"] != revision:
            return "unverified", ""
        if not revision and leader_session.artifacts(s, x):
            return "local", ""
    else:
        # Preserve the evidence checks for an existing pre-upgrade outbox entry.
        commits = [a["commit"] for a in leader_session.artifacts(s, x)]
        if x.get("signed_commits") != commits:
            return "unverified", ""
        if commits:
            pub = x.get("publication", {})
            revision = pub.get("revision", "") if pub.get("published") else ""
            if not revision:
                return "local", ""
    if revision and not SHA.fullmatch(revision):
        return "local", ""
    return "verified", revision


def completed(s, x):
    if not x.get("source_issue") or not eligible(s, x):
        return
    result, revision = outcome(s, x)
    details = x.get("issue_signoff", {})
    note = details.get("note", "") if result == "verified" or x.get("disposition") == "LIMITED" else ""
    queue(s, x, result, note, revision)


def _valid(s, x, e):
    p = s["projects"].get(x["project"])
    if not p or p.get("status") != "active" or not p.get("repo"):
        return False
    try:
        repo = governance.project_repo(p)
    except ValueError:
        return False
    lead = s["agents"].get(p["lead"], {})
    if not (lead.get("enabled") and lead.get("role") == "Leader"
            and p["lead"] == e["leader"] == x["agent"] and p["lead"] in p["team"]
            and e["number"] == x.get("source_issue") and type(e["number"]) is int
            and 0 < e["number"] < 10**10 and repo == e["repo"] == x.get("source_repo")):
        return False
    if e["outcome"] == "verified":
        if not eligible(s, x) or outcome(s, x) != ("verified", e["revision"]):
            return False
    elif x["state"] == "Completed" and (not eligible(s, x) or outcome(s, x)[0] != e["outcome"]):
        return False
    return not any(y["id"] != x["id"] and y.get("source_repo") == repo
                   and y.get("source_issue") == e["number"]
                   and (y["state"] != "Completed" or y["created"] > x["created"])
                   for y in operations.book(s)["plans"].values())


def transition(s, op, d):
    b = operations.book(s)
    box = b.get("issue_outbox", {})
    now = time.time()
    if op == "ops_issue_next":
        key = min(box, key=lambda k: box[k]["due"], default=None)
        if key is None:
            return {}
        e = box[key]
        if e["due"] > now:
            return dict(wait=e["due"] - now)
        x = b["plans"].get(key)
        if not x:
            del box[key]
            return dict(skipped=True)
        e.update(attempts=e["attempts"] + 1, due=now + 180)
        ref = x.get("issue_reference", {})
        return dict(assignment=key, **e, identity=ref.get("github_id"), scope=ref.get("scope"))
    key = d["assignment"]
    e = box.get(key)
    x = b["plans"].get(key)
    if not e or e["key"] != d["key"] or not x:
        return False
    if op == "ops_issue_current":
        return _valid(s, x, e)
    if op != "ops_issue_receipt":
        raise ValueError("Unknown GitHub receipt.")
    if d.get("retry"):
        e["due"] = now + min(1800, 15 * 2 ** min(e["attempts"] - 1, 7))
        if x["issue_sync"]["status"] == RETRY:
            return False
        status = RETRY
    else:
        del box[key]
        status = d["status"]
    x["issue_sync"].update(status=status, state=d.get("state", ""), changed=now,
                           pending=bool(d.get("retry")))
    operations.log(s, "GitHub issue", f"#{e['number']} · {status}", x["project"])
    return True


class Changed(Exception):
    pass


def body(event):
    status = MESSAGES[event["outcome"]]
    if event.get("note"):
        status += " " + event["note"]
    if event.get("revision"):
        status += "\n\nVerified commit " + event["revision"]
    return status + "\n\n<!-- maestro-update-" + event["key"] + " -->"


def seen(path, item, text, owner):
    # A lost reply after GitHub saved a comment must not cause a duplicate.
    for page in range((item["comments"] + 99) // 100, 0, -1):
        comments = gh.api(f"{path}/comments?per_page=100&page={page}")
        if any((c.get("user") or {}).get("id") == owner and c.get("body") == text for c in comments):
            return True
    return False


def publish(event, current, *, preview=False):
    """Validate at the point of writing. No office lock spans a GitHub call."""
    if not current():
        raise Changed("Skipped. The project or linked work changed")
    repo = gh.repository(event["repo"]).casefold()
    root = "repos/" + repo
    path = root + "/issues/" + str(event["number"])
    account = gh.api("user")
    meta = gh.api(root)
    if (account["login"].casefold() != gh.OWNER.casefold() or meta["full_name"].casefold() != repo
            or meta["archived"] or not meta["has_issues"]):
        raise Changed("Skipped. Check the GitHub account and repository")

    def read():
        raw = gh.api(path)
        if ("pull_request" in raw or raw["number"] != event["number"]
                or raw["repository_url"].casefold() != "https://api.github.com/" + root
                or event["identity"] and event["identity"] != raw["id"]):
            raise Changed("Skipped. The original issue could not be confirmed")
        if raw["state"] == "open" and event["scope"] and scope(raw) != event["scope"]:
            raise Changed("Left open. The issue description changed during the work")
        return raw

    item = read()
    if item["state"] == "closed":
        return dict(status="Already closed on GitHub", state="closed")
    if item["state"] != "open":
        raise Changed("Skipped. Check the issue on GitHub")
    close = event["outcome"] == "verified"
    revision = event["revision"]
    if revision:
        if not SHA.fullmatch(revision) or not close:
            raise Changed("Left open. The commit could not be confirmed")
        commit = gh.api(root + "/commits/" + revision)
        if commit["sha"] != revision:
            raise Changed("Left open. The commit could not be confirmed")
    text = body(event)
    posted = event["attempts"] > 1 and seen(path, item, text, account["id"])
    if posted and close:
        # The PATCH might have succeeded before a lost reply. Respect a later reopen.
        from datetime import datetime, timezone
        since = datetime.fromtimestamp(event["queued"], timezone.utc)
        page = 1
        while True:
            history = gh.api(f"{path}/events?per_page=100&page={page}")
            if any(v["event"] == "reopened" and datetime.fromisoformat(v["created_at"]) >= since
                   for v in history):
                return dict(status="Reopened on GitHub", state="open")
            if len(history) < 100:
                break
            page += 1
    if not current():
        raise Changed("Skipped. The assignment changed")
    if preview:
        return dict(path=path, comment="" if posted else text, close=close)
    if not posted:
        comment = gh.api(path + "/comments", "POST", dict(body=text))
        if comment.get("body") != text or (comment.get("user") or {}).get("id") != account["id"]:
            raise ValueError("No comment receipt.")
    item = read()
    if item["state"] == "closed":
        return dict(status="Closed on GitHub", state="closed")
    if not close:
        return dict(status="Update posted. Issue stays open", state="open")
    if item["state"] != "open" or not current():
        raise Changed("Skipped. The assignment or issue changed")
    result = gh.api(path, "PATCH", dict(state="closed", state_reason="completed"))
    if result.get("state") != "closed" or result.get("number") != event["number"]:
        raise ValueError("GitHub did not confirm closure.")
    return dict(status="Closed on GitHub", state="closed")


def step(store):
    e = store.run("ops_issue_next", {})
    if not e or "wait" in e:
        return e.get("wait", 60)
    if e.get("skipped"):
        return 0
    ticket = dict(assignment=e["assignment"], key=e["key"])
    try:
        receipt = publish(e, lambda: store.run("ops_issue_current", ticket))
    except Changed as exc:
        receipt = dict(status=str(exc))
    except (ValueError, OSError, KeyError, TypeError):
        receipt = dict(retry=True)
    if store.run("ops_issue_receipt", dict(ticket, **receipt)):
        store.notify()
    return 0


class Worker:
    """The live V2 service owns one writer. Only new outcomes enter its durable queue."""
    def __init__(self, store):
        self.store = store
        self.loop = asyncio.get_running_loop()
        self.event = asyncio.Event()
        self.failed = False

    def wake(self):
        self.loop.call_soon_threadsafe(self.event.set)

    async def run(self):
        while True:
            self.event.clear()
            try:
                delay = await asyncio.to_thread(step, self.store)
                self.failed = False
            except Exception:
                logging.exception("GitHub issue update delayed")
                self.failed = True
                delay = 30
            if delay:
                try:
                    await asyncio.wait_for(self.event.wait(), min(delay, 60))
                except asyncio.TimeoutError:
                    pass
