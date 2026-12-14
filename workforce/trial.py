"""Two deterministic delivery runs using the real HTTP queue, without paid calls."""

import argparse, json, sys, tempfile, threading, time, webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from maestro import server
from worker import Client, execute


def adapter():
    context = json.loads(sys.stdin.read().splitlines()[-1])
    job = context["job"]
    if context["identity"]["role"] == "Leader":
        if job["source"]:
            if "Verified" not in job["task"] or "free_GiB" not in job["task"]:
                raise RuntimeError("Expected both results")
            print("Reviewed the developer and inventory results. Trial complete.")
        else:
            print(
                json.dumps(
                    dict(
                        result="Split the work between a developer and the administrator.",
                        rules="Use the project directory for the trial artifact.",
                        assignments=[
                            dict(
                                agent=a["id"],
                                task="Verify local storage"
                                if a["role"] == "Developer"
                                else "Check host readiness",
                            )
                            for a in context["team"]
                            if a["role"] != "Leader"
                        ],
                    )
                )
            )
    else:
        f = Path("record.json")
        f.write_text(json.dumps({"project": job["project"]}), encoding="utf8")
        if json.loads(f.read_text(encoding="utf8"))["project"] != job["project"]:
            raise RuntimeError("Read back failed")
        print("Verified a local write and read in " + context["project"]["name"])


def run(root, headless):
    srv = server(root / "demo.db", demo=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    db = srv.store

    def member(name, role):
        return db.run(
            "agent",
            dict(
                name=name,
                role=role,
                runtime="Host inventory"
                if role == "System administrator"
                else "Custom CLI",
            ),
        )

    admin = member("Nora", "System administrator")
    agents = [admin]
    for name, leader, developer in [
        ("Orchard", "Ari", "Rin"),
        ("Field Notes", "Sam", "Alex"),
    ]:
        lead = member(leader, "Leader")
        dev = member(developer, "Developer")
        agents.extend([lead, dev])
        pid = db.run(
            "project",
            dict(
                name=name,
                goal="Confirm that a record can be saved and read back on this machine.",
                team=[dev["id"], admin["id"]],
                lead=lead["id"],
                start=True,
            ),
        )["id"]
        (root / pid).mkdir()
    if not headless:
        print("Private trial link", base + "/#" + srv.owner, flush=True)
        webbrowser.open(base + "/#" + srv.owner)

    def step(a):
        return execute(
            Client(base, a["key"]),
            dict(
                runtime="Host inventory" if a is admin else "Custom CLI",
                workspace_root=str(root),
                command=[sys.executable, str(Path(__file__).resolve()), "--adapter"],
            ),
        )

    try:
        with ThreadPoolExecutor(5) as pool:
            for _ in range(12):
                list(pool.map(step, agents))
                jobs = list(db.run("state", {})["jobs"].values())
                if any(j["state"] == "attention" for j in jobs):
                    raise RuntimeError(
                        [j["result"] for j in jobs if j["state"] == "attention"]
                    )
                if len(jobs) == 8 and all(j["state"] == "done" for j in jobs):
                    break
            else:
                raise RuntimeError("Work did not settle")
        print(
            "Passed · two projects, five workers, eight completed assignments. No AI calls.",
            flush=True,
        )
        if not headless:
            print(
                "Trial workers have exited. The temporary console is available until Ctrl+C."
            )
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()
    if args.adapter:
        adapter()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), args.headless)
