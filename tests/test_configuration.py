"""Offline scheduler startup, upgrade and explicit configuration edits."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from tests.fixtures import MediaTestCase

import configuration
import library
import timeline
import youtv


class ConfigurationTests(MediaTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "data"
        self.legacy = self.base / "channels.toml"

    def scheduler(self, *args):
        return subprocess.run([sys.executable, Path(youtv.__file__), *args],
                              cwd=self.base, capture_output=True, text=True, timeout=10)

    def test_import_rejects_numbers_that_round_in_the_browser(self):
        self.legacy.write_text('[[channels]]\nnumber=9007199254740993\nname="Huge"\nsources=[]')
        with self.assertRaisesRegex(ValueError, "Channel number"):
            configuration.load(self.root, self.legacy)

    def test_empty_installation_stays_empty_after_restart(self):
        result = self.scheduler()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / "current").exists())
        self.legacy.write_text("invalid toml")
        result = self.scheduler("--status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Catalogue: 0 unique videos", result.stdout)

    def test_migration_waits_for_storage_review_before_cleanup(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from tests.test_availability import PlaybackFixture
        fixture = PlaybackFixture()
        fixture.prepare(self.root)
        source = "https://www.youtube.com/@One"
        channels = [dict(number=101, name="One", sources=[source])]
        fixture.generate(0, channels)
        self.legacy.write_text(f'[[channels]]\nnumber=101\nname="One"\nsources=["{source}"]')
        channels = configuration.load(self.root, self.legacy)
        channels[0]["sources"] = []
        media = list((self.root / "media").glob("*.mp4"))
        self.assertTrue(media)
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=0)), patch("time.time", return_value=2100000000):
            with self.assertRaisesRegex(RuntimeError, "No playable media"):
                youtv.generate(self.root, channels, offline=True)
            self.assertTrue(all(path.exists() for path in media))

    def test_upgrade_keeps_the_guide_media_and_later_edits_across_restarts(self):
        channels = [
            dict(number=101, name="One", sources=["https://www.youtube.com/@One/videos"],
                 cache_gib=25, height=720, freshness=3.5),
            dict(number=219, name="Two", sources=["https://www.youtube.com/playlist?list=PLabc"]),
        ]
        self.legacy.write_text("""
[[channels]]
number = 101
name = "One"
sources = ["https://www.youtube.com/@One/videos"]
cache_gib = 25
height = 720
freshness = 3.5
[[channels]]
number = 219
name = "Two"
sources = ["https://www.youtube.com/playlist?list=PLabc"]
""")
        with closing(library.connect(self.root)) as db, db:
            media = self.root / "media"
            media.mkdir()
            for channel, video in zip(channels, ["aaaaaaaaaaa", "bbbbbbbbbbb"]):
                n = channel["number"]
                db.execute("INSERT INTO sources VALUES(?,?)", (channel["sources"][0], video))
                file = video + ".mp4"
                (media / file).write_bytes(b"film")
                db.execute("""INSERT INTO episodes(video,title,file,bytes,duration)
                              VALUES(?,?,?,4,3600000)""", (video, video, file))
                db.execute("INSERT INTO pool VALUES(?,?)", (n, video))
        youtv.generate(self.root, channels, offline=True)
        history = self.root / "101/history.sqlite3"
        prior_history = history.read_bytes()
        airings = timeline.previous(self.root, 101)
        for _ in range(2):
            result = self.scheduler("--status")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("101 One: 1 cached", result.stdout)
            self.assertIn("219 Two: 1 cached", result.stdout)

        self.assertEqual(configuration.load(self.root), channels)
        channels[0]["name"] = "After editing"
        configuration.save(self.root, channels)
        self.assertIn("101 After editing: 1 cached", self.scheduler("--status").stdout)
        self.assertEqual(history.read_bytes(), prior_history)
        youtv.generate(self.root, configuration.load(self.root), offline=True)
        self.assertEqual(timeline.previous(self.root, 101)[:len(airings)], airings)
        lineup = json.loads((self.root / "current/lineup.json").read_text())
        self.assertEqual([c["tvg_id"] for c in lineup["channels"]], ["youtv.101", "youtv.219"])
        self.assertEqual((media / "aaaaaaaaaaa.mp4").read_bytes(), b"film")

    def test_conflict_reports_the_channel_and_retries_only_until_success(self):
        channel = """
[[channels]]
number = 42
name = "News"
sources = ["https://www.youtube.com/@News/videos"]
"""
        self.legacy.write_text(channel * 2)
        result = self.scheduler("--status")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Duplicate Channel number 42", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.legacy.write_text(channel)
        self.assertIn("42 News", self.scheduler("--status").stdout)
        self.legacy.write_text(channel.replace("News", "Update"))
        self.assertIn("42 News", self.scheduler("--status").stdout)
        configuration.import_toml(self.root, self.legacy)
        self.assertIn("42 Update", self.scheduler("--status").stdout)
        self.legacy.write_text("invalid toml")
        with self.assertRaisesRegex(ValueError, "TOML"):
            configuration.import_toml(self.root, self.legacy)
        self.assertIn("42 Update", self.scheduler("--status").stdout)

    def test_invalid_changes_leave_the_entire_configuration_untouched(self):
        original = dict(number=1, name="Original", sources=["https://youtube.com/@one/videos"])
        configuration.save(self.root, [original])
        for edit in [
            dict(number=True), dict(number=0), dict(name=" "), dict(height=480),
            dict(freshness=11), dict(cache_gib=float("inf")), dict(cache_gib="1"),
            dict(sources="url"), dict(sources=["https://youtube.com.attacker.test/@one"]),
            dict(sources=["https://youtube.com/watch?v=aaaaaaaaaaa"]),
            dict(sources=["https://youtube.com/playlist"]),
            dict(sources=original["sources"] * 2), dict(password="sensitive"),
        ]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                configuration.save(self.root, [dict(original, name="Changed"),
                                               dict(dict(original, number=2), **edit)])
            self.assertEqual(configuration.load(self.root), [original])

    def test_bundled_lineup_only_migrates_for_an_existing_installation(self):
        self.legacy.write_bytes((Path(__file__).parents[1] / "channels.toml").read_bytes())
        self.assertEqual(configuration.load(self.root, self.legacy), [])
        old_root = self.base / "existing"
        with closing(library.connect(old_root)) as db, db:
            db.execute("INSERT INTO scans VALUES('source',1,0)")
        self.assertEqual([c["number"] for c in configuration.load(old_root, self.legacy)],
                         [101, 102])

    def test_second_scheduler_cannot_mutate_dataset_but_status_is_available(self):
        with youtv.scheduler_lock(self.root):
            result = self.scheduler("--fetch")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already running", result.stderr)
            self.assertEqual(self.scheduler("--status").returncode, 0)
        self.assertEqual(self.scheduler("--fetch").returncode, 0)
