"""Configuration recovery through the authenticated Settings API."""
import json
import os
import subprocess
from unittest.mock import patch

from tests.test_admin import AdminServer


class Backups(AdminServer):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, YOUTV_PRIVATE=str(self.root / "private")))
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]

    def api(self, path, body=None, expected=200):
        status, data, _ = self.request("/api/" + path, body, self.cookie)
        self.assertEqual(status, expected, data)
        self.assertNotIn(self.cookie.split("=", 1)[1], data)
        self.assertNotIn("secret-", data)
        return json.loads(data)

    def test_export_excludes_live_credentials(self):
        from tests.test_youtube_session import YouTubeSession
        self.assertEqual(self.request("/api/backup")[0], 401)
        result = subprocess.CompletedProcess([], 0, '{"id":"WL","entries":[]}', "")
        with patch("subprocess.run", return_value=result), patch("admin.notifications.HTTPSConnection"):
            self.api("youtube", dict(action="upload", cookies=YouTubeSession.cookies))
            self.api("notifications", dict(action="connect", webhook="https://discord.com/api/webhooks/123/secret-hook"))
        self.api("channels", dict(action="create", number=101, name="Jazz"))
        self.api("programming", dict(number=101, freshness=8))
        self.api("download-settings", dict(quality=720))
        backup = self.api("backup")
        self.assertEqual(backup["channels"], [dict(number=101, name="Jazz", sources=[], freshness=8)])
        self.assertEqual(backup["preferences"]["quality"], 720)
        self.assertEqual(self.api("restore", backup)["disconnected"], [])

    def test_clean_migration_and_restart(self):
        from tests.test_channels import RED
        self.api("channels", dict(action="create", number=101, name="Jazz"))
        self.api("channels", dict(action="branding", number=101, group="Music", description="Live", logo=RED))
        self.api("programming", dict(height=720, freshness=4))
        self.api("programming", dict(number=101, height=1080))
        self.api("storage", dict(global_gib=88, cache_gib=6, reserve_gib=2))
        self.api("download-settings", dict(quality=1440, target_hours=12, auto_retry=False,
                 concurrency=4, bandwidth_mib=7, scan_hours=3, window_start="23:00", window_end="04:00"))
        backup = self.api("backup")
        self.root = self.root / "new"
        self.root.mkdir()
        os.environ["YOUTV_PRIVATE"] = str(self.root / "private")
        self.start()
        self.cookie = self.request("/api/setup", self.password)[2].split(";")[0]
        self.assertEqual(self.api("channels"), [])
        result = self.api("restore", backup)
        self.assertEqual(result["disconnected"], ["YouTube", "Discord"])
        self.server.shutdown()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        self.assertEqual(self.api("backup"), backup)
        self.assertEqual(self.api("channels")[0]["logo"], RED)
        self.assertEqual(self.api("programming"), dict(cache_gib=6, height=720, freshness=4))
        self.assertEqual(self.api("download-settings")["window_end"], "04:00")

    def test_bad_import_never_changes_working_settings(self):
        self.api("channels", dict(action="create", number=101, name="Jazz"))
        original = self.api("backup")
        channel = original["channels"][0]
        changed = original | {"preferences": original["preferences"] | dict(quality=480)}
        for bad in [dict(name="Bad\nname"), dict(group='Group"'), dict(logo="broken"),
                    dict(sources=["https://youtube.com/channel/%2e%2e/videos"]),
                    dict(sources=["https://youtube.com/@one", "https://www.youtube.com/@one/videos"]),
                    dict(sources=["file:///etc/passwd"]), dict(allow_restricted=0), dict(number=103)]:
            self.api("restore", changed | dict(channels=[channel | bad]), 400)
        for bad in [dict(version=True), dict(excluded=["invalid"]), dict(channels=None), dict(cookie="x"),
                    dict(preferences=changed["preferences"] | dict(auto_retry="yes"))]:
            self.api("restore", changed | bad, 400)
        self.assertEqual(self.api("backup"), original)

    def test_rolling_backups_survive_restart_and_recover_previous_edits(self):
        self.api("channels", dict(action="create", number=1, name="Arts"))
        for i in range(12):
            self.api("download-settings", dict(scan_hours=i + 1))
        self.server.shutdown()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        history = self.api("backups")
        self.assertEqual(len(history), 10)
        old = self.api(f"backup?id={history[-1]['id']}")
        self.assertEqual(old["preferences"]["scan_hours"], 2)
        self.api("restore", old)
        self.assertEqual(self.api("download-settings")["scan_hours"], 2)
        latest = self.api("backups")[0]
        self.assertEqual(self.api(f"backup?id={latest['id']}")["preferences"]["scan_hours"], 12)

    def test_large_lineup_import_has_separate_authenticated_limit(self):
        for number in range(12):
            self.api("channels", dict(action="create", number=number+1, name="Jazz"))
        backup = self.api("backup")
        for channel in backup["channels"]:
            channel["sources"] = [f"https://youtube.com/@creator{i}" for i in range(3000)]
        self.api("restore", backup)
        self.assertEqual(self.api("backup"), backup)

    def test_identity_conflicts_and_pending_deletion_roll_back_every_setting(self):
        self.api("channels", dict(action="create", number=101, name="Music"))
        old = self.api("backup")
        self.api("channels", dict(action="create", number=102, name="Science"))
        self.api("channels", dict(action="rename", number=101, name="Jazz"))
        self.api("restore", old)
        self.assertEqual([c["name"] for c in self.api("channels")], ["Music", "Science"])
        self.api("restore", old | dict(identities={"101": "a" * 32}), 400)
        review = self.api("channels/deletion", dict(number=101))
        self.api("channels/deletion", dict(number=101, confirm=review["token"]))
        self.api("programming", dict(freshness=10))
        current = self.api("backup")
        versions = self.api("backups")
        self.api("restore", old, 400)
        self.assertEqual(self.api("backup"), current)
        self.assertEqual(self.api("backups"), versions)

    def test_both_exclusion_scopes_restore_before_indexing(self):
        self.api("channels", dict(action="create", number=101, name="Music"))
        backup = self.api("backup")
        backup["excluded"] = ["ABCDEFGHIJK"]
        channel = backup["channels"][0]
        source = "https://www.youtube.com/@creator/videos"
        channel.update(sources=[source], excluded=["ABCDEFGHIJK"], allow_restricted=False,
                       filters={source: dict(include=["concert"], streams=True)})
        self.api("restore", backup)
        self.assertEqual(self.api("backup"), backup)
        episode, = self.api("library?availability=excluded")["episodes"]
        self.assertEqual(episode["excluded"], [None, 101])
        self.api("library", dict(video="ABCDEFGHIJK", channel=None, excluded=False))
        version = self.api("backups")[0]
        self.assertEqual(self.api(f"backup?id={version['id']}"), backup)

    def test_restore_preserves_published_airings_and_media(self):
        import configuration
        from tests.test_availability import PlaybackFixture
        player = PlaybackFixture()
        player.prepare(self.root / "data")
        configuration.save(player.root, [player.first])
        self.assertEqual(player.generate(0, [player.first]), ["101"])
        backup = self.api("backup")
        guide = player.feed / "xmltv/youtv.101.xml"
        schedule = player.feed / "101/playout/0_4102444800.json"
        before = guide.read_bytes(), schedule.read_bytes()
        self.api("channels", dict(action="rename", number=101, name="Other"))
        self.api("restore", backup)
        self.assertEqual(player.generate(0, configuration.load(player.root), offline=True), ["101"])
        self.assertEqual((guide.read_bytes(), schedule.read_bytes()), before)
        self.assertEqual((player.root / "media/ABCDEFGHIJK.mp4").read_bytes(), b"episode")
