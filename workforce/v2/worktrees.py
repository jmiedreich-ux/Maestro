"""Persistent, per-session Git folders. Never update a working branch on fetch."""
from functools import lru_cache
import contextlib
import tempfile
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading

LOCK = threading.RLock()
LEGACY_PUSH_URL = "no-push://use-maestro-deliver"
COMMANDS = "add commit status diff log show switch restore merge rebase stash push".split()


def component(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", value):
        raise ValueError("Invalid workspace identifier.")
    return value


def git(root, *args):
    proc = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, *args], cwd=root,
                          capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                          env={**os.environ, "GIT_TERMINAL_PROMPT":"0"})
    if proc.returncode:
        raise ValueError("Git could not " + args[0] + " in this checkout.")
    return proc.stdout.decode("utf8").strip()


def rules(cache, root):
    # Only the session checkout gets rules. Never replace the user's rules.
    folder = root / ".codex" / "rules"
    if folder.resolve() != folder:
        raise ValueError("Unsafe local rule folder.")
    target = folder / "maestro.rules"
    if target.is_symlink() or git(root, "ls-files", "--", ".codex/rules/maestro.rules"):
        return
    lines = ['prefix_rule(pattern=["git","'+op+'"], decision="allow")\n' for op in COMMANDS]
    if target.exists():
        # Upgrade only our untracked, unedited rule file from before direct Git.
        if target.is_file() and target.read_bytes().replace(b"\r\n", b"\n") == "".join(lines[:-1]).encode():
            with target.open("a", encoding="utf8") as out:
                out.write(lines[-1])
        return
    exclude = cache / "info/exclude"
    exclude.parent.mkdir(exist_ok=True)
    entry = "/.codex/rules/maestro.rules"
    if not exclude.exists() or entry not in exclude.read_text().splitlines():
        with exclude.open("a") as out:
            out.write("\n" + entry + "\n")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with target.open("x", encoding="utf8") as out:
        out.writelines(lines)


def enable_push(cache, root, *, readonly=False):
    """Retire only Maestro's push override. Preserve every configured destination."""
    with LOCK:
        if ("origin" in git(cache, "remote").splitlines()
                and LEGACY_PUSH_URL in git(cache, "remote", "get-url", "--push", "--all", "origin").splitlines()):
            git(cache, "config", "--local", "--fixed-value", "--unset-all",
                "remote.origin.pushurl", LEGACY_PUSH_URL)
        if not readonly:
            rules(cache, root)


def source_context(root):
    try:
        ref = git(root, "config", "--get", "maestro.releaseRef")
        git(root, "check-ref-format", ref)
        tip = git(root, "rev-parse", "--verify", ref + "^{commit}")
    except ValueError:
        return "\nVerify the project branch with the Leader before editing. The local reference is unavailable."
    return (f"\nProject branch: {ref} ({tip}). Check for newer commits before development. "
            "Fetching leaves your working branch unchanged. Fast-forward only when safe. "
            "Preserve local work and coordinate divergence with the Leader.")


def prepare(home, project, agent, session, repo, source=None, *, readonly=False):
    root = Path(home).resolve() / "work" / component(project or "private") / component(session)
    if root.resolve() != root:
        raise ValueError("Unsafe session folder.")
    root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not repo:
        if (root/".git").exists():
            raise ValueError("The repository was removed. Start a new session.")
        root.mkdir(exist_ok=True, mode=0o700)
        return root
    if not source:
        from network import delivery
        source = delivery.setup(repo)
    base, head, branch = source
    base = Path(base).resolve()
    name = f"maestro/{component(project)}/{component(agent)}/{session}"
    with LOCK:
        if "origin" not in git(base, "remote").splitlines():
            git(base, "remote", "add", "origin", "https://github.com/"+repo+".git")
        git(base, "config", "--local", "maestro.repository", repo)
        if source and not (base / "refs/remotes/origin" / branch).exists():
            try:
                git(base, "rev-parse", "--verify", "refs/remotes/origin/"+branch)
            except ValueError:
                git(base, "update-ref", "refs/remotes/origin/"+branch, head, "")
        git(base, "config", "maestro.releaseRef", "refs/remotes/origin/" + branch)
        if root.exists():
            common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
            if Path(common).resolve() != base or Path(git(root,"rev-parse","--show-toplevel")).resolve() != root:
                raise ValueError("The project repository changed. Start a new session.")
        else:
            git(base, "worktree", "add", "-b", name, str(root), head)
        enable_push(base, root, readonly=readonly)
    return root


