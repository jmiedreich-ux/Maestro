"""Async bindings and authenticated signaling. The native library owns ICE and data."""

import asyncio
import ctypes as C
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

import aiohttp
from cryptography.fernet import Fernet

from .identity import digest

ROOT = Path(__file__).resolve().parent
CAP = 4 * 1024 * 1024


def load():
    name = {"win32": "maestro_peer.dll", "darwin": "libmaestro_peer.dylib"}.get(
        sys.platform, "libmaestro_peer.so"
    )
    path = Path(os.environ.get("MAESTRO_PEER_LIBRARY", ROOT / "build" / name))
    lib = C.CDLL(str(path.resolve()))
    ptr, integer, string = C.c_void_p, C.c_int, C.c_char_p
    for func, restype, params in [
        ("create", ptr, [integer, string, integer]),
        ("close", None, [ptr]),
        ("state", integer, [ptr]),
        ("description", integer, [ptr, ptr, integer]),
        ("remote", integer, [ptr, string]),
        ("send", integer, [ptr, string, integer]),
        ("receive", integer, [ptr, ptr, integer]),
    ]:
        f = getattr(lib, "mn_" + func)
        f.restype = restype
        f.argtypes = params
    return lib


class Link:
    def __init__(self, lib, offer, ice, relay=False):
        self.lib = lib
        self.handle = lib.mn_create(offer, "\n".join(ice).encode(), relay)
        if not self.handle:
            raise RuntimeError("Could not create peer. Check ICE configuration.")
        self.buf = C.create_string_buffer(CAP)
        self.lock = asyncio.Lock()
        self.peer_relay = False

    def close(self):
        if self.handle:
            self.lib.mn_close(self.handle)
            self.handle = None

    @property
    def state(self):
        status = self.lib.mn_state(self.handle)
        if status < 0:
            raise ConnectionError("Peer disconnected")
        if status and self.peer_relay:
            return "relayed"
        return ("connecting", "direct", "relayed", "connected")[status]

    async def description(self):
        while True:
            n = self.lib.mn_description(self.handle, self.buf, 65536)
            if n < 0:
                raise ConnectionError("Invalid local description")
            if n:
                return self.buf[:n].decode()
            await asyncio.sleep(0.02)

    def remote(self, sdp):
        if (
            not isinstance(sdp, str)
            or "\0" in sdp
            or self.lib.mn_remote(self.handle, sdp.encode()) != 1
        ):
            raise ConnectionError("Invalid peer description")

    async def send(self, obj):
        msg = json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode()
        if len(msg) > CAP:
            raise ValueError("Response exceeds peer frame limit")
        async with self.lock:
            async with asyncio.timeout(12):
                while True:
                    result = self.lib.mn_send(self.handle, msg, len(msg))
                    if result == 1:
                        return
                    if result < 0:
                        raise ConnectionError("Send failed")
                    await asyncio.sleep(0.02)

    async def receive(self):
        while True:
            n = self.lib.mn_receive(self.handle, self.buf, CAP)
            if n < 0:
                raise ConnectionError("Invalid data frame")
            if n:
                return json.loads(self.buf[:n])
            self.state
            await asyncio.sleep(0.015)


def check_url(url):
    addr = urlparse(url)
    local = addr.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        (addr.scheme != "wss" and not (addr.scheme == "ws" and local))
        or not addr.hostname
        or not addr.netloc.isascii()
        or any(c.isspace() for c in url)
        or addr.username is not None
        or addr.query
        or addr.fragment
    ):
        raise ValueError("Use a wss:// signaling URL. Only loopback supports ws://.")
    return url


async def rendezvous(lib, broker, key, side, ice=(), relay=False):
    # A random per-handshake challenge binds the DTLS fingerprints to the pair
    # secret. The signaling endpoint gets neither the key nor unencrypted SDP.
    box = Fernet(key)
    room = digest("maestro-v1/" + key)
    link = None
    try:
        async with aiohttp.ClientSession() as client:
            async with client.ws_connect(
                check_url(broker), heartbeat=25, max_msg_size=128 * 1024
            ) as ws:
                await ws.send_json(dict(side=side, room=room))
                if await ws.receive_str() != "ready":
                    raise ConnectionError("Rendezvous failed")
                async with asyncio.timeout(65):

                    async def emit(kind, **fields):
                        await ws.send_bytes(
                            box.encrypt(
                                json.dumps(
                                    dict(kind=kind, room=room, **fields)
                                ).encode()
                            )
                        )

                    async def read(kind):
                        msg = json.loads(box.decrypt(await ws.receive_bytes(), ttl=120))
                        if msg.get("kind") != kind or msg.get("room") != room:
                            raise PermissionError
                        return msg

                    if side == "hub":
                        nonce = secrets.token_hex(24)
                        await emit("hello", nonce=nonce)
                        msg = await read("offer")
                        if msg["nonce"] != nonce:
                            raise PermissionError
                        link = Link(lib, False, ice, relay)
                        link.remote(msg["sdp"])
                        await emit(
                            "answer",
                            nonce=msg["challenge"],
                            sdp=await link.description(),
                        )
                    else:
                        msg = await read("hello")
                        link = Link(lib, True, ice, relay)
                        nonce = secrets.token_hex(24)
                        await emit(
                            "offer",
                            nonce=msg["nonce"],
                            challenge=nonce,
                            sdp=await link.description(),
                        )
                        msg = await read("answer")
                        if msg["nonce"] != nonce:
                            raise PermissionError
                        link.remote(msg["sdp"])
        async with asyncio.timeout(40):
            while link.state == "connecting":
                await asyncio.sleep(0.03)
            # ICE can represent one end of a TURN path as peer-reflexive.
            # Exchange observations before reporting the route to the console.
            await link.send({"protocol": 1, "route": link.state})
            hello = await link.receive()
            if hello.get("protocol") != 1:
                raise ConnectionError("Incompatible peer")
            link.peer_relay = hello["route"] == "relayed"
            if relay and link.state != "relayed":
                raise ConnectionError("No relay selected")
        return link
    except BaseException:
        if link:
            link.close()
        raise
