"""Exercise YouTube credentials through the administrator and downloader."""
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import test_admin


class YouTubeSession(unittest.TestCase):
    password = test_admin.WebAdministration.password
    start = test_admin.WebAdministration.start
    request = test_admin.WebAdministration.request
    endpoint = "/api/youtube"
    cookies = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2000000000\tSID\tsecret-a\n"

    def setUp(self):
        test_admin.WebAdministration.setUp(self)
        self.enterContext(patch.dict(os.environ, YOUTV_PRIVATE=str(self.root / "private")))
        self.login = self.request("/api/setup", self.password)[2].split(";")[0]
        self.valid = "secret-a"
        self.enterContext(patch("subprocess.run", side_effect=self.youtube))

    def youtube(self, args, **kwargs):
        jar = Path(args[args.index("--cookies") + 1])
        self.assertFalse(jar.is_relative_to(self.root / "data"))
        self.assertEqual(jar.stat().st_mode & 0o077, 0)
        self.assertNotIn("secret-", str(args))
        if self.valid in jar.read_text():
            return subprocess.CompletedProcess(args, 0, '{"id":"WL", "entries":[]}', "")
        return subprocess.CompletedProcess(args, 1, "", "Sign in " + jar.read_text())

    def session(self, body=None, expected=200):
        status, data, _ = self.request(self.endpoint, body, self.login)
        self.assertEqual(status, expected, data)
        self.assertNotIn("secret-", data)
        return json.loads(data)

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

    def test_public_and_authorized_playout(self):
        import youtv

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
            with patch("subprocess.run", side_effect=download), \
                 patch("subprocess.check_output", return_value=json.dumps(probe).encode()):
                youtv.generate(root, channels, fetch=True, offline=False)
            lineup = json.loads((root / "current/lineup.json").read_text())
            self.assertEqual(len(lineup["channels"]), number)
            self.assertEqual((root / "media" / (video + ".mp4")).read_bytes(), b"episode")
