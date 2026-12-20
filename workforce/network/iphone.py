"""Opt-in iPhone Web Push. Subscription data never enters workspace snapshots."""
import base64
import contextlib
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from model import check
from .conversation_view import requests as leader_requests

def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def chat_route(room, message=""):
    parts = room.split(".")
    if len(parts) != 3:
        return None
    kind, project, key = parts
    if kind == "dm":
        route = f"messages/{key}/{project}"
    elif kind == "group":
        route = f"messages/group/{key}"
    elif kind == "channel":
        route = f"{project}/conversation/{key}"
    else:
        return None
    return route + (f"/focus/{message}" if message else "")

def validate(sub):
    from cryptography.hazmat.primitives.asymmetric import ec
    url=sub.get("endpoint","")
    check(isinstance(url,str) and re.fullmatch(r"https://(?:[a-z0-9-]+\.)+push\.apple\.com/[A-Za-z0-9_./~%?=&+-]{8,2048}",url),
          "Open Maestro from your iPhone Home Screen.")
    keys=sub.get("keys")
    check(isinstance(keys,dict),"Missing device keys.")
    for k,size in (("auth",16),("p256dh",65)):
        v=keys.get(k)
        check(isinstance(v,str) and re.fullmatch(r"[-_A-Za-z0-9]{20,90}",v),"Invalid device key.")
        raw=base64.urlsafe_b64decode(v+"===")
        check(len(raw)==size,"Invalid device key length.")
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),raw)
    return dict(endpoint=url,keys={k:keys[k] for k in ("p256dh","auth")})


class Alerts:
    def __init__(self,home,stop,*,background=True,session_alerts=False):
        self.home=Path(home)
        self.path=self.home/"iphone.db"
        self.stop=stop
        self.lock=threading.Lock()
        with self.db() as db:
            db.execute("create table if not exists devices(url text primary key,peer text,sub text,since real)")
            db.execute("create table if not exists sent(url text,mid text,at real,primary key(url,mid))")
        os.chmod(self.path,0o600)
        self.worker=threading.Thread(target=self.loop,daemon=True,name="iPhone alerts")
        self.session_alerts = session_alerts
        self.legacy = background
        if background or session_alerts:
            self.worker.start()

    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.path,timeout=4)) as db, db:
            yield db

    def key(self):
        from py_vapid import Vapid
        file=self.home/"iphone-vapid.pem"
        with self.lock:
            if not file.exists():
                signer=Vapid()
                signer.generate_keys()
                with open(file.with_suffix(".tmp"),"wb") as stream:
                    os.fchmod(stream.fileno(),0o600)
                    stream.write(signer.private_pem())
                file.with_suffix(".tmp").replace(file)
            return Vapid.from_file(str(file))

    def public(self):
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        return encode(self.key().public_key.public_bytes(Encoding.X962,PublicFormat.UncompressedPoint))

    def device(self,peer,data):
        sub=validate(data.get("subscription") or {})
        url=sub["endpoint"]
        with self.db() as db:
            if data.get("enabled") is True:
                db.execute("insert or replace into devices values (?,?,?,?)",(url,peer,json.dumps(sub),time.time()))
            elif data.get("enabled") is False:
                db.execute("delete from devices where url=? and peer=?",(url,peer))
                db.execute("delete from sent where url=?",(url,))
            return dict(enabled=bool(db.execute("select 1 from devices where url=? and peer=?",(url,peer)).fetchone()))

    def loop(self):
        import logging
        while not self.stop.wait(8):
            try:
                self.flush()
            except Exception as err:
                logging.warning("iPhone delivery unavailable (%s)",type(err).__name__)

    def notices(self):
        if self.session_alerts:
            with contextlib.closing(sqlite3.connect((self.home/"v2.db").as_uri()+"?mode=ro",uri=True)) as db:
                rows = db.execute("""SELECT r.id,r.opened,r.kind,s.room FROM requests r
                           JOIN sessions s ON r.session=s.id WHERE r.state='open' AND s.closed IS NULL""").fetchall()
            for key, at, kind, room in rows:
                route = chat_route(room)
                if not route:
                    continue
                yield key, at, dict(title="Question" if kind=="question" else "Approval needed",
                                    body="Open Maestro to respond.", route=route, id=key)
        if not (self.legacy or self.session_alerts):
            return
        with contextlib.closing(sqlite3.connect((self.home/"office.db").as_uri()+"?mode=ro",uri=True)) as db:
            state=json.loads(db.execute("select data from state").fetchone()[0])
        for v in leader_requests(state):
            if not self.legacy and not v["v2_question"]:
                continue
            if v["state"] == "open" and v["alert"] and time.time()-v["alerted"]<=86400:
                route = chat_route(v["room"], v["message"])
                body = (state["projects"][v["project"]]["name"] if v["room"].startswith("channel.")
                        else "Open Maestro to respond.")
                alert = f'{v["alert"]}:{v["version"]}' if v["v2_question"] else v["alert"]
                yield alert, v["alerted"], dict(title="Decision needed", body=body,
                                                route=route, id=v["id"])

    def flush(self):
        with self.db() as db:
            devices=db.execute("select url,sub,since from devices").fetchall()
        if not devices:
            return
        from pywebpush import webpush,WebPushException
        from requests import Session
        class Direct(Session):
            def post(self,*args,**kwargs):
                return super().post(*args,**kwargs,allow_redirects=False)
        for alert, alerted, payload in self.notices():
            for url,sub,since in devices:
                if since>alerted or self.stop.is_set():
                    continue
                with self.db() as db:
                    if db.execute("select 1 from sent where url=? and mid=?",(url,alert)).fetchone():
                        continue
                    if not db.execute("select 1 from devices where url=?",(url,)).fetchone():
                        continue
                try:
                    with Direct() as client:
                        res=webpush(subscription_info=validate(json.loads(sub)),data=json.dumps(payload),vapid_private_key=self.key(),
                            vapid_claims={"sub":"https://github.com/jmiedreich-ux/Maestro"},ttl=3600,timeout=7,requests_session=client)
                    status=res.status_code
                except WebPushException as err:
                    status=getattr(err.response,"status_code",0)
                with self.db() as db:
                    if status in (404,410):
                        db.execute("delete from devices where url=?",(url,))
                        db.execute("delete from sent where url=?",(url,))
                    elif 200<=status<300:
                        db.execute("insert or ignore into sent values(?,?,?)",(url,alert,time.time()))
                        db.execute("delete from sent where at<? and mid not like 's_%:%'",(time.time()-172800,))
