"""Exercise YouTube credentials through the administrator and downloader."""
import json
import os
from pathlib import Path
import subprocess
from tests.test_downloads import SimulatedTransfer
from unittest.mock import patch

from tests import test_admin
import youtv


class YouTubeSession(test_admin.AdminServer):
    endpoint = "/api/youtube"
    cookies = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2000000000\tSID\tsecret-a\n"

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, YOUTV_PRIVATE=str(self.root / "private")))
        self.login = self.request("/api/setup", self.password)[2].split(";")[0]
        self.valid = "secret-a"
        self.enterContext(patch("subprocess.run", side_effect=self.youtube))

    def youtube(self, args, **kwargs):
        jar = Path(args[args.index("--cookies") + 1])
        self.assertFalse(jar.is_relative_to(self.root / "data"))
        self.assertEqual(jar.stat().st_mode & 0o077, 0)
        self.assertNotIn("secret-", str(args))
        self.assertNotIn("secret-other", jar.read_text())
        if self.valid in jar.read_text():
            return subprocess.CompletedProcess(args, 0, '{"id":"WL", "entries":[]}', "")
        return subprocess.CompletedProcess(args, 1, "", "Sign in " + jar.read_text())

    def session(self, body=None, expected=200):
        status, data, _ = self.request(self.endpoint, body, self.login)
        self.assertEqual(status, expected, data)
        self.assertNotIn("secret-", data)
        return json.loads(data)

    def test_upload_with_python_311_temporary_files(self):
        import tempfile
        temporary = tempfile.NamedTemporaryFile

        def legacy(*, mode, dir, delete=True):
            return temporary(mode=mode, dir=dir, delete=delete)

        with patch("tempfile.NamedTemporaryFile", legacy):
            self.assertEqual(self.session({"action": "upload", "cookies": self.cookies})["state"], "connected")

    def test_admin_can_connect_and_check_status(self):
        upload = {"action": "upload", "cookies": self.cookies}
        self.assertEqual(self.request(self.endpoint, upload)[0], 401)
        self.assertEqual(self.session()["state"], "disconnected")
        result = self.session(upload)
        self.assertEqual(result["state"], "connected")
        self.assertGreater(result["checked"], 0)
        self.assertEqual(self.session(), result)

    def test_rejects_invalid_or_unrelated_cookies_without_losing_working_session(self):
        first = self.session({"action": "upload", "cookies": self.cookies})
        for invalid in [None, "secret-a", self.cookies.replace(".youtube.com", ".notyoutube.com"),
                        self.cookies.replace("2000000000", "invalid"),
                        self.cookies.replace("secret-a", "secret-revoked")]:
            self.session({"action": "upload", "cookies": invalid}, 400)
            self.assertEqual(self.session(), first)

    def test_revocation_replacement_and_disconnect(self):
        self.session({"action": "upload", "cookies": self.cookies})
        self.valid = "secret-b"
        self.assertEqual(self.session({"action": "test"})["state"], "expired")
        self.assertEqual(self.session()["state"], "expired")
        self.session({"action": "upload", "cookies": self.cookies.replace("secret-a", "secret-b")})
        self.assertEqual(self.session({"action": "test"})["state"], "connected")
        self.session({"action": "disconnect"})
        self.assertEqual(self.session(), {"state": "disconnected", "checked": None})
        self.session({"action": "test"}, 400)

    def advance(self, now):
        with patch("time.time", return_value=now):
            youtv.generate(self.root / "data", [])
        return self.session()

    def test_renewal_persists_after_restart(self):
        first = self.session({"action": "upload", "cookies": self.cookies})
        now = first["checked"] + 6 * 3600

        def renew(args, **kwargs):
            result = self.youtube(args)
            jar = Path(args[args.index("--cookies") + 1])
            jar.write_text(self.cookies.replace("secret-a", "secret-b")
                           + ".google.com\tTRUE\t/\tTRUE\t0\tNID\tsecret-other\n")
            return result

        with patch("subprocess.run", side_effect=renew):
            current = self.advance(now)
        self.assertEqual(current["checked"], now)
        self.assertEqual(current["maintenance"], "active")
        self.valid = "secret-b"
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.login = self.request("/api/login", self.password)[2].split(";")[0]
        self.assertEqual(self.advance(now + 60), current)
        self.assertEqual(self.advance(now + 6 * 3600)["state"], "connected")

    def test_outage_backs_off_without_losing_the_verified_session(self):
        first = self.session({"action": "upload", "cookies": self.cookies})
        now = first["checked"] + 6 * 3600
        outage = subprocess.CompletedProcess([], 1, "", "HTTP Error 503 secret-a")
        with patch("subprocess.run", return_value=outage) as checks:
            waiting = self.advance(now)
            self.assertEqual(waiting["maintenance"], "retrying")
            self.assertEqual(waiting["checked"], first["checked"])
            self.assertEqual(self.advance(now + 3599), waiting)
            self.assertEqual(checks.call_count, 1)
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired([], 30)):
            self.assertEqual(self.advance(now + 3600)["maintenance"], "retrying")
        self.assertEqual(self.advance(now + 7200)["maintenance"], "active")

    def test_revocation_stops_checks_until_replacement(self):
        first = self.session({"action": "upload", "cookies": self.cookies})
        self.valid = "secret-b"
        now = first["checked"] + 6 * 3600
        expired = self.advance(now)
        self.assertEqual(expired["state"], "expired")
        self.assertEqual(expired["maintenance"], "stopped")
        with patch("subprocess.run") as checks:
            self.assertEqual(self.advance(now + 86400), expired)
            checks.assert_not_called()
        replacement = self.cookies.replace("secret-a", "secret-b")
        self.session({"action": "upload", "cookies": replacement})
        self.assertEqual(self.advance(now + 86400)["maintenance"], "active")
        self.session({"action": "disconnect"})
        with patch("subprocess.run") as checks:
            self.assertEqual(self.advance(now + 172800)["state"], "disconnected")
            checks.assert_not_called()

    def test_unreadable_private_volume_does_not_interrupt_public_service(self):
        with patch.dict(os.environ, YOUTV_PRIVATE=os.devnull):
            youtv.generate(self.root / "data", [])
            self.assertTrue((self.root / "data/current/lineup.json").is_file())

    def test_public_and_authorized_playout(self):
        root = self.root / "data"
        probe = {"format": {"duration": "3600"},
                 "streams": [{"codec_type": "audio"}, {"codec_type": "video"}]}

        def download(args, **kwargs):
            if "--flat-playlist" in args:
                self.assertNotIn("--cookies", args)
                return subprocess.CompletedProcess(args, 0, json.dumps({"id": args[-1].split("@")[-1]}))
            if video == "restricted1":
                if "--cookies" not in args or self.youtube(args).returncode:
                    return subprocess.CompletedProcess(args, 1, "", "Sign in to confirm your age")
            else:
                self.assertNotIn("--cookies", args)
            path = Path(args[args.index("-o") + 1]).parent / (video + ".mp4")
            path.write_bytes(b"episode")
            path.with_suffix(".info.json").write_text(json.dumps({"id": video}))
            return subprocess.CompletedProcess(args, 0)

        channels = []
        for number, video in enumerate(["publicone01", "restricted1", "publictwo02"], 1):
            if number == 2:
                self.session({"action": "upload", "cookies": self.cookies})
            if number == 3:
                self.valid = "revoked"
                self.session({"action": "test"})
            channels.append(dict(number=number, name=video, sources=["https://www.youtube.com/@" + video]))
            with patch("subprocess.Popen", SimulatedTransfer), patch("subprocess.run", side_effect=download), \
                 patch("subprocess.check_output", return_value=json.dumps(probe).encode()):
                youtv.generate(root, channels, fetch=True, offline=False)
            lineup = json.loads((root / "current/lineup.json").read_text())
            self.assertEqual(len(lineup["channels"]), number)
            self.assertEqual((root / "media" / (video + ".mp4")).read_bytes(), b"episode")
