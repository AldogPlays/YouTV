"""Stage ErsatzTV Next configurations and keep existing tunes on their HLS worker."""
from contextlib import closing
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import xml.etree.ElementTree as ET


class Worker:
    def __init__(self, slot):
        self.temp = TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.key = self.folder.name
        self.last_request = time.monotonic()
        self.process = None
        self.lineup = json.loads((slot / "lineup.json").read_text())
        self.channels = self.lineup["channels"]
        # Keep active logos alive when the scheduler reuses a staging slot.
        self.logos = {}
        for channel in self.channels:
            if path := channel.get("logo"):
                if not re.fullmatch(r"/logos/[a-f0-9]{64}\.png", path):
                    raise ValueError("Unexpected logo path")
                png = (slot / path[1:]).read_bytes()
                if path != "/logos/" + hashlib.sha256(png).hexdigest() + ".png":
                    raise ValueError("Invalid staged logo")
                self.logos[path] = png
        self.configs = {c["number"]: (slot / c["number"] / "channel.json").read_bytes()
                        for c in self.channels}

    def start(self, slot):
        if not self.channels:
            return
        for number, config in self.configs.items():
            (self.folder / number).mkdir()
            (self.folder / number / "channel.json").write_bytes(config)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.lineup["server"] = dict(bind_address="127.0.0.1", port=self.port)
        self.lineup["output"] = dict(folder=str(self.folder / "hls"))
        (self.folder / "guide").symlink_to(slot / "xmltv")
        self.lineup["xmltv"] = dict(folder=str(self.folder / "guide"))
        config = self.folder / "lineup.json"
        config.write_text(json.dumps(self.lineup))
        self.process = subprocess.Popen(["/app/ersatztv", config])
        for _ in range(100):
            if self.process.poll() is not None:
                raise RuntimeError("Next exited during startup")
            try:
                with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)) as client:
                    client.request("GET", "/channels.m3u")
                    playlist = client.getresponse().read().decode()
                    client.request("GET", "/xmltv.xml")
                    guide = ET.fromstring(client.getresponse().read())
                break
            except ConnectionRefusedError:
                time.sleep(.05)
        else:
            raise RuntimeError("Next startup timed out")
        expected = []
        for channel in self.channels:
            tvg = channel["tvg_id"]
            name = channel["name"]
            number = channel["number"]
            if (f'tvg-id="{tvg}" tvg-chno="{number}" channel-number="{number}" tvg-name="{name}"'
                    not in playlist or guide.findtext(f"channel[@id='{tvg}']/display-name") != f"{number} {name}"):
                raise RuntimeError("Next skipped a Channel")
            listing = next(line for line in playlist.splitlines() if line.startswith(f'#EXTINF:0 tvg-id="{tvg}"'))
            icon = guide.find(f"channel[@id='{tvg}']/icon")
            if (f'group-title="{channel["group"]}"' not in listing
                    or (icon.get("src") if icon is not None else None) != channel.get("logo")
                    or ("logo" in channel and f'tvg-logo="{channel["logo"]}"' not in listing)):
                raise RuntimeError("Next returned incomplete branding")
            expected.extend(ET.parse(slot / "xmltv" / (tvg + ".xml")).findall("programme"))
        def listings(rows):
            return [(r.attrib, r.findtext("title")) for r in rows]
        if listings(expected) != listings(guide.findall("programme")):
            raise RuntimeError("Incomplete guide")

    def close(self):
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.temp.cleanup()


class Supervisor:
    def __init__(self, root):
        self.root = root
        self.active = None
        self.pending = None
        self.sessions = {}
        self.armed = False

    def prepare(self, slot):
        self.check()
        self.armed = False
        self.slot = slot
        marker = slot / "generation"
        self.generation = marker.read_text() if marker.exists() else None
        if self.pending:
            self.pending.close()
            self.pending = None
        candidate = Worker(slot)
        if (self.active and self.active.channels == candidate.channels
                and self.active.configs == candidate.configs
                and (not self.active.process or self.active.process.poll() is None)):
            candidate.close()
            return
        try:
            candidate.start(slot)
        except Exception:
            candidate.close()
            raise
        self.pending = candidate

    def arm(self, generation):
        if generation != self.generation or (self.slot / "generation").read_text() != generation:
            raise ValueError("Stale generation")
        if self.pending and self.pending.process and self.pending.process.poll() is not None:
            raise RuntimeError("Staged broadcaster exited")
        self.armed = True

    def check(self):
        current = self.root / "current"
        if (self.pending and self.armed and current.resolve() == self.slot
                and (not self.generation or (current / "generation").read_text() == self.generation)):
            worker = self.pending
            if worker.channels:
                (worker.folder / ".next").symlink_to(current / "xmltv")
                (worker.folder / ".next").replace(worker.folder / "guide")
            self.sessions[worker.key] = self.active = worker
            self.pending = None
        for key, worker in list(self.sessions.items()):
            if worker is not self.active and time.monotonic() - worker.last_request > 90:
                del self.sessions[key]
                worker.close()
        if self.active and self.active.process and self.active.process.poll() is not None:
            raise RuntimeError("Active broadcaster exited")


