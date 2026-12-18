"""Apply bounded text edits in detached worktrees. Never execute project code."""

import contextlib, os, subprocess, threading, time, hashlib, json, re, tempfile
from pathlib import Path, PurePosixPath
from model import check
from . import source_review, sprints, github_link as gh

LOCK = threading.RLock()
ROOT = Path.home() / ".local/share/maestro-delivery"
CODE = source_review.CODE | {
    ".md",
    ".xaml",
    ".csproj",
    ".slnx",
    ".json",
    ".xml",
    ".txt",
    ".tsx",
    ".jsx",
}


def safe(name):
    check(
        isinstance(name, str)
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9 _./+-]{0,215}", name)
        and str(PurePosixPath(name)) == name
        and all(
            v and v[0] != "." and not v.endswith((".", " ")) for v in name.split("/")
        )
        and not source_review.SENSITIVE.search(name)
        and not re.search(
            "(?i)(credential|password|private.key|signing.key|secret|\\.env|\\.pem|\\.pfx)",
            name,
        ),
        "Unsafe or sensitive path.",
    )
    return name


def validate_paths(paths):
    check(
        isinstance(paths, list) and len(paths) <= 24,
        "Select up to 24 file paths or directories.",
    )
    return list(dict.fromkeys(safe(p) for p in paths))


