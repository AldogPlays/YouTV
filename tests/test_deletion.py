"""Channel deletion through authenticated HTTPS and the published lineup."""
import json

import configuration
from tests.test_downloads import TransferFixture


class Deletion(TransferFixture):
    def deletion(self, number=101, status=200, **fields):
        code, data, _ = self.request("/api/channels/deletion", dict(number=number, **fields), self.cookie)
        self.assertEqual(code, status, data)
        return json.loads(data)

    def test_preview_and_cancel_leave_the_channel_intact(self):
        self.channels[0]["sources"].append("https://www.youtube.com/@extra")
        configuration.save(self.data, self.channels)
        self.generate()
        impact = self.deletion()
        self.assertEqual((impact["sources"], impact["episodes"], impact["exclusive_bytes"]), (2, 2, 7))
        self.deletion(status=400, confirm=True)
        self.deletion(status=400, release=True)
        self.assertEqual(configuration.load(self.data), self.channels)
        self.generate(offline=True)
        self.assertTrue((self.data / "current/xmltv/youtv.101.xml").exists())

    def publish(self, hours=0):
        self.clock += hours * 3600
        self.channels = configuration.load(self.data)
        self.generate(offline=True)
        lineup = json.loads((self.data / "current/lineup.json").read_text())
        return [row["number"] for row in lineup["channels"]]

    def create(self, status):
        code, data, _ = self.request("/api/channels", dict(number=101, action="create", name="New"), self.cookie)
        self.assertEqual(code, status, data)

    def test_default_release_waits_for_expiry_and_preserves_shared_media_and_history(self):
        self.channels[0]["sources"].append("https://www.youtube.com/@extra")
        configuration.save(self.data, self.channels)
        self.generate()
        # The initial guide is available before the second Episode downloads.
        # Let the hourly extension announce the exclusive Episode before deletion.
        self.publish(1)
        self.assertIn("abcde123456", (self.data / "current/xmltv/youtv.101.xml").read_text())
        self.deletion(confirm=self.deletion()["token"])
        self.create(400)
        self.assertEqual(self.publish(1), ["102"])
        self.assertFalse((self.data / "current/xmltv/youtv.101.xml").exists())
        exclusive = self.data / "media/abcde123456.mp4"
        self.assertEqual(exclusive.read_bytes(), b"episode")
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        self.assertEqual(self.publish(2), ["102"])
        self.assertTrue(exclusive.exists())
        self.assertEqual(self.publish(22), ["102"])
        self.assertFalse(exclusive.exists())
        self.assertEqual((self.data / "media/ABCDEFGHIJK.mp4").read_bytes(), b"episode")
        self.assertTrue((self.data / "101/history.sqlite3").exists())
        self.create(400)

    def test_final_channel_can_leave_media_without_passing_it_or_history_to_new_channel(self):
        self.channels.pop()
        configuration.save(self.data, self.channels)
        self.generate()
        self.deletion(confirm=self.deletion()["token"], erase=True, release=False)
        self.assertEqual(self.publish(1), [])
        self.assertFalse(list((self.data / "current/xmltv").iterdir()))
        self.assertEqual(self.publish(25), [])
        self.assertFalse((self.data / "101/history.sqlite3").exists())
        self.assertEqual((self.data / "media/ABCDEFGHIJK.mp4").read_bytes(), b"episode")
        self.create(200)
        self.assertEqual(self.deletion()["episodes"], 0)
        self.assertEqual(self.publish(), [])

    def test_a_confirmation_cannot_delete_a_replacement_with_the_same_name(self):
        token = self.deletion()["token"]
        self.deletion(confirm=token, erase=True)
        self.publish()
        configuration.save(self.data, self.channels + [dict(number=101, name="101", sources=[
            "https://www.youtube.com/@one"])])
        self.deletion(confirm=token, status=400)
        self.assertEqual(self.deletion()["name"], "101")
