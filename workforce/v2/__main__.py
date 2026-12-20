"""Private session preview. Leave legacy worker and sprint automation stopped."""
import argparse
import asyncio
import os
from pathlib import Path

from network.preview import preview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    os.umask(0o077)
    home = args.home.expanduser().resolve()
    if not (home / "hub/office.db").is_file():
        parser.error("Select an existing workspace.")
    asyncio.run(preview(home, args.port, False, background=False))


if __name__ == "__main__":
    main()
