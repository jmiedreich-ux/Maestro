"""Generate a user service for an existing installation. No elevated privileges."""

import argparse
import subprocess
import sys
from pathlib import Path


def unit(role, allow_cli=False):
    def quote(path):
        return (
            '"'
            + str(path).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"')
            + '"'
        )

    command = quote(sys.executable) + " -m network"
    if role == "preview":
        command += ".preview --no-browser"
    elif role == "broker":
        command += ".broker"
    else:
        command += " " + role
    if role == "node":
        command += " --no-browser"
        if allow_cli:
            command += " --allow-cli"
    return f"""[Unit]
Description=Maestro Network {role}
After=network.target

[Service]
Type=simple
WorkingDirectory={str(Path(__file__).resolve().parents[1]).replace("%", "%%")}
EnvironmentFile=-%h/.maestro-network/{role}.env
ExecStart={command}
UMask=0077
Restart=on-failure
RestartSec=5
KillSignal=SIGINT
TimeoutStopSec=45

[Install]
WantedBy=default.target
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("role", choices=["hub", "broker", "node", "preview"])
    p.add_argument("--allow-cli", action="store_true")
    p.add_argument(
        "--install", action="store_true", help="Install and start this service"
    )
    args = p.parse_args()
    config = unit(args.role, args.allow_cli)
    if not args.install:
        print(config)
        return
    install(args.role, config)


def install(role, config):
    path = (
        Path.home() / ".config" / "systemd" / "user" / ("maestro-" + role + ".service")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        f.write(config)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", path.name], check=True)


if __name__ == "__main__":
    main()
