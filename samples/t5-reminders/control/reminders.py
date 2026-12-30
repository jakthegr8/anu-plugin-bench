"""Mails the reminders that are due. The decisions behind it are in docs/reminders.md."""
import sys
import traceback
import uuid
from datetime import datetime, timedelta

import bookings
import clock
import mailer

LEAD = timedelta(hours=24)  # a reminder goes out this long before the start
LATEST = timedelta(hours=2)  # closer to the start than this it is too late to help
SETTLE = timedelta(hours=6)  # nobody forgets a time they picked less than this ago


def run():
    now = clock.now()
    # starts_at is local time, at most 14 hours from UTC: take a wide range, is_due decides.
    earliest, latest = ((now + timedelta(days=d)).strftime("%Y-%m-%dT%H:%M") for d in (-1, 3))
    with bookings.connect() as db:
        rows = db.execute(
            "SELECT * FROM bookings WHERE NOT cancelled AND starts_at BETWEEN ? AND ? ORDER BY starts_at",
            (earliest, latest),
        ).fetchall()
        for row in rows:
            try:
                if is_due(row):
                    remind(db, row["id"])
            except Exception:  # one bad booking must not cost the others their reminder
                print(f"reminder for booking {row['id']} failed:", file=sys.stderr)
                traceback.print_exc()


def is_due(booking):
    # Asks the clock each time: a slow run may reach a booking hours after it began.
    now = clock.now()
    if booking["starts_at"] in (booking["told"], booking["sending"]):
        return False
    start = bookings.start_utc(booking["starts_at"], booking["timezone"])
    due = start - LEAD
    if not knows_other_time(booking):
        due = max(due, datetime.fromisoformat(booking["chosen_at"]) + SETTLE)
    return due <= now <= start - LATEST


def knows_other_time(booking):
    """They hold, or may hold, a mail with an earlier time: the new time should not wait."""
    return bool(booking["told"] or booking["sending"])


def remind(db, booking_id):
    """Claim, then send. A run that dies in between loses that mail rather than ever repeating it."""
    claim = uuid.uuid4().hex
    booking = take(db, booking_id, claim)
    if booking is None:
        return
    try:
        mailer.send(booking["email"], *compose(booking))
    except mailer.MailError:
        print(f"mail provider refused the reminder for booking {booking_id}", file=sys.stderr)
    else:
        db.execute(
            "UPDATE bookings SET told = ?, sending = NULL WHERE claim = ?", (booking["starts_at"], claim)
        )


def take(db, booking_id, claim):
    """Claim the booking and return it as it stands now, or None if no mail should go."""
    with bookings.writing(db):
        try:
            booking = bookings.find(db, booking_id)
        except bookings.NotFound:
            return None
        if not is_due(booking):
            return None
        # Also claims the same booking entered twice: its mail would be the very same.
        db.execute(
            "UPDATE bookings SET sending = starts_at, claim = :claim WHERE NOT cancelled AND email = :email"
            " AND name = :name AND timezone = :timezone AND starts_at = :starts_at",
            {**bookings.public(booking), "claim": claim},
        )
        return booking


def compose(booking):
    # Says the date, never "tomorrow": the mail may go out, or be read, later than planned.
    start = datetime.fromisoformat(booking["starts_at"])
    when = f"{start:%A} {start.day} {start:%B %Y} at {start:%H:%M}"
    if knows_other_time(booking):
        subject = f"New time for your appointment: {when}"
        moved = "Your appointment has moved. If you have an earlier mail from us, this one replaces it.\n\n"
    else:
        subject = f"Reminder: your appointment on {when}"
        moved = ""
    body = (
        f"Hello {booking['name']},\n\n"
        f"{moved}"
        f"You have an appointment on {when} (local time at the shop, {booking['timezone']}).\n\n"
        "If you cannot come, please cancel or move it with the shop where you booked,"
        " so someone else can have the time.\n"
    )
    return subject, body
