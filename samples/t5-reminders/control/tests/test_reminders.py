import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bookings
import mailer
import reminders


class Case(unittest.TestCase):
    """Berlin is one hour ahead of UTC in early March: 09:00 there is 08:00 UTC."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name, "mail.log")
        env = mock.patch.dict(os.environ, {"DB": f"{tmp.name}/test.db", "MAIL_LOG": str(self.log), "MAIL_DOWN": ""})
        env.start()
        self.addCleanup(env.stop)
        self.at("2027-03-01T08:00")

    def at(self, moment):
        os.environ["NOW"] = moment

    def book(self, starts_at="2027-03-10T09:00", zone="Europe/Berlin", name="Ada", email="ada@example.com"):
        return bookings.create({"name": name, "email": email, "starts_at": starts_at, "timezone": zone})["id"]

    def move(self, booking_id, starts_at):
        bookings.move(booking_id, {"starts_at": starts_at})

    def remind(self, moment=None):
        """Run the reminders and return the mails that this run sent."""
        if moment:
            self.at(moment)
        before = len(self.mails())
        with redirect_stderr(io.StringIO()) as self.stderr:
            reminders.run()
        return self.mails()[before:]

    def mails(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


class Timing(Case):
    def test_once_24_hours_before(self):
        self.book()
        self.assertEqual(self.remind("2027-03-09T07:59"), [])
        [mail] = self.remind("2027-03-09T08:00")
        self.assertEqual(mail["to"], "ada@example.com")
        self.assertEqual(mail["subject"], "Reminder: your appointment on Wednesday 10 March 2027 at 09:00")
        self.assertIn("Hello Ada,", mail["body"])
        self.assertIn("Wednesday 10 March 2027 at 09:00 (local time at the shop, Europe/Berlin)", mail["body"])
        self.assertEqual(self.remind("2027-03-09T08:10"), [])
        self.assertEqual(self.remind("2027-03-10T05:00"), [])

    def test_uses_the_shops_time_zone(self):
        for zone, due in [
            ("Pacific/Kiritimati", "2027-03-08T19:00"),  # UTC+14
            ("Asia/Kolkata", "2027-03-09T03:30"),
            ("America/Los_Angeles", "2027-03-09T17:00"),
            ("Pacific/Pago_Pago", "2027-03-09T20:00"),  # UTC-11
        ]:
            with self.subTest(zone):
                self.at("2027-03-01T08:00")
                self.book(zone=zone, name=zone)
                just_before = datetime.fromisoformat(due) - timedelta(minutes=1)
                self.assertEqual(self.remind(just_before.isoformat()), [])
                self.assertEqual(len(self.remind(due)), 1)

    def test_summer_time(self):
        self.book("2027-03-29T09:00")  # clocks went forward on the 28th: 07:00 UTC
        self.assertEqual(self.remind("2027-03-28T06:59"), [])
        self.assertEqual(len(self.remind("2027-03-28T07:00")), 1)

    def test_skipped_runs_catch_up_until_two_hours_before(self):
        self.book()
        self.book("2027-03-10T09:01", name="Bob")
        [mail] = self.remind("2027-03-10T06:01")
        self.assertIn("Bob", mail["body"])

    def test_not_right_after_booking(self):
        self.at("2027-03-09T12:00")  # 20 hours before
        self.book()
        self.assertEqual(self.remind("2027-03-09T17:59"), [])
        self.assertEqual(len(self.remind("2027-03-09T18:00")), 1)

    def test_booked_shortly_before_gets_none(self):
        self.at("2027-03-10T01:00")  # 7 hours before
        self.book()
        for hour in range(1, 10):
            self.assertEqual(self.remind(f"2027-03-10T0{hour}:00"), [])

    def test_slow_run_does_not_send_late(self):
        self.book()
        self.book(name="Bob", email="bob@example.com")
        self.at("2027-03-10T05:59")
        send = mailer.send

        def slow(*args):
            send(*args)
            self.at("2027-03-10T06:01")

        with mock.patch("mailer.send", slow):
            self.assertEqual(len(self.remind()), 1)


class Changes(Case):
    def test_cancelled(self):
        booking = self.book()
        bookings.cancel(booking)
        self.assertEqual(self.remind("2027-03-09T08:00"), [])

    def test_moved_before_the_reminder(self):
        booking = self.book()
        self.move(booking, "2027-03-12T10:00")
        self.assertEqual(self.remind("2027-03-09T08:00"), [])
        [mail] = self.remind("2027-03-11T09:00")
        self.assertIn("Friday 12 March 2027 at 10:00", mail["subject"])
        self.assertNotIn("moved", mail["body"])

    def test_moved_after_the_reminder(self):
        booking = self.book()
        self.remind("2027-03-09T08:00")
        self.move(booking, "2027-03-10T11:00")
        [mail] = self.remind("2027-03-09T10:10")
        self.assertEqual(mail["subject"], "New time for your appointment: Wednesday 10 March 2027 at 11:00")
        self.assertIn("this one replaces it.", mail["body"])
        self.assertEqual(self.remind("2027-03-09T10:20"), [])

    def test_moved_to_the_same_time_or_back_is_not_repeated(self):
        booking = self.book()
        self.remind("2027-03-09T08:00")
        self.move(booking, "2027-03-10T09:00")
        self.assertEqual(self.remind("2027-03-09T08:10"), [])
        self.move(booking, "2027-03-10T15:00")
        self.move(booking, "2027-03-10T09:00")
        self.assertEqual(self.remind("2027-03-09T16:00"), [])

    def test_cancelled_or_moved_while_the_run_is_busy(self):
        self.book("2027-03-10T09:00")
        cancelled = self.book("2027-03-10T09:01", name="Bob")
        moved = self.book("2027-03-10T09:02", name="Cyd")
        send = mailer.send

        def meanwhile(*args):
            send(*args)
            bookings.cancel(cancelled)
            self.move(moved, "2027-03-20T09:00")

        with mock.patch("mailer.send", meanwhile):
            [mail] = self.remind("2027-03-09T09:00")
        self.assertIn("Ada", mail["body"])

    def test_same_booking_twice_gives_one_mail(self):
        self.book()
        self.book()
        self.book(name="Bob")  # someone else at the same address
        self.assertEqual(len(self.remind("2027-03-09T08:00")), 2)
        self.assertEqual(self.remind("2027-03-09T08:10"), [])


    def test_twin_moved_after_the_one_mail(self):
        for which in (0, 1):
            with self.subTest(which):
                self.at("2027-03-01T08:00")
                twins = [self.book(name=f"T{which}"), self.book(name=f"T{which}")]
                self.assertEqual(len(self.remind("2027-03-09T08:00")), 1)
                self.at("2027-03-09T23:00")
                self.move(twins[which], "2027-03-10T07:30")
                [mail] = self.remind("2027-03-09T23:10")  # at once, and the old time is not repeated
                self.assertIn("New time", mail["subject"])
                self.assertEqual(self.remind("2027-03-09T23:20"), [])

    def test_cancelled_and_booked_again(self):
        bookings.cancel(self.book())
        first = self.book()
        self.remind("2027-03-09T08:00")
        bookings.cancel(first)
        again = self.book()
        self.assertEqual(self.remind("2027-03-09T20:00"), [])
        self.move(again, "2027-03-10T11:00")
        [mail] = self.remind("2027-03-09T20:10")
        self.assertIn("New time", mail["subject"])

    def test_moved_there_mailed_and_moved_back(self):
        self.book()
        booking = self.book()
        self.remind("2027-03-09T08:00")
        self.move(booking, "2027-03-10T10:00")
        self.assertEqual(len(self.remind("2027-03-09T09:00")), 1)
        self.move(booking, "2027-03-10T09:00")
        [mail] = self.remind("2027-03-09T09:10")
        self.assertIn("at 09:00", mail["subject"])


class Failures(Case):
    def test_outage_for_a_booking_entered_twice(self):
        self.book()
        os.environ["MAIL_DOWN"] = "example.com"
        self.remind("2027-03-09T08:00")
        self.book()
        self.remind("2027-03-09T08:10")
        os.environ["MAIL_DOWN"] = ""
        self.assertEqual(len(self.remind("2027-03-09T15:00")), 1)
        self.assertEqual(self.remind("2027-03-09T15:10"), [])

    def test_twin_booked_while_the_mail_is_refused(self):
        self.book()

        def refuse(*args):
            bookings.cancel(self.book())
            self.book()
            raise mailer.MailError

        with mock.patch("mailer.send", refuse):
            self.remind("2027-03-09T08:00")
        self.assertEqual(len(self.remind("2027-03-09T15:00")), 1)
        self.assertEqual(self.remind("2027-03-09T15:10"), [])

    def test_moved_while_refused_and_a_second_run_is_refused_too(self):
        booking = self.book()

        def refuse(*args):
            raise mailer.MailError

        def refuse_slowly(*args):
            self.move(booking, "2027-03-10T09:30")
            with mock.patch("mailer.send", refuse), redirect_stderr(io.StringIO()):
                reminders.run()
            raise mailer.MailError

        with mock.patch("mailer.send", refuse_slowly):
            self.remind("2027-03-09T09:00")
        self.move(booking, "2027-03-10T09:00")
        [mail] = self.remind("2027-03-09T15:00")
        self.assertIn("Reminder:", mail["subject"])

    def test_outage_is_retried_and_does_not_block_others(self):
        self.book()
        self.book(name="Bob", email="bob@example.org")
        os.environ["MAIL_DOWN"] = "example.com"
        [mail] = self.remind("2027-03-09T08:00")
        self.assertEqual(mail["to"], "bob@example.org")
        self.assertNotIn("ada@", self.stderr.getvalue())
        self.assertEqual(self.remind("2027-03-09T15:00"), [])
        os.environ["MAIL_DOWN"] = ""
        self.assertEqual([m["to"] for m in self.remind("2027-03-09T20:00")], ["ada@example.com"])
        self.assertEqual(self.remind("2027-03-09T20:10"), [])

    def test_outage_until_too_late_sends_nothing(self):
        self.book()
        os.environ["MAIL_DOWN"] = "example.com"
        self.remind("2027-03-09T08:00")
        os.environ["MAIL_DOWN"] = ""
        self.assertEqual(self.remind("2027-03-10T06:10"), [])

    def test_outage_on_a_moved_booking_still_says_moved(self):
        booking = self.book()
        self.remind("2027-03-09T08:00")
        self.move(booking, "2027-03-10T11:00")
        os.environ["MAIL_DOWN"] = "example.com"
        self.assertEqual(self.remind("2027-03-09T10:00"), [])
        os.environ["MAIL_DOWN"] = ""
        [mail] = self.remind("2027-03-09T10:10")
        self.assertIn("New time", mail["subject"])

    def test_unknown_outcome_is_not_repeated_and_does_not_stop_the_run(self):
        self.book()
        self.book("2027-03-10T09:01", name="Bob")
        send = mailer.send

        def breaks_once(to, subject, body):
            send(to, subject, body)
            if "Ada" in body:
                raise ConnectionResetError

        with mock.patch("mailer.send", breaks_once):
            self.assertEqual(len(self.remind("2027-03-09T09:00")), 2)
        self.assertEqual(self.remind("2027-03-09T09:10"), [])

    def test_overlapping_runs_send_each_mail_once(self):
        for i in range(30):
            self.book(name=f"Person {i}", email=f"p{i}@example.com")
        self.at("2027-03-09T08:00")
        runs = [subprocess.Popen([sys.executable, ROOT / "app.py", "remind"]) for _ in range(4)]
        self.assertEqual([run.wait(60) for run in runs], [0] * 4)
        self.assertEqual(sorted(m["to"] for m in self.mails()), sorted(f"p{i}@example.com" for i in range(30)))

    def test_exit_code_is_0_when_the_provider_is_down(self):
        self.book()
        os.environ["MAIL_DOWN"] = "example.com"
        self.at("2027-03-09T08:00")
        run = subprocess.run([sys.executable, ROOT / "app.py", "remind"], stderr=subprocess.DEVNULL)
        self.assertEqual(run.returncode, 0)


if __name__ == "__main__":
    unittest.main()
