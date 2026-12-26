"""Read branch history and source evidence from the Network repository cache."""

import os, subprocess, threading
from pathlib import Path
from model import check
from . import github_link as gh

CACHE = Path.home() / ".local/share/maestro-network-live/network-sprints.git"
REPO = gh.OWNER + "/Maestro"
BRANCH = "feature/maestro-workforce-v2"
REF = "refs/heads/" + BRANCH
URL = "https://github.com/" + REPO + ".git"
BASE = "fa1c678a7813360f86ddcb805a6f2b0bad30ad9d"
LOCK = threading.RLock()
# Scope of the Network source review in source_review.collect.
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


def git(*args):
    check(gh.enabled and CACHE.is_dir(), "Sprint storage unavailable.")
    env = dict(
        os.environ,
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL="/dev/null",
    )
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


def refresh():
    """Read only the configured branch. Refuse divergent local history."""
    with LOCK:
        git("fetch", "--no-tags", URL, REF + ":" + REF)
        return git("rev-parse", REF)


def revisions(head):
    rows = git(
        "log", "--first-parent", "--format=%H%x09%s", BASE + ".." + head
    ).splitlines()
    rows.append(git("show", "-s", "--format=%H%x09%s", BASE))
    return [dict(sha=row[:40], title=row[41:]) for row in rows]


def mount(api):
    @api.get("/github/network/plan")
    def history():
        head = refresh()
        return dict(head=head, history=revisions(head), branch=BRANCH)
