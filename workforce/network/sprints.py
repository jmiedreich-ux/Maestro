"""Review the Network source tree separately from the deployed workspace."""

import os, subprocess, tempfile, threading
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from model import check
from . import github_link as gh

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path.home() / ".local/share/maestro-network-live/network-sprints.git"
REPO = gh.OWNER + "/Maestro"
BRANCH = "feature/maestro-workforce-v2"
REF = "refs/heads/" + BRANCH
URL = "https://github.com/" + REPO + ".git"
BASE = "fa1c678a7813360f86ddcb805a6f2b0bad30ad9d"
LOCK = threading.RLock()
FILES = (
    "README.md",
    "ui/app.js",
    "ui/style.css",
    "model.py",
    "worker.py",
    "engines.py",
    "relay.py",
    "releases.py",
    "release.json",
    "windows/README.md",
    "windows/companion.py",
    "windows/host-release.json",
    "windows/requirements.txt",
    "windows/build.py",
    "windows/installer.py",
    "windows/runner.py",
    "windows/supervisor.py",
    "windows/service.py",
    "windows/upgrade.py",
    "windows/Setup.cmd",
    "windows/Upgrade.cmd",
    "windows/Remove.cmd",
    "network/windows_service.py",
    "network/__main__.py",
    "network/preview.py",
    "network/mesh.py",
    "v2/__init__.py",
    "v2/__main__.py",
    "v2/base.py",
    "v2/assignments.py",
    "v2/team_tools.py",
    "v2/routing.py",
    "v2/worktrees.py",
    "v2/manager.py",
    "v2/host_files.py",
    "v2/link.py",
    "v2/codex.py",
    "v2/claude.py",
    "v2/qwen.py",
    "v2/decisions.py",
    "v2/runtime.py",
    "v2/support.py",
    "v2/remote.py",
    "v2/desktop.py",
    "v2/host.py",
    "v2/store.py",
    "v2/versions.py",
    "v2/terminal.py",
    "v2/ui/session.css",
    "v2/ui/session.js",
) + tuple(
    "network/" + f
    for f in """
ARCHITECTURE.md ARCHITECTURE-SCANS.md ARCHITECTURE-CHECKS.md AUTHORITY.md authority.py settings_files.py COMMUNICATIONS.md conversation_view.py verify_conversation_view.py discussions.py recap.py closeout.py iphone.py maestro-sw.js requirements.txt agent_files.py leader_session.py OPERATIONS.md machines.py development.py project_chat.py knowledge.py capacity.py reliability.py compare_leader.py acceptance.py FIDELITY.md verify_evidence.py evidence.py investigation.py judgment.py operations.py handbooks.py governance.py delivery.py operations.js topics.py providers.py source_review.py specialists.py deferred.py agent_skills.py components.py architecture.py enrichment.py LIBRARY.md library.py library.js stewards.py fabric_files.py machine.py console.py context.py control.py conversations.py github.js github_link.py issue_work.py issue_sync.py
network.js machine_update.py leadership.py leader_preferences.py mission.py MISSION.md verify_settings.py guidance.py standards.py guidance.js guidance.css login.css login.html login.js native/peer.cpp review.css review.js settings.js settings.css desk.js desk.css work.js work.css workspace.js workspace.css writing.js writing.py writing_context.py
sign-out.html sign-out.js talk_api.py talk.css reading.js talk.js sprints.py SPRINTS.md
""".split()
)


class Sprint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal["github_sprint"]
    head: str = Field(pattern="^[0-9a-f]{40}$")
    tree: str = Field(pattern="^[0-9a-f]{40}$")
    restore: str = Field("", pattern="^([0-9a-f]{40})?$")
    message: str = Field(min_length=5, max_length=160, pattern=r"^[^\r\n\x00]+$")


