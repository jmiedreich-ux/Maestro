"""Local owner console. Remote workers connect through an encrypted tunnel."""

import argparse, json, os, secrets, webbrowser, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from model import Store, token

UI = Path(__file__).with_name("ui")


class Handler(BaseHTTPRequestHandler):
    def send(self, status, content, kind="application/json"):
        data = json.dumps(content).encode() if kind == "application/json" else content
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
            "/icons.svg": ("icons.svg", "image/svg+xml"),
        }
        if self.path not in files:
            return self.send(404, {})
        file, mime = files[self.path]
        self.send(200, (UI / file).read_bytes(), mime)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 200000:
                return self.send(413, {"error": "Check request size"})
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                raise PermissionError
            key = auth[7:]
            data = json.loads(self.rfile.read(n))
            if not isinstance(data, dict):
                raise ValueError("Expected an object")
            prefix, op = self.path.rsplit("/", 1)
            if prefix == "/api" and secrets.compare_digest(
                key.encode(), self.server.owner.encode()
            ):
                key = None
            elif prefix != "/worker":
                raise PermissionError
            res = self.server.store.run(op, data, key)
            if op == "state":
                res["demo"] = self.server.demo
            self.send(200, res)
        except PermissionError:
            self.send(
                401,
                {"error": "Open the latest console link or check your pairing key."},
            )
        except (ValueError, TypeError, RecursionError) as e:
            self.send(400, {"error": str(e)[:300]})
        except Exception:
            self.log_error("Request failed")
            self.send(500, {"error": "Service error. Check the local database."})

    def log_request(self, *args):
        pass


def server(path, port=0, demo=False):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.store = Store(path)
    srv.owner = token()
    srv.demo = demo
    return srv


def examples(db):
    if db.run("state", {})["agents"]:
        return
    ids = []
    for name, role, runtime, skills in [
        ("Ada", "Leader", "Claude Code CLI", "Architecture, reviews"),
        ("Felix", "Developer", "Codex CLI", "Windows, .NET"),
        ("Kai", "Developer", "Qwen CLI", "Linux, Python"),
        ("Nora", "System administrator", "Host inventory", "Machine readiness"),
        ("Mara", "Leader", "Codex CLI", "Product design"),
    ]:
        ids.append(
            db.run("agent", dict(name=name, role=role, runtime=runtime, skills=skills))[
                "id"
            ]
        )
    for idx, (name, goal, team) in enumerate(
        [
            (
                "Orchard",
                "Compare grocery prices across stores and identify missing product matches.",
                [0, 1, 2],
            ),
            (
                "Hourglass",
                "Verify time entries across interruptions and reconnects.",
                [4, 1, 3],
            ),
            ("Studio North", "Test menu imports with real cinema layouts.", [0, 2, 3]),
            (
                "Field Notes",
                "Prepare the mobile quote workflow for field testing.",
                [4, 2],
            ),
        ]
    ):
        pid = db.run(
            "project",
            dict(
                name=name,
                goal=goal,
                lead=ids[team[0]],
                team=[ids[i] for i in team],
                start=idx < 2,
            ),
        )["id"]
        if idx == 3:
            db.run("status", dict(project=pid, status="paused"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--home", type=Path, default=Path.home() / ".maestro-workforce")
    args = ap.parse_args()
    if os.name != "nt":
        os.umask(0o077)
    srv = server(
        args.home / ("demo.db" if args.demo else "office.db"), args.port, args.demo
    )
    if args.demo:
        examples(srv.store)
    url = f"http://127.0.0.1:{srv.server_port}/#{srv.owner}"
    print("Private owner link (changes at restart)\n" + url, flush=True)
    if not args.no_browser:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
