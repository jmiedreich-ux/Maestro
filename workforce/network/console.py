"""The only browser listener is on the paired console's loopback interface."""

import asyncio
import secrets
from pathlib import Path

from aiohttp import web

from . import phone

HERE = Path(__file__).resolve().parent
UI = HERE.parent / "ui"
POLICY = "default-src 'self'; connect-src 'self' {socket}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"


def application(node, port, mobile=None):
    if node.device["role"] != "console":
        raise PermissionError("This device is not a console")
    host = mobile.host if mobile else f"127.0.0.1:{port}"
    origin = ("https://" if mobile else "http://") + host
    socket = ("wss://" if mobile else "ws://") + host
    cookie = "maestro_" + node.device["peer"][:12]
    if mobile:
        cookie = "__Host-" + cookie
    watchers = set()

    @web.middleware
    async def guard(req, handler):
        if mobile:
            if (
                req.remote != "127.0.0.1"
                or not mobile.current()
                or req.headers.getall("Tailscale-User-Login", []) != [mobile.login]
            ):
                raise web.HTTPForbidden()
        if req.headers.getall("Host", []) != [host]:
            raise web.HTTPForbidden()
        if req.method not in ("GET", "HEAD") or req.path in ("/api/v1/live", "/api/v1/stream"):
            if req.headers.getall("Origin", []) != [origin]:
                raise web.HTTPForbidden()
        if (
            req.path.startswith("/api/")
            and req.path not in ("/api/v1/live", "/api/v1/stream")
            and req.headers.get("X-Maestro") != "1"
        ):
            raise web.HTTPForbidden()
        if not node.online.is_set():
            if req.path.startswith("/api/"):
                return web.json_response({"error": "Peer offline"}, status=503)
            return web.Response(
                text="Waiting for the paired Maestro server. This page will retry.",
                status=503,
                headers={"Refresh": "4", "Cache-Control": "no-store"},
            )
        try:
            res = await handler(req)
        except (ValueError, TimeoutError, ConnectionError):
            res = web.json_response(
                {"error": "Connection interrupted. Verify the result before retrying."},
                status=503,
            )
        if not res.prepared:
            res.headers.update(
                {
                    "Cache-Control": "no-store",
                    "Referrer-Policy": "no-referrer",
                    "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": POLICY.format(socket=socket),
                }
            )
        return res

    async def call(req, path, method="GET", data=None):
        return await node.request(
            dict(
                method=method,
                path=path,
                data=data or {},
                token=req.cookies.get(cookie, ""),
            )
        )

    async def gateway(req):
        data = await req.json() if req.can_read_body else {}
        if req.method == "GET" and req.query:
            data = dict(req.query)
        result = await call(req, req.path, req.method, data)
        status = result["status"]
        content = result["body"]
        if isinstance(content, dict) and "detail" in content and status >= 400:
            content = {"error": content["detail"]}
        if req.path == "/api/v1/sessions" and status == 200:
            res = web.json_response({"authenticated": True})
            res.set_cookie(
                cookie,
                content["token"],
                path="/",
                max_age=43200,
                httponly=True,
                secure=bool(mobile),
                samesite="Strict",
            )
        else:
            res = web.json_response(content, status=status)
        if (
            status == 401
            or req.path == "/api/v1/sessions/current"
            and req.method == "DELETE"
        ):
            res.set_cookie(
                cookie,
                "",
                path="/",
                max_age=0,
                secure=bool(mobile),
                httponly=True,
                samesite="Strict",
            )
        return res

    previous = node.change

    def notify():
        previous()
        for evt in list(watchers):
            evt.set()

    node.change = notify

    async def live(req):
        if (await call(req, "/api/v1/session"))["status"] != 200:
            raise web.HTTPUnauthorized()
        sock = web.WebSocketResponse(heartbeat=15, max_msg_size=100)
        await sock.prepare(req)
        evt = asyncio.Event()
        watchers.add(evt)

        async def reader():
            async for _ in sock:
                break
            evt.set()

        task = asyncio.create_task(reader())
        try:
            while not sock.closed:
                try:
                    await asyncio.wait_for(evt.wait(), 20)
                except TimeoutError:
                    pass
                if (
                    task.done()
                    or not node.online.is_set()
                    or (mobile and not mobile.current())
                ):
                    break
                if (await call(req, "/api/v1/session"))["status"] != 200:
                    break
                if evt.is_set():
                    evt.clear()
                    await sock.send_str("changed")
        except (ConnectionError, TimeoutError, ValueError):
            pass
        finally:
            watchers.discard(evt)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await sock.close()
        return sock

    subscriptions = {}
    previous_stream = getattr(node, "stream", None)

    def forward(frame):
        if previous_stream:
            previous_stream(frame)
        q = subscriptions.get(frame.get("subscription"))
        if q is not None:
            if q.full():
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)  # reconnect and replay from the browser cursor
            else:
                q.put_nowait(frame["stream"])

    node.stream = forward

    async def stream(req):
        if (await call(req, "/api/v1/session"))["status"] != 200:
            raise web.HTTPUnauthorized()
        sock = web.WebSocketResponse(heartbeat=15, max_msg_size=65536)
        await sock.prepare(req)
        key = secrets.token_hex(16)
        q = subscriptions[key] = asyncio.Queue(128)

        async def subscribe(rooms, after):
            return await call(req, "/api/v1/subscribe", "POST",
                              dict(subscription=key, open=rooms, after=after))

        async def reader():
            async for message in sock:
                if message.type != web.WSMsgType.TEXT:
                    return
                body = message.json()
                if (await subscribe(body["open"], body.get("after", {})))["status"] != 200:
                    return

        task = asyncio.create_task(reader())
        try:
            while not task.done() and node.online.is_set() and (not mobile or mobile.current()):
                take = asyncio.create_task(q.get())
                done, _ = await asyncio.wait([take, task], timeout=15, return_when=asyncio.FIRST_COMPLETED)
                if take not in done:
                    take.cancel()
                    if (await call(req, "/api/v1/session"))["status"] != 200:
                        break
                elif take.result() is None:
                    break
                else:
                    await sock.send_json({"stream": take.result()})
        finally:
            subscriptions.pop(key, None)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if node.online.is_set():
                try:
                    await subscribe([], {})
                except (TimeoutError, ConnectionError, ValueError):
                    pass
            await sock.close()
        return sock

    async def asset(req):
        if req.path == "/":
            authenticated = (await call(req, "/api/v1/session"))["status"] == 200
            if not authenticated:
                return web.Response(
                    text=(HERE / "login.html").read_text(encoding="utf-8"),
                    content_type="text/html",
                )
            index = (
                (UI / "index.html")
                .read_text(encoding="utf-8")
                .replace(
                    "</head>",
                    '<link rel="stylesheet" href="/talk.css"><link rel="stylesheet" href="/session.css"><link rel="stylesheet" href="/review.css"><link rel="stylesheet" href="/settings.css"><link rel="stylesheet" href="/work.css"><link rel="stylesheet" href="/desk.css"><link rel="stylesheet" href="/guidance.css"><link rel="stylesheet" href="/workspace.css"><link rel="manifest" href="/manifest.webmanifest"></head>',
                )
                .replace(
                    '<script src="/app.js">',
                    '<script src="/network.js"></script><script src="/operations.js"></script><script src="/reading.js"></script><script src="/session.js"></script><script src="/talk.js"></script><script src="/library.js"></script><script src="/github.js"></script><script src="/review.js"></script><script src="/settings.js"></script><script src="/writing.js"></script><script src="/guidance.js"></script><script src="/desk.js"></script><script src="/work.js"></script><script src="/workspace.js"></script><script src="/app.js">',
                )
            )
            return web.Response(text=index, content_type="text/html")
        if req.path=="/manifest.webmanifest":
            return web.json_response(dict(name="Maestro",short_name="Maestro",start_url="/",scope="/",display="standalone",
                background_color="#19191c",theme_color="#19191c"),content_type="application/manifest+json")
        if req.path=="/maestro-sw.js":
            return web.Response(body=(HERE/"maestro-sw.js").read_bytes(),content_type="application/javascript")
        name = req.path[1:]
        if name in ("session.js", "session.css"):
            if (await call(req, "/api/v1/session"))["status"] != 200:
                raise web.HTTPUnauthorized()
            return web.Response(body=(HERE.parent / "v2" / "ui" / name).read_bytes(),
                                content_type="application/javascript" if name.endswith(".js") else "text/css")
        if name not in {
            "login.js",
            "login.css",
            "network.js",
            "operations.js",
            "settings.js",
            "desk.js", "guidance.js", "guidance.css", "workspace.css", "workspace.js",
            "settings.css",
            "desk.css",
            "work.js",
            "writing.js",
            "work.css",
            "reading.js",
            "talk.js",
            "library.js",
            "github.js",
            "review.js",
            "review.css",
            "talk.css",
            "app.js",
            "style.css",
            "icons.svg",
        }:
            raise web.HTTPNotFound()
        if (
            name
            in (
                "app.js",
                "network.js",
                "operations.js",
                "settings.js",
                "desk.js", "guidance.js", "guidance.css", "workspace.css", "workspace.js",
                "settings.css",
                "desk.css",
                "work.js",
                "writing.js",
                "work.css",
                "reading.js",
                "talk.js",
                "library.js",
                "github.js",
                "review.js",
            )
            and (await call(req, "/api/v1/session"))["status"] != 200
        ):
            raise web.HTTPUnauthorized()
        src = (
            HERE
            if name
            in (
                "network.js",
                "operations.js",
                "settings.js",
                "desk.js", "guidance.js", "guidance.css", "workspace.css", "workspace.js",
                "settings.css",
                "desk.css",
                "work.js",
                "writing.js",
                "work.css",
                "login.js",
                "login.css",
                "reading.js",
                "talk.js",
                "talk.css",
                "library.js",
                "github.js",
                "review.js",
                "review.css",
            )
            else UI
        )
        return web.Response(
            body=(src / name).read_bytes(),
            content_type={
                "css": "text/css",
                "js": "text/javascript",
                "svg": "image/svg+xml",
            }[name.split(".")[-1]],
        )

    app = web.Application(middlewares=[guard], client_max_size=180000)
    app.router.add_get("/api/v1/live", live)
    app.router.add_get("/api/v1/stream", stream)
    app.router.add_route("*", "/api/v1/{path:.*}", gateway)
    app.router.add_get("/{name:.*}", asset)
    return app


async def listen_phone(node, home):
    mobile = phone.load(home)
    if not mobile:
        return None
    runner = web.AppRunner(
        application(node, phone.PORT, mobile), access_log=None, shutdown_timeout=2
    )
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", phone.PORT).start()
    except BaseException:
        await runner.cleanup()
        raise
    print("Phone bookmark  https://" + mobile.host + "/", flush=True)
    return runner
