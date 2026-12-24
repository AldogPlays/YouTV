"""Exercise shared Source policy through published listings and transfers."""
import json
import os
from unittest.mock import patch
import subprocess
from pathlib import Path

from tests.test_downloads import TransferFixture


class Eligibility(TransferFixture):
    def setUp(self):
        super().setUp()
        self.source = self.channels[0]["sources"][0]
        self.episode = dict(id="ABCDEFGHIJK", title="A Travel Film", duration=3600,
                            timestamp=1797983999)

    def downloader(self, args, **kwargs):
        if args[-1].endswith("playlist?list=WL"):
            return subprocess.CompletedProcess(args, 0, '{"id":"WL"}')
        if "--flat-playlist" in args:
            return subprocess.CompletedProcess(args, 0, json.dumps(self.episode))
        result = super().downloader(args, **kwargs)
        path = Path(args[args.index("-o") + 1]).parent / "ABCDEFGHIJK.info.json"
        path.write_text(json.dumps(self.episode))
        return result

    def guide(self, number):
        path = self.data / f"current/{number}/schedule.json"
        return json.loads(path.read_text()) if path.exists() else []

    def test_refresh_supplies_missing_duration_and_date_for_filtered_episode(self):
        self.channels = [dict(self.channels[0], filters={self.source: dict(min_seconds=120, from_date="2026-12-01")})]
        complete = self.episode
        self.episode = dict(id="ABCDEFGHIJK", title="Upcoming")
        self.generate()
        self.assertFalse(self.transfers)
        self.episode = complete
        self.clock += 13 * 3600
        self.generate()
        self.assertTrue(self.guide(101))

    def test_inclusive_bounds_and_keyword_changes_preserve_published_airings(self):
        rules = dict(min_seconds=3600, max_seconds=3600, from_date="2026-12-22",
                     to_date="2026-12-22", include=["other", "travel"], exclude=["trailer"])
        self.channels[0]["filters"] = {self.source: rules}
        self.channels[1]["filters"] = {self.source: dict(rules, exclude=["FILM"])}
        self.generate()
        original = self.guide(101)
        self.assertEqual(len(original), 24)
        self.assertFalse(self.guide(102))
        rules["max_seconds"] = 3599
        rules["min_seconds"] = 0
        self.clock += 3600
        self.generate(offline=True)
        self.assertEqual(self.guide(101), original[1:])

    def test_creator_shorts_and_archives_require_opt_in(self):
        def browse(args, **kwargs):
            if "--flat-playlist" in args and not args[-1].endswith("/shorts"):
                return subprocess.CompletedProcess(args, 0, json.dumps(dict(self.episode, live_status="was_live",
                                                                           id="abcdefghijk")))
            return original(args, **kwargs)

        original = self.downloader
        self.channels[1]["filters"] = {self.source: dict(shorts=True)}
        with patch.object(self, "downloader", side_effect=browse):
            self.generate()
        self.assertEqual(self.transfers, ["https://www.youtube.com/watch?v=ABCDEFGHIJK"])
        self.assertFalse(self.guide(101))
        self.assertEqual(len(self.guide(102)), 24)

    def test_restricted_download_requires_session_and_cached_playout_respects_opt_out(self):
        self.enterContext(patch.dict(os.environ, YOUTV_PRIVATE=str(self.root / "private")))
        self.episode["age_limit"] = 18
        self.generate()
        self.assertFalse(self.transfers)
        self.assertEqual(self.jobs()["failures"][0]["failure"], "age restricted")
        cookies = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2000000000\tSID\tsynthetic\n"
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, '{"id":"WL"}')):
            self.assertEqual(self.request("/api/youtube", dict(action="upload", cookies=cookies), self.cookie)[0], 200)
        self.clock += 1
        self.channels[1]["allow_restricted"] = False
        self.generate()
        self.assertEqual(len(self.transfers), 1)
        original = self.guide(101)
        self.assertEqual(len(original), 24)
        self.assertFalse(self.guide(102))
        self.channels[0]["allow_restricted"] = False
        self.clock += 3600
        self.generate(offline=True)
        self.assertEqual(self.guide(101), original[1:])

    def test_playlist_archive_with_upload_date(self):
        source = "https://www.youtube.com/playlist?list=PL123"
        self.episode.pop("timestamp")
        self.episode.update(upload_date="20261222", was_live=True)
        for channel in self.channels:
            channel["sources"] = [source]
        self.channels[1]["filters"] = {source: dict(videos=False, streams=True, from_date="2026-12-22")}
        self.generate()
        self.assertEqual(len(self.guide(102)), 24)
        self.assertEqual(len(self.guide(101)), 0)

    def test_missing_transfer_metadata_retains_catalogue_date_and_title(self):
        self.channels[0]["filters"] = {self.source: dict(include=["travel"], to_date="2026-12-22")}
        original = self.downloader

        def sparse(args, **kwargs):
            result = original(args, **kwargs)
            if "-o" in args:
                path = Path(args[args.index("-o") + 1]).parent / "ABCDEFGHIJK.info.json"
                path.write_text(json.dumps({"id": "ABCDEFGHIJK"}))
            return result

        with patch.object(self, "downloader", side_effect=sparse):
            self.generate()
        self.assertEqual(len(self.guide(101)), 24)
