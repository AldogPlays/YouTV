"""Compare the administrator's guide to the household feeds over HTTPS."""
from datetime import datetime
import json
from unittest.mock import patch
import xml.etree.ElementTree as ET

from tests.test_downloads import TransferFixture


class Guide(TransferFixture):
    def listings(self):
        with patch("time.time", return_value=self.clock):
            status, body, _ = self.request("/api/guide", cookie=self.cookie)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_empty_before_first_publication(self):
        self.assertEqual(self.request("/api/guide")[0], 401)
        self.assertEqual(self.listings()["channels"], [])
        self.assertEqual(self.request("/api/guide", {}, self.cookie)[0], 404)

    def test_boundaries_refresh_and_restart_match_published_feeds(self):
        self.generate()
        first, second = self.listings()["channels"]
        self.assertEqual([first["id"], second["id"]], ["youtv.101", "youtv.102"])
        self.assertEqual(len(first["airings"]), 24)
        self.clock += 3599
        self.assertEqual(self.listings()["channels"][0], first)
        self.clock += 1
        self.assertEqual(self.listings()["channels"][0]["airings"], first["airings"][1:])
        self.channels[0]["name"] = "Evening"
        self.generate(offline=True)
        refreshed = self.listings()
        self.assertEqual(refreshed["now"], self.clock)
        row = refreshed["channels"][0]
        self.assertEqual(row["name"], "Evening")
        self.assertEqual(len(row["airings"]), 24)
        feed = self.data / "current"
        items = json.loads((feed / "101/playout/0_4102444800.json").read_text())["items"]
        programmes = ET.parse(feed / "xmltv/youtv.101.xml").findall("programme")
        for airing, item, programme in zip(row["airings"], items, programmes, strict=True):
            self.assertEqual(airing["title"], programme.findtext("title"))
            for key, attr in (("start", "start"), ("finish", "stop")):
                self.assertEqual(airing[key], datetime.fromisoformat(item[key]).timestamp())
                self.assertEqual(airing[key], datetime.strptime(
                    programme.get(attr), "%Y%m%d%H%M%S %z").timestamp())
        self.server.shutdown()
        self.server.server_close()
        self.start()
        self.cookie = self.request("/api/login", self.password)[2].split(";")[0]
        self.assertEqual(self.listings(), refreshed)

    def test_details_remain_available_with_sparse_episode_metadata(self):
        self.generate()
        airing = self.listings()["channels"][0]["airings"][0]
        self.assertEqual(airing["title"], "A shared Episode")
        self.assertEqual(airing["finish"] - airing["start"], 3600)
        self.assertFalse(airing["description"])
        self.assertEqual(airing["url"], "https://www.youtube.com/watch?v=ABCDEFGHIJK")
        self.assertIn("/vi/ABCDEFGHIJK/", airing["thumbnail"])
