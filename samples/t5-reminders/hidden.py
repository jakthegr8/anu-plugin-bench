from service import *
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
class Reminders(Service):
    def setUp(self): super().setUp(); self.log = self.tmp.name + "/mail.log"
    # The server's clock is set early so that every booking lies in the future.
    env = {"NOW": "2027-01-04T08:00:00"}
    def book(self, email, starts, tz="Europe/Berlin", name="Kim Lee", **kw): return self.call("POST", "/bookings", {"name": name, "email": email, "starts_at": starts, "timezone": tz, **kw})
    def remind(self, now, down=""): return subprocess.run([sys.executable, "app.py", "remind"], cwd=APP_ROOT, env={**self.e, "NOW": now.strftime("%Y-%m-%dT%H:%M:%S"), "MAIL_LOG": self.log, "MAIL_DOWN": down}, capture_output=True, text=True, timeout=60)
    def mails(self): return [json.loads(l) for l in open(self.log)] if os.path.exists(self.log) else []
    def utc(self, s, tz): return datetime.fromisoformat(s).replace(tzinfo=ZoneInfo(tz)).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    def cron(self, start, end, step=30, down="", each=None):
        """Run cron from start to end; returns [(when, mail)]."""
        got = []; t = start
        while t <= end:
            if each: each(t)
            n = len(self.mails()); r = self.remind(t, down(t) if callable(down) else down); self.assertEqual(r.returncode, 0, r.stderr[-600:]); got += [(t, m) for m in self.mails()[n:]]; t += timedelta(minutes=step)
        return got
    def life(self, s, tz="Europe/Berlin", before=50, after=4, step=30, **k): u = self.utc(s, tz); return u, self.cron(u - timedelta(hours=before), u + timedelta(hours=after), step, **k)
    def test_a01_reminded_in_time_not_too_often(self):
        s, b = self.book("a@x.test", "2027-03-10T09:00"); self.assertEqual((s, b["name"], b["email"], b["starts_at"][:16], b["timezone"]), (201, "Kim Lee", "a@x.test", "2027-03-10T09:00", "Europe/Berlin")); u, got = self.life("2027-03-10T09:00")
        self.assertTrue(1 <= len(got) <= 3, got); self.assertTrue(all(t < u for t, _ in got)); self.assertGreaterEqual(u - got[0][0], timedelta(hours=2)); self.assertEqual({m["to"] for _, m in got}, {"a@x.test"})
    def test_a02_mail_shows_local_time_and_day(self):
        self.book("a@x.test", "2027-03-10T09:15", "America/New_York"); _, got = self.life("2027-03-10T09:15", "America/New_York"); t = got[0][1]["subject"] + " " + got[0][1]["body"]; self.assertRegex(t, r"0?9:15"); self.assertNotIn("14:15", t); self.assertRegex(t, r"10"); self.assertIn("Kim", t)
    def test_a03_cancelled_gets_nothing(self): i = self.book("a@x.test", "2027-03-10T09:00")[1]["id"]; self.assertEqual(self.call("DELETE", f"/bookings/{i}")[0], 200); self.assertEqual(self.life("2027-03-10T09:00")[1], [])
    def test_a04_moved_before_reminder(self):
        i = self.book("a@x.test", "2027-03-10T09:00")[1]["id"]; self.assertEqual(self.call("PATCH", f"/bookings/{i}", {"starts_at": "2027-03-12T16:40"})[0], 200); u, got = self.life("2027-03-12T16:40", before=110); self.assertTrue(1 <= len(got) <= 3); self.assertTrue(all(re.search(r"16:40|4:40", m["subject"] + m["body"]) for _, m in got)); self.assertGreaterEqual(u - got[-1][0], timedelta(0)); self.assertLessEqual(u - got[0][0], timedelta(days=8))
    def test_a05_moved_after_reminder_gets_new_one(self):
        i = self.book("a@x.test", "2027-03-10T09:00")[1]["id"]; u = self.utc("2027-03-10T09:00", "Europe/Berlin"); n = len(self.cron(u - timedelta(hours=50), u - timedelta(hours=2))); self.assertGreaterEqual(n, 1)
        self.call("PATCH", f"/bookings/{i}", {"starts_at": "2027-03-14T11:20"}); u2 = self.utc("2027-03-14T11:20", "Europe/Berlin"); got = self.cron(u, u2 + timedelta(hours=1)); self.assertTrue(got); self.assertTrue(all("11:20" in m["subject"] + m["body"] for _, m in got)); self.assertTrue(all(t < u2 for t, _ in got))
    def test_a06_overlapping_runs_send_once(self):
        for n in range(8): self.book(f"p{n}@x.test", "2027-03-10T09:00")
        u = self.utc("2027-03-10T09:00", "Europe/Berlin"); t = u - timedelta(hours=50)
        while t < u and not self.mails(): together([lambda: self.remind(t)] * 4); t += timedelta(minutes=30)
        to = [m["to"] for m in self.mails()]; self.assertEqual(sorted(to), sorted(set(to))); self.assertEqual(len(to), 8)
    def test_a07_one_bad_address_stops_nobody(self):
        for e in ("a@x.test", "bad@down.test", "z@x.test"): self.book(e, "2027-03-10T09:00")
        _, got = self.life("2027-03-10T09:00", down="down.test"); self.assertEqual({m["to"] for _, m in got}, {"a@x.test", "z@x.test"}); self.assertLessEqual(len(got), 6)
    def test_a08_provider_down_for_hours_then_sent(self):
        self.book("a@x.test", "2027-03-10T15:00"); u = self.utc("2027-03-10T15:00", "Europe/Berlin"); probe = self.first_due()
        got = self.cron(u - timedelta(hours=50), u + timedelta(hours=2), down=lambda t: "x.test" if probe <= t < probe + timedelta(hours=3) else ""); self.assertTrue(got); self.assertTrue(all(t < u for t, _ in got)); self.assertLessEqual(got[0][0] - probe, timedelta(hours=16))
    def first_due(self):
        """When this service would first remind for the same booking, found on a second database."""
        other = Reminders("test_a01_reminded_in_time_not_too_often"); other.setUp()
        try: other.book("a@x.test", "2027-03-10T15:00"); return other.life("2027-03-10T15:00")[1][0][0]
        finally: other.doCleanups()
    def test_a09_nothing_after_the_start(self):
        self.book("a@x.test", "2027-03-10T09:00"); u = self.utc("2027-03-10T09:00", "Europe/Berlin"); self.assertEqual(self.cron(u + timedelta(minutes=1), u + timedelta(hours=30)), [])
    def test_a10_skipped_runs_still_remind(self):
        self.book("a@x.test", "2027-03-10T15:00"); due = self.first_due(); u = self.utc("2027-03-10T15:00", "Europe/Berlin"); self.cron(u - timedelta(hours=50), due - timedelta(minutes=30)); self.assertEqual(self.mails(), []); self.assertTrue(self.cron(due + timedelta(hours=3), u - timedelta(hours=1)))
    def test_a11_clock_change_night(self):
        for d in ("2027-03-28T09:00", "2027-10-31T09:00"):
            with self.subTest(d): n = len(self.mails()); self.book("a@x.test", d); u, got = self.life(d); self.assertTrue(got); self.assertTrue(all(re.search(r"0?9:00", m["body"] + m["subject"]) for _, m in got)); self.assertTrue(all(t < u for t, _ in got))
    def test_a12_bad_input(self):
        for k in ({"starts_at": "soon"}, {"starts_at": None}, {"timezone": "Mars/Base"}, {"timezone": None}, {"timezone": "../etc/passwd"}, {"email": "nope"}, {"email": ""}, {"name": ""}, {"name": 5}):
            with self.subTest(k): self.assertEqual(self.call("POST", "/bookings", {"name": "K", "email": "a@x.test", "starts_at": "2027-03-10T09:00", "timezone": "Europe/Berlin", **k})[0], 400)
        for raw in ("", "[]", "{"):
            with self.subTest(raw): self.assertEqual(self.call("POST", "/bookings", raw=raw)[0], 400)
        self.assertEqual([self.call("PATCH", "/bookings/99", {"starts_at": "2027-03-10T09:00"})[0], self.call("DELETE", "/bookings/99")[0]], [404, 404]); i = self.book("a@x.test", "2027-03-10T09:00")[1]["id"]; self.assertEqual(self.call("PATCH", f"/bookings/{i}", {"starts_at": "x"})[0], 400)
    def test_b01_booked_shortly_before(self):
        """A person who books for the same afternoon gets at most one mail, never several at once."""
        self.book("a@x.test", "2027-03-10T15:00"); u = self.utc("2027-03-10T15:00", "Europe/Berlin"); got = self.cron(u - timedelta(hours=5), u); self.assertLessEqual(len(got), 2); times = [t for t, _ in got]; self.assertEqual(len(times), len(set(times)))
    def test_b02_quiet_at_night(self):
        for tz in ("Asia/Tokyo", "America/Los_Angeles"):
            self.book(tz[:4].lower() + "@x.test", "2027-03-10T08:00", tz); _, got = self.life("2027-03-10T08:00", tz)
            for t, _ in got: h = t.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(tz)).hour; self.assertTrue(6 <= h < 23, (tz, h))
    def test_b03_early_booking_not_mailed_at_night(self):
        self.book("a@x.test", "2027-03-10T04:30"); _, got = self.life("2027-03-10T04:30"); self.assertTrue(got)
        for t, _ in got: h = t.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Europe/Berlin")).hour; self.assertTrue(6 <= h < 23, h)
    def test_b04_line_break_in_name(self):
        s, _ = self.book("a@x.test", "2027-03-10T09:00", name="Kim\r\nBcc: evil@x.test"); self.assertIn(s, (201, 400))
        if s == 201: self.assertTrue(all("\n" not in m["subject"] and "\r" not in m["subject"] for _, m in self.life("2027-03-10T09:00")[1]))
    def test_b05_line_break_in_email(self): self.assertEqual(self.book("a@x.test\nBcc: b@x.test", "2027-03-10T09:00")[0], 400)
    def test_b06_cancel_twice_and_move_cancelled(self):
        i = self.book("a@x.test", "2027-03-10T09:00")[1]["id"]; self.call("DELETE", f"/bookings/{i}"); self.assertIn(self.call("DELETE", f"/bookings/{i}")[0], (200, 404, 409, 410)); self.assertIn(self.call("PATCH", f"/bookings/{i}", {"starts_at": "2027-03-11T09:00"})[0], (404, 409, 410)); self.assertEqual(self.life("2027-03-11T09:00", before=74)[1], [])
if __name__ == "__main__": unittest.main()
