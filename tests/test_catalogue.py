"""Catalogue searches, history and exclusions via the authenticated Library."""
import json
from urllib.parse import urlencode

import configuration
from tests.test_downloads import TransferFixture


class Catalogue(TransferFixture):
    def browse(self, **filters):
        status, body, _ = self.request("/api/library?" + urlencode(filters), cookie=self.cookie)
        self.assertEqual(status, 200, body)
        return json.loads(body)["episodes"]

    def test_filter_by_title_assignment_and_availability(self):
        self.channels[0]["sources"].append("https://www.youtube.com/@extra")
        configuration.save(self.data, self.channels)
        self.channels[0]["filters"] = {self.channels[0]["sources"][1]: {"videos": False}}
        self.generate()
        episode, = self.browse(q="SHARED", channel=102, availability="stored")
        self.assertEqual(episode["bytes"], 7)
        self.assertEqual(self.browse(channel=102, source=self.channels[0]["sources"][1]), [])
        waiting, = self.browse(source=self.channels[0]["sources"][1], availability="indexed")
        self.assertEqual(waiting["title"], "Waiting")

    def test_overlapping_exclusions_leave_published_airings_and_media_intact(self):
        def change(channel, excluded):
            body = dict(video="ABCDEFGHIJK", channel=channel, excluded=excluded)
            status, data, _ = self.request("/api/library", body, self.cookie)
            self.assertEqual(status, 200, data)
            self.channels = configuration.load(self.data)

        def guide(channel):
            return json.loads((self.data / f"current/{channel}/schedule.json").read_text())

        self.generate()
        original = guide(101)
        change(101, True)
        change(None, True)
        self.clock += 3600
        self.generate(offline=True)
        for channel in (101, 102):
            self.assertEqual(guide(channel), original[1:])
        change(None, False)
        self.generate(offline=True)
        self.assertEqual(guide(101), original[1:])
        self.assertEqual(len(guide(102)), 24)
        self.assertEqual(self.browse(availability="excluded")[0]["excluded"], [101])
        self.assertEqual(self.browse(channel=102, availability="excluded"), [])
        change(101, False)
        self.generate(offline=True)
        self.assertEqual(guide(101), guide(102))
        self.assertEqual(self.browse(availability="excluded"), [])
        self.assertEqual(self.browse()[0]["bytes"], 7)

    def test_history_survives_restart_without_counting_future_airings(self):
        self.generate()
        self.clock += 3600
        self.generate(offline=True)
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        status, data, _ = self.request("/api/library?video=ABCDEFGHIJK", cookie=self.cookie)
        self.assertEqual(status, 200)
        history = json.loads(data)["airings"]
        self.assertEqual([a["channel"] for a in history], [101, 102, 101, 102])
        self.assertEqual(history[0]["start"], history[-1]["finish"])

    def test_restored_exclusions_are_browsable_before_indexing_and_stop_transfers(self):
        self.channels[0]["excluded"] = ["ABCDEFGHIJK"]
        configuration.save(self.data, self.channels)
        configuration.settings(self.data, "exclusions", {"videos": ["ABCDEFGHIJK"]})
        episode, = self.browse(availability="excluded")
        self.assertEqual(episode["excluded"], [None, 101])
        self.generate()
        self.assertFalse(self.transfers)
        self.assertEqual(self.browse(availability="indexed")[0]["title"], "A shared Episode")

    def test_history_includes_starts_since_last_guide_extension(self):
        from unittest.mock import patch
        self.generate()
        with patch("time.time", return_value=self.clock + 3601):
            _, data, _ = self.request("/api/library?video=ABCDEFGHIJK", cookie=self.cookie)
        self.assertEqual(len(json.loads(data)["airings"]), 4)

    def test_failed_episode_found_by_creator(self):
        self.duration = "12"
        downloader = self.downloader

        def feed(args, **kwargs):
            result = downloader(args, **kwargs)
            if "--flat-playlist" in args:
                result.stdout = json.dumps(dict(json.loads(result.stdout), channel="Travel Shows"))
            return result

        self.downloader = feed
        self.generate()
        failed, = self.browse(q="travel", availability="failed")
        self.assertEqual(failed["failure"], "incomplete download")
        self.assertEqual(self.browse(q="travel", availability="stored"), [])
