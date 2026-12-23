"""Source administration through authenticated HTTP and published listings."""
import json
import subprocess
from unittest.mock import patch

import configuration
from test_availability import PlaybackFixture
from test_admin import AdminServer


class Sources(AdminServer):
    creator = "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv/videos"
    artwork = "https://yt3.ggpht.com/creator"

    def setUp(self):
        super().setUp()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        for number in (101, 102):
            self.call("/api/channels", dict(action="create", number=number, name=str(number)))

    def call(self, path, body=None, status=200):
        code, data, _ = self.request(path, body, self.cookie)
        self.assertEqual(code, status, data)
        return json.loads(data)

    def source(self, action, number=101, status=200, **fields):
        return self.call("/api/sources", dict(action=action, number=number, **fields), status)

    def preview(self, **metadata):
        result = subprocess.CompletedProcess([], 0, json.dumps(dict(
            _type="playlist", channel="Ada", channel_id="UCabcdefghijklmnopqrstuv",
            thumbnails=[{"url": self.artwork}], entries=[], **metadata)))
        with patch("subprocess.run", return_value=result):
            return self.source("preview", url="https://m.youtube.com/@ada?si=tracking")

    def test_preview_creator_before_assignment(self):
        preview = self.preview()
        self.assertEqual((preview["type"], preview["name"], preview["thumbnail"], preview["url"]),
                         ("Creator", "Ada", self.artwork, self.creator))
        self.assertEqual(self.call("/api/channels")[0]["sources"], [])

    def test_confirmation_shared_source_and_duplicate(self):
        token = self.preview()["token"]
        self.source("add", token="invented", status=400)
        self.source("add", token=token)
        self.source("add", token=token, status=400)
        self.source("add", number=102, token=token)
        for channel in self.call("/api/channels"):
            self.assertEqual(channel["sources"], [self.creator])

    def test_video_urls_foreign_hosts_and_failed_discovery(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("yt-dlp", 30)) as run:
            for url in ("https://youtube.com/watch?v=ABCDEFGHIJK&list=PL123",
                        "https://youtu.be/ABCDEFGHIJK", "https://youtube.com/shorts/ABCDEFGHIJK",
                        "https://youtube.com@invalid.org/@foo", "https://youtube.com.evil/@foo",
                        "https://youtube.com/channel/%2e%2e", None):
                self.source("preview", url=url, status=400)
            run.assert_not_called()
            self.source("preview", url=self.creator, status=400)
        self.assertEqual(self.call("/api/channels")[0]["sources"], [])

    def test_playlist_preview_uses_first_episode_art_when_cover_is_missing(self):
        url = "https://www.youtube.com/playlist?list=PL123"
        result = subprocess.CompletedProcess([], 0, json.dumps(dict(
            _type="playlist", title="Cooking", entries=[{"id": "ABCDEFGHIJK"}])))
        with patch("subprocess.run", return_value=result):
            preview = self.source("preview", url=url + "&si=tracking")
        self.assertEqual((preview["type"], preview["name"], preview["thumbnail"]),
                         ("Playlist", "Cooking", "https://i.ytimg.com/vi/ABCDEFGHIJK/hqdefault.jpg"))
        self.source("add", token=preview["token"])
        self.assertEqual(self.call("/api/channels")[0]["sources"], [url])

    def test_removing_last_source_keeps_published_airings_and_shared_media(self):
        fixture = PlaybackFixture()
        fixture.prepare(self.root / "data")
        first = dict(fixture.first, freshness=4, height=720)
        other = dict(fixture.other, sources=first["sources"])
        configuration.save(fixture.root, [first, other])
        self.assertEqual(fixture.generate(0, [first, other]), ["101", "102"])
        guide = fixture.feed / "101/schedule.json"
        original = json.loads(guide.read_text())
        self.source("remove", url=first["sources"][0])
        channels = configuration.load(fixture.root)
        self.assertEqual(channels, [dict(first, sources=[]), other])
        self.assertEqual(fixture.generate(1, channels, offline=True), ["101", "102"])
        self.assertEqual(json.loads(guide.read_text()), original[1:])
        self.assertEqual(fixture.generate(2, channels), ["101", "102"])
        self.assertEqual(json.loads(guide.read_text()), original[2:])
        self.assertEqual(len(json.loads((fixture.feed / "102/schedule.json").read_text())), 24)
        self.assertEqual(next((fixture.root / "media").glob("*.mp4")).read_bytes(), b"episode")

    def test_filter_assignment_and_validation(self):
        token = self.preview()["token"]
        self.source("add", token=token)
        self.source("add", number=102, token=token)
        filters = dict(videos=False, shorts=True, streams=True, min_seconds=1, max_seconds=120,
                       include=["Travel"], exclude=["Trailer"], from_date="2026-01-01", to_date="2026-12-31")
        self.source("filters", url=self.creator, filters=filters)
        self.source("age", allow_restricted=False)
        for fields in (dict(min_seconds=121), dict(max_seconds=-1), dict(from_date="2027-01-01"),
                       dict(from_date="2026-02-29"), dict(videos=1), dict(include="Bad")):
            self.source("filters", url=self.creator, filters=filters | fields, status=400)
        first, other = self.call("/api/channels")
        self.assertEqual(first["filters"], {self.creator: filters})
        self.assertFalse(first["allow_restricted"])
        self.assertNotIn("filters", other)
        self.assertNotIn("allow_restricted", other)
        self.source("remove", url=self.creator)
        self.source("add", token=token)
        self.assertFalse(self.call("/api/channels")[0].get("filters"))