def git(path, *args, data=None):
    env = dict(
        os.environ,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="Maestro",
        GIT_COMMITTER_NAME="Maestro",
        GIT_AUTHOR_EMAIL=gh.OWNER + "@users.noreply.github.com",
        GIT_COMMITTER_EMAIL=gh.OWNER + "@users.noreply.github.com",
    )
    r = subprocess.run(
        [
            "/usr/bin/git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "credential.helper=!/usr/bin/gh auth git-credential",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=path,
        input=data,
        capture_output=True,
        env=env,
        timeout=60,
    )
    check(
        r.returncode == 0,
        "Git could not confirm the operation. Check access, baseline and conflicts.",
    )
    return r.stdout.decode("utf8").rstrip("\n")


def cache(repo):
    return ROOT / hashlib.sha256(repo.lower().encode()).hexdigest()[:24]


def setup(repo):
    repo = gh.repository(repo)
    base = cache(repo)
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with LOCK:
        if not (base / "HEAD").exists():
            git(base, "init", "--bare")
        network = repo.casefold() == sprints.REPO.casefold()
        if network:
            source = str(sprints.CACHE)
            branch = sprints.BRANCH
        else:
            check(gh.enabled, "GitHub unavailable.")
            source = "https://github.com/" + repo + ".git"
            branch = gh.info(repo)["branch"]
        git(base, "check-ref-format", "refs/heads/" + branch)
        git(base, "fetch", "--no-tags", source, "refs/heads/" + branch)
        return base, git(base, "rev-parse", "FETCH_HEAD"), branch


@contextlib.contextmanager
def checkout(base, sha):
    check(source_review.SHA.fullmatch(sha), "Expected a pinned source revision.")
    with tempfile.TemporaryDirectory(dir=ROOT) as dirname:
        tree = Path(dirname) / "src"
        with LOCK:
            git(base, "worktree", "add", "--detach", str(tree), sha)
        try:
            yield tree
        finally:
            with LOCK:
                git(base, "worktree", "remove", "--force", str(tree))


def file_path(tree, name, allowed):
    safe(name)
    check(
        PurePosixPath(name).suffix.lower() in CODE
        and any(name == p or name.startswith(p + "/") for p in allowed),
        "File outside reserved source paths.",
    )
    path = tree / name
    check(
        path.resolve() == path
        and tree in path.parents
        and (not path.exists() or path.is_file() and path.stat().st_size <= 250000),
        "Unexpected file type or size.",
    )
    return path


def read_scope(tree, paths):
    data = {}
    size = 0
    for name in git(tree, "ls-files", "-z", "--", *paths).split("\0"):
        if not name or size >= 19000:
            break
        try:
            text = file_path(tree, name, paths).read_text()
            if source_review.RISK.search(text):
                continue
        except (ValueError, OSError):
            continue
        data[name] = text[: min(11000, 19000 - size)]
        size += len(data[name])
    return data


def apply(tree, paths, edits):
    check(
        isinstance(edits, list) and 0 < len(edits) <= 32,
        "Expected source edits within the approved paths.",
    )
    changed = set()
    for edit in edits:
        name = edit["path"]
        path = file_path(tree, name, paths)
        old, new = edit["before"], edit["after"]
        check(
            isinstance(old, str)
            and isinstance(new, str)
            and old != new
            and "\0" not in new
            and not source_review.RISK.search(new),
            "Unsafe or empty edit.",
        )
        if path.exists():
            text = path.read_bytes().decode("utf-8")
            check(
                old and text.count(old) == 1 and not source_review.RISK.search(text),
                "Expected a unique unchanged source excerpt.",
            )
            text = text.replace(old, new, 1)
        else:
            check(not old, "New files require an empty before value.")
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            text = new
        if name.endswith(".py"):
            compile(text, name, "exec")
        elif name.endswith(".json"):
            json.loads(text)
        elif name.endswith((".xml", ".csproj", ".xaml")):
            import xml.etree.ElementTree as ET

            ET.fromstring(text)
        path.write_bytes(text.encode())
        changed.add(name)
    git(tree, "add", "--", *sorted(changed))
    check(
        set(git(tree, "diff", "--cached", "--name-only", "-z").strip("\0").split("\0"))
        == changed,
        "Unexpected changes outside the approved edit set.",
    )
    git(tree, "diff", "--cached", "--check")
    return sorted(changed)


def run(cfg, root, bundle, beat):
    import engines, worker

    execution = bundle["execution"]
    spec = execution["route"]
    tools = engines.discover()
    check(
        spec["runtime"] in ("Codex CLI", "Claude Code CLI"),
        "No controlled development adapter for this model.",
    )
    config = dict(
        cfg,
        **spec,
        command=engines.command(spec, tools),
        timeout=max(1, execution["deadline"] - time.time()),
    )
    if not execution["approved_paths"]:
        return worker.run_cli(config, root, bundle, beat)
    job = bundle["job"]
    repo = job["repository"]
    base, head, branch = setup(repo)
    baseline = job.get("resume_from") or execution.get("base") or head
    with checkout(base, baseline) as tree:
        bundle["source_excerpts"] = read_scope(tree, execution["approved_paths"])
        bundle["delivery_instructions"] = (
            "The service applies proposed edits. Work read-only. Return only JSON containing result and edits, each with path, before (unique exact excerpt, empty for new files), after. No deletions or shell commands. Use ok=false for missing evidence. For delegation only return assignments with authorized disjoint paths."
        )
        beat()
        answer = worker.run_cli(config, tree, bundle, beat)
        if not answer.get("ok", True) or answer.get("assignments"):
            return answer
        beat()
        files = apply(tree, execution["approved_paths"], answer.pop("edits", None))
        git(tree, "commit", "-m", "Maestro task " + job["id"])
        commit = git(tree, "rev-parse", "HEAD")
        git(
            base,
            "update-ref",
            "refs/maestro/tasks/" + job["id"] + "/" + str(job["attempt"]),
            commit,
        )
        answer["artifact"] = dict(
            commit=commit, base=baseline, branch=branch, files=files, repo=repo
        )
        answer["result"] = answer["result"][:30000] + "\nLocal commit " + commit
        return answer


def patch(artifact, source):
    if isinstance(artifact, list):
        parts = [patch(a, "")[0] for a in artifact]
        coverage = f"{len(parts)} task patches · bounded excerpts"
        return source[:4100] + "\n" + "\n".join(
            p[: max(1, 11500 // len(parts))] for p in parts
        ), coverage
    base = cache(artifact["repo"])
    lines = []
    for path in artifact["files"]:
        raw = git(
            base,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            artifact["base"],
            artifact["commit"],
            "--",
            safe(path),
        )
        lines.append(path + "\n" + "\n".join(source_review.numbered(raw)))
    label = (
        "Local task patch "
        + artifact["base"]
        + " → "
        + artifact["commit"]
        + " · bounded excerpts"
    )
    return (
        source[:4100]
        + "\n\nUntrusted code evidence. Numbered excerpts only.\n"
        + label
        + "\n"
        + "\n".join(lines)[:11500],
        label,
    )


def cohort(s, ref):
    return [
        x for x in s["_operations"]["plans"].values() if (x["sprint"] or x["id"]) == ref
    ]


def payload(s, name, ref):
    if name == "Backup":
        return {}
    rows = cohort(s, ref)
    from . import governance

    for x in rows:
        p = s["projects"][x["project"]]
        if (
            p["status"] != "active"
            or governance.protected(p)
            or any(
                j.get("artifact")
                and j["artifact"]["repo"] != governance.project_repo(p)
                for j in (s["jobs"][i] for i in x["jobs"])
            )
        ):
            return dict(artifacts=[], publish=False)
    ids = [s["jobs"][i] for x in rows for i in x["jobs"]]
    return dict(
        artifacts=[j["artifact"] for j in ids if j.get("artifact")],
        publish=bool(
            rows
            and rows[0]["sprint"]
            and s["_operations"]["sprints"][rows[0]["project"]].get("publish")
        ),
    )


def execute(event, data):
    arts = data["artifacts"]
    check(arts, "Missing source artifacts.")
    repo = arts[0]["repo"]
    base, head, branch = setup(repo)
    check(
        all(a["repo"] == repo and a["branch"] == branch for a in arts),
        "Mixed source baselines.",
    )
    ref = "refs/heads/codex/sprint-" + event["ref"]
    with checkout(base, head) as tree:
        seen = set()
        for a in arts:
            check(
                a["base"] == head or a["base"] in seen,
                "Project changed. Reconcile the baseline.",
            )
            git(tree, "cherry-pick", "--no-commit", a["commit"])
            seen.add(a["commit"])
        git(tree, "diff", "--cached", "--check")
        git(tree, "commit", "-m", "Integrated Maestro scope " + event["ref"])
        revision = git(tree, "rev-parse", "HEAD")
        git(base, "update-ref", "refs/maestro/integrated/" + event["ref"], revision)
        if data["publish"]:
            url = "https://github.com/" + gh.repository(repo) + ".git"
            check(
                git(base, "ls-remote", url, "refs/heads/" + branch).split()[0] == head,
                "Remote baseline changed.",
            )
            git(base, "push", url, revision + ":" + ref)
            check(
                git(base, "ls-remote", url, ref).split()[0] == revision,
                "Publication unverified.",
            )
        return dict(
            message=(
                "Published " + ref + " · "
                if data["publish"]
                else "Integrated locally · "
            )
            + revision,
            revision=revision,
        )


def record(s, event, result):
    from . import governance as g

    rows = cohort(s, event["ref"])
    if result.get("error"):
        for x in rows:
            g.hold(s, x, result["message"])
        if rows and rows[0]["sprint"]:
            g.sprint(s, rows[0]["project"])["state"] = "Attention"
    elif rows:
        g.finish(s, rows, result["message"])
