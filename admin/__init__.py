"""HTTPS listener independent of broadcaster and scheduler readiness."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from http.cookies import SimpleCookie
from .access import Access, COOKIE
import os
from pathlib import Path
import ssl
import subprocess
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from . import pages, routes
import re


def start(root):
    private = Path(os.getenv("YOUTV_PRIVATE", "private"))
    private.mkdir(mode=0o700, exist_ok=True)
    cert, key = private / "cert.pem", private / "key.pem"
    if not cert.exists() and not key.exists():
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec",
                        "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-days", "365", "-subj", "/CN=YouTV", "-keyout", key,
                        "-out", cert], check=True, stderr=subprocess.DEVNULL)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    host, port = os.environ["YOUTV_ADMIN"].rsplit(":", 1)
    server = ThreadingHTTPServer((host, int(port)), Handler)
    server.tls = tls
    server.root = root
    server.access = Access(private)
    Thread(target=server.serve_forever, daemon=True).start()
    return server


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        self.request = self.server.tls.wrap_socket(self.request, server_side=True,
                                                   do_handshake_on_connect=False)
        super().setup()

    def finish(self):
        try:
            super().finish()
        finally:
            self.request.close()

    def log_message(self, *args):
        # Never record request URLs or credentials.
        pass

    def respond(self, status, data, content_type="application/json", cookie=None):
        if content_type == "application/json":
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "img-src 'self' data: https://i.ytimg.com https://yt3.ggpht.com https://yt3.googleusercontent.com; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)

    def token(self):
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        return cookie.value if cookie else ""

    def do_GET(self):
        path = urlsplit(self.path).path
        access = self.server.access
        authenticated = access.authenticated(self.token())
        if path == "/":
            return self.respond(200, pages.page(authenticated, not access.path.exists()),
                                "text/html; charset=utf-8")
        if re.fullmatch(r"/static/[a-zA-Z0-9_-]+\.(css|js)", path):
            asset = Path(__file__).parent / path[1:]
            if asset.is_file():
                mime = "text/css" if path.endswith(".css") else "text/javascript"
                return self.respond(200, asset.read_bytes(), mime)
        if path == "/api/session":
            return self.respond(200, {"setup": not access.path.exists(),
                                      "authenticated": authenticated})
        self.resource({})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            restore = self.path == "/api/restore" and self.server.access.authenticated(self.token())
            if not 0 < length <= (16 if restore else 1) * 1024 * 1024:
                return self.respond(413, {"error": "Invalid request size."})
            raw = self.rfile.read(length)
            if self.headers.get("Origin") != "https://" + self.headers.get("Host", ""):
                return self.respond(403, {"error": "Same origin required."})
            if self.headers.get_content_type() != "application/json":
                return self.respond(415, {"error": "Expected JSON."})
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.respond(400, {"error": "Invalid request."})
        access = self.server.access
        if self.path == "/api/setup":
            status, data, cookie = access.create(body.get("password"))
        elif self.path == "/api/login":
            status, data, cookie = access.login(body.get("password"))
        elif self.path == "/api/logout" and access.authenticated(self.token()):
            status, data, cookie = access.logout(self.token())
        else:
            return self.resource(body)
        self.respond(status, data, cookie=cookie)

    def resource(self, body):
        if not self.server.access.authenticated(self.token()):
            return self.respond(401, {"error": "Sign in first."})
        url = urlsplit(self.path)
        try:
            result = routes.dispatch(self.server.root, self.command, url.path,
                                     parse_qs(url.query), body)
        except LookupError:
            return self.respond(404, {"error": "Unknown endpoint."})
        except ValueError as exc:
            return self.respond(400, {"error": str(exc)})
        except Exception:
            return self.respond(500, {"error": "Request failed. Check service health."})
        self.respond(200, result)
