from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from tests.fixtures import MediaTestCase
from unittest.mock import patch
import xml.etree.ElementTree as ET

import sqlite3
import subprocess
from tests.test_downloads import SimulatedTransfer
import time
from contextlib import closing
import library
import broadcast
import timeline
import youtv


class PlaybackTests(MediaTestCase):
    now = datetime(2026, 12, 22, tzinfo=UTC)
    videos = {
        key: dict(title="Film & " + key, path=f"/media/{key}.mp4",
                  duration=1_234_567, published=None)
        for key in ("a", "b", "c")
    }

    def test_freshness(self):
        stamp = self.now.timestamp()
        self.assertEqual(timeline.weight(stamp, self.now, 3), 3)
        self.assertEqual(timeline.weight(stamp, self.now + timedelta(days=7), 3), 2)
        self.assertEqual(timeline.weight(None, self.now, 3), 1)
        self.assertEqual(timeline.weight(stamp, self.now, 1), 1)

    def test_schedule_is_continuous_and_restart_safe(self):
        rows = timeline.schedule(self.videos, [], self.now, 2)
        for a, b in zip(rows, rows[1:]):
            self.assertEqual(a["finish"], b["start"])
            self.assertNotEqual(a["video"], b["video"])
        later = self.now + timedelta(minutes=21)
        new = timeline.schedule(self.videos, rows, later, 2)
        self.assertEqual(new[:len(rows)-1], rows[1:])
        self.assertGreaterEqual(datetime.fromisoformat(new[-1]["finish"]), later + timeline.DAY)

    def test_independent_channels_and_consistent_guide(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            channels = [dict(number=101, name="One", freshness=1),
                        dict(number=102, name="Two", freshness=3)]
            pools = [{"a": self.videos["a"]}, {"b": self.videos["b"]}]
            for channel in channels:
                channel["sources"] = ["source"]
            with patch("library.playable", side_effect=pools), patch("library.index", return_value=set()), \
                 patch("library.members", return_value=[1]), patch("library.fetch") as fetch:
                youtv.generate(root, channels, False)
                fetch.assert_not_called()
            root = root / "current"
            lineup = json.loads((root / "lineup.json").read_text())
            self.assertEqual([c["number"] for c in lineup["channels"]], ["101", "102"])
            for channel, key in zip(lineup["channels"], ("a", "b")):
                tvg = channel["tvg_id"]
                guide = ET.parse(root / "xmltv" / f"{tvg}.xml").findall("programme")
                playout = root / channel["number"] / "playout/0_4102444800.json"
                items = json.loads(playout.read_text())["items"]
                self.assertGreater(len(items), 1)
                for item, listing in zip(items, guide, strict=True):
                    self.assertEqual(listing.get("channel"), tvg)
                    self.assertEqual(listing.findtext("title"), self.videos[key]["title"])
                    self.assertEqual(item["source"]["path"], self.videos[key]["path"])
                    self.assertEqual(listing.get("start"), broadcast.guide_time(item["start"]))
                    self.assertEqual(listing.get("stop"), broadcast.guide_time(item["finish"]))

    def test_unavailable_file_never_enters_rebuilt_lineup(self):
        rows = timeline.schedule(self.videos, [], self.now, 2)
        remaining = self.videos.copy()
        del remaining[rows[0]["video"]]
        new = timeline.schedule(remaining, rows, self.now, 2)
        self.assertTrue(all(row["video"] in remaining for row in new))

    def test_restart_at_exact_cutoff_and_replaced_file(self):
        first = timeline.schedule(self.videos, [], self.now, 2)
        later = datetime.fromisoformat(first[-1]["finish"])
        new = timeline.schedule(self.videos, first, later, 2)
        self.assertNotEqual(first[-1]["video"], new[0]["video"])
        changed = {k: dict(v, duration=100_000) for k, v in self.videos.items()}
        new = timeline.schedule(changed, first, self.now, 2)
        self.assertEqual(datetime.fromisoformat(new[0]["finish"]), self.now+timedelta(seconds=100))

    def test_reused_feed_contains_only_configured_channels(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            rows = timeline.schedule(self.videos, [], self.now, 1)
            plans = [(dict(number=n, name=str(n)), self.videos, rows) for n in (101, 102)]
            broadcast.publish_lineup(root, plans)
            broadcast.publish_lineup(root, plans[:1])
            broadcast.publish_lineup(root, plans[:1])
            current = root / "current"
            self.assertEqual({p.name for p in (current / "xmltv").iterdir()}, {"youtv.101.xml"})
            self.assertFalse((current / "102").exists())
            self.assertEqual(timeline.previous(root, 102), [])
            self.assertEqual(timeline.previous(root, 101), rows)

    def test_published_lineup_supersedes_legacy_channel_schedules(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            rows = timeline.schedule(self.videos, [], self.now, 1)
            (root / "102").mkdir()
            (root / "102/schedule.json").write_text(json.dumps(rows))
            self.assertEqual(timeline.previous(root, 102), rows)
            broadcast.publish_lineup(root, [(dict(number=101, name="One"), self.videos, rows)])
            self.assertEqual(timeline.previous(root, 102), [])

    def test_history_and_publication_recovery(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            channel = dict(number=101, name="History")
            videos = {"a": dict(self.videos["a"], thumbnail="https://img/a.jpg", creator="A & B")}
            rows = timeline.advance(root, channel, videos, self.now)
            broadcast.publish_lineup(root, [(channel, videos, rows)])
            later = self.now + timedelta(days=2)
            new = timeline.advance(root, channel, videos, later)
            with patch("broadcast.document", side_effect=OSError("disk full")), self.assertRaises(OSError):
                broadcast.publish_lineup(root, [(channel, videos, new)])
            self.assertEqual(timeline.previous(root, 101), rows)
            timeline.advance(root, channel, videos, later)
            broadcast.publish_lineup(root, [(channel, videos, new)])
            self.assertEqual(timeline.previous(root, 101), new)
            entry = ET.parse(root / "current/xmltv/youtv.101.xml").find("programme")
            self.assertEqual(entry.find("icon").get("src"), "https://img/a.jpg")
            self.assertEqual(entry.findtext("sub-title"), "A & B")
            self.assertEqual(entry.get("start"), "20261224000000 +0000")
            with closing(sqlite3.connect(root / "101/history.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM airings").fetchone()[0], len(rows))


class LibraryTests(MediaTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = library.connect(self.root)
        self.addCleanup(self.db.close)
        self.channel = dict(number=101, sources=["source"], cache_gib=1)
        self.key = "ABCDEFGHIJK"
        with self.db:
            self.db.execute("INSERT INTO sources VALUES('source',?)", (self.key,))
            self.db.execute("INSERT INTO episodes(video,title) VALUES(?,'Film')", (self.key,))

    def seed(self, key):
        path = self.root / (key + ".mp4")
        path.write_bytes(b"1234")
        with patch("library.inspect_video", return_value=50000):
            library.store(self.db, self.root, path, dict(id=key), 101, 10)

    def test_online_generation_refills_missing_media_before_next_scan(self):
        self.seed(self.key)
        media = self.root / "media" / f"{self.key}.mp4"
        media.unlink()
        self.generate_after_scan([dict(self.channel, name="One")])
        self.assertEqual(media.read_bytes(), b"restored")
        self.assertEqual(timeline.previous(self.root, 101)[0]["video"], self.key)

    def test_new_channel_repairs_damaged_shared_media_before_reuse(self):
        self.seed(self.key)
        (self.root / "media" / f"{self.key}.mp4").write_bytes(b"")
        self.generate_after_scan([dict(self.channel, number=102, name="Two"),
                                  dict(self.channel, name="One")])
        for number in (101, 102):
            self.assertEqual(timeline.previous(self.root, number)[0]["video"], self.key)

    def generate_after_scan(self, channels):
        media = self.root / "media" / f"{self.key}.mp4"
        scan = subprocess.CompletedProcess([], 0, json.dumps({"id": self.key}))
        with patch("subprocess.run", return_value=scan):
            library.index(self.db, channels, int(time.time()))

        def download(args, **kwargs):
            target = Path(args[args.index("-o") + 1]).parent / media.name
            target.write_bytes(b"restored")
            target.with_suffix(".info.json").write_text(json.dumps({"id": self.key}))
            return subprocess.CompletedProcess(args, 0)

        probe = {"format": {"duration": "3600"},
                 "streams": [{"codec_type": "audio"}, {"codec_type": "video"}]}
        with patch("subprocess.Popen", SimulatedTransfer), patch("subprocess.run", side_effect=download), \
             patch("subprocess.check_output", return_value=json.dumps(probe).encode()):
            youtv.generate(self.root, channels)

    def test_offline_generation_keeps_previous_guide_when_pool_is_damaged(self):
        channel = dict(self.channel, name="One")
        self.seed(self.key)
        with patch("subprocess.run", side_effect=AssertionError("offline network access")):
            youtv.generate(self.root, [channel], offline=True)
            guide = self.root / "current/xmltv/youtv.101.xml"
            published = guide.read_bytes()
            (self.root / "media" / f"{self.key}.mp4").write_bytes(b"")
            with self.assertRaisesRegex(RuntimeError, "No playable media"):
                youtv.generate(self.root, [channel], offline=True)
            self.assertEqual(guide.read_bytes(), published)

    def test_one_download_two_channels_and_last_reference_eviction(self):
        self.seed(self.key)
        other = dict(self.channel, number=102)
        with patch("library.fetch") as fetch:
            library.refresh(self.db, self.root, other, set(), 1)
            fetch.assert_not_called()
        for n in [101, 102]:
            library.release(self.db, self.root, n, library.members(self.db, n)[0])
            self.assertEqual((self.root/"media/ABCDEFGHIJK.mp4").exists(), n == 101)
        self.assertEqual(self.db.execute("SELECT count(*) FROM episodes").fetchone()[0], 1)

    def test_published_items_protected_at_limit(self):
        self.seed("aaaaaaaaaaa")
        self.seed("bbbbbbbbbbb")
        channel = dict(self.channel, cache_gib=8/library.GIB)
        with patch("library.fetch") as fetch:
            library.refresh(self.db, self.root, channel, {"aaaaaaaaaaa", "bbbbbbbbbbb"}, 2)
            fetch.assert_not_called()
        self.assertEqual(len(library.members(self.db, 101)), 2)

    def test_size_limit_before_admission(self):
        path = self.root / (self.key + ".mp4")
        path.write_bytes(b"12345")
        with self.assertRaisesRegex(ValueError, "cache limit"):
            library.store(self.db, self.root, path, dict(id=self.key), 101, 4)
        self.assertEqual(library.members(self.db, 101), [])

    def test_cursor_and_last_good_catalogue_after_outage(self):
        entries = [{"id": f"{i:011}", "title": "Film"} for i in range(50)]
        response = subprocess.CompletedProcess([], 0, json.dumps({"entries": entries}))
        with patch("library.subprocess.run", return_value=response) as run:
            library.index(self.db, [self.channel, self.channel], 1)
            library.index(self.db, [self.channel], 2)
            self.assertEqual(run.call_count, 1)
            run.side_effect = subprocess.TimeoutExpired("yt-dlp", 120)
            library.index(self.db, [self.channel], 50000)
        self.assertEqual(tuple(self.db.execute("SELECT cursor,checked FROM scans").fetchone()), (46,1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM episodes").fetchone()[0], 51)

    def test_restricted_video_does_not_break_cached_playback(self):
        self.seed("aaaaaaaaaaa")
        with self.db:
            self.db.execute("INSERT INTO sources VALUES('source','aaaaaaaaaaa')")
        result = subprocess.CompletedProcess([], 1, "", "Sign in to confirm your age")
        with patch("subprocess.Popen", SimulatedTransfer), patch("library.subprocess.run", return_value=result):
            library.refresh(self.db, self.root, self.channel, set(), 123)
        self.assertEqual(list(library.playable(self.db, self.root, self.channel)), ["aaaaaaaaaaa"])
        self.assertEqual(self.db.execute("SELECT failure FROM episodes WHERE video=?",
                                        (self.key,)).fetchone()[0], "age restricted")

    def test_published_only_file_already_frees_enough_space_for_rotation(self):
        for key in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"):
            self.seed(key)
        with self.db:
            self.db.executemany("INSERT INTO sources VALUES('source',?)", [("aaaaaaaaaaa",), ("bbbbbbbbbbb",)])
        channel = dict(self.channel, cache_gib=12/library.GIB)
        videos = library.playable(self.db, self.root, channel, {"ccccccccccc"})
        now = datetime(2026, 12, 22, tzinfo=UTC)
        current = dict(video="ccccccccccc", start=now.isoformat(), finish=(now + timedelta(seconds=50)).isoformat())
        rows = timeline.schedule(videos, [current], now, 1)
        self.assertEqual(rows[0], current)
        self.assertEqual({r["video"] for r in rows[1:3]}, {"aaaaaaaaaaa", "bbbbbbbbbbb"})

    def test_channel_filter_and_retirement_do_not_cancel_published_airings(self):
        for key in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"):
            self.seed(key)
            with self.db:
                self.db.execute("INSERT INTO sources VALUES('source',?)", (key,))
        self.assertFalse(library.playable(self.db, self.root, dict(self.channel, sources=["other"])))
        videos = library.playable(self.db, self.root, dict(self.channel, cache_gib=12/library.GIB))
        retiring = next(k for k, v in videos.items() if v.get("retiring"))
        now = datetime(2026, 12, 22, tzinfo=UTC)
        current = dict(video=retiring, start=now.isoformat(), finish=(now + timedelta(seconds=50)).isoformat())
        rows = timeline.schedule(videos, [current], now, 1)
        self.assertEqual(rows[0], current)
        self.assertNotIn(retiring, [row["video"] for row in rows[1:]])

    def test_backfill_revisits_head_and_advances_with_overlap(self):
        entries = [{"id": f"{i:011}"} for i in range(50)]
        response = subprocess.CompletedProcess([], 0, json.dumps({"entries": entries}))
        with patch("library.subprocess.run", return_value=response) as run:
            library.index(self.db, [self.channel], 1)
            library.index(self.db, [self.channel], 43201)
            self.assertIn("1:10,46:95", run.call_args.args[0])
        self.assertEqual(self.db.execute("SELECT count(*) FROM episodes").fetchone()[0], 51)
