"""Dedicated worker-only HTTPS listener. The owner UI stays loopback-only."""

import base64, ipaddress, json, ssl, subprocess, threading
from http.server import ThreadingHTTPServer


class Listener(ThreadingHTTPServer):
    def finish_request(self, request, address):
        request.settimeout(12)
        try:
            with self.ctx.wrap_socket(request, server_side=True) as secure:
                super().finish_request(secure, address)
        except (ssl.SSLError, TimeoutError, ConnectionError):
            return


def start(owner, handler, host, port, home):
    addr = ipaddress.IPv4Address(host)
    if addr.is_unspecified or addr.is_multicast:
        raise ValueError("Choose a specific interface")
    cert = home / f"runtime-{addr}.crt"
    key = cert.with_suffix(".key")
    if not cert.exists():
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "ec",
                "-pkeyopt",
                "ec_paramgen_curve:prime256v1",
                "-nodes",
                "-days",
                "365",
                "-subj",
                "/CN=Maestro Runtime",
                "-addext",
                f"subjectAltName=IP:{addr}",
                "-addext",
                "basicConstraints=critical,CA:FALSE",
                "-addext",
                "extendedKeyUsage=serverAuth",
                "-keyout",
                str(key),
                "-out",
                str(cert),
            ],
            check=True,
        )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv = Listener((str(addr), port), handler)
    srv.ctx = ctx
    srv.remote = True
    srv.store = owner.store
    owner.endpoint = f"https://{addr}:{srv.server_port}"
    owner.certificate = cert.read_text(encoding="ascii")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def invitation(owner, ticket, agent=None):
    raw = json.dumps(
        dict(
            server=owner.endpoint,
            certificate=owner.certificate,
            ticket=ticket,
            agent=agent,
        )
    ).encode()
    return "MR1." + base64.urlsafe_b64encode(raw).decode()
