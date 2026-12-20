"""Build source in isolation, check exact revisions and integrate reviewed work."""

import base64, contextlib, secrets, os, subprocess, threading, time, hashlib, re, tempfile
from pathlib import Path, PurePosixPath
from model import check
from . import source_review, sprints, github_link as gh

LOCK = threading.RLock()
ROOT = Path.home() / ".local/share/maestro-delivery"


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
            if gh.enabled:
                # Update only the configured sprint branch. A divergent local
                # branch requires reconciliation, never an implicit reset.
                with sprints.LOCK:
                    sprints.CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
                    if not (sprints.CACHE / "HEAD").exists():
                        git(sprints.CACHE, "init", "--bare")
                    sprints.git("fetch", "--no-tags", sprints.URL, sprints.REF + ":" + sprints.REF)
        else:
            check(gh.enabled, "GitHub unavailable.")
            source = "https://github.com/" + repo + ".git"
            branch = gh.info(repo)["branch"]
        git(base, "check-ref-format", "refs/heads/" + branch)
        remote = "refs/remotes/origin/" + branch
        git(base, "fetch", "--no-tags", source, "refs/heads/" + branch + ":" + remote)
        return base, git(base, "rev-parse", remote), branch


def export_bundle(repository, revision):
    """Export only the authorized commit and its reachable history."""
    repo = gh.repository(repository)
    if revision:
        check(source_review.SHA.fullmatch(revision), "Expected a pinned source revision.")
        base = cache(repo)
    else:
        base, revision, _ = setup(repo)
    ref = "refs/maestro/export/" + secrets.token_hex(16)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        path = str(Path(tmp) / "source.bundle")
        with LOCK:
            check(git(base, "cat-file", "-t", revision) == "commit",
                  "Source revision is not a commit.")
            git(base, "update-ref", ref, revision, "0" * 40)
            try:
                git(base, "bundle", "create", path, ref)
            finally:
                git(base, "update-ref", "-d", ref, revision)
        git(base, "bundle", "verify", path)
        check(git(base, "bundle", "list-heads", path) == revision + " " + ref,
              "Unexpected Git bundle head.")
        content = Path(path).read_bytes()
    return dict(repository=repo, base=revision, ref=ref,
                bundle=base64.b64encode(content).decode("ascii"),
                sha256=hashlib.sha256(content).hexdigest())


def _changed(root, *revisions):
    # A rename consumes both the deleted and added path grants.
    names = git(root, "diff", "--no-renames", "--name-only", "-z", *revisions, "--")
    return names.rstrip("\0").split("\0") if names else []


def _clean_tip(root):
    tip = git(root, "rev-parse", "--verify", "HEAD^{commit}")
    status = git(root, "status", "--porcelain=v1", "-z", "--no-renames",
                 "--untracked-files=all", "--ignore-submodules=none")
    if status:
        names = [entry[3:] for entry in status.rstrip("\0").split("\0")]
        raise ValueError("Commit or set aside these uncommitted files first: " + ", ".join(names))
    return tip


def session_artifact(root, repo, branch, paths, summary, checks, job):
    """Pin the committed session tree as a single delivery commit without changing HEAD."""
    root = Path(root).resolve()
    allowed = validate_paths(paths)
    check(isinstance(summary, str) and summary.strip() and "\0" not in summary,
          "Provide a delivery summary.")
    check(isinstance(checks, list) and all(isinstance(c, str) for c in checks),
          "Provide a list of checks.")
    with LOCK:
        common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        check(common.resolve() == cache(repo).resolve()
              and Path(git(root, "rev-parse", "--show-toplevel")).resolve() == root,
              "This worktree belongs to another repository.")
        remote = "refs/remotes/origin/" + branch
        git(root, "check-ref-format", remote)
        tip = _clean_tip(root)
        base = git(root, "merge-base", remote, tip)
        files = _changed(root, base, tip)
        check(files, "No committed changes to deliver.")
        for name in files:
            safe(name)
            check(any(name == path or name.startswith(path + "/") for path in allowed),
                  "File outside granted paths: " + name)
        commit = git(root, "commit-tree", tip + "^{tree}", "-p", base, "-m", summary)
        ref = "refs/maestro/tasks/" + job + "/" + commit
        git(root, "check-ref-format", ref)
        check(_clean_tip(root) == tip, "The session branch changed. Review the new tip.")
        git(common, "update-ref", ref, commit)
    return dict(repo=repo, base=base, commit=commit, branch=branch, files=files, checks=list(checks),
                captured_at=time.time_ns())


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


def latest_artifacts(artifacts):
    """Session squashes contain the entire change. Keep older incremental jobs intact."""
    rows = list(artifacts)
    latest = {}
    for index, art in enumerate(rows):
        sid = art.get("session")
        if sid:
            latest[sid] = max(latest.get(sid, (0, -1)), (art.get("captured_at", 0), index))
    return [art for index, art in enumerate(rows)
            if not art.get("session") or latest[art["session"]][1] == index]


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
        artifacts=latest_artifacts(
            a for j in ids if j.get("artifact")
            for a in [*j.get("prior_artifacts", []), j["artifact"]]
        ),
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
                and git(base, "show", "-s", "--format=%P", a["commit"]) == a["base"],
                "Task commit ancestry changed.",
            )
            check(
                set(_changed(base, a["base"], a["commit"]))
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

        files = _changed(tree, "--cached")
        for name in files:
            safe(name)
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
