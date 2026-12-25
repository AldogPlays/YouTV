"""Exercise generated playout through time, storage and downloader boundaries."""
from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess
from tests.test_downloads import SimulatedTransfer
from tempfile import TemporaryDirectory
from tests.fixtures import MediaTestCase
from unittest.mock import patch
import xml.etree.ElementTree as ET

import youtv


class PlaybackFixture:
    def prepare(self, root):
        self.root = root
        self.feed = self.root / "current"
        self.first = dict(number=101, name="One", sources=["https://www.youtube.com/@one"])
        self.other = dict(number=102, name="Two", sources=["https://www.youtube.com/@two"])
        self.outages = set()
        self.malformed = set()

    def downloader(self, args, **kwargs):
        if "--flat-playlist" in args:
            if args[-1] in self.malformed:
                return subprocess.CompletedProcess(args, 0, json.dumps({"entries": [123]}))
            if args[-1] in self.outages:
                raise subprocess.TimeoutExpired("yt-dlp", 120)
            video = "ABCDEFGHIJK" if args[-1].endswith("one") else "abcdefghijk"
            return subprocess.CompletedProcess(args, 0, json.dumps({"id": video}))
        video = args[-1].split("=")[-1]
        path = Path(args[args.index("-o") + 1]).parent / (video + ".mp4")
        path.write_bytes(b"episode")
        path.with_suffix(".info.json").write_text(json.dumps({"id": video}))
        return subprocess.CompletedProcess(args, 0)

    def generate(self, hour, channels, offline=False):
        clock = datetime(2026, 12, 22, hour, tzinfo=UTC)
        probe = {"format": {"duration": "3600"},
                 "streams": [{"codec_type": "audio"}, {"codec_type": "video"}]}
        with patch("subprocess.Popen", SimulatedTransfer), patch("subprocess.run", side_effect=self.downloader), \
             patch("subprocess.check_output", return_value=json.dumps(probe).encode()), \
             patch("time.time", return_value=clock.timestamp()):
            youtv.generate(self.root, channels, fetch=True, offline=offline)
        return [row["number"] for row in json.loads((self.feed / "lineup.json").read_text())["channels"]]


class IndependentChannels(PlaybackFixture, MediaTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.prepare(Path(temp.name))

    def test_failed_scan_does_not_block_hourly_extension_or_recovery(self):
        channels = [self.other, self.first]
        self.outages.add(self.other["sources"][0])
        self.assertEqual(self.generate(0, channels), ["101"])
        guide = self.feed / "xmltv/youtv.101.xml"
        original = ET.parse(guide).findall("programme")
        self.outages.add(self.first["sources"][0])
        self.assertEqual(self.generate(1, channels), ["101"])
        self.assertEqual(ET.parse(guide).find("programme").attrib, original[1].attrib)
        self.assertEqual(self.generate(2, channels, offline=True), ["101"])
        previous = ET.parse(guide).findall("programme")
        self.outages.clear()
        self.assertEqual(self.generate(3, channels), ["102", "101"])
        extended = ET.parse(guide).findall("programme")
        self.assertEqual(extended[0].attrib, previous[1].attrib)
        self.assertEqual(extended[-1].get("stop"), "20261222050000 +0000")

    def test_empty_startup_and_disabled_channel_leave_no_playout(self):
        channels = [dict(self.first, sources=[]), dict(self.other, enabled=False)]
        self.assertEqual(self.generate(0, channels), [])
        self.assertEqual(list((self.feed / "xmltv").iterdir()), [])
        self.assertEqual(self.generate(1, [self.first, channels[1]]), ["101"])

    def test_damaged_channel_schedule_does_not_block_the_other_channel(self):
        channels = [self.first, self.other]
        self.generate(0, channels)
        (self.feed / "101/schedule.json").write_text("[")
        self.assertEqual(self.generate(1, channels, offline=True), ["102"])
        self.assertEqual(self.generate(2, channels), ["101", "102"])

    def test_invalid_source_response_does_not_block_another_channel(self):
        self.malformed.add(self.other["sources"][0])
        self.assertEqual(self.generate(0, [self.other, self.first]), ["101"])
