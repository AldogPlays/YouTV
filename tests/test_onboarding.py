"""First playback through the administrator API and published guide."""
import json
import subprocess
from unittest.mock import patch
import xml.etree.ElementTree as ET

import configuration

from tests.test_admin import AdminServer
from tests.test_availability import PlaybackFixture


class FirstPlayback(AdminServer):
    def setUp(self):
        super().setUp()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]

    def api(self, path, body=None):
        status, data, _ = self.request("/api/" + path, body, self.cookie)
        self.assertEqual(status, 200, data)
        return json.loads(data)

    def test_resume_channel_inspector_until_first_publication(self):
        self.api("onboarding", {"step": "channels"})
        self.api("channels", dict(action="create", number=101, name="One"))
        self.assertEqual(self.api("onboarding")["step"], "channels")
        self.assertEqual(self.api("onboarding")["availability"][0]["state"], "empty")

        source = dict(number=101, action="preview", url="https://youtube.com/watch?v=ABCDEFGHIJK")
        self.assertEqual(self.request("/api/sources", source, self.cookie)[0], 400)
        playlist = "https://www.youtube.com/playlist?list=PL123"
        metadata = json.dumps(dict(_type="playlist", title="My Playlist"))
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, metadata)):
            preview = self.api("sources", dict(source, url=playlist))
        self.api("sources", dict(number=101, action="add", token=preview["token"]))
        fixture = PlaybackFixture()
        fixture.prepare(self.root / "data")
        channels = configuration.load(fixture.root)
        fixture.outages.add(playlist)
        self.assertEqual(fixture.generate(0, channels), [])
        self.assertEqual(self.api("onboarding")["availability"][0]["state"], "failed")
        fixture.outages.clear()
        self.assertEqual(fixture.generate(1, channels), ["101"])
        state = self.api("onboarding")
        self.assertEqual(state["step"], "jellyfin")
        self.assertEqual(state["availability"][0]["state"], "on-air")
        programmes = ET.parse(fixture.feed / "xmltv/youtv.101.xml").findall("programme")
        self.assertEqual(programmes[0].get("stop"), programmes[1].get("start"))
