"""Optional black-box smoke test. See README for the isolated Docker invocation."""
from datetime import UTC, datetime, timedelta
import base64
import json
import os
from pathlib import Path
import subprocess
import time
import unittest
from urllib.request import urlopen
import xml.etree.ElementTree as ET

import broadcast
from tests.test_channels import RED, WIDE


@unittest.skipUnless(os.getenv("YOUTV_TEST_FEED"), "requires a disposable broadcaster and data volume")
class BroadcastTransition(unittest.TestCase):
    def test_rename_and_quality_across_tunes(self):
        root = Path(os.environ["YOUTV_TEST_DATA"]).absolute()
        base = os.environ["YOUTV_TEST_FEED"]
        now = datetime.now(UTC) - timedelta(seconds=2)
        rows = [dict(video="sample", start=(now + timedelta(seconds=i)).isoformat(),
                     finish=(now + timedelta(seconds=i + 30)).isoformat())
                for i in range(0, 600, 30)]
        videos = {"sample": dict(title="Sample", path=str(root / "source.mp4"))}

        def read(url):
            with urlopen(url, timeout=40) as response:
                return response.read().decode()

        def tune():
            for i in range(3):
                try:
                    return read(base + "/channel/101.m3u8").splitlines()[-1]
                except OSError:
                    if i == 2:
                        raise
                    time.sleep(1)

        def height(url):
            data = subprocess.check_output(["ffprobe", "-loglevel", "error", "-select_streams",
                                            "v:0", "-show_entries", "stream=height", "-of", "json",
                                            url], timeout=40)
            return json.loads(data)["streams"][0]["height"]

        def change(name, target, logo):
            channel = dict(number=101, name=name, height=target, group=name,
                           logo=logo)
            broadcast.publish_lineup(root, [(channel, videos, rows)])
            self.assertIn(f'tvg-name="{name}"', read(base + "/channels.m3u"))
            self.assertIn(f'group-title="{name}"', read(base + "/channels.m3u"))

            guide = ET.fromstring(read(base + "/xmltv.xml"))
            icon = guide.find("channel[@id='youtv.101']/icon").get("src")
            self.assertTrue(icon.startswith(base + "/logos/"))
            self.assertIn(f'tvg-logo="{icon}"', read(base + "/channels.m3u"))
            with urlopen(icon, timeout=5) as response:
                self.assertEqual(response.headers["Content-Type"], "image/png")
                self.assertEqual(response.read(), base64.b64decode(logo))
            self.assertEqual(guide.findtext("channel/display-name"), "101 " + name)
            self.assertEqual([e.get("start") for e in guide.findall("programme")],
                             [broadcast.guide_time(r["start"]) for r in rows])

        change("First", 720, RED)
        original = tune()
        self.assertEqual(height(original), 720)
        change("Second", 1080, WIDE)
        self.assertEqual(height(tune()), 1080)
        self.assertEqual(height(original), 720)
        with self.assertRaises(ET.ParseError):
            broadcast.publish_lineup(root, [(dict(number=101, name="Third"),
                                             {"sample": dict(videos["sample"], title="\0")}, rows)])
        self.assertIn('tvg-name="Second"', read(base + "/channels.m3u"))
        self.assertEqual(height(tune()), 1080)
