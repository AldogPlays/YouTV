"""Programming defaults through HTTPS and their effect on published playout."""
import json
import random
import subprocess
from pathlib import Path

from tests.test_downloads import TransferFixture

import configuration
from tests.test_admin import AdminServer
from tests.test_availability import PlaybackFixture


class Programming(AdminServer):
    def setUp(self):
        super().setUp()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        self.data = self.root / "data"

    def api(self, body=None, *, path="/api/programming", status=200):
        code, data, _ = self.request(path, body, self.cookie)
        self.assertEqual(code, status, data)
        return json.loads(data)

    def test_imported_overrides_and_inherited_defaults_survive_restart(self):
        legacy = self.root / "channels.toml"
        legacy.write_text("""
[[channels]]
number = 1
name = "One"
sources = []
cache_gib = 10
height = 1080
freshness = 3.5
[[channels]]
number = 2
name = "Two"
sources = []
""")
        configuration.load(self.data, legacy)
        self.assertEqual(self.api(), dict(height=1080, freshness=2, cache_gib=10))
        defaults = dict(height=720, freshness=1, cache_gib=25)
        self.api(defaults)
        self.api(dict(number=2, freshness=10))
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        self.assertEqual(self.api(), defaults)
        one, two = self.api(path="/api/channels")
        self.assertEqual((one["height"], one["freshness"], one["cache_gib"]), (1080, 3.5, 10))
        self.assertEqual(two["freshness"], 10)
        self.assertNotIn("height", two)
        self.api(dict(number=1, cache_gib=None))
        self.api(dict(number=2, freshness=None))
        one, two = self.api(path="/api/channels")
        self.assertNotIn("freshness", two)
        self.assertEqual(one["height"], 1080)
        self.assertEqual([c["budget_bytes"] for c in self.api(path="/api/storage")["channels"]],
                         [25 * 2**30, 25 * 2**30])

    def test_invalid_changes_leave_both_scopes_untouched(self):
        original = self.api(dict(action="create", number=1, name="One"), path="/api/channels")
        defaults = self.api()
        for bad in [dict(height=480), dict(height="720"), dict(freshness=True),
                    dict(freshness=0.9), dict(freshness=10.1), dict(cache_gib=0),
                    dict(cache_gib=-1), dict(cache_gib="1"), dict(quality=720)]:
            for scope in ({}, {"number": 1}):
                self.api({"height": 720, **scope, **bad}, status=400)
        self.api(dict(freshness=None), status=400)
        self.api(dict(number=True, height=720), status=400)
        self.assertEqual(self.api(), defaults)
        self.assertEqual(self.api(path="/api/channels"), original)

    def test_default_and_override_change_future_playout_without_reordering_the_guide(self):
        fixture = PlaybackFixture()
        fixture.prepare(self.data)
        configuration.save(self.data, [fixture.first, fixture.other])

        def publish(hour):
            fixture.generate(hour, configuration.load(self.data), offline=hour > 0)

        def target(number):
            channel = json.loads((fixture.feed / str(number) / "channel.json").read_text())
            return channel["normalization"]["video"]["height"]

        def items():
            return json.loads((fixture.feed / "101/playout/0_4102444800.json").read_text())["items"]

        publish(0)
        initial = items()
        self.assertEqual(target(101), 1080)
        self.api(dict(height=720, freshness=10, cache_gib=30))
        self.assertEqual(self.api(path="/api/application")["state"], "saved")
        self.assertEqual(target(101), 1080)
        self.api(dict(number=102, height=1080))
        publish(1)
        self.assertEqual(self.api(path="/api/application")["state"], "applied")
        self.assertEqual((target(101), target(102)), (720, 1080))
        self.assertEqual(self.api(path="/api/download-settings")["quality"], 1080)
        self.assertEqual(items()[:-1], initial[1:])
        self.assertEqual(items()[-1]["start"], initial[-1]["finish"])
        self.api(dict(number=102, height=None))
        publish(2)
        self.assertEqual(target(102), 720)
        self.assertEqual(self.api(path="/api/onboarding")["channels"][0]["cache_gib"], 30)


class Freshness(TransferFixture):
    def downloader(self, args, **kwargs):
        if "--flat-playlist" not in args:
            path = Path(args[args.index("-o") + 1]).parent / (args[-1].split("=")[-1] + ".mp4")
            path.write_bytes(b"episode")
            path.with_suffix(".info.json").write_text(json.dumps(dict(id=path.stem, duration=300)))
            return subprocess.CompletedProcess(args, 0)
        entries = [dict(id=f"{i:011}", duration=300, timestamp=self.clock if i == 0 else 1)
                   for i in range(16)]
        return subprocess.CompletedProcess(args, 0, json.dumps(dict(entries=entries)))

    def test_new_releases_receive_more_future_airings_only_on_the_boosted_channel(self):
        self.request("/api/download-settings", dict(target_hours=24), self.cookie)
        self.duration = "300"
        self.generate()
        for edit in [dict(freshness=10), dict(number=102, freshness=1)]:
            self.assertEqual(self.request("/api/programming", edit, self.cookie)[0], 200)
        self.channels = configuration.load(self.data)
        self.clock += 86400
        self.addCleanup(random.setstate, random.getstate())
        random.seed(42)
        self.generate(offline=True)

        def new_airings(number):
            path = self.data / f"current/{number}/playout/0_4102444800.json"
            files = [Path(item["source"]["path"]).stem for item in json.loads(path.read_text())["items"]]
            self.assertEqual(len(files), 288)
            self.assertEqual(len(set(files)), 16)
            self.assertTrue(all(a != b for a, b in zip(files, files[1:])))
            return files.count("00000000000")

        self.assertGreater(new_airings(101), 2 * new_airings(102))

    def test_rolling_guide_promotes_a_new_release_with_higher_freshness(self):
        self.duration = "300"
        self.channels[0]["freshness"] = 10
        self.channels[1]["freshness"] = 1
        self.generate()

        def position(number):
            guide = self.data / f"current/{number}/guide.json"
            return [r["video"] for r in json.loads(guide.read_text())].index("00000000000")

        self.assertLess(position(101), position(102))
