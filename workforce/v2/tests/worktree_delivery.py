"""Offline native Git check. Run python -m v2.tests.worktree_delivery [--codex /path/to/codex]."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ..worktrees import LEGACY_PUSH_URL, prepare, git
from .contract import Trial
from .scenarios import scenario
from .standin import Fixture


SOURCE = Path(__file__).resolve().parents[1]
PACKAGE = "workforce/v2"


def copy_source(tree, name):
    path = tree / PACKAGE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE / name, path)
    return path.relative_to(tree).as_posix()


def commit(tree, path):
    git(tree, "add", "--", path)
    git(tree, "commit", "-m", "Add " + path)
    return git(tree, "rev-parse", "HEAD")


async def codex_commit(tree, path, executable, agent):
    """Only the session's local rules may approve these two Git operations."""
    assert (tree / ".codex/rules/maestro.rules").is_file()
    with Fixture() as box:
        config = box.home / "config.toml"
        body = config.read_text()
        old = f"[projects.{json.dumps(str(box.cwd))}]"
        assert body.count(old) == body.count("trust_level") == 1
        config.write_text(body.replace(old, f"[projects.{json.dumps(str(tree))}]"))
        box.cwd = tree
        box.server.script = scenario
        email = agent + "@maestro.invalid"
        box.env.update(GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
                       GIT_AUTHOR_NAME=agent, GIT_COMMITTER_NAME=agent,
                       GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_EMAIL=email)
        assert not (box.home / "rules").exists()
        trial = Trial(box, executable, "dm.all." + agent)
        trial.spec.agent_id = agent
        try:
            await trial.start()
            for command in ("git add -- " + path, "git commit -m Add-session-journals"):
                await trial.send("Git check " + command)
                # Trial.until rejects request.opened without ever deciding it.
                item = await trial.until("item.completed", lambda e: e.data.get("kind") == "command")
                await trial.until("turn.completed")
                assert item.data["exit"] == 0, item.data
                if command.startswith("git add"):
                    assert git(tree, "diff", "--cached", "--name-only") == path
            assert not any(e.type == "request.opened" for e in trial.history)
            assert git(tree, "show", "-s", "--format=%ae", "HEAD") == email
            assert git(tree, "diff", "--name-only", "HEAD^", "HEAD") == path
            assert not any((box.home / "rules").glob("*.rules"))
            print("PASS isolated Codex add and commit with checkout rules, no owner approval")
            return git(tree, "rev-parse", "HEAD")
        finally:
            await trial.agent.close()


def exercise(root, executable):
    # All remotes and pushes are confined to disposable local repositories.
    from ..host import _checkout

    branch = "main"
    upstream = root / "upstream"
    upstream.mkdir()
    git(upstream, "init", "--initial-branch=" + branch)
    head = commit(upstream, copy_source(upstream, "base.py"))
    cache = root / "repositories" / "session"
    cache.mkdir(parents=True)
    git(cache, "init", "--bare")
    git(cache, "fetch", "--no-tags", str(upstream), "refs/heads/main:refs/remotes/origin/main")
    source = cache, head, branch
    repo = "Maestro/Workforce"
    project, agent, session = "project", "worker", "session"
    tree = prepare(root, project, agent, session, repo, source=source)
    session_ref = git(tree, "symbolic-ref", "HEAD")
    assert session_ref == f"refs/heads/maestro/{project}/{agent}/{session}"
    assert git(tree, "remote", "get-url", "--push", "origin") == "https://github.com/" + repo + ".git"
    rules = tree / ".codex/rules/maestro.rules"
    assert '["git","push"]' in rules.read_text()
    path = copy_source(tree, "host_files.py")
    tip = asyncio.run(codex_commit(tree, path, executable, agent)) if executable else commit(tree, path)
    staged = copy_source(tree, "manager.py")
    git(tree, "add", "--", staged)
    untracked = copy_source(tree, "store.py")
    before = git(tree, "status", "--porcelain")
    assert staged in before and untracked in before
    # Revisit a checkout made before direct Git. Keep additional destinations.
    git(cache, "config", "--unset", "maestro.repository")
    git(cache, "config", "--add", "remote.origin.pushurl", LEGACY_PUSH_URL)
    git(cache, "config", "--add", "remote.origin.pushurl", str(upstream))
    rules.write_text("".join(rules.read_text().splitlines(keepends=True)[:-1]))
    info = dict(project=project, agent=agent, repo=repo, readonly=False)
    assert _checkout(root, session, info, None) == tree
    assert git(tree, "remote", "get-url", "--push", "--all", "origin") == str(upstream)
    assert '["git","push"]' in rules.read_text()
    git(tree, "push", "origin", "HEAD:" + session_ref)
    assert git(upstream, "rev-parse", session_ref) == tip
    assert git(upstream, "rev-parse", branch) == head
    assert git(tree, "status", "--porcelain") == before
    print("PASS paired migration and native Git push preserve both local changes and exact commit")

    git(cache, "remote", "set-url", "origin", str(upstream))
    git(cache, "config", "--replace-all", "remote.origin.pushurl", LEGACY_PUSH_URL)
    rules.write_text("# Project rules\n")
    assert prepare(root, project, agent, session, repo, source=source) == tree
    assert _checkout(root, session, info, None) == tree
    assert git(tree, "remote", "get-url", "--push", "origin") == str(upstream)
    assert git(tree, "symbolic-ref", "HEAD") == session_ref
    assert git(tree, "rev-parse", "HEAD") == tip
    assert git(tree, "status", "--porcelain") == before
    assert rules.read_text() == "# Project rules\n"
    try:
        _checkout(root, session, dict(info, repo="Other/Repository"), None)
    except ValueError:
        pass
    else:
        raise AssertionError("A changed project repository was accepted")
    print("PASS custom origin, rules, staged files and untracked files survive resume, changed project refused")


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="maestro-git-") as folder:
        root = Path(folder).resolve()
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        env.update(HOME=str(root), GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="Maestro", GIT_COMMITTER_NAME="Maestro",
                   GIT_AUTHOR_EMAIL="test@maestro.invalid", GIT_COMMITTER_EMAIL="test@maestro.invalid")
        with patch.dict(os.environ, env, clear=True):
            exercise(root, args.codex)


if __name__ == "__main__":
    main()
