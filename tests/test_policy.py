"""Download preferences through HTTPS and simulated scheduler cycles."""
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import patch
from tests.test_downloads import TransferFixture


class Policy(TransferFixture):
    def settings(self, changes=None, expected=200):
        status, body, _ = self.request("/api/download-settings", changes, self.cookie)
        self.assertEqual(status, expected, body)
        return json.loads(body)

    def test_edit_restart_and_reject_invalid_changes(self):
        defaults = self.settings()
        self.assertEqual(defaults, dict(concurrency=1, bandwidth_mib=5, quality=1080,
            scan_hours=12, target_hours=24, auto_retry=True, window_start="", window_end=""))
        saved = self.settings(dict(quality=720, bandwidth_mib=0, concurrency=2,
                                   window_start="22:00", window_end="05:30"))
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        self.assertEqual(self.settings(), saved)
        self.assertEqual(saved["quality"], 720)
        for change in [dict(concurrency=0), dict(bandwidth_mib=-1), dict(scan_hours=False),
                       dict(quality=1200), dict(auto_retry=1), dict(window_end="24:01"),
                       dict(window_start=""), dict(window_start="05:30"), dict(step="done")]:
            self.settings(change, 400)
        self.assertEqual(self.settings(), saved)

    def test_overnight_window_and_source_cadence(self):
        self.settings(dict(window_start="23:00", window_end="08:00", scan_hours=2))
        self.generate()  # 08:00 UTC
        self.assertFalse(self.transfers)
        self.assertEqual(self.jobs()["sources"][0]["next"], self.clock + 7200)
        self.clock += 7199
        self.generate()
        self.assertEqual(len(self.scans), 1)
        self.clock += 1
        self.generate()
        self.assertEqual(len(self.scans), 2)
        self.clock += 13 * 3600
        self.generate()  # 23:00
        self.assertEqual(len(self.transfers), 1)
        self.clock += 2 * 3600
        self.channels[1]["sources"].append("https://www.youtube.com/@extra")
        self.generate()  # 01:00
        self.assertEqual(len(self.transfers), 2)

    def test_manual_retry_outside_automatic_policy(self):
        self.settings(dict(auto_retry=False))
        self.duration = "11"
        self.generate()
        job, = self.jobs()["failures"]
        self.assertIsNone(job["retry"])
        self.duration = "3600"
        self.clock += 86401
        self.generate()
        self.assertEqual(len(self.transfers), 1)
        status, _, _ = self.request("/api/downloads", dict(id=job["id"], action="retry"), self.cookie)
        self.assertEqual(status, 200)
        self.generate()
        self.assertEqual(self.jobs()["history"][0]["retries"], 1)

    def test_concurrent_preset_shares_rate_and_caps_quality(self):
        cookie = self.cookie
        _, body, _ = self.request("/api/onboarding", cookie=cookie)
        preset = json.loads(body)["presets"]["Balanced"]
        self.request("/api/onboarding", dict(step="done", preferences=preset), cookie)
        self.settings(dict(quality=720))
        self.channels[1]["sources"] = ["https://www.youtube.com/@extra"]
        running = {}
        download = self.downloader

        def overlap(args, **kwargs):
            if "--flat-playlist" not in args:
                if args[-1] not in running:
                    running[args[-1]] = args
                    raise subprocess.TimeoutExpired(args, .25)
                self.assertEqual(len(running), 2)
            return download(args, **kwargs)

        self.downloader = overlap
        self.generate()
        self.assertEqual(len(self.jobs()["history"]), 2)
        for command in running.values():
            self.assertEqual(command[command.index("--limit-rate") + 1], "5242880")
            for option in command[command.index("-f") + 1].split("/"):
                self.assertIn("height<=720", option)

    def test_global_priority_and_unlimited_under_disk_pressure(self):
        self.channels[1]["sources"] = ["https://www.youtube.com/@extra"]
        self.settings(dict(concurrency=2, bandwidth_mib=0, window_start="10:00", window_end="12:00"))
        self.generate()
        job = next(j for j in self.jobs()["queue"] if j["channels"] == [102])
        status, _, _ = self.request("/api/downloads", dict(id=job["id"], action="prioritize"), self.cookie)
        self.assertEqual(status, 200)
        self.clock += 7200
        download = self.downloader

        def constrained(args, **kwargs):
            if "--flat-playlist" not in args:
                self.assertNotIn("--limit-rate", args)
                self.assertEqual(sum(j["state"] == "active" for j in self.jobs()["queue"]), 1)
            return download(args, **kwargs)

        self.downloader = constrained
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=24 * 1024**3)):
            self.generate()
        self.assertEqual(len(self.transfers), 2)
        self.assertTrue(self.transfers[0].endswith(job["video"]))

    def test_manual_failure_does_not_block_other_episodes(self):
        self.settings(dict(auto_retry=False))
        self.duration = "11"
        self.generate()
        self.clock += 86401
        self.duration = "3600"
        download = self.downloader

        def more_episodes(args, **kwargs):
            if "--flat-playlist" in args:
                entries = [dict(id="ABCDEFGHIJK"), dict(id="abcde123456")]
                return subprocess.CompletedProcess(args, 0, json.dumps(dict(entries=entries)))
            return download(args, **kwargs)

        self.downloader = more_episodes
        self.generate()
        self.assertEqual([j["video"] for j in self.jobs()["history"]], ["abcde123456"])
