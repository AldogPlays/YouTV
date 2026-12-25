"""Rolling downloads observed through local media, the guide and playout."""
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

import configuration
from tests.test_downloads import TransferFixture


class Rolling(TransferFixture):
    def setUp(self):
        super().setUp()
        self.channels = [dict(self.channels[0], sources=[
            f"https://www.youtube.com/@creator{i}" for i in range(3)])]
        configuration.save(self.data, self.channels)

    def downloader(self, args, **kwargs):
        if "--flat-playlist" in args:
            creator = args[-1][-1]
            entries = [dict(id=f"{creator}{i:010}", channel=creator, title=f"{creator}-{i}",
                            timestamp=self.clock - int(creator) * 86400, duration=int(self.duration))
                       for i in range(10)]
            return subprocess.CompletedProcess(args, 0, json.dumps(dict(entries=entries)))
        result = super().downloader(args, **kwargs)
        key = args[-1].split("=")[-1]
        path = Path(args[args.index("-o") + 1]).parent / (key + ".info.json")
        path.write_text(json.dumps(dict(id=key, duration=int(self.duration))))
        return result

    def stored(self):
        return {p.stem for p in (self.data / "media").glob("*.mp4")}

    def playout(self):
        path = self.data / "current/101/playout/0_4102444800.json"
        return [Path(item["source"]["path"]).stem for item in json.loads(path.read_text())["items"]]

    def guide(self):
        return ET.parse(self.data / "current/xmltv/youtv.101.xml").findall("programme")

    def test_default_prefetch_mixes_creators_before_downloading(self):
        self.generate()
        self.assertEqual(len(self.transfers), 3)
        self.assertEqual({v[0] for v in self.stored()}, {"0", "1", "2"})
        self.assertEqual(self.jobs()["queue"], [])

    def test_guide_plans_ahead_and_advances_one_file_at_a_time(self):
        self.generate()
        first = self.playout()
        self.assertEqual(len(first), 3)
        self.assertEqual(set(first), self.stored())
        shows = self.guide()
        self.assertEqual(len(shows), 24)
        self.assertEqual(len({p.findtext("sub-title") for p in shows[:3]}), 3)
        next_file = shows[3].find("icon").get("src").split("/")[-2]
        self.clock += 3600
        self.generate()
        self.assertEqual(self.playout(), first[1:] + [next_file])
        self.assertEqual(self.stored(), set(self.playout()))
        self.assertEqual(len(self.transfers), 4)
        self.assertEqual(self.guide()[0].attrib, shows[1].attrib)
        self.generate()
        self.assertEqual(len(self.transfers), 4)

    def test_upgrade_releases_surplus_and_reconciles_old_queue_after_offline_restart(self):
        self.channels[0]["cache_gib"] = 8 * 7 / 2**30
        configuration.save(self.data, self.channels)
        self.request("/api/download-settings", dict(target_hours=24), self.cookie)
        self.generate()
        old = self.playout()
        self.assertGreater(len(self.stored()), 3)
        self.assertTrue(self.jobs()["queue"])
        self.assertEqual(self.request("/api/download-settings", dict(target_hours=0), self.cookie)[0], 200)
        self.generate(offline=True)
        self.generate()
        self.assertEqual(self.playout()[:len(old)], old)
        self.assertEqual(self.stored(), set(self.playout()))
        self.assertEqual(len(self.stored()), 3)
        self.assertEqual(len({key[0] for key in self.stored()}), 2)
        self.assertEqual(self.jobs()["queue"], [])
        self.clock += 7200
        self.generate()
        self.assertEqual(len({key[0] for key in self.stored()}), 3)
        self.assertTrue(self.stored().isdisjoint(old))
        self.assertEqual(len(json.loads(self.request("/api/library", cookie=self.cookie)[1])["episodes"]), 30)

    def test_short_episodes_cycle_all_creators_and_keep_the_announced_order(self):
        self.channels[0]["sources"].append("https://www.youtube.com/@creator3")
        self.duration = "120"
        self.generate()
        planned = [p.find("icon").get("src").split("/")[-2] for p in self.guide()]
        for step in range(1, 7):
            self.clock += 120
            self.generate()
            self.assertEqual(self.playout(), planned[step:step + 3])
            self.assertEqual(set(self.playout()), self.stored())

    def test_watcher_replenishes_at_the_first_boundary(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import youtv
        from tests.test_downloads import SimulatedTransfer

        self.duration = "120"
        probe = dict(format=dict(duration=self.duration), streams=[dict(codec_type="audio"), dict(codec_type="video")])
        self.clock += 0.5  # Real playout starts between whole seconds.
        start = self.clock

        def tick(delay):
            self.clock += delay
            if self.clock > start + 124:
                raise KeyboardInterrupt
            return False

        with patch("subprocess.Popen", SimulatedTransfer), patch("subprocess.run", side_effect=self.downloader), \
             patch("subprocess.check_output", return_value=json.dumps(probe).encode()), \
             patch("time.time", side_effect=lambda: self.clock), patch("time.monotonic", side_effect=lambda: self.clock), \
             patch("downloads.wake.wait", side_effect=tick), self.assertRaises(KeyboardInterrupt):
            youtv.run(self.data, SimpleNamespace(watch=True, fetch=False))
        self.assertEqual(len(self.transfers), 4)
        self.assertEqual(self.stored(), set(self.playout()))

    def test_failed_prefetch_leaves_backup_playable_and_replaces_failed_listing(self):
        self.generate()
        initial = self.playout()
        self.clock += 3600
        self.duration = "0"
        self.generate()
        failed, = self.jobs()["failures"]
        self.assertEqual(self.playout(), initial[1:])
        self.assertNotIn(failed["video"], {p.find("icon").get("src").split("/")[-2] for p in self.guide()})
        self.duration = "3600"
        self.generate()
        self.assertEqual(self.playout()[:2], initial[1:])
        self.assertEqual(len(self.stored()), 3)

    def test_slow_download_extends_playout_before_the_last_ready_episode_ends(self):
        import time
        self.duration = "120"
        self.generate()
        self.clock += 120
        download = self.downloader

        def stall(args, **kwargs):
            if "--flat-playlist" not in args:
                if time.time() == self.clock:
                    time.time.return_value += 190
                    raise subprocess.TimeoutExpired(args, .25)
                self.assertGreaterEqual(len(self.playout()), 2)
                self.assertGreater(len(self.guide()), len(self.playout()))
                from datetime import datetime
                end = datetime.strptime(self.guide()[len(self.playout()) - 1].get("stop"), "%Y%m%d%H%M%S %z")
                self.assertGreater(end.timestamp(), time.time() + 60)
                self.assertTrue(set(self.playout()) <= self.stored())
            return download(args, **kwargs)

        self.downloader = stall
        self.generate()

    def test_restart_after_playout_elapsed_does_not_retain_a_fourth_file(self):
        self.generate()
        self.clock += 5 * 3600
        self.generate()
        self.assertEqual(len(self.stored()), 3)
        self.assertEqual(self.stored(), set(self.playout()))
        self.assertEqual(len({v[0] for v in self.stored()}), 3)

    def test_expiring_video_can_move_to_another_channel_with_downloads_closed(self):
        self.generate()
        first = self.playout()[0]
        source = self.channels[0]["sources"][int(first[0])]
        self.channels.append(dict(number=102, name="Replay", sources=[source],
                                  filters={source: dict(include=[f"{first[0]}-{int(first[1:])}"])}))
        self.clock += 3600
        self.request("/api/download-settings", dict(window_start="01:00", window_end="02:00"), self.cookie)
        self.generate()
        self.assertEqual(len(self.transfers), 3)
        self.assertTrue((self.data / "current/102/schedule.json").exists())
        self.assertIn(first, self.stored())

    def test_closed_download_window_keeps_backups_until_replacements_arrive(self):
        self.generate()
        original = self.stored()
        self.request("/api/download-settings", dict(window_start="01:00", window_end="02:00"), self.cookie)
        for _ in range(2):
            self.clock += 3600
            self.generate()
            self.assertEqual(self.stored(), original)
            self.assertGreaterEqual(len(set(self.playout())), 2)
        self.request("/api/download-settings", dict(window_start="", window_end=""), self.cookie)
        self.generate()
        self.assertEqual(len(self.stored()), 3)
        self.assertEqual(self.stored(), set(self.playout()))
        self.assertNotEqual(self.stored(), original)

    def test_short_playout_covers_a_blocking_source_refresh(self):
        from datetime import datetime
        self.duration = "30"
        self.generate()
        self.clock += 30
        self.request("/api/downloads", dict(action="refresh", source=self.channels[0]["sources"][0]), self.cookie)
        download = self.downloader

        def outage(args, **kwargs):
            if "--flat-playlist" in args:
                end = self.guide()[len(self.playout()) - 1].get("stop")
                self.assertGreater(datetime.strptime(end, "%Y%m%d%H%M%S %z").timestamp(), self.clock + 120)
                self.assertTrue(set(self.playout()) <= self.stored())
                raise subprocess.TimeoutExpired(args, 120)
            return download(args, **kwargs)

        self.downloader = outage
        self.generate()