class Control(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health":
            return self.send_error(404)
        worker = service.active
        code = 204
        if worker and worker.channels:
            try:
                with closing(http.client.HTTPConnection("127.0.0.1", worker.port, timeout=1)) as client:
                    client.request("GET", "/channels.m3u")
                    with client.getresponse() as response:
                        code = 200 if response.status == 200 else 503
            except (OSError, http.client.HTTPException):
                code = 503
        self.send_response(code)
        self.end_headers()

    def do_POST(self):
        try:
            if self.path in ("/prepare/feed-a", "/prepare/feed-b"):
                service.prepare(service.root / self.path.split("/")[-1])
            elif re.fullmatch(r"/commit/[0-9a-f]{32}", self.path):
                service.arm(self.path.split("/")[-1])
            elif self.path != "/activate":
                return self.send_error(404)
            service.check()
        except Exception as exc:
            print(f"Publication failed: {exc}")
            return self.send_error(503)
        self.send_response(204)
        self.end_headers()


class Feed(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path
        active = service.active
        if active and path in active.logos:
            png = active.logos[path]
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            return self.wfile.write(png)
        host = self.headers.get("Host", "localhost")
        if not re.fullmatch(r"(?:[a-zA-Z0-9._-]+|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?", host):
            return self.send_error(400)
        if match := re.fullmatch(r"/view/([\w.-]+)(/session/.*)", path):
            worker = service.sessions.get(match[1])
            path = match[2]
        elif path in ("/channels.m3u", "/xmltv.xml") or re.fullmatch(r"/channel/\d+.m3u8", path):
            worker = service.active
        else:
            return self.send_error(404)
        if not worker or not worker.channels:
            return self.send_error(503)
        worker.last_request = time.monotonic()
        with closing(http.client.HTTPConnection("127.0.0.1", worker.port, timeout=65)) as client:
            headers = {"Host": host}
            if "Range" in self.headers:
                headers["Range"] = self.headers["Range"]
            try:
                client.request("GET", path, headers=headers)
                response = client.getresponse()
            except (OSError, http.client.HTTPException):
                return self.send_error(503)
            self.send_response(response.status)
            for field in ("Content-Type", "Content-Range", "Accept-Ranges", "Cache-Control"):
                if field in response.headers:
                    self.send_header(field, response.headers[field])
            if path.startswith("/channel/") or (worker.logos and path in ("/channels.m3u", "/xmltv.xml")):
                data = response.read()
                if path.startswith("/channel/"):
                    data = data.replace(b"/session/", f"/view/{worker.key}/session/".encode())
                else:
                    # Use the same address Jellyfin used for this request, including LAN port mappings.
                    prefix = b'tvg-logo="' if path == "/channels.m3u" else b'<icon src="'
                    data = data.replace(prefix + b"/logos/", prefix + f"http://{host}/logos/".encode())
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                if "Content-Length" in response.headers:
                    self.send_header("Content-Length", response.headers["Content-Length"])
                self.end_headers()
                shutil.copyfileobj(response, self.wfile)
            worker.last_request = time.monotonic()


if __name__ == "__main__":
    service = Supervisor(Path(sys.argv[1]).absolute())
    control = HTTPServer(("", 8411), Control)
    control.timeout = .5
    feed = ThreadingHTTPServer(("", 8409), Feed)
    Thread(target=feed.serve_forever, daemon=True).start()
    current = service.root / "current"
    if current.exists():
        service.prepare(current.resolve())
        service.armed = True
        service.check()
    while True:
        control.handle_request()
        service.check()
