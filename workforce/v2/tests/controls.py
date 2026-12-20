"""Exercise two independent browser logins against browser_path's disposable office."""
import asyncio
import re
import secrets

import aiohttp


async def check(origin, room, secret):
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", origin):
        raise ValueError("The isolated loopback fixture is required.")
    base = origin + "/api/v1"
    messages = f"/conversations/{room}/messages"
    controls = f"/rooms/{room}/control"
    items = f"/rooms/{room}/items"

    def browser():
        return aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True),
                                     headers={"X-Maestro": "1", "Origin": origin})

    async def call(client, path, body=None, race=False):
        method = "GET" if body is None else "POST"
        async with client.request(method, base + path, json=body, allow_redirects=False) as response:
            if race:
                await response.read()
                return response.status
            assert response.status in (200, 201), (path, response.status)
            return await response.json()

    async def pending(client):
        return [r for r in (await call(client, "/requests"))["requests"] if r["room"] == room]

    async def send(text):
        return await call(first, messages, dict(client_id=secrets.token_hex(16), text=text))

    async with browser() as first, browser() as second, asyncio.timeout(60):
        for client in (first, second):
            await call(client, "/sessions", dict(username="tester", password=secret))
        assert not await pending(first)
        posted = await send("Approve a command from two browsers")
        while not (requests := await pending(first)):
            await asyncio.sleep(.1)
        request, = requests
        assert await pending(second) == requests
        sid, turn, data = request["session"], request["turn"], request["data"]
        assert data["method"] == "item/commandExecution/requestApproval"
        assert "approval-confirmed" in data["params"]["command"]
        body = dict(action="decide", session=sid, turn=turn, request=data["id"],
                    decision={"decision": "accept"})
        statuses = await asyncio.gather(*(call(c, controls, body, race=True) for c in (first, second)))
        assert sorted(statuses) == [200, 409], statuses
        while True:
            rows = (await call(second, messages))["messages"]
            if any(row.get("reply_to") == posted["id"] and row.get("turn_id") == turn for row in rows):
                break
            await asyncio.sleep(.1)
        assert not await pending(first) and not await pending(second)
        events = [e for e in (await call(first, items))["items"] if e["session"] == sid]
        opened, = [e for e in events if e["turn"] == turn and e["type"] == "request.opened"]
        closed, = [e for e in events if e["seq"] > opened["seq"] and e["type"] == "request.closed"
                   and e["data"]["id"] == data["id"]]
        assert closed["data"]["decision"] == body["decision"]
        command, = [e for e in events if e["turn"] == turn and e["type"] == "item.completed"
                    and e["data"]["kind"] == "command"]
        assert command["data"]["exit"] == 0
        print("PASS two authenticated browsers, one approval, one conflict, one command")

        async with first.ws_connect(base + "/stream") as ws:
            await ws.send_json(dict(open=[room], after={sid: events[-1]["seq"]}))
            posted = await send("Stream a command")
            running = None
            while True:
                batch = (await ws.receive_json())["stream"]
                for event in batch:
                    if event["session"] != sid:
                        continue
                    if event["type"] == "turn.started" and posted["id"] in event["data"]["message_ids"]:
                        running = event["turn"]
                    if running and event["turn"] == running and event["type"] == "output.delta":
                        break
                else:
                    continue
                break
            assert await call(second, controls, dict(action="stop", session=sid, turn=turn), race=True) == 409
            await call(second, controls, dict(action="stop", session=sid, turn=running))
            while True:
                rows = (await call(first, messages))["messages"]
                original, = [row for row in rows if row["id"] == posted["id"]]
                if original.get("status") == "cancelled":
                    break
                assert original.get("status") not in ("answered", "failed"), original.get("status")
                await asyncio.sleep(.1)
            assert not any(row.get("reply_to") == posted["id"] for row in rows)
            saved = (await call(second, items))["items"]
            assert [e["type"] for e in saved if e["session"] == sid and e["turn"] == running
                    and e["type"] in ("turn.completed", "turn.failed", "turn.stopped")] == ["turn.stopped"]
            print("PASS second browser stops a streaming command, cancelled state and durable stop")
