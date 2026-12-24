"""Exercise Channel changes through the authenticated inspector API."""
import base64
import json

import configuration
from tests.test_admin import AdminServer
from tests.test_availability import PlaybackFixture


class Channels(AdminServer):
    def setUp(self):
        super().setUp()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]

    def channels(self, body=None, status=200):
        code, data, _ = self.request("/api/channels", body, self.cookie)
        self.assertEqual(code, status, data)
        return json.loads(data)

    def test_creation_rejects_an_orphaned_legacy_history(self):
        history = self.root / "data/999/history.sqlite3"
        history.parent.mkdir(parents=True)
        history.touch()
        previous = self.channels()
        self.channels(dict(action="create", number=999, name="Other"), 400)
        self.assertEqual(self.channels(), previous)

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

    def test_branding_survives_restart_and_rejects_playlist_injection(self):
        self.channels(dict(action="create", number=101, name="One"))
        edit = dict(action="branding", number=101, group="Arts & Culture", description="An evening of jazz.")
        saved, = self.channels(edit)
        self.assertEqual(saved["group"], "Arts & Culture")
        self.assertEqual(saved["description"], "An evening of jazz.")
        self.assertNotIn("logo", saved)
        for fields in (dict(group='Films" tvg-logo="xxx'), dict(group="One\nTwo"),
                       dict(description=True), dict(logo_url="https://example.org")):
            self.channels(edit | fields, 400)
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        self.assertEqual(self.channels(), [saved])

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

    def test_branding_preserves_the_published_schedule(self):
        fixture = PlaybackFixture()
        fixture.prepare(self.root / "data")
        configuration.save(fixture.root, [fixture.first])
        fixture.generate(0, [fixture.first])
        schedule = fixture.feed / "101/playout/0_4102444800.json"
        guide = fixture.feed / "xmltv/youtv.101.xml"
        original = schedule.read_bytes(), guide.read_bytes()
        for logo in (RED, WIDE, None):
            self.channels(dict(action="branding", number=101, group="Arts", description="Jazz", logo=logo))
            fixture.generate(0, configuration.load(fixture.root), offline=True)
            listing, = json.loads((fixture.feed / "lineup.json").read_text())["channels"]
            self.assertEqual((listing["tvg_id"], listing["group"]), ("youtv.101", "Arts"))
            if logo:
                image = fixture.feed / listing["logo"].lstrip("/")
                self.assertEqual(image.read_bytes(), base64.b64decode(logo))
            else:
                self.assertNotIn("logo", listing)
            self.assertEqual((schedule.read_bytes(), guide.read_bytes()), original)

    def test_replace_or_remove_logo_without_losing_branding_on_bad_upload(self):
        self.channels(dict(action="create", number=101, name="One"))
        edit = dict(action="branding", number=101, group="", description="")
        saved = self.channels(dict(edit, logo=RED))
        self.assertEqual(saved[0]["logo"], RED)
        for logo in ("not base64!", "PHN2Zy8+", RED[:-8], RED.replace("GP4", "GQ4"),
                     TOO_WIDE, "A" * 90000, False, ""):
            self.channels(dict(edit, logo=logo, group="Unwanted"), 400)
        self.assertEqual(self.channels(), saved)
        self.channels(dict(edit, logo=WIDE))
        self.assertEqual(self.channels(edit)[0]["logo"], WIDE)
        self.assertNotIn("logo", self.channels(dict(edit, logo=None))[0])


# Static 1, 2 and 513 pixel wide RGBA PNGs.
RED = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="
WIDE = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAYAAAD0In+KAAAAEUlEQVR4nGP8z8Dwn4GBgQEADQUCAOAHawIAAAAASUVORK5CYII="
TOO_WIDE = "iVBORw0KGgoAAAANSUhEUgAAAgEAAAABCAYAAABHeX1IAAAAGklEQVR4nO3BAQEAAAgCIPs/WocEXJMGAHhnBfUCACxaTbIAAAAASUVORK5CYII="
