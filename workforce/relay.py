"""Project-scoped local mailbox bridge. Network packets never select commands."""

import base64, json, os, platform, re, socket, uuid
from pathlib import Path


def valid_id(v):
    return isinstance(v, str) and re.fullmatch("[a-f0-9]{12}", v)


def decode(code):
    if not code.startswith("MR1."):
        raise ValueError("Paste the Windows pairing code from Connect worker")
    data = json.loads(base64.urlsafe_b64decode(code[4:]))
    if not data["server"].startswith("https://"):
        raise ValueError("Pairing requires HTTPS")
    return data


def pair(code, client_type):
    data = decode(code)
    c = client_type(data["server"], data["ticket"], data["certificate"])
    result = c.call("pair", machine=socket.gethostname(), os=platform.system())
    if not valid_id(result["agent"]):
        raise ValueError("Invalid identity")
    return {**result, "server": data["server"], "certificate": data["certificate"]}


def put(path, data):
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    os.replace(tmp, path)


def exchange(client, cfg, ready):
    if not cfg.get("relay_root"):
        return
    root = Path(cfg["relay_root"])
    ids = [pid for pid in sorted(ready) if valid_id(pid)]
    for pid in ids:
        box = root / pid
        for name in ["outbox", "inbox", "sent", "rejected"]:
            (box / name).mkdir(exist_ok=True, parents=True)
        for f in list((box / "outbox").glob("*.json"))[:12]:
            try:
                if f.is_symlink() or f.stat().st_size > 64000:
                    raise ValueError("Invalid message")
                doc = json.loads(f.read_text(encoding="utf-8-sig"))
                if not isinstance(doc, dict):
                    raise ValueError("Invalid message")
                client.call(
                    "send",
                    project=pid,
                    to=doc.get("to"),
                    text=doc.get("text"),
                    key=f.name,
                )
            except ValueError as e:
                if str(e).startswith(("HTTP 5", "HTTP 401")):
                    raise
                f.replace(box / "rejected" / f.name)
            else:
                f.replace(box / "sent" / f.name)
    for m in client.call("receive", projects=ids)["messages"]:
        if m["project"] not in ids or not re.fullmatch("[a-f0-9]{64}", m["id"]):
            raise ValueError("Invalid delivery")
        path = root / m["project"] / "inbox" / (m["id"] + ".json")
        if not path.exists():
            put(path, m)
        client.call("ack", id=m["id"])
