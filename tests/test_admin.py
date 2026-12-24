"""Exercise an isolated HTTPS deployment through browser-visible requests."""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
from tests.fixtures import MediaTestCase
from unittest.mock import patch

import admin


class AdminServer(MediaTestCase):
    password = {"password": "long and unique password"}

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.start()

    def start(self):
        with patch.dict(os.environ, YOUTV_ADMIN="127.0.0.1:0",
                        YOUTV_PRIVATE=str(self.root / "private")):
            self.server = admin.start(self.root / "data")
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.host = f"127.0.0.1:{self.server.server_port}"

    def request(self, path, body=None, cookie="", origin=None):
        client = http.client.HTTPSConnection(self.host, timeout=5,
                                             context=ssl._create_unverified_context())
        headers = {"Cookie": cookie, "Origin": origin or f"https://{self.host}",
                   "Content-Type": "application/json"}
        with closing(client):
            client.request("GET" if body is None else "POST", path,
                           None if body is None else json.dumps(body), headers)
            response = client.getresponse()
            data = response.read().decode()
            self.assertNotIn(self.password["password"], data)
            return response.status, data, response.getheader("Set-Cookie", "")

class WebAdministration(AdminServer):
    def test_first_boot_without_lineup(self):
        status, html, _ = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("YouTV", html)
        self.assertEqual(json.loads(self.request("/api/session")[1]),
                         {"setup": True, "authenticated": False})
        self.assertEqual(self.request("/api/channels")[0], 401)

    def test_setup_is_once_only_and_same_origin(self):
        self.assertEqual(self.request("/api/setup", self.password, origin="https://other")[0], 403)
        self.assertEqual(self.request("/api/setup", {"password": "short"})[0], 400)
        status, _, cookie = self.request("/api/setup", self.password)
        self.assertEqual(status, 200)
        for flag in ("Secure", "HttpOnly", "SameSite=Strict"):
            self.assertIn(flag, cookie)
        self.assertTrue(json.loads(self.request("/api/session", cookie=cookie.split(";")[0])[1])
                        ["authenticated"])
        self.assertEqual(self.request("/api/setup", self.password)[0], 409)

    def test_login_and_logout_across_restart(self):
        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.assertEqual(json.loads(self.request("/api/session", cookie=cookie)[1]),
                         {"setup": False, "authenticated": False})
        self.assertEqual(self.request("/api/setup", self.password)[0], 409)
        self.assertEqual(self.request("/api/login", {"password": "wrong password"})[0], 401)
        status, _, cookie = self.request("/api/login", self.password)
        self.assertEqual(status, 200)
        cookie = cookie.split(";")[0]
        self.assertEqual(self.request("/api/logout", {}, cookie, "https://other")[0], 403)
        self.assertEqual(self.request("/api/logout", {}, cookie)[0], 200)
        self.assertEqual(self.request("/api/logout", {}, cookie)[0], 401)

    def test_admin_navigation_is_separate_from_jellyfin(self):
        self.assertIn("Create administrator", self.request("/")[1])
        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        html = self.request("/", cookie=cookie)[1]
        for title in ("Dashboard", "Channels", "TV Guide", "Library", "Downloads", "Settings"):
            self.assertIn(title, html)
        self.assertIn("Sign in", self.request("/")[1])
        for path in ("/channels.m3u", "/xmltv.xml", "/private/key.pem", "/../administrator"):
            self.assertEqual(self.request(path, cookie=cookie)[0], 404)

    def test_saved_lineup_is_distinct_from_published_guide(self):
        import configuration
        import youtv

        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        root = self.root / "data"
        configuration.save(root, [])

        def state():
            code, data, _ = self.request("/api/application", cookie=cookie)
            self.assertEqual(code, 200)
            return json.loads(data)["state"]

        self.assertEqual(state(), "saved")
        youtv.generate(root, [])
        self.assertEqual(state(), "applied")
        configuration.save(root, [dict(number=101, name="One", sources=[])])
        self.assertEqual(state(), "saved")
        with self.assertRaises(ValueError):
            configuration.save(root, [dict(number=0, name="Invalid", sources=[])])
        self.assertEqual(state(), "saved")

    def test_rejected_commit_preserves_last_publication(self):
        import broadcast
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread

        class RejectCommit(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(204 if self.path.startswith("/prepare/") else 503)
                self.end_headers()

        root = self.root / "data"
        broadcast.publish_lineup(root, [(dict(number=101, name="First"), {}, [])])
        original = (root / "current/lineup.json").read_text()
        with HTTPServer(("127.0.0.1", 0), RejectCommit) as service:
            Thread(target=service.serve_forever, daemon=True).start()
            address = f"127.0.0.1:{service.server_port}"
            try:
                with patch.dict(os.environ, YOUTV_BROADCASTER=address), self.assertRaises(OSError):
                    broadcast.publish_lineup(root, [])
            finally:
                service.shutdown()
        self.assertEqual((root / "current/lineup.json").read_text(), original)

    def test_unreachable_broadcaster_retains_last_publication(self):
        import configuration
        import youtv
        import socket

        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        root = self.root / "data"
        configuration.save(root, [])
        youtv.generate(root, [])
        import broadcast
        broadcast.publish_lineup(root, [(dict(number=101, name="First"), {}, [])])
        original = (root / "current/lineup.json").read_text()
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            address = f"127.0.0.1:{closed.getsockname()[1]}"
            with patch.dict(os.environ, YOUTV_BROADCASTER=address), self.assertRaises(OSError):
                youtv.generate(root, [])
        self.assertEqual((root / "current/lineup.json").read_text(), original)
        self.assertEqual(json.loads(self.request("/api/application", cookie=cookie)[1])["state"],
                         "failed")

    def test_review_volume_before_selecting_setup_preset(self):
        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        with patch("shutil.disk_usage") as volume:
            volume.return_value.free = 40 * 1024**3
            status, data, _ = self.request("/api/onboarding", cookie=cookie)
        self.assertEqual(status, 200)
        setup = json.loads(data)
        self.assertEqual(setup["location"], str(self.root / "data"))
        self.assertEqual(setup["free_bytes"], 40 * 1024**3)
        self.assertEqual(setup["step"], "storage")
        self.assertEqual(setup["channels"], [])
        self.assertEqual(setup["preferences"], {
            "global_gib": 30, "cache_gib": 10, "concurrency": 1,
            "bandwidth_mib": 5, "reserve_gib": 20})
        self.assertEqual(setup["preferences"], setup["presets"]["Conservative"])
        self.assertEqual(setup["presets"]["Balanced"], {
            "global_gib": 100, "cache_gib": 25, "concurrency": 2,
            "bandwidth_mib": 10, "reserve_gib": 20})
        self.assertEqual(setup["presets"]["Large NAS"], {
            "global_gib": 1024, "cache_gib": 100, "concurrency": 3,
            "bandwidth_mib": 0, "reserve_gib": 20})
        self.assertIn("reserve", setup["warning"])

    def test_resume_setup_with_custom_preferences_after_restart(self):
        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        values = dict(global_gib=850, cache_gib=50, concurrency=3,
                      bandwidth_mib=0, reserve_gib=12.5)
        status, data, _ = self.request("/api/onboarding", {
            "step": "youtube", "preferences": values}, cookie)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["step"], "youtube")
        self.server.shutdown()
        self.server.server_close()
        self.start()
        cookie = self.request("/api/login", self.password)[2].split(";")[0]
        state = json.loads(self.request("/api/onboarding", cookie=cookie)[1])
        self.assertEqual(state["step"], "youtube")
        self.assertEqual(state["preferences"], values)
        for change in ({"bandwidth_mib": -1}, {"reserve_gib": -1}, {"cache_gib": 0},
                       {"concurrency": 1.5}, {"global_gib": True}, {"cache_gib": "10"}):
            status, _, _ = self.request("/api/onboarding", {
                "step": "storage", "preferences": values | change}, cookie)
            self.assertEqual(status, 400)
        self.assertEqual(self.request("/api/onboarding", {"step": "oops"}, cookie)[0], 400)
        state = json.loads(self.request("/api/onboarding", cookie=cookie)[1])
        self.assertEqual(state["step"], "youtube")
        self.assertEqual(state["preferences"], values)

    def test_imported_channels_skip_creation_and_keep_budget(self):
        import configuration
        legacy = self.root / "channels.toml"
        legacy.write_text('[[channels]]\nnumber=22\nname="Music"\ncache_gib=4\nsources=[]')
        configuration.load(self.root / "data", legacy)
        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        setup = json.loads(self.request("/api/onboarding", cookie=cookie)[1])
        self.assertEqual(setup["channels"], [{"number": 22, "name": "Music", "cache_gib": 4}])
        self.request("/api/onboarding", {
            "step": "youtube", "preferences": setup["presets"]["Balanced"]}, cookie)
        with patch.dict(os.environ, YOUTV_PORT="9856"):
            setup = json.loads(self.request("/api/onboarding", {"step": "channels"}, cookie)[1])
        self.assertEqual(setup["step"], "jellyfin")
        self.assertEqual(setup["feed_port"], 9856)
        self.assertEqual(setup["channels"][0]["cache_gib"], 4)
        self.assertEqual(setup["preferences"]["cache_gib"], 25)
        self.request("/api/onboarding", {"step": "done"}, cookie)
        self.assertEqual(json.loads(self.request("/api/onboarding", cookie=cookie)[1])["step"], "done")

    def test_readiness_explains_empty_and_failed_channels(self):
        import configuration
        import subprocess
        import youtv

        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        root = self.root / "data"
        channels = [dict(number=101, name="One", sources=[]),
                    dict(number=102, name="Two", sources=["https://www.youtube.com/@two"])]
        configuration.save(root, channels)
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("yt-dlp", 120)):
            youtv.generate(root, channels)
        status, body, _ = self.request("/api/availability", cookie=cookie)
        self.assertEqual(status, 200)
        empty, failed = json.loads(body)
        self.assertEqual(empty["state"], "empty")
        self.assertIn("Source", empty["cause"])
        self.assertEqual(failed["state"], "failed")
        self.assertIn("refresh", failed["cause"])
        self.assertEqual(failed["playable"], 0)

    def test_watcher_applies_saved_changes_without_restart(self):
        import configuration
        import subprocess
        import sys
        import time

        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        root = self.root / "data"
        configuration.save(root, [])
        process = subprocess.Popen([sys.executable, str(Path(__file__).parents[1] / "src" / "youtv.py"), "--watch"],
                                   cwd=self.root)

        def wait_for_publication():
            for _ in range(40):
                state = json.loads(self.request("/api/application", cookie=cookie)[1])
                if state["state"] == "applied":
                    return
                time.sleep(.1)
            self.fail(f"Watcher left configuration {state}")

        try:
            wait_for_publication()
            configuration.save(root, [dict(number=101, name="First", sources=[])])
            wait_for_publication()
            configuration.save(root, [])
            wait_for_publication()
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_removing_published_channel_prompts_jellyfin_refresh(self):
        import broadcast
        import configuration
        import youtv

        cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        root = self.root / "data"
        configuration.save(root, [])
        broadcast.publish_lineup(root, [(dict(number=101, name="Previous"), {}, [])])
        youtv.generate(root, [])
        self.assertTrue(json.loads(self.request("/api/application", cookie=cookie)[1])["refresh"])
        youtv.generate(root, [], offline=True)
        self.assertTrue(json.loads(self.request("/api/application", cookie=cookie)[1])["refresh"])
        response = self.request("/api/application", {"acknowledge": True}, cookie)
        self.assertEqual(response[0], 200)
        self.assertFalse(json.loads(response[1])["refresh"])
