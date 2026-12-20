"""Offline Linux check. Run python -m v2.tests.worktree_delivery --codex /path/to/codex."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch
import uuid

from network import agent_files, delivery, github_link, sprints
from network.delivery import git
from ..worktrees import BLOCKED, prepare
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
    # The default sprint branch lives in a disposable, local repository.
    upstream = sprints.CACHE
    upstream.mkdir()
    git(upstream, "init", "--initial-branch=" + sprints.BRANCH)
    baseline = commit(upstream, copy_source(upstream, "base.py"))
    repo = sprints.REPO
    source = delivery.setup(repo)
    cache, head, branch = source
    assert head == baseline and branch == sprints.BRANCH
    home = root / "host"
    home.mkdir()
    project, agent, session, job = [uuid.uuid4().hex[:12] for _ in range(4)]
    tree = prepare(home, project, agent, session, repo, source=source)
    assert tree.resolve().is_relative_to(home)
    session_ref = git(tree, "symbolic-ref", "HEAD")
    assert session_ref == f"refs/heads/maestro/{project}/{agent}/{session}"
    assert git(tree, "remote", "get-url", "--push", "origin") == BLOCKED
    assert git(tree, "rev-parse", "HEAD") == head

    def deliver(paths):
        return delivery.session_artifact(
            tree, repo, branch, paths, "Add session journals and the session manager", [], job)

    def refuse(paths, reason, name):
        try:
            deliver(paths)
        except ValueError as exc:
            assert reason in str(exc) and name in str(exc), str(exc)
        else:
            raise AssertionError("Delivery should have refused " + name)
        assert not git(cache, "for-each-ref", "refs/maestro/tasks/")

    first = copy_source(tree, "host_files.py")
    first_sha = asyncio.run(codex_commit(tree, first, executable, agent))
    second = copy_source(tree, "manager.py")
    assert prepare(home, project, agent, session, repo, source=source) == tree
    assert git(tree, "rev-parse", "HEAD") == first_sha
    assert (tree / second).read_bytes() == (SOURCE / "manager.py").read_bytes()
    refuse([PACKAGE], "uncommitted", second)
    git(tree, "add", "--", second)
    refuse([PACKAGE], "uncommitted", second)
    tip = commit(tree, second)
    assert git(tree, "show", "-s", "--format=%P", tip) == first_sha
    assert git(tree, "rev-list", "--count", head + "..HEAD") == "2"
    refuse([first], "outside granted paths", second)
    refuse([second], "outside granted paths", first)
    print("PASS untracked and staged files refused, both commits require grants")

    artifact = deliver([PACKAGE])
    squash = artifact["commit"]
    assert artifact["base"] == head and set(artifact["files"]) == {first, second}
    assert git(cache, "show", "-s", "--format=%P", squash) == head
    assert git(cache, "rev-parse", f"refs/maestro/tasks/{job}/{squash}") == squash
    expected_tree = git(tree, "rev-parse", tip + "^{tree}")
    assert git(cache, "rev-parse", squash + "^{tree}") == expected_tree
    worktrees = git(cache, "worktree", "list", "--porcelain")
    result = delivery.execute({"ref": job}, {"artifacts": [artifact], "publish": False})
    assert not result.get("error"), result
    assert "Python compile" in result["checks"]
    assert not result["publication"]["published"] and not result["publication"]["branch"]
    revision = result["revision"]
    assert git(cache, "rev-parse", revision + "^{tree}") == expected_tree
    assert git(cache, "show", "-s", "--format=%P", revision) == head
    assert git(cache, "worktree", "list", "--porcelain") == worktrees
    assert git(tree, "symbolic-ref", "HEAD") == session_ref
    assert git(tree, "rev-parse", "HEAD") == tip and not git(tree, "status", "--porcelain")
    assert git(upstream, "rev-parse", sprints.REF) == head
    print("PASS two commits squashed and integrated offline, branch and worktree preserved")


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", default=shutil.which("codex"))
    args = parser.parse_args()
    if not args.codex:
        parser.error("Specify the isolated Codex CLI executable.")
    executable = str(Path(args.codex).absolute())
    with TemporaryDirectory(prefix="maestro-delivery-") as folder:
        root = Path(folder).resolve()
        # Exclude inherited GIT_DIR, index, hooks, remotes and user configuration.
        with (patch.dict(os.environ, {"PATH": os.defpath, "HOME": str(root),
                                      "GIT_ALLOW_PROTOCOL": "file"}, clear=True),
              patch.object(github_link, "enabled", False),
              patch.object(sprints, "CACHE", root / "upstream"),
              patch.object(delivery, "ROOT", root / "delivery"),
              patch.object(agent_files, "ROOT", root / "agents")):
            exercise(root, executable)
    assert not root.exists()


if __name__ == "__main__":
    main()
