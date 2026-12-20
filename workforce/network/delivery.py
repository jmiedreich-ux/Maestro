"""Build source in isolation, check exact revisions and integrate reviewed work."""

import contextlib, os, subprocess, threading, time, hashlib, re, tempfile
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
        isinstance(paths, list),
        "Select file paths or directories.",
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
    from .settings_files import source_options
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
        and (not path.exists() or path.is_file() and path.stat().st_size <= source_options()["file_bytes"]),
        "Unexpected file type or size.",
    )
    return path


@contextlib.contextmanager
def review_sources(artifacts):
    """Materialize exact server receipts, never the Leader's unrelated worktree."""
    from . import development
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        root = Path(folder)
        index = []
        for i, art in enumerate(artifacts):
            base = cache(art["repo"])
            rev = art["commit"]
            check(source_review.SHA.fullmatch(rev) and
                  git(base, "rev-parse", rev + "^") == art["base"],
                  "Task revision does not match its recorded parent.")
            dest = root / str(i + 1)
            dest.mkdir()
            with checkout(base, rev) as tree:
                work, files = development.prepare(tree, dest, rev)
                check(set(art["files"]) <= files.keys(), "Missing reviewed source.")
            (dest / "baseline.json").unlink()
            index.append(dict(path="." if len(artifacts) == 1 else str(work.relative_to(root)), revision=rev,
                              parent=art["base"], files=art["files"], checks=art["checks"]))
        yield (root if len(index) > 1 else root / "1" / "work"), index



def run(cfg, root, bundle, beat):
    import engines, worker

    execution = bundle["execution"]
    spec = execution["route"]
    tools = engines.discover()
    check(
        spec["runtime"] in engines.TOOLS,
        "No controlled development adapter for this model.",
    )
    config = dict(
        cfg,
        **spec,
        command=engines.command(spec, tools, bundle.get("cli_options")),
        timeout=max(1,execution["deadline"]-time.time()) if execution["deadline"] else None,
    )
    from . import development, crew

    job = bundle["job"]
    from . import workspaces
    if execution["approved_paths"]:
        return development.develop(bundle,tools,beat)
    spec=dict(bundle.get("workspace_spec") or dict(agent=job["agent"],project=job["project"],repo="",revision=""))
    if job.get("pull"):
        spec.update(repo=job["repository"],revision="" if job["pull"]=="head" else job["pull"])
    arts=execution.get("review_sources",[])
    if len(arts)==1 and not job.get("pull"):
        spec.update(repo=arts[0]["repo"],revision=arts[0]["commit"])
    with workspaces.project(spec) as (work,revision):
        bundle["checkout"]=dict(folder=str(work),revision=revision)
        if len(arts)>1 and not job.get("pull"):
            for art in arts:
                dst=workspaces.path(job["agent"],job["project"])/"branches"/art["commit"]
                with worker.project_lock(dst),checkout(cache(art["repo"]),art["commit"]) as tree:
                    workspaces.refresh(dst,tree,art["commit"])
        bundle["source_review"]=dict(revision=revision,revisions=[
            dict(revision=a["commit"],parent=a["base"],files=a["files"],path="." if a["commit"]==revision else "../branches/"+a["commit"]+"/code")
            for a in arts if not job.get("pull")],
            instructions="Persistent project folder. Source is pulled through the runtime. Git metadata is separate. Inspect without editing unless assigned write paths.")
        if spec["runtime"] in ("Codex CLI","Claude Code CLI") and (job["agent"]==bundle["project"]["lead"] or job.get("leader_task")):
            return crew.run(bundle,work,tools,beat)
        return worker.run_cli(config, work, bundle, beat)


