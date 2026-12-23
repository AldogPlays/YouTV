"""Download activity observed over authenticated HTTPS and published listings."""
import json
from pathlib import Path
import subprocess
import time
from unittest.mock import patch

import configuration
import test_admin
import youtv


class TransferFixture(test_admin.AdminServer):
    def setUp(self):
        super().setUp()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        self.data = self.root / "data"
        self.channels = [dict(number=n, name=str(n), sources=["https://www.youtube.com/@one"])
                         for n in (101, 102)]
        configuration.save(self.data, self.channels)
        self.transfers = []
        self.duration = "3600"
        self.clock = 1800000000
        self.interrupt = False

    def jobs(self):
        status, body, _ = self.request("/api/downloads", cookie=self.cookie)
        self.assertEqual(status, 200)
        return json.loads(body)

    def downloader(self, args, **kwargs):
        episode = dict(id="ABCDEFGHIJK", title="A shared Episode", duration=3600)
        if "--flat-playlist" in args:
            if args[-1].endswith("extra"):
                episode.update(id="abcde123456", title="Waiting")
            return subprocess.CompletedProcess(args, 0, json.dumps(episode))
        self.transfers.append(args[-1])
        if self.interrupt:
            kwargs["stdout"].write("youtv 512 1024 NA 4000\n")
            kwargs["stdout"].flush()
            for _ in range(30):
                self.active = self.jobs()["queue"]
                if any(job.get("speed") for job in self.active):
                    break
                time.sleep(.05)
            raise KeyboardInterrupt
        episode.update(id=args[-1].split("=")[-1])
        path = Path(args[args.index("-o") + 1]).parent / (episode["id"] + ".mp4")
        path.write_bytes(b"episode")
        path.with_suffix(".info.json").write_text(json.dumps(episode))
        return subprocess.CompletedProcess(args, 0)

    def generate(self, offline=False):
        probe = {"format": {"duration": self.duration},
                 "streams": [{"codec_type": "audio"}, {"codec_type": "video"}]}
        with patch("subprocess.run", side_effect=self.downloader), \
             patch("subprocess.check_output", return_value=json.dumps(probe).encode()), \
             patch("time.time", return_value=self.clock):
            youtv.generate(self.data, self.channels, offline=offline)


class Downloads(TransferFixture):
    def test_shared_episode_downloaded_once_and_recorded_after_restart(self):
        self.generate()
        self.generate(offline=True)
        self.assertEqual(len(self.transfers), 1)
        job, = self.jobs()["history"]
        self.assertEqual(job["title"], "A shared Episode")
        self.assertEqual(job["channels"], [101, 102])
        self.assertEqual(job["state"], "completed")
        for number in (101, 102):
            guide = self.data / f"current/xmltv/youtv.{number}.xml"
            self.assertIn("A shared Episode", guide.read_text())

    def test_restart_recovers_shared_active_and_pending_work(self):
        self.channels[0]["sources"].append("https://www.youtube.com/@extra")
        self.interrupt = True
        with self.assertRaises(KeyboardInterrupt):
            self.generate()
        active, = [j for j in self.active if j["state"] == "active"]
        self.assertEqual(active["channels"], [101, 102])
        self.assertEqual((active["progress"], active["speed"]), (50, 4000))
        self.assertIn("pending", {j["state"] for j in self.active})
        self.interrupt = False
        self.generate(offline=True)
        self.assertFalse(list((self.data / "current/xmltv").glob("*.xml")))
        self.generate()
        self.assertEqual(self.jobs()["queue"], [])
        self.assertEqual(len(self.jobs()["history"]), 2)

    def test_failed_validation_defers_retry_and_keeps_partial_media_off_air(self):
        self.duration = "12"
        self.generate()
        failed, = self.jobs()["failures"]
        self.assertEqual(failed["failure"], "incomplete download")
        self.assertEqual(failed["retry"], self.clock + 86400)
        self.assertFalse(list((self.data / "current/xmltv").glob("*.xml")))
        self.duration = "3600"
        self.clock += 86399
        self.generate()
        self.assertEqual(len(self.transfers), 1)
        self.clock += 1
        self.generate()
        self.assertEqual(len(self.transfers), 2)
        self.assertEqual(self.jobs()["failures"], [])
        self.assertEqual(self.jobs()["history"][0]["retries"], 1)
