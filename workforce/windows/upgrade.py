"""One-time upgrade for the original per-agent Windows services."""

import ctypes as C
import json, shutil, subprocess, sys, time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from installer import PROGRAMS, SHELL, message, sc, state, wait_for
import releases, supervisor

PROGRAM_FILES = (
    *releases.FILES,
    "service.py",
    "supervisor.py",
    "runner.py",
    "releases.py",
    "release.json",
)


def update(root):
    name = root.name
    if (
        root.is_junction()
        or root.is_symlink()
        or root.resolve().parent != PROGRAMS.resolve()
    ):
        raise ValueError("Unexpected installation location")
    if (root / "supervisor.py").exists():
        message(name + " already supports updates. Open Workforce in Maestro.")
        return
    if state(name) != 4:
        raise ValueError("Start the existing service first.")
    if (
        message(
            f"Upgrade {name} to {releases.VERSION}?\n\nPause its projects and let all assignments finish first. The service will restart. The existing key, settings and work will be kept.",
            36,
        )
        != 6
    ):
        return
    package = releases.published()
    backup = root / ("before-update-" + str(time.time_ns()))
    backup.mkdir()
    for filename in PROGRAM_FILES:
        target = root / filename
        if target.is_symlink() or target.is_junction():
            raise ValueError("Unexpected program path")
        if target.exists():
            shutil.copy2(target, backup / filename)
    sc("stop", name)
    wait_for(name, 1)
    try:
        for filename in PROGRAM_FILES:
            shutil.copyfile(BASE / filename, root / filename)
        supervisor.validate(root, package)
        check = subprocess.run(
            [
                str(root / "python.exe"),
                "-B",
                str(root / "runner.py"),
                json.dumps(package),
                "probe",
            ],
            stdin=subprocess.PIPE,
            timeout=50,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if check.returncode != 0:
            raise RuntimeError("Startup check failed")
        sc("start", name)
        wait_for(name, 4)
        time.sleep(2)
        if state(name) != 4:
            raise RuntimeError("Service did not stay running")
    except Exception:
        if state(name) != 1:
            sc("stop", name, allow=True)
            wait_for(name, 1)
        for filename in PROGRAM_FILES:
            saved = backup / filename
            if saved.exists():
                shutil.copyfile(saved, root / filename)
            else:
                (root / filename).unlink(missing_ok=True)
        sc("start", name)
        wait_for(name, 4)
        message(
            f"Update failed. The previous files were restored and {name} restarted. Confirm the Maestro server is online and updated before trying again.",
            16,
        )
        return
    message(
        f"{name} updated to {releases.VERSION}. Check the runtime version under Workforce."
    )


def main():
    if not SHELL.IsUserAnAdmin():
        args = subprocess.list2cmdline(["-B", str(BASE / "upgrade.py")])
        SHELL.ShellExecuteW.restype = C.c_ssize_t
        if SHELL.ShellExecuteW(None, "runas", sys.executable, args, str(BASE), 1) <= 32:
            raise OSError("Windows administrator approval is required")
        return
    for root in PROGRAMS.glob("MaestroRuntime-*"):
        if len(root.name.split("-")[-1]) == 12 and (root / "runtime.json").is_file():
            update(root)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        message(
            "Check the service in Services. Upgrade could not finish. "
            + str(exc)[:200],
            16,
        )
