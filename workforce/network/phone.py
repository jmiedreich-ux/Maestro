"""Configure the optional Tailscale Serve entrance on an already trusted console."""

import argparse
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .identity import Registry, private_write

PORT = 8788
ORIGIN_PORT = 8443


@dataclass(frozen=True)
class Phone:
    name: str
    login: str
    path: Path

    def __post_init__(self):
        if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+ts\.net", self.name):
            raise ValueError("Expected the console's Tailscale DNS name")
        if not re.fullmatch(r"[!-~]{1,254}", self.login) or "," in self.login:
            raise ValueError("Enter one exact Tailscale account login")

    @property
    def host(self):
        return f"{self.name}:{ORIGIN_PORT}"

    def current(self):
        try:
            return load(self.path.parent) == self
        except (ValueError, OSError, KeyError, TypeError):
            return False


def load(home):
    path = home / "phone.json"
    if not path.exists():
        return None
    config = json.loads(path.read_text(encoding="utf-8"))
    return Phone(config["name"], config["login"], path)


def configure(home, login):
    raw = subprocess.check_output(["tailscale", "status", "--json"], timeout=10)
    status = json.loads(raw)
    if status.get("BackendState") != "Running":
        raise ValueError("Connect Tailscale on the console first")
    name = status["Self"]["DNSName"].rstrip(".").lower()
    phone = Phone(name, login, home / "phone.json")
    old = load(home)
    if old and phone != old:
        raise ValueError("Disable the previous phone entrance first with --off.")
    private_write(phone.path, dict(name=name, login=login))
    return phone


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--node",
        action="store_true",
        help="Use the paired node instead of the isolated preview",
    )
    parser.add_argument("--home", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--off", action="store_true")
    mode.add_argument(
        "--install",
        action="store_true",
        help="Start a Linux user service using the default home",
    )
    args = parser.parse_args()
    role = "node" if args.node else "preview"
    home = (args.home or Path.home() / ".maestro-network" / role).expanduser().resolve()
    if args.off:
        (home / "phone.json").unlink(missing_ok=True)
        print(
            "Phone access disabled. Remove the dedicated Serve route with sudo tailscale serve --https=8443 off"
        )
        return
    if args.home and args.install:
        parser.error("--install uses the default home only")
    try:
        if args.node:
            if json.loads((home / "device.json").read_text())["role"] != "console":
                raise ValueError("Only a paired console can enable phone access")
        elif args.install:
            from .preview import initialize

            initialize(Registry(home / "hub"))
        login = input("Tailscale login used on your phone ").strip()
        phone = configure(home, login)
        if args.install:
            from .linux_service import install, unit

            install(role, unit(role))
        else:
            print("Restart your paired console or preview to load the phone settings.")
        if not os.environ.get("MAESTRO_PHONE_SETUP"):
            print("Check tailscale serve status first. If port 8443 is free, run")
            print(
                f"sudo tailscale serve --bg --https={ORIGIN_PORT} http://127.0.0.1:{PORT}"
            )
            print(f"Phone bookmark  https://{phone.host}/")
    except (
        KeyError,
        TypeError,
        ValueError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Phone setup failed. {exc}\n")


if __name__ == "__main__":
    if os.name != "nt":
        os.umask(0o077)
    main()