def git(*args, data=None, index=None):
    check(gh.enabled and CACHE.is_dir(), "Sprint storage unavailable.")
    env = dict(
        os.environ,
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_AUTHOR_NAME=gh.OWNER,
        GIT_COMMITTER_NAME=gh.OWNER,
        GIT_AUTHOR_EMAIL=gh.OWNER + "@users.noreply.github.com",
        GIT_COMMITTER_EMAIL=gh.OWNER + "@users.noreply.github.com",
    )
    if index:
        env["GIT_INDEX_FILE"] = index
    try:
        r = subprocess.run(
            [
                "/usr/bin/git",
                "--git-dir=" + str(CACHE),
                "-c",
                "credential.helper=!/usr/bin/gh auth git-credential",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=15,
            check=True,
            cwd="/",
        )
        return r.stdout.decode(errors="replace").rstrip("\n")
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(
            "Git could not confirm the branch operation. Check GitHub and refresh."
        ) from exc


def current():
    head = gh.api("repos/" + REPO + "/git/ref/heads/" + BRANCH)["object"]["sha"]
    check(
        head == git("rev-parse", REF),
        "Branch changed outside Maestro. Reconcile it on the AI Box before publishing.",
    )
    return head


def revisions(head):
    rows = git(
        "log", "--first-parent", "--format=%H%x09%s", BASE + ".." + head
    ).splitlines()
    rows.append(git("show", "-s", "--format=%H%x09%s", BASE))
    return [dict(sha=row[:40], title=row[41:]) for row in rows]


def snapshot(head):
    with tempfile.TemporaryDirectory() as tmp:
        index = tmp + "/index"
        git("read-tree", head, index=index)
        for name in FILES:
            path = ROOT / name
            check(
                path.resolve() == path and path.is_file(),
                "Missing source file or unsafe path.",
            )
            blob = path.read_bytes()
            check(
                len(blob) < 1000000 and b"\x00" not in blob,
                "Only source text is supported.",
            )
            sha = git("hash-object", "-w", "--stdin", data=blob)
            git(
                "update-index",
                "--add",
                "--cacheinfo",
                "100644," + sha + ",workforce/" + name,
                index=index,
            )
        return git("write-tree", index=index)


def source_tree(head, history, restore):
    if restore:
        check(
            restore in [x["sha"] for x in history[1:]],
            "Choose a previous Network version.",
        )
        tree = git("rev-parse", restore + "^{tree}")
    else:
        tree = snapshot(head)
    return tree


def plan(restore="", expected=None):
    with LOCK:
        head = current()
        history = revisions(head)
        tree = source_tree(head, history, restore)
        if expected:
            check(
                head == expected["head"] and tree == expected["tree"],
                "Source changed. Create a fresh review.",
            )
        stats = git("diff", "--stat=90", head, tree)
        return dict(
            head=head, tree=tree, restore=restore, changes=stats, history=history, branch=BRANCH
        )


def validate(d):
    meta = gh.api("repos/" + REPO)
    check(
        meta["full_name"] == REPO
        and meta["permissions"]["push"]
        and gh.api("user")["login"] == gh.OWNER,
        "Confirm repository ownership and push access.",
    )
    check(plan(d["restore"], d)["changes"], "No changes to publish.")
    check(d["message"].strip(),"Enter a commit message.")


def deliver(d, dry=False):
    with LOCK:
        validate(d)
        sha = git("commit-tree", d["tree"], "-p", d["head"], "-m", d["message"])
        # Parent is always the observed head. The lease also rejects branch deletion.
        flags = ["--dry-run"] if dry else []
        git(
            "push",
            *flags,
            "--force-with-lease=" + REF + ":" + d["head"],
            URL,
            sha + ":" + REF,
        )
        if dry:
            return sha
        check(
            gh.api("repos/" + REPO + "/git/ref/heads/" + BRANCH)["object"]["sha"]
            == sha,
            "Verify the GitHub branch.",
        )
        git("update-ref", REF, sha, d["head"])
        return dict(repository=REPO, branch=BRANCH, commit=sha)


def mount(api, store):
    @api.get("/github/network/plan")
    def preview():
        return plan()

    @api.get("/github/network/restore/{restore}")
    def rollback(restore: str):
        return plan(restore)

    @api.get("/github/network/review/{rid}/{version}/{file}")
    def changes(rid: str, version: int, file: int):
        row = store.run("leader_read", dict(id=rid))
        d = row["actions"][0]
        check(
            row["status"] == "Pending"
            and row["version"] == version
            and d["op"] == "github_sprint",
            "Reload the sprint review.",
        )
        validate(d)
        args = [d["head"], d["tree"]]
        files = git("diff", "--name-only", *args).splitlines()
        if file == -1:
            return dict(files=files)
        check(0 <= file < len(files), "Choose a changed file.")
        patch = git("diff", "--no-ext-diff", *args, "--", files[file])
        return dict(patch=patch)
