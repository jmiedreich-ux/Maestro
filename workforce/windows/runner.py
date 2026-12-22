"""Run exactly one verified worker version under the service identity."""

import json, os, sys, threading
from pathlib import Path
import supervisor

ROOT = Path(__file__).resolve().parent


class Updater:
    def __init__(self, meta, probe):
        self.meta = meta
        self.probe = probe
        self.pending = None

    def check(self, client):
        if self.probe:
            return False
        state = supervisor.read(ROOT / "data" / "active.json", {})
        try:
            offer = client.call(
                "runtime_report",
                installed={k:v for k,v in self.meta.items() if k!="pair"},
                service_version=self.meta["version"], updater_version=1,
                pair_digest=self.meta.get("pair",""),
                request=state.get("request"),
                outcome=state.get("outcome"),
            )
        except ValueError as exc:
            if str(exc).startswith("HTTP 400"):
                return False  # older hub
            raise
        if offer.get("request"):
            self.pending = offer
            supervisor.save(ROOT / "data" / "requested.json", offer)
            return True
        return False

    def ready(self):
        if self.probe:
            raise SystemExit(0)


def run():
    meta = json.loads(sys.argv[1])
    updater = Updater(meta, sys.argv[2] == "probe")
    source = supervisor.validate(ROOT, meta)
    sys.path.insert(0, str(source))
    import worker

    if Path(worker.__file__).resolve().parent != source.resolve():
        raise RuntimeError("Wrong worker version loaded")
    config = supervisor.read(ROOT / "runtime.json", None)
    config["_updater"] = updater
    key = (ROOT / "binding.key").read_text(encoding="ascii").strip()
    if not config.get("certificate") or not config["server"].startswith("https://"):
        raise RuntimeError("Pairing certificate required")
    client = worker.Client(config["server"], key, config["certificate"])
    stop = threading.Event()

    def monitor():
        os.read(0, 1)
        stop.set()

    if not updater.probe:
        threading.Thread(target=monitor, daemon=True).start()
    worker.serve(client, config, stop)
    if updater.pending:
        return 42
    return 1 if updater.probe else 0


if __name__ == "__main__":
    sys.exit(run())
