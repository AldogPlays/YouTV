"""Channel population observed through HTTPS and the published XMLTV guide."""
from contextlib import closing
from datetime import datetime
import json
import subprocess
from unittest.mock import patch
import xml.etree.ElementTree as ET

import library
from tests.test_downloads import SimulatedTransfer, TransferFixture


class Population(TransferFixture):
    def test_initial_fill_varies_the_guide_without_replacing_first_airing(self):
        self.catalogue(2)
        self.generate()
        rows = self.guide()
        self.assertEqual(len(rows), 24)
        items = json.loads((self.data / "current/101/playout/0_4102444800.json").read_text())["items"]
        self.assertNotEqual(items[0]["source"], items[1]["source"])

    def guide(self, number=101):
        return ET.parse(self.data / f"current/xmltv/youtv.{number}.xml").findall("programme")

    def test_first_playback_survives_interrupted_fill(self):
        self.catalogue(3)
        download = self.downloader

        def stop_second(args, **kwargs):
            if "--flat-playlist" not in args and self.transfers:
                self.assertEqual(len(self.guide()), 1)
                raise KeyboardInterrupt
            return download(args, **kwargs)

        self.downloader = stop_second
        with self.assertRaises(KeyboardInterrupt):
            self.generate()
        self.downloader = download
        first = self.guide()[0].attrib
        self.clock += 300
        self.generate(offline=True)
        self.assertEqual(len(self.guide()), 3)
        self.generate()
        self.assertEqual(len(self.transfers), 3)
        items = json.loads((self.data / "current/101/playout/0_4102444800.json").read_text())["items"]
        self.assertEqual(self.guide()[0].attrib, first)
        self.assertEqual(len({item["source"]["path"] for item in items[2:5]}), 3)
        for item, programme in zip(items, self.guide(), strict=True):
            self.assertEqual(datetime.fromisoformat(item["start"]),
                             datetime.strptime(programme.get("start"), "%Y%m%d%H%M%S %z"))

    def test_cached_second_episode_joins_the_first_open_slot(self):
        self.channels[1]["sources"] = ["https://www.youtube.com/@extra"]
        self.generate()
        self.channels[0]["sources"].extend(self.channels[1]["sources"])
        self.clock += 300
        self.generate()
        self.assertEqual(len(self.transfers), 2)
        items = json.loads((self.data / "current/101/playout/0_4102444800.json").read_text())["items"]
        self.assertNotEqual(items[1]["source"], items[2]["source"])

    def population(self):
        status, body, _ = self.request("/api/population", cookie=self.cookie)
        self.assertEqual(status, 200)
        return json.loads(body)

    def catalogue(self, count):
        download = self.downloader

        def many(args, **kwargs):
            if "--flat-playlist" in args:
                self.scans.append(args[-1])
                entries = [dict(id=f"{i:011}", duration=3600) for i in range(count)]
                return subprocess.CompletedProcess(args, 0, json.dumps(dict(entries=entries)))
            return download(args, **kwargs)

        self.downloader = many

    def test_unique_hours_ignore_reruns_and_stop_without_another_scan(self):
        self.catalogue(30)
        self.assertEqual(self.population()["target_hours"], 0)
        for target in (False, -1, 2.5):
            self.assertEqual(self.request("/api/download-settings", dict(target_hours=target), self.cookie)[0], 400)
        self.assertEqual(self.request("/api/download-settings", dict(target_hours=3), self.cookie)[0], 200)
        self.generate()
        self.clock += 3600
        self.generate()
        self.assertEqual(len(self.scans), 1)
        self.assertEqual(len(self.transfers), 3)
        self.assertEqual(len(self.guide()), 24)
        for row in self.population()["channels"]:
            self.assertEqual((row["playable"], row["unique_ms"]), (3, 10800000))
        self.request("/api/download-settings", dict(target_hours=24), self.cookie)
        self.generate()
        self.assertEqual(len(self.transfers), 24)
        self.assertEqual(self.jobs()["queue"], [])

    def test_healthy_guide_advances_while_another_transfer_is_running(self):
        import time
        self.generate()
        original = self.guide()[-1].get("stop")
        self.channels[1]["sources"].append("https://www.youtube.com/@extra")
        download = self.downloader

        def slow(args, **kwargs):
            if "--flat-playlist" not in args:
                if time.time() == self.clock:
                    time.time.return_value += 3600
                    raise subprocess.TimeoutExpired(args, .25)
                self.assertGreater(self.guide()[-1].get("stop"), original)
            return download(args, **kwargs)

        self.downloader = slow
        self.generate()

    def test_shared_first_episode_and_unreported_durations(self):
        self.request("/api/download-settings", dict(target_hours=2), self.cookie)
        download = self.downloader

        def unknown(args, **kwargs):
            if "--flat-playlist" in args:
                entries = [dict(id=f"{i:011}") for i in range(5)]
                return subprocess.CompletedProcess(args, 0, json.dumps(dict(entries=entries)))
            if self.transfers:
                self.assertTrue((self.data / "current/xmltv/youtv.102.xml").exists())
            return download(args, **kwargs)

        self.downloader = unknown
        self.generate()
        self.assertEqual(len(self.transfers), 2)
        self.assertEqual(self.jobs()["queue"], [])

    def test_shared_pool_stops_at_target_without_guide_updates(self):
        self.catalogue(5)
        self.request("/api/download-settings", dict(target_hours=3), self.cookie)
        probe = dict(format=dict(duration="7200"), streams=[dict(codec_type="audio"), dict(codec_type="video")])
        with closing(library.connect(self.data)) as db, patch("subprocess.run", side_effect=self.downloader), \
             patch("subprocess.Popen", SimulatedTransfer), patch("subprocess.check_output", return_value=json.dumps(probe)):
            pools = {101: {}, 102: {}}
            scanned = library.index(db, self.channels, self.clock)
            work = library.plan(db, self.data, self.channels, self.clock, scanned, pools)
            library.refresh_all(db, self.data, self.channels, {101: set(), 102: set()}, self.clock, work, pools=pools)
        self.assertEqual(len(self.transfers), 2)
        self.assertEqual(self.jobs()["queue"], [])
        self.assertEqual([row["unique_ms"] for row in self.population()["channels"]], [14400000, 14400000])

    def test_shared_download_keeps_only_the_channel_still_below_target(self):
        first, second = self.channels
        self.channels = [first]
        self.generate()
        self.request("/api/download-settings", dict(target_hours=2), self.cookie)
        extra = "https://www.youtube.com/@extra"
        first["sources"].append(extra)
        second["sources"] = [extra]
        self.channels = [first, second]
        download = self.downloader

        def unknown(args, **kwargs):
            if "--flat-playlist" in args:
                entries = [dict(id=f"{i:011}") for i in range(4)]
                return subprocess.CompletedProcess(args, 0, json.dumps(dict(entries=entries)))
            return download(args, **kwargs)

        def interrupt(args, **kwargs):
            if "--flat-playlist" not in args and len(self.transfers) == 2:
                raise KeyboardInterrupt
            return unknown(args, **kwargs)

        self.downloader = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.generate()
        self.downloader = unknown
        self.generate()
        jobs = {j["video"]: j["channels"] for j in self.jobs()["history"]}
        self.assertEqual(jobs["00000000000"], [101, 102])
        self.assertEqual(jobs["00000000001"], [102])
        self.assertEqual(self.jobs()["queue"], [])
        self.assertEqual(len(self.transfers), 3)

    def test_small_budget_preserves_first_playable_and_waits_for_capacity(self):
        self.request("/api/download-settings", dict(target_hours=24), self.cookie)
        self.catalogue(5)
        self.channels = [dict(self.channels[0], cache_gib=7 / 1024**3)]
        self.generate()
        self.clock += 3600
        self.generate()
        self.assertEqual(len(self.transfers), 1)
        self.assertEqual(len(self.guide()), 2)
        self.assertEqual(self.population()["channels"][0]["unique_ms"], 3600000)
        self.assertFalse(self.jobs()["failures"])
        self.channels[0]["cache_gib"] = 1
        self.generate()
        self.assertEqual(len(self.transfers), 5)
        self.assertEqual(len(self.scans), 1)

    def test_fill_does_not_churn_unpublished_files_under_a_tiny_budget(self):
        self.request("/api/download-settings", dict(target_hours=24), self.cookie)
        self.catalogue(12)
        self.channels = [dict(self.channels[0], cache_gib=14 / 1024**3)]
        self.generate()
        self.clock += 3600
        self.generate()
        self.assertEqual(len(self.transfers), 2)
        self.assertEqual(len(list((self.data / "media").glob("*.mp4"))), 2)

    def test_damaged_session_does_not_block_public_transfers_or_guide_extension(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, YOUTV_PRIVATE=str(self.root / "private")):
            (self.root / "private/youtube.json").write_text("{}")
            self.generate()
            end = self.guide()[-1].get("stop")
            self.clock += 3600
            self.generate()
            self.assertGreater(self.guide()[-1].get("stop"), end)
            self.assertEqual(len(self.transfers), 1)
            status = self.request("/api/youtube", cookie=self.cookie)
            self.assertEqual(json.loads(status[1])["state"], "disconnected")

    def test_lower_target_honours_priority_while_window_closed(self):
        self.catalogue(3)
        self.request("/api/download-settings", dict(window_start="09:00", window_end="10:00"), self.cookie)
        self.generate()
        last = next(job for job in self.jobs()["queue"] if job["video"] == "00000000002")
        self.request("/api/downloads", dict(id=last["id"], action="prioritize"), self.cookie)
        self.request("/api/download-settings", dict(target_hours=1), self.cookie)
        self.generate()
        self.assertEqual(self.jobs()["queue"][0]["id"], last["id"])
        self.request("/api/download-settings", dict(window_start="", window_end=""), self.cookie)
        self.generate()
        self.assertTrue(self.transfers[0].endswith("00000000002"))

    def test_disable_during_transfer_prevents_publication_and_further_admissions(self):
        self.catalogue(3)
        download = self.downloader

        def disable(args, **kwargs):
            result = download(args, **kwargs)
            if self.transfers:
                for number in (101, 102):
                    response = self.request("/api/channels", dict(action="disable", number=number), self.cookie)
                    self.assertEqual(response[0], 200)
            return result

        self.downloader = disable
        self.generate()
        self.assertEqual(len(self.transfers), 1)
        self.assertFalse((self.data / "current/xmltv/youtv.101.xml").exists())
        self.assertEqual(len(list((self.data / "media").glob("*.mp4"))), 1)

    def test_guide_extends_before_first_airing_ends_if_second_transfer_stalls(self):
        import time
        self.catalogue(2)
        download = self.downloader
        first = []

        def slow(args, **kwargs):
            if "--flat-playlist" not in args and self.transfers:
                if not first:
                    first.append(self.guide()[0].attrib)
                    time.time.return_value += 1800
                    raise subprocess.TimeoutExpired(args, .25)
                self.assertEqual(len(self.guide()), 3)
                self.assertEqual(first[0], self.guide()[0].attrib)
            return download(args, **kwargs)

        self.downloader = slow
        self.generate()
        self.assertEqual(len(self.transfers), 2)