def patch(artifact, source):
    if isinstance(artifact,list) and len(artifact)==1:
        return patch(artifact[0],source)
    if isinstance(artifact, list):
        parts = [patch(a, "")[0] for a in artifact]
        coverage = f"{len(parts)} task patches · bounded excerpts"
        return source + "\n" + "\n".join(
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
            artifact.get("review_base", artifact["base"]),
            artifact["commit"],
            "--",
            safe(path),
        )
        lines.append(path + "\n" + "\n".join(source_review.numbered(raw)))
    size = min(36000,max(11500,71000-len(source.encode())))
    if sum(len(line.encode()) for line in lines)>size:
        # Keep every changed file represented, including later files.
        share=size//max(len(lines),1)
        lines=[line.encode()[:share].decode(errors="ignore") for line in lines]
    label = (
        "Local task patch "
        + artifact.get("review_base", artifact["base"])
        + " → "
        + artifact["commit"]
        + " · bounded excerpts"
    )
    return (
        source
        + "\n\nUntrusted code evidence. Numbered excerpts only.\n"
        + label
        + "\n"
        + "\n".join(lines),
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
    merges=[v.get("merge") for v in rows]
    if any(merges):
        from . import leader_session
        check(all(m and m["leader"]==s["projects"][v["project"]]["lead"]
                  and m["commits"]==[a["commit"] for a in leader_session.artifacts(s,v)]
                  for v,m in zip(rows,merges)), "Every included assignment needs matching Leader sign-off.")
    return dict(
        merge=merges[0]["target"] if merges and all(merges) else "",
        artifacts=[a for j in ids if j.get("artifact")
                   for a in [*j.get("prior_artifacts", []), j["artifact"]]],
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
            check(
                source_review.SHA.fullmatch(a["commit"])
                and git(base, "rev-parse", a["commit"] + "^") == a["base"],
                "Task commit ancestry changed.",
            )
            check(
                set(
                    git(base, "diff", "--name-only", "-z", a["base"], a["commit"])
                    .strip("\0")
                    .split("\0")
                )
                == set(a.get("delta_files", a["files"])),
                "Commit and approved file list differ.",
            )
            try:
                git(tree, "cherry-pick", "--no-commit", a["commit"])
            except ValueError:
                conflicts=git(tree,"diff","--name-only","--diff-filter=U")
                return dict(error=True,message="Integration conflict at "+a["commit"]+" against "+head+
                    ". Files: "+(conflicts or ", ".join(a["files"]))[:1500])
            seen.add(a["commit"])
        git(tree, "diff", "--cached", "--check")
        from . import development

        files = (
            git(tree, "diff", "--cached", "--name-only", "-z").strip("\0").split("\0")
        )
        checks = development.verify(tree, files, lambda: None)
        git(tree, "commit", "-m", "Integrated Maestro scope " + event["ref"])
        revision = git(tree, "rev-parse", "HEAD")
        git(base, "update-ref", "refs/maestro/integrated/" + event["ref"], revision)
        if data["publish"]:
            url = "https://github.com/" + gh.repository(repo) + ".git"
            check(
                git(base, "ls-remote", url, "refs/heads/" + branch).split()[0] == head,
                "Remote baseline changed.",
            )
            if data.get("merge"):
                check(data["merge"]==branch, "The target branch changed.")
                git(base,"push","--atomic",url,revision+":"+ref,revision+":refs/heads/"+branch)
                check(git(base,"ls-remote",url,"refs/heads/"+branch).split()[0]==revision,"Merge not verified.")
            else:
                git(base, "push", url, revision + ":" + ref)
            check(
                git(base, "ls-remote", url, ref).split()[0] == revision,
                "Publication unverified.",
            )
        return dict(
            message=(
                ("Merged into "+branch+" and published " if data.get("merge") else "Published ") + ref + " · "
                if data["publish"]
                else "Integrated locally · "
            )
            + revision
            + " · "
            + ", ".join(checks),
            revision=revision,
            publication=dict(revision=revision,branch=ref if data["publish"] else "",
                             published=data["publish"],merged=bool(data.get("merge") and data["publish"])),
            checks=checks,
        )


def record(s, event, result):
    from . import governance as g

    rows = cohort(s, event["ref"])
    if result.get("error"):
        if rows and all(v.get("leader_session") for v in rows):
            from . import leader_session
            for x in rows:
                x.pop("leader_signoff",None)
                x.pop("merge",None)
                x.setdefault("integration_feedback",[]).append(result["message"])
                if x.get("sprint"):
                    g.sprint(s,x["project"])["state"]="Active"
                leader_session.send(s,x,"Git integration returned: "+result["message"])
            return
        for x in rows:
            g.hold(s, x, result["message"])
        if rows and rows[0]["sprint"]:
            g.sprint(s, rows[0]["project"])["state"] = "Attention"
    elif rows:
        for row in rows:
            row["publication"]=result.get("publication",{})
        g.finish(s, rows, result["message"])
