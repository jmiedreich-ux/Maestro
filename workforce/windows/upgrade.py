"""Install a matched host and worker without replacing the service identity."""

import ctypes as C
import json, shutil, subprocess, sys, time
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from installer import PROGRAMS, SHELL, desktop_folder, message, sc, state, wait_for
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
    programs = (*PROGRAM_FILES, *releases.verify_host(BASE))
    package = releases.published()
    for target in (root / "v2", *(root / filename for filename in programs)):
        if target.is_symlink() or target.is_junction():
            raise ValueError("Unexpected program path")
    installed = supervisor.read(root / "release.json", None)
    if releases.valid(installed) and tuple(map(int, installed["version"].split("."))) > tuple(map(int, releases.VERSION.split("."))):
        raise ValueError("The installed host is newer than this upgrade.")
    if state(name) != 4:
        raise ValueError("Start the existing service first.")
    if (
        message(
            f"Upgrade {name} to {releases.VERSION}?\n\nPause its projects and let all assignments finish first. "
            "The service will restart. The existing key, settings and work will be kept. "
            "If missing, setup creates a private ProgramData folder for the service, signed-in user, SYSTEM and local administrators.",
            36,
        )
        != 6
    ):
        return
    desktop_folder(name)  # Fail before stopping the service if desktop access cannot be verified.
    backup = root / ("before-update-" + str(time.time_ns()))
    backup.mkdir()
    (backup / "v2").mkdir()
    for filename in programs:
        target = root / filename
        if target.is_symlink() or target.is_junction():
            raise ValueError("Unexpected program path")
        if target.exists():
            shutil.copy2(target, backup / filename)
    sc("stop", name)
    wait_for(name, 1)
    try:
        (root / "v2").mkdir(exist_ok=True)
        for filename in programs:
            shutil.copyfile(BASE / filename, root / filename)
        releases.verify_host(root)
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
        for filename in programs:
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
        f"{name} updated to {releases.VERSION}. Start the matching Desktop Companion as the signed-in "
        "user and check both versions in Maestro."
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