@lru_cache(maxsize=1)
def login():
    env = dict(os.environ)
    if os.name != "nt":
        raw = subprocess.check_output(["bash", "-lc", "env -0"], timeout=20)
        for record in raw.split(b"\0"):
            key, _, value = record.partition(b"=")
            if re.fullmatch(rb"[a-zA-Z_][a-zA-Z0-9_]*", key):
                env[os.fsdecode(key)] = os.fsdecode(value)
    import engines
    staged=list(dict.fromkeys(str(p.parent) for p in engines.selected_tools.values()))
    if staged:
        env["PATH"]=os.pathsep.join(staged+[env.get("PATH","")])
    return {k:v for k,v in env.items() if not k.upper().startswith("MAESTRO_")}


def environment(name, aid):
    if re.search(r"[\r\n<>]",name):
        raise ValueError("Invalid commit author name.")
    email = component(aid) + "@maestro.invalid"
    return dict(login(), GIT_AUTHOR_NAME=name, GIT_COMMITTER_NAME=name,
                GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_EMAIL=email)


def details():
    import engines
    env = login()
    installed = engines.discover()
    tools, signed = {}, {}
    for label in ("git","node","python","dotnet","codex","claude","qwen"):
        path = installed.get({"codex":"Codex CLI","claude":"Claude Code CLI","qwen":"Qwen CLI"}.get(label))
        path = path or shutil.which(label,path=env.get("PATH"))
        if not path and label=="python":
            path = shutil.which("python3",path=env.get("PATH"))
        tools[label] = "Unavailable"
        if not path:
            continue
        try:
            def probe(*args):
                return subprocess.run([*engines.executable(path),*args], capture_output=True, env=env, timeout=8,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            res = probe("--version")
            if not res.returncode:
                tools[label] = (res.stdout or res.stderr).decode(errors="replace").splitlines()[0][:100]
            if label in ("codex","claude"):
                signed[label] = probe("login" if label=="codex" else "auth","status").returncode==0
        except (OSError, subprocess.TimeoutExpired, IndexError):
            continue
    return dict(tools=tools, login=signed)


def inventory(home, row):
    folder = Path(row["folder"])
    if not folder.is_dir() or not folder.resolve().is_relative_to(Path(home).resolve()/"work"):
        return None
    if not (folder/".git").is_file():
        return None
    size = sum(f.stat().st_size for f in folder.rglob("*") if not f.is_symlink() and f.is_file())
    return dict(session=row["id"], agent=row["agent"], project=row["project"], closed=bool(row["closed"]),
                dirty=bool(git(folder,"status","--porcelain","--untracked-files=all")), folder=str(folder),
                delivered=git(folder,"rev-parse","HEAD")==row.get("delivered"), size=size)


def remove(home,row):
    data = inventory(home,row)
    if not data or not data["closed"]:
        raise ValueError("Only a closed session worktree can be removed.")
    folder = Path(data["folder"])
    expected = Path(home).resolve()/"work"/component(row["project"])/component(row["id"])
    if folder != expected or folder.resolve()!=folder:
        raise ValueError("Session folder changed.")
    cache = git(folder,"rev-parse","--path-format=absolute","--git-common-dir")
    git(cache,"worktree","remove","--force",str(folder))


def verify(home, row, info):
    root = Path(row["folder"])
    if (root.resolve()!=root or not root.is_dir()
            or not root.is_relative_to(Path(home).resolve()/"work")):
        raise ValueError("Session folder is missing or has moved.")
    if info["project"] and root.name!=row["id"]:
        raise ValueError("Start a new session for the changed checkout.")
    if info["repo"]:
        from network import delivery
        common = Path(git(root,"rev-parse","--path-format=absolute","--git-common-dir")).resolve()
        if common != delivery.cache(info["repo"]).resolve() or Path(git(root,"rev-parse","--show-toplevel")).resolve()!=root:
            raise ValueError("Session repository changed.")
        enable_push(common, root, readonly=info.get("readonly", False))
    elif info["project"] and (root/".git").exists():
        raise ValueError("Session repository was removed.")
    return root


def describe(state,aid,pid,assignment="",room=""):
    from network import governance, topics
    p = state["projects"][pid]
    if aid not in topics.roster(state, p):
        raise PermissionError("Project access changed.")
    return dict(agent=aid, project=pid, repo=governance.project_repo(p) if p.get("repo") else "",
                revision="", assignment=assignment, room=room)


@contextlib.contextmanager
def review(spec):
    """Ephemeral detached review only. Never use the developer's checkout."""
    if not spec or not spec.get("repo"):
        with tempfile.TemporaryDirectory() as tmp:
            yield Path(tmp),""
        return
    from network import delivery
    cache, head, _ = delivery.setup(spec["repo"])
    with delivery.checkout(cache, head) as path:
        yield path,head
