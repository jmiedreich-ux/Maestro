"""Local owner, revocable machine memberships and single-use invitations."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def secret():
    return Fernet.generate_key().decode()


def encode_invite(obj):
    return "MN1." + base64.urlsafe_b64encode(json.dumps(obj).encode()).decode()


def decode_invite(code):
    if not code.startswith("MN1.") or len(code) > 4096:
        raise ValueError("Invalid machine invitation")
    try:
        obj = json.loads(base64.urlsafe_b64decode(code[4:]))
        if (
            not isinstance(obj, dict)
            or obj["role"] not in ("console", "worker")
            or not isinstance(obj["peer"], str)
            or len(obj["peer"]) != 24
            or not isinstance(obj["broker"], str)
            or not isinstance(obj["expires"], int)
        ):
            raise ValueError
        Fernet(obj["secret"])
    except (KeyError, ValueError, TypeError) as e:
        raise ValueError("Invalid machine invitation") from e
    if obj["expires"] <= time.time():
        raise ValueError("Invitation expired")
    return obj


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=2**15,
        r=8,
        p=3,
        dklen=32,
        maxmem=64 * 1024 * 1024,
    )


def private_write(path, obj):
    import tempfile

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf8", delete=False, dir=path.parent
    ) as f:
        json.dump(obj, f)
        f.flush()
        os.fsync(f.fileno())
    Path(f.name).replace(path)


class Registry:
    def __init__(self, home):
        home = Path(home)
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = home / "access.db"
        self.limit = threading.BoundedSemaphore(2)
        with self.tx() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS owner(id INTEGER PRIMARY KEY, name TEXT, salt BLOB, verifier BLOB);
            CREATE TABLE IF NOT EXISTS peers(id TEXT PRIMARY KEY, name TEXT, role TEXT, expires INTEGER, secret TEXT, status TEXT, created INTEGER);
            CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, peer TEXT, expires INTEGER);
            CREATE TABLE IF NOT EXISTS attempts(peer TEXT, at INTEGER);
            CREATE TABLE IF NOT EXISTS audit(at INTEGER,peer TEXT,action TEXT,result TEXT);
            CREATE TABLE IF NOT EXISTS orders(agent TEXT PRIMARY KEY,peer TEXT,ticket TEXT,expires INTEGER);
            CREATE TABLE IF NOT EXISTS grants(agent TEXT PRIMARY KEY,peer TEXT,keyhash TEXT);
            """)
        if os.name != "nt":
            self.path.chmod(0o600)

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.path, timeout=8)
        c.row_factory = sqlite3.Row
        try:
            with c:
                c.execute("BEGIN IMMEDIATE")
                yield c
        finally:
            c.close()

    def record(self, peer, action, result):
        with self.tx() as c:
            c.execute(
                "INSERT INTO audit VALUES(?,?,?,?)", (time.time(), peer, action, result)
            )

    def set_owner(self, name, password):
        if not 1 <= len(name.strip()) <= 64 or not 15 <= len(password) <= 256:
            raise ValueError("Choose a name and a password of 15–256 characters")
        salt = secrets.token_bytes(16)
        value = derive(password, salt)
        with self.tx() as c:
            c.execute(
                "INSERT OR REPLACE INTO owner VALUES (1,?,?,?)",
                (name.strip(), salt, value),
            )
            c.execute("DELETE FROM sessions")
            c.execute("DELETE FROM attempts")

    def configured(self):
        with self.tx() as c:
            return bool(c.execute("SELECT id FROM owner").fetchone())

    def invite(self, name, role, hours, broker):
        if (
            role not in ("console", "worker")
            or not 0 < len(name.strip()) <= 70
            or not 0 <= hours <= 8760
        ):
            raise ValueError("Invalid machine settings")
        pid = secrets.token_hex(12)
        key = secret()
        now = int(time.time())
        end = now + hours * 3600 if hours else 0
        with self.tx() as c:
            c.execute(
                "INSERT INTO peers VALUES(?,?,?,?,?,?,?)",
                (pid, name.strip(), role, end, key, "pending", now),
            )
        return encode_invite(
            dict(peer=pid, role=role, secret=key, broker=broker, expires=now + 600)
        )

    def get(self, pid, include_pending=False):
        with self.tx() as c:
            row = c.execute("SELECT * FROM peers WHERE id=?", (pid,)).fetchone()
            if not row or (row["expires"] and row["expires"] <= time.time()):
                return None
            if row["status"] == "active" or (
                include_pending
                and row["status"] == "pending"
                and row["created"] + 600 > time.time()
            ):
                return dict(row)
        return None

    def peers(self):
        with self.tx() as c:
            rows = [
                dict(r)
                for r in c.execute(
                    "SELECT id,name,role,expires,status,created FROM peers ORDER BY created"
                )
            ]
        for row in rows:
            if row["status"] != "revoked" and (
                (row["expires"] and row["expires"] <= time.time())
                or (row["status"] == "pending" and row["created"] + 600 <= time.time())
            ):
                row["status"] = "expired"
        return rows

    def enroll(self, pid, original, replacement):
        Fernet(replacement)
        if replacement == original:
            raise ValueError("Use a fresh device secret")
        now = time.time()
        with self.tx() as c:
            updated = c.execute(
                "UPDATE peers SET status='active',secret=? WHERE id=? AND secret=? AND status='pending' AND created>? AND (expires=0 OR expires>?)",
                (replacement, pid, original, now - 600, now),
            )
            if not updated.rowcount:
                raise PermissionError("Invitation no longer valid")
        self.record(pid, "enroll", "accepted")

    def revoke(self, pid):
        with self.tx() as c:
            if not c.execute(
                "UPDATE peers SET secret=NULL,status='revoked' WHERE id=?", (pid,)
            ).rowcount:
                raise ValueError("Unknown machine")
            c.execute("DELETE FROM sessions WHERE peer=?", (pid,))
            c.execute("DELETE FROM orders WHERE peer=?", (pid,))
            c.execute("DELETE FROM grants WHERE peer=?", (pid,))

    def assigned(self, pid, key):
        with self.tx() as c:
            return bool(
                c.execute(
                    "SELECT 1 FROM grants WHERE peer=? AND keyhash=?",
                    (pid, digest(key)),
                ).fetchone()
            )

    def login(self, pid, name, password):
        peer = self.get(pid)
        if not peer or peer["role"] != "console":
            raise PermissionError
        now = time.time()
        with self.tx() as c:
            c.execute("DELETE FROM attempts WHERE at<?", (now - 120,))
            count = c.execute(
                "SELECT COUNT(*) FROM attempts WHERE peer=?", (pid,)
            ).fetchone()[0]
            if count >= 6:
                raise TimeoutError("Please wait two minutes before trying again.")
            c.execute("INSERT INTO attempts VALUES(?,?)", (pid, now))
            owner = c.execute("SELECT * FROM owner").fetchone()
        if not owner or len(password) > 256:
            raise PermissionError
        with self.limit:
            valid = hmac.compare_digest(
                derive(password, owner["salt"]), owner["verifier"]
            )
        if not valid or name != owner["name"]:
            raise PermissionError
        token = secrets.token_urlsafe(32)
        with self.tx() as c:
            if not c.execute(
                "SELECT 1 FROM owner WHERE verifier=?", (owner["verifier"],)
            ).fetchone():
                raise PermissionError
            c.execute("DELETE FROM attempts WHERE peer=?", (pid,))
            c.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            c.execute(
                "INSERT INTO sessions VALUES(?,?,?)",
                (digest(token), pid, now + 12 * 3600),
            )
        return token

    def authenticated(self, pid, token):
        with self.tx() as c:
            row = c.execute(
                "SELECT owner.name FROM sessions JOIN peers ON peers.id=sessions.peer CROSS JOIN owner WHERE sessions.peer=? AND sessions.id=? AND sessions.expires>? AND peers.role='console' AND peers.status='active' AND (peers.expires=0 OR peers.expires>?)",
                (pid, digest(token), time.time(), time.time()),
            ).fetchone()
        return row[0] if row else None

    def logout(self, pid, token):
        with self.tx() as c:
            c.execute(
                "DELETE FROM sessions WHERE peer=? AND id=?", (pid, digest(token))
            )

    def pending_agent(self, agent, pid, ticket):
        with self.tx() as c:
            c.execute(
                "INSERT OR REPLACE INTO orders VALUES(?,?,?,?)",
                (agent, pid, ticket, time.time() + 600),
            )

    def offers(self, pid):
        with self.tx() as c:
            c.execute("DELETE FROM orders WHERE expires<=?", (time.time(),))
            return [
                dict(row)
                for row in c.execute(
                    "SELECT agent,ticket FROM orders WHERE peer=?", (pid,)
                )
            ]

    def finish_offer(self, pid, agent, ticket, key):
        with self.tx() as c:
            if not c.execute(
                "DELETE FROM orders WHERE agent=? AND peer=? AND ticket=? AND expires>?",
                (agent, pid, ticket, time.time()),
            ).rowcount:
                raise PermissionError
            c.execute(
                "INSERT OR REPLACE INTO grants VALUES(?,?,?)", (agent, pid, digest(key))
            )

    def members(self, pid):
        with self.tx() as c:
            return [
                x[0] for x in c.execute("SELECT agent FROM grants WHERE peer=?", (pid,))
            ]

    def unassign(self, agent):
        with self.tx() as c:
            c.execute("DELETE FROM grants WHERE agent=?", (agent,))
            c.execute("DELETE FROM orders WHERE agent=?", (agent,))
