"""Build and smoke-test the C++ library in place. Run from workforce."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import transport


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--test",
        action="store_true",
        help="Also build the loopback TURN fixture and run the network tests",
    )
    p.add_argument(
        "--source",
        type=Path,
        help="Prepared libdatachannel source with submodules, for offline builds",
    )
    p.add_argument("--jobs", type=int, default=2)
    args = p.parse_args()
    root = Path(__file__).resolve().parent
    build = root / "build"
    configure = [
        "cmake",
        "-S",
        root / "native",
        "-B",
        build,
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
    ]
    if args.source:
        configure.append(
            "-DFETCHCONTENT_SOURCE_DIR_RTC:PATH=" + str(args.source.resolve())
        )
    subprocess.run(configure, check=True)
    targets = ["maestro_peer"]
    if args.test:
        targets.append("test_relay")
    subprocess.run(
        [
            "cmake",
            "--build",
            build,
            "--config",
            "Release",
            "--parallel",
            str(args.jobs),
            "--target",
            *targets,
        ],
        check=True,
    )
    os.environ.pop("MAESTRO_PEER_LIBRARY", None)
    transport.load()
    if args.test:
        fixture = build / (
            "Release/test_relay.exe" if os.name == "nt" else "test_relay"
        )
        if not fixture.exists():
            fixture = build / "test_relay.exe"
        os.environ["MAESTRO_TEST_RELAY"] = str(fixture)
        subprocess.run(
            [sys.executable, "-m", "unittest", "network.test_network"], check=True
        )
    print("Maestro peer library ready")


if __name__ == "__main__":
    main()
