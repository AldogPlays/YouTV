"""Observe session recovery through authenticated requests and scheduled playback."""
import json
import os
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_downloads import TransferFixture


class Recovery(TransferFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, YOUTV_PRIVATE=str(self.root / "private")))
        self.attempts = []
        self.denied = False

    def downloader(self, args, **kwargs):
        if "--flat-playlist" in args:
            if args[-1].endswith("@broken"):
                return subprocess.CompletedProcess(args, 0, '{"id":"broken12345"}')
        elif args[-1].endswith("ABCDEFGHIJK"):
            self.attempts.append("--cookies" in args)
            if not self.attempts[-1] or self.denied:
                return subprocess.CompletedProcess(args, 1, "", "Login required" if self.denied else "Sign in to watch")
        elif args[-1].endswith("broken12345"):
            return subprocess.CompletedProcess(args, 1, "", "HTTP Error 503")
        return super().downloader(args, **kwargs)

    def validate(self, action="upload", valid=True):
        cookies = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tsynthetic\n"
        result = subprocess.CompletedProcess([], int(not valid), '{"id":"WL"}', "Sign in")
        with patch("subprocess.run", return_value=result), patch("time.time", return_value=self.clock):
            status, data, _ = self.request("/api/youtube", dict(action=action, cookies=cookies), self.cookie)
        self.assertEqual(status, 200, data)
        self.assertEqual(json.loads(data)["state"], "connected" if valid else "expired")

    def test_recheck_session_after_window_and_disk_deferrals(self):
        self.generate()
        self.assertEqual(self.jobs()["failures"][0]["failure"], "sign-in required")
        settings = dict(window_start="09:00", window_end="10:00", auto_retry=False)
        self.assertEqual(self.request("/api/download-settings", settings, self.cookie)[0], 200)
        self.validate()
        self.validate("test")
        self.generate(offline=True)
        self.generate()
        job, = self.jobs()["queue"]
        self.assertEqual(job["channels"], [101, 102])
        self.assertEqual(self.attempts, [False])
        self.clock += 3600
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=0)):
            self.generate()
        self.assertEqual(self.attempts, [False])
        self.validate("test", valid=False)
        self.generate()
        self.assertEqual(self.attempts, [False])
        self.validate()
        self.generate()
        self.assertEqual(self.attempts, [False, True])
        completed, = self.jobs()["history"]
        self.assertEqual(completed["channels"], [101, 102])

    def test_denied_access_preserves_public_playback_and_unrelated_failure(self):
        self.channels[0]["sources"].extend(["https://www.youtube.com/@extra", "https://www.youtube.com/@broken"])
        self.generate()
        guide = self.data / "current/xmltv/youtv.101.xml"
        self.assertIn("A shared Episode", guide.read_text())
        public = self.data / "media/abcde123456.mp4"
        self.assertEqual(public.read_bytes(), b"episode")
        broken, = [j for j in self.jobs()["failures"] if j["video"] == "broken12345"]
        self.channels[1]["filters"] = {self.channels[1]["sources"][0]: {"exclude": ["shared"]}}
        self.clock += 60
        self.denied = True
        self.validate()
        self.generate()
        self.generate()
        self.assertEqual(self.attempts, [False, True])
        failures = {j["video"]: j for j in self.jobs()["failures"]}
        self.assertEqual(failures["broken12345"], broken)
        self.assertEqual(failures["ABCDEFGHIJK"]["failure"], "sign-in required")
        self.assertEqual(failures["ABCDEFGHIJK"]["channels"], [101])
        self.assertEqual(public.read_bytes(), b"episode")
        self.assertIn("A shared Episode", guide.read_text())
        self.denied = False
        self.validate("test")
        self.generate()
        self.assertEqual(self.attempts, [False, True, True])
        self.assertEqual(self.jobs()["failures"], [broken])
        self.assertFalse((self.data / "current/xmltv/youtv.102.xml").exists())
