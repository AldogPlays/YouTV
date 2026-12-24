"""Incidents observed by the administrator over HTTPS."""
import json
import os
import time
from unittest.mock import patch

from tests.test_downloads import TransferFixture


class Notifications(TransferFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, YOUTV_PRIVATE=str(self.root / "private")))

    def centre(self, body=None, expected=200):
        status, data, _ = self.request("/api/notifications", body, self.cookie)
        self.assertEqual(status, expected, data)
        self.assertNotIn("secret-", data)
        return json.loads(data)

    def test_outages_and_recovery(self):
        self.assertEqual(self.request("/api/notifications")[0], 401)
        self.generate()
        with patch.dict(os.environ, YOUTV_BROADCASTER="127.0.0.1:0"), \
             patch("time.time", return_value=time.time() + 7300):
            active = self.centre()["active"]
            self.assertIn("stalled", active["scheduler"]["message"])
            self.assertIn("offline", active["broadcaster"]["message"])
        self.generate(offline=True)
        result = self.centre()
        for key in ("scheduler", "broadcaster"):
            self.assertNotIn(key, result["active"])
            self.assertIn(key, [row["key"] for row in result["resolved"]])

    def test_low_content_disk_and_repeated_failures(self):
        from types import SimpleNamespace
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=1)):
            self.assertIn("reserve", self.centre()["active"]["disk"]["message"])
        self.duration = "12"
        self.generate()
        active = self.centre()["active"]
        self.assertNotIn("disk", active)
        self.assertIn("101", active["content-101"]["message"])
        self.assertNotIn("downloads", active)
        self.clock += 86400
        self.generate()
        self.assertIn("102", self.centre()["active"]["downloads"]["message"])
        self.duration = "3600"
        self.clock += 86400
        self.generate()
        self.assertNotIn("downloads", self.centre()["active"])
        self.request("/api/download-settings", {"target_hours": 1}, self.cookie)
        self.assertNotIn("content-101", self.centre()["active"])

    def test_only_conclusive_expiration_prompts_replacement(self):
        import subprocess
        from tests.test_youtube_session import YouTubeSession
        def validate(action, code, error):
            response = subprocess.CompletedProcess([], code, '{"id":"WL","entries":[]}', error)
            with patch("subprocess.run", return_value=response):
                body = {"action": action, "cookies": YouTubeSession.cookies}
                self.assertEqual(self.request("/api/youtube", body, self.cookie)[0], 200)
            return self.centre()["active"]

        validate("upload", 0, "")
        self.assertNotIn("youtube", validate("test", 1, "HTTP Error 503 secret-a"))
        expired = validate("test", 1, "Sign in secret-a")
        self.assertIn("cookies.txt", expired["youtube"]["message"])
        self.assertNotIn("youtube", validate("upload", 0, ""))

    def test_discord_is_optional_and_reports_delivery_failure_without_leaking_credentials(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        logs = StringIO()
        hook = "https://discord.com/api/webhooks/123/secret-token"
        with patch("admin.notifications.HTTPSConnection") as client, \
             redirect_stdout(logs), redirect_stderr(logs):
            connection = client.return_value
            self.assertFalse(self.centre({"action": "check"})["enabled"])
            self.centre({"action": "connect", "webhook": hook.replace("discord.com", "example.org")}, 400)
            client.assert_not_called()
            connection.request.side_effect = OSError(hook)
            failed = self.centre({"action": "connect", "webhook": hook})
            self.assertTrue(failed["delivery_failed"])
            self.generate()
            self.assertIn("A shared Episode", (self.data / "current/xmltv/youtv.101.xml").read_text())
            connection.request.side_effect = None
            connection.getresponse.return_value.status = 204
            self.assertFalse(self.centre({"action": "check"})["delivery_failed"])
            self.assertIn("Channel 101", connection.request.call_args.args[2])
            self.centre({"action": "check"})
            self.assertEqual(connection.request.call_count, 2)
            self.request("/api/download-settings", {"target_hours": 1}, self.cookie)
            self.centre({"action": "check"})
            self.assertIn("Resolved", connection.request.call_args.args[2])
            self.assertFalse(self.centre({"action": "disconnect"})["enabled"])
            self.request("/api/download-settings", {"target_hours": 24}, self.cookie)
            self.centre({"action": "check"})
            self.assertEqual(connection.request.call_count, 3)
        self.assertNotIn("secret-", logs.getvalue())
        for path in self.data.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"secret-token", path.read_bytes())

    def test_long_gap_is_reported_even_if_restart_already_republished(self):
        self.generate()
        with patch("time.time", return_value=time.time() - 8000):
            self.centre({"action": "check"})
        self.generate(offline=True)
        result = self.centre({"action": "check"})
        self.assertNotIn("scheduler", result["active"])
        self.assertIn("monitoring gap", result["resolved"][0]["message"])
