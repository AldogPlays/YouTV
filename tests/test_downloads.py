"""Download activity observed over authenticated HTTPS and published listings."""
from concurrent.futures import ThreadPoolExecutor
import os
import sys
import json
from pathlib import Path
import subprocess
import time
from unittest.mock import patch

import configuration
from tests import test_admin
import youtv


class SimulatedTransfer:
    """Expose a subprocess.run test double through the Popen interface."""
    def __init__(self, args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.returncode = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def poll(self):
        return self.returncode

    def communicate(self, timeout):
        self.returncode = 1
        result = subprocess.run(self.args, **self.kwargs)
        self.returncode = result.returncode
        return None, result.stderr


class TransferFixture(test_admin.AdminServer):
    def setUp(self):
        super().setUp()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        self.data = self.root / "data"
        self.channels = [dict(number=n, name=str(n), sources=["https://www.youtube.com/@one"])
                         for n in (101, 102)]
        configuration.save(self.data, self.channels)
        self.transfers = []
        self.scans = []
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
            self.scans.append(args[-1])
            if args[-1].endswith("extra"):
                episode.update(id="abcde123456", title="Waiting")
            return subprocess.CompletedProcess(args, 0, json.dumps(episode))
        if self.interrupt and kwargs["stdout"].tell():
            self.active = self.jobs()["queue"]
            raise KeyboardInterrupt
        self.transfers.append(args[-1])
        if self.interrupt:
            kwargs["stdout"].write("youtv 512 1024 NA 4000\n")
            kwargs["stdout"].flush()
            raise subprocess.TimeoutExpired(args, .25)
        episode.update(id=args[-1].split("=")[-1])
        path = Path(args[args.index("-o") + 1]).parent / (episode["id"] + ".mp4")
        path.write_bytes(b"episode")
        path.with_suffix(".info.json").write_text(json.dumps(episode))
        return subprocess.CompletedProcess(args, 0)

    def generate(self, offline=False):
        probe = {"format": {"duration": self.duration},
                 "streams": [{"codec_type": "audio"}, {"codec_type": "video"}]}
        with patch("subprocess.Popen", SimulatedTransfer), patch("subprocess.run", side_effect=self.downloader), \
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

    def action(self, job, action, expected=200):
        status, body, _ = self.request("/api/downloads", {"id": job["id"], "action": action}, self.cookie)
        self.assertEqual(status, expected, body)

    def interrupted(self):
        self.interrupt = True
        with self.assertRaises(KeyboardInterrupt):
            self.generate()
        self.interrupt = False
        return self.jobs()["queue"]

    def test_pause_survives_restart_and_resume(self):
        job, = self.interrupted()
        self.action(job, "pause")
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        self.generate()
        self.assertEqual(self.jobs()["queue"][0]["state"], "paused")
        self.assertEqual(len(self.transfers), 1)
        self.action(job, "resume")
        self.generate()
        self.assertEqual(self.jobs()["history"][0]["id"], job["id"])
        self.action(job, "pause", 400)

    def test_retry(self):
        self.duration = "12"
        self.generate()
        job, = self.jobs()["failures"]
        self.action(job, "retry")
        self.action(job, "retry", 400)
        self.duration = "3600"
        self.generate()
        completed, = self.jobs()["history"]
        self.assertEqual(completed["retries"], 1)
        self.assertEqual(len(self.transfers), 2)

    def test_cancel_active(self):
        self.generate()
        media = self.data / "media/ABCDEFGHIJK.mp4"
        self.channels[0]["sources"].append("https://www.youtube.com/@extra")
        tool = self.root / "yt-dlp"
        tool.write_text(f"#!{sys.executable}\n" + """
import sys, time
if '--flat-playlist' in sys.argv:
    print('{"id":"abcde123456","title":"Waiting"}')
else:
    print('youtv 1 10 NA 50', flush=True)
    time.sleep(5)
""")
        tool.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.root)), ThreadPoolExecutor(1) as pool:
            future = pool.submit(youtv.generate, self.data, self.channels)
            for _ in range(50):
                jobs = self.jobs()["queue"]
                if jobs and jobs[0]["progress"]:
                    break
                time.sleep(.05)
            job, = jobs
            self.action(job, "cancel")
            future.result(timeout=2)
        self.generate()
        self.assertEqual(self.jobs()["queue"], [])
        self.assertIn("cancelled", {j["state"] for j in self.jobs()["history"]})
        self.assertEqual(len(self.transfers), 1)
        self.assertEqual(media.read_bytes(), b"episode")
        for n in (101, 102):
            self.assertIn("A shared Episode", (self.data / f"current/xmltv/youtv.{n}.xml").read_text())

    def test_priority(self):
        self.channels[0]["sources"].append("https://www.youtube.com/@extra")
        pending = next(job for job in self.interrupted() if job["state"] == "pending")
        self.action(pending, "prioritize")
        self.assertIn("normal", self.jobs()["queue"][0]["actions"])
        self.action(pending, "normal")
        self.action(pending, "prioritize")
        self.generate()
        self.assertTrue(self.transfers[1].endswith(pending["video"]))

    def test_refresh(self):
        self.generate()
        source, = self.jobs()["sources"]
        self.assertEqual((source["last"], source["next"]), (self.clock, self.clock + 43200))
        self.clock += 60
        for _ in range(2):
            status, body, _ = self.request("/api/downloads", {
                "action": "refresh", "source": source["source"]}, self.cookie)
            self.assertEqual(status, 200, body)
        self.assertTrue(self.jobs()["sources"][0]["requested"])
        self.assertEqual(len(self.scans), 1)
        self.generate()
        self.generate()
        self.assertEqual(len(self.scans), 2)
        refreshed, = self.jobs()["sources"]
        self.assertEqual(refreshed["last"], self.clock)
        self.assertFalse(refreshed["requested"])
        self.assertEqual(len(self.transfers), 1)
