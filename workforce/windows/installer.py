"""Interactive Windows x64 setup. No key is passed through the command line."""

import ctypes as C
from ctypes import wintypes as W
import json, os, shutil, subprocess, sys, time
from pathlib import Path
from relay import pair, valid_id, decode
from worker import Client
import releases

HERE = Path(__file__).resolve().parent
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
PROGRAMS = Path(os.environ["ProgramFiles"])
USER = C.windll.user32
KERNEL = C.windll.kernel32
SHELL = C.windll.shell32


def message(text, style=64):
    return USER.MessageBoxW(None, text, "Maestro Runtime · Windows service", style)


def read_code():
    if not USER.OpenClipboard(None):
        raise ValueError("Clipboard busy. Copy a fresh pairing code and retry.")
    USER.GetClipboardData.restype = W.HANDLE
    KERNEL.GlobalLock.argtypes = [W.HANDLE]
    KERNEL.GlobalLock.restype = C.c_void_p
    KERNEL.GlobalUnlock.argtypes = [W.HANDLE]
    try:
        h = USER.GetClipboardData(13)
        if not h:
            raise ValueError("Copy the Windows pairing code before installing.")
        ptr = KERNEL.GlobalLock(h)
        if not ptr:
            raise ValueError("Unable to read the pairing code.")
        try:
            code = C.wstring_at(ptr).strip()
        finally:
            KERNEL.GlobalUnlock(h)
    finally:
        USER.CloseClipboard()
    if not code.startswith("MR1.") or len(code) > 8192:
        raise ValueError("Copy a Windows pairing code from Maestro first.")
    return code


