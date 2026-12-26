"""Run in a disposable process from workforce with python -B -m network.verify_maintenance."""

import hashlib
import os
from pathlib import Path
import shutil
import tempfile

import worker
from . import maintenance
from .conversations import Workspace


def verify():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        store = Workspace(root / "office.db")
        os.environ["MAESTRO_TOOL_SOURCE"] = str(root / "approved")

        def request(action, **args):
            return store.run("ops_maintenance", dict(host="server", action=action, **args))

        def complete(action, **args):
            job = request(action, **args)
            maintenance.process_local(store)
            return request("status", request=job["id"])["receipt"]

        for action in ("inventory", "diagnostics"):
            result = complete(action)
            assert result["status"] == "verified"
            print(action, result["inventory"]["tools"], result["inventory"]["sdks"])
        assert request("update")["update"]["status"] == "server-managed"
        for action, args in [("activate", {}), ("maintain", {"tool":"shell"}),
                             ("inventory", {"path":"."}), ("status", {"request":"unknown"})]:
            try:
                request(action, **args)
            except ValueError:
                continue
            raise AssertionError(action)

        # Exercise the exact installed Node binary in a private staged release.
        original = Path(worker.tool_path("node")).resolve()
        version = worker.tool_version(original)
        approved = worker.tool_source() / "node"
        release = approved / version
        release.mkdir(parents=True)
        target = release / ("node.exe" if os.name == "nt" else "node")
        shutil.copy2(original, target)
        (approved / "current").write_text(version)
        digest = release / "sha256.txt"
        digest.write_text("0"*64)
        assert complete("maintain", tool="node")["status"] == "failed"
        assert Path(worker.tool_path("node")).resolve() == original
        with target.open("rb") as stream:
            digest.write_text(hashlib.file_digest(stream, "sha256").hexdigest())
        result = complete("maintain", tool="node")
        assert result["status"] == "verified" and result["after"] == version
        assert Path(worker.tool_path("node")).resolve() == target
        print("Verified the approved Node release", version, "and rejected an incorrect digest.")


if __name__ == "__main__":
    verify()
