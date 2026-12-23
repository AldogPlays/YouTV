"""Exercise Channel changes through the authenticated inspector API."""
import json

import configuration
from test_admin import AdminServer
from test_availability import PlaybackFixture


class Channels(AdminServer):
    def setUp(self):
        super().setUp()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]

    def channels(self, body=None, status=200):
        code, data, _ = self.request("/api/channels", body, self.cookie)
        self.assertEqual(code, status, data)
        return json.loads(data)

    def test_create_rename_and_restart(self):
        self.assertEqual(self.channels(), [])
        self.channels(dict(action="create", number=101, name="One"))
        self.channels(dict(action="create", number=102, name="Two"))
        self.channels(dict(action="rename", number=102, name="  Second  "))
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        one, two = self.channels()
        self.assertEqual((one["number"], one["name"]), (101, "One"))
        self.assertEqual((two["number"], two["name"]), (102, "Second"))
        self.assertEqual(two["sources"], [])
        self.assertEqual(two["state"], "empty")

    def test_invalid_edits_leave_the_lineup_untouched(self):
        original = self.channels(dict(action="create", number=1, name="One"))
        for number in (1, -2, 0, True, 1.5, "2", None):
            self.channels(dict(action="create", number=number, name="Other"), 400)
        for name in ("", "  ", "Bad\nName", None, 12):
            self.channels(dict(action="rename", number=1, name=name), 400)
        self.channels(dict(action="rename", number=True, name="Other"), 400)
        self.channels(dict(action="rename", number=2, name="Other"), 400)
        self.channels(dict(action="rename", number=1, name="Other", sources=[]), 400)
        self.assertEqual(self.channels(), original)

    def test_disable_and_resume_cached_channel(self):
        fixture = PlaybackFixture()
        fixture.prepare(self.root / "data")
        configuration.save(fixture.root, [fixture.first, fixture.other])

        def publish(hour):
            return fixture.generate(hour, configuration.load(fixture.root), offline=hour > 0)

        self.assertEqual(publish(0), ["101", "102"])
        self.assertEqual(self.channels()[0]["state"], "on-air")
        disabled, other = self.channels(dict(action="disable", number=101))
        self.assertEqual(disabled["state"], "disabled")
        self.assertEqual(other["state"], "on-air")
        self.assertEqual(publish(1), ["102"])
        self.channels(dict(action="enable", number=101))
        self.assertEqual(publish(2), ["101", "102"])
        restored, other = self.channels()
        self.assertEqual(restored["sources"], fixture.first["sources"])
        self.assertEqual(restored["state"], "on-air")
