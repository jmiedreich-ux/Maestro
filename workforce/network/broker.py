"""Small signaling appliance. Do not deploy this listener as a public HTTP endpoint."""

import argparse
import asyncio
import re

from aiohttp import WSMsgType, web


def application():
    waiting = {}

    async def join(req):
        if len(waiting) >= 1024:
            raise web.HTTPServiceUnavailable
        sock = web.WebSocketResponse(max_msg_size=128 * 1024, heartbeat=30)
        await sock.prepare(req)
        slot = None
        try:
            hello = await asyncio.wait_for(sock.receive_json(), 5)
            side, room = hello["side"], hello["room"]
            if side not in ("node", "hub") or not re.fullmatch("[a-f0-9]{64}", room):
                return sock
            slot = (room, side)
            other = (room, "hub" if side == "node" else "node")
            if slot in waiting:
                return sock
            waiting[slot] = sock
            partner = waiting.get(other)
            if partner is not None:
                await partner.send_str("ready")
                await sock.send_str("ready")
            count = 0
            async for packet in sock:
                dst = waiting.get(other)
                count += 1
                if not dst or packet.type != WSMsgType.BINARY or count > 2:
                    break
                await dst.send_bytes(packet.data)
        except (TimeoutError, ValueError, TypeError, KeyError, ConnectionError):
            pass
        finally:
            if slot and waiting.get(slot) is sock:
                waiting.pop(slot, None)
                dst = waiting.get(other)
                if dst:
                    await dst.close()
            await sock.close()
        return sock

    app = web.Application()
    app.router.add_get("/signal", join)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8790)
    args = parser.parse_args()
    web.run_app(application(), host="127.0.0.1", port=args.port, access_log=None)
