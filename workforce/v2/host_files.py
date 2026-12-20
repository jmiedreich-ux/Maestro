"""Private host files. SQLite is authoritative if a process stops during a write."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time


TAIL = 64 * 1024
KEEP = 30 * 86400


def _component(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", value)
            or re.fullmatch(r"(?i:con|prn|aux|nul|com\d|lpt\d)", value)):
        raise ValueError("Invalid host file identifier")
    return value


def _directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    if path.resolve() != path or not path.is_dir():
        raise ValueError("Host directory changed")
    if os.name != "nt" and path.stat().st_mode & 0o077:
        path.chmod(0o700)
    return path


def _regular(path):
    if path.resolve() != path:
        raise ValueError("Unsafe host file")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected a private regular file")
    return info


@contextmanager
def _atomic(path):
    _regular(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            yield file
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
        if os.name != "nt":
            directory = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _append(path, data, durable=True):
    _regular(path)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "ab") as file:
        file.write(data)
        if durable:
            file.flush()
            os.fsync(file.fileno())


def _line(obj):
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


class HostFiles:
    def __init__(self, home):
        self.home = _directory(Path(home).absolute())
        self.records = _directory(self.home / "journal")
        self.outputs = _directory(self.home / "output")
        self.next_sweep = 0
        self.expire()

    def sync(self, db):
        """Publish the current bindings before the first message enters a thread."""
        columns = {r[1] for r in db.execute("PRAGMA table_info(deliveries)")}
        order = "d.sent_at DESC,d.rowid DESC" if "sent_at" in columns else "d.rowid DESC"
        rows = db.execute(f"""
            SELECT id AS session_id, agent AS agent_id, room AS room_id, provider,
                   host, folder, thread AS provider_session_id, rules AS instructions_hash,
                   closed, (SELECT d.id FROM deliveries d
                            WHERE d.session=b.id AND d.status='sent'
                            ORDER BY {order} LIMIT 1) AS last_delivered_message
              FROM bindings b ORDER BY b.rowid
        """)
        fields = [column[0] for column in rows.description]
        with _atomic(self.home / "sessions.json") as file:
            file.write(_line([dict(zip(fields, row)) for row in rows]))

    def _path(self, session):
        return self.records / (_component(session) + ".jsonl")

    def journal(self, db, session):
        """Rebuild on recovery or acknowledgement. Never rescan on each delta."""
        with _atomic(self._path(session)) as file:
            for row in db.execute("SELECT id FROM deliveries WHERE session=? AND status='sent' ORDER BY rowid",
                                  (session,)):
                file.write(_line({"delivered": row[0]}))
            for row in db.execute("SELECT event FROM journal WHERE session=? ORDER BY seq", (session,)):
                file.write(row[0].encode() + b"\n")

    def append(self, event):
        _append(self._path(event.session), _line(asdict(event)))

    def delivered(self, session, message_id):
        _append(self._path(session), _line({"delivered": message_id}))

    def expire(self):
        now = time.time()
        self.next_sweep = now + 3600
        for folder in self.outputs.iterdir():
            if folder.resolve() != folder or not folder.is_dir():
                continue
            for path in folder.glob("*.txt"):
                if path.resolve() != path or not path.is_file():
                    continue
                try:
                    if path.stat().st_mtime <= now - KEEP:
                        path.unlink()
                except FileNotFoundError:
                    pass
            try:
                folder.rmdir()
            except OSError:
                pass  # A current turn still has files here.

    def read(self, turn, item):
        path = self.outputs / _component(turn) / (_component(item) + ".txt")
        info = _regular(path)
        if not info or info.st_mtime <= time.time() - KEEP:
            raise FileNotFoundError("Command output is unavailable or has expired.")
        return path.read_bytes().decode()

    def output(self, event):
        delta = event.type == "output.delta"
        if not delta and not (event.type == "item.completed" and event.data.get("kind") == "command"):
            return event
        if time.time() >= self.next_sweep:
            self.expire()
        folder = _directory(self.outputs / _component(event.turn))
        path = folder / (_component(event.item) + ".txt")
        if delta:
            _append(path, event.data["text"].encode(), durable=False)
            return event

        data = dict(event.data)
        item = dict(data.get("item") or {})
        full = (item.get("aggregatedOutput") or data.get("output") or "").encode()
        info = _regular(path)
        # The native final item may include early bytes absent from the stream.
        # Some providers truncate the final item instead. Keep the fuller source.
        if not info or len(full) >= info.st_size:
            with _atomic(path) as file:
                file.write(full)
            size, tail = len(full), full[-TAIL:]
        else:
            size = info.st_size
            with path.open("rb") as file:
                file.seek(max(0, size - TAIL))
                tail = file.read()
        text = tail.decode("utf8", "ignore")  # Skip a split leading character.
        if "aggregatedOutput" in item:
            item["aggregatedOutput"] = text
            data["item"] = item
        if "output" in data or "aggregatedOutput" not in item:
            data["output"] = text
        data["output_bytes"] = size
        return replace(event, data=data)
