"""Fetch project sources, transfer checkouts and read historical patch evidence."""

import base64, contextlib, secrets, os, subprocess, threading, hashlib, re, tempfile
from pathlib import Path, PurePosixPath
from model import check
from . import source_review, sprints, github_link as gh

LOCK = threading.RLock()
ROOT = Path.home() / ".local/share/maestro-delivery"


def safe(name):
    check(
        isinstance(name, str)
        and name and not PurePosixPath(name).is_absolute()
        and str(PurePosixPath(name)) == name and "\\" not in name and "\0" not in name
        and all(v not in (".", "..", ".git") for v in name.casefold().split("/"))
        and not re.search(
            r"(?i)(?:^|/)(?:\.env(?:\.|$)|\.ssh/|\.aws/|\.git-credentials|\.netrc|\.npmrc|auth\.json|id_(?:rsa|ed25519)|credentials?(?:\.|/|$)|secrets?(?:\.|/|$))|(?:credential|password|secret|private.key|signing.key|\.(?:pem|pfx|p12)$)",
            name,
        ),
        "Unsafe or sensitive path.",
    )
    return name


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
                    sprints.refresh()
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
            ":(literal)" + safe(path),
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