def run(tool, *args, allow=False):
    out = subprocess.run(
        [str(SYSTEM / tool), *map(str, args)],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if out.returncode and not allow:
        raise OSError(f"{tool} {args[0]} failed with Windows code {out.returncode}.")
    return out.returncode


def sc(*args, **kw):
    return run("sc.exe", *args, **kw)


def state(name):
    api = C.windll.advapi32
    api.OpenSCManagerW.restype = W.HANDLE
    api.OpenServiceW.argtypes = [W.HANDLE, W.LPCWSTR, W.DWORD]
    api.OpenServiceW.restype = W.HANDLE
    api.CloseServiceHandle.argtypes = [W.HANDLE]
    api.QueryServiceStatus.argtypes = [W.HANDLE, C.c_void_p]
    manager = api.OpenSCManagerW(None, None, 1)
    service = api.OpenServiceW(manager, name, 4)
    try:
        data = (W.DWORD * 7)()
        if not service or not api.QueryServiceStatus(service, data):
            raise OSError("Cannot query the service")
        return data[1]
    finally:
        if service:
            api.CloseServiceHandle(service)
        if manager:
            api.CloseServiceHandle(manager)


def wait_for(name, target):
    for _ in range(100):
        if state(name) == target:
            return
        time.sleep(0.4)
    raise OSError(
        "Service did not reach the expected state. Check Services and the local service log."
    )


def desktop_folder(service):
    """Create a private service/desktop exchange, never broaden an existing ACL."""
    if service != "MaestroPeer" and not (
        service.startswith("MaestroRuntime-") and valid_id(service.removeprefix("MaestroRuntime-"))
    ):
        raise ValueError("Unexpected desktop service name.")
    base = Path(os.environ["ProgramData"])
    folder = base / ("MaestroMachines-" + service)
    if not base.is_absolute() or folder.resolve() != folder or folder.is_junction() or folder.is_symlink():
        raise ValueError("Use a local desktop exchange folder without links.")
    # Elevation can use another account. Grant access only to the Windows
    # shell in this session, never to the account that typed the UAC password.
    USER.GetShellWindow.restype = W.HWND
    USER.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
    pid = W.DWORD()
    shell = USER.GetShellWindow()
    if not shell or not USER.GetWindowThreadProcessId(shell, C.byref(pid)):
        raise OSError("Sign in to the Windows desktop and run setup from that session.")
    setup = r"""
$ErrorActionPreference = 'Stop'
$path = $env:MAESTRO_INSTALL_EXCHANGE
$shell = Get-Process -Id ([int]$env:MAESTRO_SHELL_PID) -IncludeUserName
if ($shell.SessionId -ne [Diagnostics.Process]::GetCurrentProcess().SessionId) { throw 'Wrong desktop' }
$sid = [Security.Principal.SecurityIdentifier]
$desktop = [Security.Principal.NTAccount]::new($shell.UserName).Translate($sid)
$service = [Security.Principal.NTAccount]::new('NT SERVICE', $env:MAESTRO_INSTALL_SERVICE).Translate($sid)
$system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
$admins = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
$allowed = @($desktop.Value, $service.Value, $system.Value, $admins.Value)
if (-not [IO.Directory]::Exists($path)) {
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner($admins)
    foreach ($account in @($system, $admins, $desktop, $service)) {
        $rights = if ($account -eq $desktop -or $account -eq $service) { 'Modify' } else { 'FullControl' }
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            $account, $rights, 'ContainerInherit, ObjectInherit', 'None', 'Allow'))
    }
    # Windows PowerShell uses the .NET Framework overload that sets the
    # security descriptor when the directory is created.
    [void][IO.Directory]::CreateDirectory($path, $acl)
}
$target = [IO.DirectoryInfo]::new($path)
if ($target.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected link' }
$actual = $target.GetAccessControl()
if (-not $actual.AreAccessRulesProtected -or $actual.GetOwner($sid).Value -notin $allowed) {
    throw 'Unprotected desktop folder'
}
$granted = @{}
foreach ($rule in $actual.GetAccessRules($true, $true, $sid)) {
    $id = $rule.IdentityReference.Value
    if ($rule.AccessControlType -ne 'Allow' -or $id -notin $allowed) { throw 'Unexpected access rule' }
    if ($rule.PropagationFlags -eq 'None' -and
        ($rule.InheritanceFlags -band 3) -eq 3 -and
        ($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]::Modify) -eq
           [Security.AccessControl.FileSystemRights]::Modify) {
        $granted[$id] = $true
    }
}
if (-not $granted[$desktop.Value] -or -not $granted[$service.Value]) { throw 'Desktop access unavailable' }
"""
    result = subprocess.run(
        [str(SYSTEM / "WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile",
         "-NonInteractive", "-WindowStyle", "Hidden", "-Command", setup],
        env=dict(os.environ, MAESTRO_INSTALL_EXCHANGE=str(folder),
                 MAESTRO_SHELL_PID=str(pid.value), MAESTRO_INSTALL_SERVICE=service),
        stdin=subprocess.DEVNULL, capture_output=True, timeout=45,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode or not folder.is_dir() or folder.resolve() != folder:
        raise OSError(f"Cannot verify private access to {folder}. Check the desktop user and service account. Existing permissions were left unchanged.")
    return folder


def remove():
    name = HERE.name
    if (
        not name.startswith("MaestroRuntime-")
        or not valid_id(name.split("-")[-1])
        or HERE.parent != PROGRAMS
    ):
        raise ValueError("Run Remove.cmd from the installed service folder.")
    if message(f"Stop and unregister {name}? Local work will remain on disk.", 36) != 6:
        return
    if state(name) != 1:
        sc("stop", name)
        wait_for(name, 1)
    sc("delete", name)
    (HERE / "binding.key").unlink(missing_ok=True)
    message(
        "Service removed. Revoke access in Maestro. Preserve any work you need before deleting the installation folder."
    )


def install():
    releases.published()
    programs = releases.verify_host()
    if (
        message(
            "Copy a Windows pairing code from your Maestro dashboard first.\n\nUse the code on the clipboard to install an automatic Windows service on this PC? Only use a code from your own server. No shared drive or account password is required.",
            36,
        )
        != 6
    ):
        return
    code = read_code()
    details = decode(code)
    expected = details.get("agent")
    if not valid_id(expected):
        raise ValueError("Pairing code needs an agent ID")
    if (PROGRAMS / ("MaestroRuntime-" + expected)).exists():
        raise ValueError(
            "Already installed. Use Remove.cmd in the installed folder first. Back up and move the retained folder before installing again."
        )
    if (
        message(
            "Connect this PC to " + details["server"] + " for agent " + expected + "?\n\n"
            "The service and signed-in desktop user will share a new private folder in ProgramData. "
            "Only those accounts, SYSTEM and local administrators can access it.",
            36,
        )
        != 6
    ):
        return
    info = pair(code, Client)
    if info["agent"] != expected:
        raise ValueError("Identity mismatch")
    name = "MaestroRuntime-" + info["agent"]
    root = PROGRAMS / name
    account = "NT SERVICE\\" + name
    if root.exists():
        raise ValueError(
            "An installation folder already exists. Remove the previous service and preserve or move its folder before pairing again."
        )
    root.mkdir()
    data = root / "data"
    binary = subprocess.list2cmdline(
        [str(root / "python.exe"), "-B", str(root / "service.py")]
    )
    created = False
    try:
        (root / "v2").mkdir()
        for name_in_package, source in programs.items():
            shutil.copy2(source, root / name_in_package)
        for f in HERE.iterdir():
            if f.is_file() and f.name not in programs and f.name not in (
                "Setup.cmd",
                "binding.key",
                "runtime.json",
            ):
                shutil.copy2(f, root / f.name)
        releases.verify_host(root)
        releases.verify(releases.bundle(root), releases.published())
        sc(
            "create",
            name,
            "binPath=",
            binary,
            "start=",
            "auto",
            "obj=",
            account,
            "DisplayName=",
            "Maestro Runtime · " + info["agent"],
        )
        created = True
        sc("sidtype", name, "unrestricted")
        sc(
            "description",
            name,
            "Maestro project assignments, reliable messaging and worker health.",
        )
        sc(
            "failure",
            name,
            "reset=",
            "86400",
            "actions=",
            "restart/10000/restart/30000/restart/60000",
        )
        run(
            "icacls.exe",
            root,
            "/inheritance:r",
            "/grant:r",
            "*S-1-5-18:(OI)(CI)F",
            "*S-1-5-32-544:(OI)(CI)F",
            account + ":(OI)(CI)RX",
        )
        desktop_folder(name)
        data.mkdir()
        run("icacls.exe", data, "/grant:r", account + ":(OI)(CI)M")
        for sub in ("work", "messages", "jobs"):
            (data / sub).mkdir()
        key = info.pop("key")
        cfg = dict(
            **info,
            service=name,
            workspace_root=str(data / "work"),
            relay_root=str(data / "messages"),
            shared=str(data / "jobs"),
            transport="files",
            projects={},
            provision=True,
        )
        (root / "runtime.json").write_text(json.dumps(cfg, indent=2), encoding="utf8")
        (root / "binding.key").write_text(key, encoding="ascii")
        sc("start", name)
        wait_for(name, 4)
    except Exception:
        if created:
            sc("stop", name, allow=True)
            sc("delete", name, allow=True)
        (root / "binding.key").unlink(missing_ok=True)
        if not (root / "runtime.json").exists():
            shutil.rmtree(root, ignore_errors=True)
        raise
    message(
        f"{name} is running and will start at boot. Check the agent in Workforce.\n\nFolder: {root}\n\n"
        "Inventory runs through the service. Start the matching Desktop Companion as the signed-in user for CLI sessions."
    )


def main():
    if not SHELL.IsUserAnAdmin():
        args = subprocess.list2cmdline(
            ["-B", str(HERE / "installer.py"), *sys.argv[1:]]
        )
        SHELL.ShellExecuteW.restype = C.c_ssize_t
        if (
            SHELL.ShellExecuteW(
                None, "runas", str(HERE / "pythonw.exe"), args, str(HERE), 1
            )
            <= 32
        ):
            raise OSError("Windows administrator approval is required.")
        return
    if "--remove" in sys.argv:
        remove()
    else:
        install()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        message(
            f"Setup could not finish. {type(exc).__name__}: {str(exc)[:280]}\n\nCheck the connection and generate a new pairing code if needed.",
            16,
        )
