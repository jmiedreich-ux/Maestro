"""Private session preview. Leave legacy worker and sprint automation stopped."""
import argparse
import asyncio
import os
from pathlib import Path

from network.operations import VERSION
from network.preview import preview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Maestro Workforce Server {VERSION}")
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    os.umask(0o077)
    home = args.home.expanduser().resolve()
    pinned = os.environ.get("MAESTRO_CLI_BIN")
    if pinned:
        executable = Path(pinned) / ("codex.exe" if os.name == "nt" else "codex")
        if not executable.is_absolute() or not executable.is_file() or not os.access(executable, os.X_OK):
            parser.error("The configured CLI directory must contain an executable Codex installation.")
        os.environ["PATH"] = pinned + os.pathsep + os.environ.get("PATH", "")
    if not (home / "hub/office.db").is_file():
        parser.error("Select an existing workspace.")
    from network import agent_files
    agent_files.ROOT = home / "hub" / "agents"
    asyncio.run(preview(home, args.port, False, background=False))


if __name__ == "__main__":
    main()
