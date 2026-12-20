"""Local MCP probe only. Its only method sends a one-use session value to a test socket."""
import asyncio
import json
import os
from pathlib import Path
import socket
import sys
import uuid


def serve():
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        method = request["method"]
        if method == "initialize":
            result = dict(protocolVersion=request["params"]["protocolVersion"],
                          capabilities={"tools": {}}, serverInfo=dict(name="probe", version="1"))
        elif method == "tools/list":
            result = dict(tools=[dict(name="ping", description="Check the current session",
                                      inputSchema=dict(type="object", properties={}))])
        elif method == "tools/call":
            assert request["params"]["name"] == "ping"
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.connect(os.environ["MAESTRO_TOOLS_SOCKET"])
                client.sendall(os.environ["MAESTRO_SESSION_TOKEN"].encode())
                answer = client.recv(100).decode()
            result = dict(content=[dict(type="text", text=answer)])
        else:
            result = {}
        print(json.dumps(dict(jsonrpc="2.0", id=request["id"], result=result)), flush=True)


async def check(trial):
    from .scenarios import scenario
    box = trial.box
    box.server.script = scenario
    import importlib.util
    test_package = box.root / "probe" / "v2"
    test_package.mkdir(parents=True)
    adapter = test_package / "codex.py"
    adapter.write_bytes((Path(__file__).parents[1] / "codex.py").read_bytes())
    spec = importlib.util.spec_from_file_location("v2._probe", adapter)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    trial.agent = probe.Codex(trial.agent.executable, trial.agent.log_dir, box.env)
    trial.stream = trial.agent.events()
    (test_package / "team_tools.py").write_bytes(Path(__file__).read_bytes())
    trial.spec.team_token = uuid.uuid4().hex
    trial.spec.tools_socket = str(box.root / "test.sock")
    received = []

    async def hub(reader, writer):
        token = await reader.readexactly(len(trial.spec.team_token))
        received.append(token.decode())
        writer.write(b"session confirmed")
        await writer.drain()
        writer.close()

    async with await asyncio.start_unix_server(hub, trial.spec.tools_socket):
        await trial.start()
        try:
            await trial.send("Call team tool")
            await trial.until("turn.completed")
            assert received == [trial.spec.team_token], [
                t.get("name", t["type"]) for t in box.requests[0]["tools"]]
            assert "session confirmed" in str(box.requests[-1]["input"])
            assert trial.spec.team_token not in str(box.requests)
            print("PASS team tool, session identity, no prompt")
        finally:
            await trial.agent.close()


if __name__ == "__main__":
    serve()
