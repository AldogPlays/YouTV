"""Health and Source visibility from authenticated administration."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from threading import Thread
import time
from unittest.mock import patch

from tests.test_downloads import TransferFixture


class Dashboard(TransferFixture):
    def health(self):
        status, body, _ = self.request("/api/health", cookie=self.cookie)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_scheduler_stalls_after_missing_two_hourly_publications_and_recovers(self):
        self.assertEqual(self.request("/api/health")[0], 401)
        self.assertEqual(self.health()["scheduler"], "starting")
        self.generate()
        self.assertEqual(self.health()["scheduler"], "healthy")
        with patch("time.time", return_value=time.time() + 7300):
            self.assertEqual(self.health()["scheduler"], "stalled")
        self.generate(offline=True)
        self.assertEqual(self.health()["scheduler"], "healthy")

    def test_broadcaster_reports_idle_live_and_unreachable_independently_of_guide(self):
        class Probe(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(self.server.code if self.path == "/health" else 404)
                self.end_headers()

        self.generate()
        with HTTPServer(("127.0.0.1", 0), Probe) as server:
            address = f"127.0.0.1:{server.server_port}"
            with patch.dict(os.environ, YOUTV_BROADCASTER=address):
                for code, expected in [(204, "idle"), (200, "healthy"), (503, "offline")]:
                    server.code = code
                    Thread(target=server.handle_request, daemon=True).start()
                    self.assertEqual(self.health()["broadcaster"], expected)
        with patch.dict(os.environ, YOUTV_BROADCASTER=address):
            self.assertEqual(self.health()["broadcaster"], "offline")

    def test_source_totals_include_catalogue_even_after_transfer_failure(self):
        self.duration = "12"
        self.generate()
        jobs = self.jobs()
        source, = jobs["sources"]
        self.assertEqual(source["indexed"], 1)
        self.assertEqual((source["last"], source["next"]), (self.clock, self.clock + 43200))
        self.assertEqual(jobs["failures"][0]["failure"], "incomplete download")
