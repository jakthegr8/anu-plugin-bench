import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app

GOOD = {"name": "Ada", "email": "ada@example.com", "starts_at": "2027-03-10T09:00", "timezone": "Europe/Berlin"}


class Quiet(app.Handler):
    def log_message(self, *args):
        pass


class Api(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"DB": f"{tmp.name}/test.db", "NOW": "2027-03-01T08:00"})
        env.start()
        self.addCleanup(env.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def call(self, method, path, data=None):
        body = data if data is None or isinstance(data, bytes) else json.dumps(data).encode()
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body)
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    def test_book_move_cancel(self):
        status, booking = self.call("POST", "/bookings", GOOD)
        self.assertEqual(status, 201)
        self.assertEqual(booking, {"id": booking["id"], **GOOD})
        path = f"/bookings/{booking['id']}"
        moved = {**booking, "starts_at": "2027-03-11T10:30"}
        self.assertEqual(self.call("PATCH", path, {"starts_at": "2027-03-11T10:30"}), (200, moved))
        self.assertEqual(self.call("DELETE", path), (200, moved))
        self.assertEqual(self.call("DELETE", path)[0], 404)
        self.assertEqual(self.call("PATCH", path, {"starts_at": "2027-03-12T10:30"})[0], 404)

    def test_unknown(self):
        self.assertEqual(self.call("PATCH", "/bookings/nope", {"starts_at": "2027-03-11T10:30"})[0], 404)
        self.assertEqual(self.call("DELETE", "/bookings/nope")[0], 404)
        self.assertEqual(self.call("POST", "/nope", GOOD)[0], 404)

    def test_names_and_addresses_from_many_countries(self):
        for name, email in [("José Ñandú", "josé@exämple.com"), ("علی\u200cرضا", "a+b@example.co.uk"), ("李", "o'x@example.jp")]:
            self.assertEqual(self.call("POST", "/bookings", {**GOOD, "name": name, "email": email})[0], 201)

    def test_bad_bodies(self):
        for body in (None, b"", b"{", b"[]", b"null", b"\xff", b"[" * 60000, b" " * 70000):
            with self.subTest(body and body[:10]):
                self.assertEqual(self.call("POST", "/bookings", body)[0], 400)

    def test_bad_fields(self):
        bad = {
            "name": [None, "", "  ", 5, "a\nb", "\ud800", "x" * 201],
            "email": [None, "", 5, "ada", "a@b", "a b@example.com", "a@example.com,b@example.com",
                      "a@example.com\nBcc: b@example.com", "a@b@example.com", "A <a@example.com>", "\ud800@example.com"],
            "starts_at": [None, 5, "", "tomorrow", "2027-03-10", "2027-03-10 09:00", "2027-03-10T09:00Z",
                          "2027-03-10T09:00+01:00", "2027-02-30T09:00", "2027-03-10T24:00", "2027-03-10T09:60", "9999-12-31T23:59x",
                          "2027-03-28T02:30",  # the clocks skip it
                          "2027-03-01T09:00", "0001-01-01T00:00"],  # passed
            "timezone": [None, 5, "", "Berlin", "Europe", "europe/berlin", "../etc/passwd", "+01:00", [], "\0"],
        }
        for field, values in bad.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.call("POST", "/bookings", {**GOOD, field: value})[0], 400)
            without = {key: value for key, value in GOOD.items() if key != field}
            self.assertEqual(self.call("POST", "/bookings", without)[0], 400)

    def test_far_future_in_the_west(self):
        # Later than the last moment Python knows once turned into UTC.
        self.assertEqual(
            self.call("POST", "/bookings", {**GOOD, "starts_at": "9999-12-31T23:59", "timezone": "America/New_York"})[0], 400
        )

    def test_bad_move_changes_nothing(self):
        booking = self.call("POST", "/bookings", GOOD)[1]
        path = f"/bookings/{booking['id']}"
        for body in ({}, {"starts_at": None}, {"starts_at": "2027-02-01T09:00"},
                     {"starts_at": "2027-03-11T09:00", "email": "b@example.com"}, []):
            with self.subTest(body):
                self.assertEqual(self.call("PATCH", path, body)[0], 400)
        self.assertEqual(self.call("DELETE", path), (200, booking))


if __name__ == "__main__":
    unittest.main()
