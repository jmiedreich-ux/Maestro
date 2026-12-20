"""Check the installed CLI once per version. A version change never disables chat."""
import asyncio
import json
from pathlib import Path
import sys
import time

TESTED = "0.179.0"


async def check(executable, home):
    proc = await asyncio.create_subprocess_exec(
        str(executable), "--version", stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT)
    raw, _ = await proc.communicate()
    version = raw.decode(errors="replace").strip().split()[-1]
    record = Path(home) / "codex-contract.json"
    if record.exists():
        try:
            prior = json.loads(record.read_bytes())
            if prior["installed"] == version and prior.get("status") != "Running":
                return prior
        except (ValueError, KeyError):
            pass
    status = dict(installed=version, tested=TESTED, at=time.time(),
                  status="Tested" if version == TESTED else "Running")

    def write():
        temp = record.with_suffix(".tmp")
        temp.write_text(json.dumps(status), encoding="utf8")
        temp.replace(record)

    write()
    if version != TESTED:
        for flags in ([], ["--comparison"], ["--hold"]):
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "v2.tests.contract", "--codex", str(executable), *flags,
                cwd=Path(__file__).resolve().parents[1],
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            try:
                output, _ = await proc.communicate()
            except asyncio.CancelledError:
                if proc.returncode is None:
                    proc.terminate()
                    await proc.wait()
                raise
            status.setdefault("checks", []).append(output.decode(errors="replace"))
            if proc.returncode:
                status["status"] = "Failed"
                break
        else:
            status["status"] = "Passed"
        write()
    return status
