"""Storage outcomes through HTTPS, the scheduler and retained media."""
import json
from types import SimpleNamespace
from unittest.mock import patch

import configuration
from library import GIB
from tests.test_downloads import TransferFixture


class Storage(TransferFixture):
    def usage(self, changes=None):
        status, body, _ = self.request("/api/storage", changes, self.cookie)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_storage_presets_show_real_space_and_default_to_conservative(self):
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=45 * GIB)):
            state = self.usage()
        self.assertEqual(state["free_bytes"], 45 * GIB)
        self.assertIn("exceed", state["warning"])
        self.assertEqual(state["preferences"], dict(global_gib=30, cache_gib=10, reserve_gib=20,
                                                    concurrency=1, bandwidth_mib=5))
        self.assertEqual(state["presets"]["Conservative"], state["preferences"])
        self.assertEqual(state["presets"]["Balanced"], dict(global_gib=100, cache_gib=25, reserve_gib=20,
                                                           concurrency=2, bandwidth_mib=10))
        self.assertEqual(state["presets"]["Large NAS"], dict(global_gib=1024, cache_gib=100, reserve_gib=20,
                                                            concurrency=3, bandwidth_mib=0))

    def test_custom_nas_persists_and_only_inherited_budgets_follow_it(self):
        legacy = self.root / "channels.toml"
        legacy.write_text("""
[[channels]]
number = 101
name = "Imported"
sources = []
cache_gib = 23
[[channels]]
number = 102
name = "Inherited"
sources = []
""")
        configuration.import_toml(self.data, legacy)
        self.request("/api/download-settings", {"quality": 720}, self.cookie)
        nas = dict(self.usage()["presets"]["Large NAS"], global_gib=900, reserve_gib=80)
        self.usage(nas)
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        state = self.usage()
        self.assertEqual(state["preferences"], nas)
        self.assertEqual([c["budget_bytes"] for c in state["channels"]], [23 * GIB, 100 * GIB])
        policy = json.loads(self.request("/api/download-settings", cookie=self.cookie)[1])
        self.assertEqual((policy["concurrency"], policy["bandwidth_mib"], policy["quality"]), (3, 0, 720))

    def test_shared_usage_and_independent_budgets(self):
        configuration.settings(self.data, "preferences", {"cache_gib": 12})
        self.channels[0]["cache_gib"] = 8
        configuration.save(self.data, self.channels)
        self.generate()
        usage = self.usage()
        self.assertEqual((usage["physical_bytes"], usage["saved_bytes"]), (7, 7))
        self.assertEqual([(c["used_bytes"], c["budget_bytes"], c["exclusive_bytes"])
                          for c in usage["channels"]], [(7, 8 * GIB, 0), (7, 12 * GIB, 0)])

    def test_merge_headroom_and_reserve_block_then_resume_pending_work(self):
        disk = SimpleNamespace(free=21 * GIB)
        with patch("shutil.disk_usage", return_value=disk):
            self.generate()
            self.assertFalse(self.transfers)
            self.assertEqual(self.jobs()["queue"][0]["state"], "pending")
            self.assertIn("merge", self.usage()["paused"])
            disk.free = 19 * GIB
            self.generate()
            self.assertFalse(self.transfers)
            self.assertIn("reserve", self.usage()["paused"])
            disk.free = 30 * GIB
            self.generate()
            self.assertEqual(len(self.transfers), 1)
            self.assertFalse(self.usage()["paused"])

    def test_lower_limit_retires_shared_file_only_after_both_guides_expire(self):
        for channel in self.channels:
            channel["sources"].append("https://www.youtube.com/@extra")
        configuration.save(self.data, self.channels)
        self.generate()
        guides = [self.data / f"current/xmltv/youtv.{n}.xml" for n in (101, 102)]
        published = [g.read_bytes() for g in guides]
        self.usage({"global_gib": 7 / GIB})
        self.generate(offline=True)
        self.assertEqual([g.read_bytes() for g in guides], published)
        self.assertEqual(self.usage()["physical_bytes"], 14)
        self.assertIn("published", self.usage()["cleanup"])
        self.assertIn("limit", self.usage()["paused"])
        self.clock += 25 * 3600
        self.generate(offline=True)
        self.assertEqual(self.usage()["physical_bytes"], 7)
        self.assertEqual(self.usage()["cleanup"], "")
        self.assertEqual(len(list((self.data / "media").glob("*.mp4"))), 1)
        for guide in guides:
            self.assertNotIn("ABCDEFGHIJK", guide.read_text())
        configuration.settings(self.data, "preferences", {"global_gib": 30})
        self.generate()
        self.assertEqual(self.usage()["physical_bytes"], 14)

    def test_space_consumed_during_transfer_prevents_promotion(self):
        disk = SimpleNamespace(free=30 * GIB)
        download = self.downloader

        def shrinking_disk(args, **kwargs):
            result = download(args, **kwargs)
            if "--flat-playlist" not in args:
                disk.free = 19 * GIB
            return result

        self.downloader = shrinking_disk
        with patch("shutil.disk_usage", return_value=disk):
            self.generate()
            self.assertFalse(list((self.data / "media").glob("*.mp4")))
            self.assertEqual(self.jobs()["queue"][0]["state"], "pending")
            self.assertFalse(self.jobs()["failures"])

    def test_default_budget_releases_only_the_channel_without_an_override(self):
        for channel in self.channels:
            channel["sources"].append("https://www.youtube.com/@extra")
        self.channels[1]["cache_gib"] = 5
        configuration.save(self.data, self.channels)
        self.generate()
        self.usage({"cache_gib": 7 / GIB})
        self.generate(offline=True)
        self.assertIn("published", self.usage()["cleanup"])
        self.clock += 25 * 3600
        self.generate(offline=True)
        usage = self.usage()
        self.assertEqual([c["used_bytes"] for c in usage["channels"]], [7, 14])
        self.assertEqual((usage["physical_bytes"], usage["saved_bytes"]), (14, 7))
        self.assertIn("ABCDEFGHIJK", (self.data / "current/xmltv/youtv.102.xml").read_text())
        self.assertTrue((self.data / "media/ABCDEFGHIJK.mp4").exists())

    def test_pending_transfer_replaces_an_older_episode_at_the_global_limit(self):
        for channel in self.channels:
            channel["sources"].append("https://www.youtube.com/@extra")
        configuration.save(self.data, self.channels)
        self.generate()
        configuration.settings(self.data, "preferences", {"global_gib": 14 / GIB})
        self.channels[0]["sources"].append("https://www.youtube.com/@third")
        configuration.save(self.data, self.channels)
        download = self.downloader

        def new_source(args, **kwargs):
            result = download(args, **kwargs)
            if "--flat-playlist" in args and args[-1].endswith("third"):
                result.stdout = json.dumps(dict(id="yyyyyyyyyyy", title="Third"))
            return result

        self.downloader = new_source
        self.generate()
        self.assertEqual(len(self.transfers), 2)
        self.assertTrue(self.usage()["cleanup"])
        self.clock += 25 * 3600
        self.generate()
        self.assertEqual(self.usage()["physical_bytes"], 14)
        self.assertTrue((self.data / "media/yyyyyyyyyyy.mp4").exists())

    def test_reenabled_channel_keeps_withdrawn_media_until_expiry(self):
        self.channels = [self.channels[0]]
        self.channels[0]["sources"].append("https://www.youtube.com/@extra")
        self.generate()
        self.channels[0]["enabled"] = False
        self.generate()
        self.usage({"global_gib": 7 / GIB})
        self.channels[0]["enabled"] = True
        self.generate()
        self.assertEqual(self.usage()["physical_bytes"], 14)
        self.clock += 25 * 3600
        self.generate(offline=True)
        self.assertEqual(self.usage()["physical_bytes"], 7)

    def test_replace_expired_ineligible_last_episode_in_full_pool(self):
        self.channels = [dict(self.channels[0], cache_gib=7 / GIB)]
        self.generate()
        self.channels[0]["sources"] = ["https://www.youtube.com/@extra"]
        self.generate()
        self.assertEqual(len(self.transfers), 1)
        self.clock += 25 * 3600
        self.generate()
        self.assertTrue((self.data / "media/abcde123456.mp4").exists())
        self.assertFalse((self.data / "media/ABCDEFGHIJK.mp4").exists())
