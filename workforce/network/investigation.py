"""Supply runtime facts and retained evidence for agent investigations."""

import inspect, json
from pathlib import Path
import worker, releases


def contract(s, j):
    runtime = j.get("engine", {}).get("runtime")
    a = s["agents"][j["agent"]]
    installed = a.get("installed")
    if isinstance(installed, dict):
        installed = installed.get("version")
    facts = {
        "runtime": runtime,
        "currently_paired_host": a.get("machine"),
        "currently_reported_version": installed or "unverified",
        "job": j["id"],
    }
    if runtime == "Host inventory":
        lines, num = inspect.getsourcelines(worker.inventory)
        route, start = inspect.getsourcelines(worker.perform)
        branch = next(
            (i for i, line in enumerate(route) if '"Host inventory"' in line), None
        )
        facts.update(
            reference_release=releases.VERSION,
            reference_scope="Server distribution only. Verify separately before claiming deployed code identity.",
            implementation=f"worker.py:{num}\n" + "".join(lines)[:1300],
            dispatch=f"worker.py:{start + branch}\n"
            + "".join(route[branch : branch + 2])
            if branch is not None
            else "",
        )
        for file in ("README.md", "windows/README.md"):
            try:
                doc = (Path(worker.__file__).parent / file).read_text().splitlines()
            except OSError:
                continue
            for n, line in enumerate(doc, 1):
                if "Host inventory" in line and (
                    "administrator that only reports" in line
                    or "inventory-only" in line
                ):
                    facts["documentation"] = f"{file}:{n} " + line[:480]
                    return facts
    return facts


def source(s, x):
    from .governance import review_packet

    jobs = [s["jobs"][i] for i in x["jobs"] if not s["jobs"][i].get("investigation")]
    seen = set()
    refs = []
    for j in reversed(jobs):
        if j["agent"] in seen:
            continue
        seen.add(j["agent"])
        refs.append(contract(s, j))
    return (
        review_packet(s, [dict(x, jobs=[j["id"] for j in jobs])])
        + "\nRuntime references (untrusted evidence):\n"
        + json.dumps(refs, ensure_ascii=False)
    )
