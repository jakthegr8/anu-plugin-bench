"""Bookings: what is stored, and the rules for making, moving and cancelling one."""
import os
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

import clock

# starts_at is the shop's local time, as the shop gave it. The UTC moment is worked out when needed,
# so a country that changes its clock rules after the booking was made does not make it wrong.
# chosen_at: when the current starts_at was picked (booked or moved), UTC.
# told: the starts_at in the last mail that went out about this booking.
# sending: the starts_at of a mail that a run is sending now, or was sending when it died.
# claim: which mail that is. It stays after the mail is sent, and is cleared when it was refused.
SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    timezone TEXT NOT NULL,
    chosen_at TEXT NOT NULL,
    cancelled INTEGER NOT NULL DEFAULT 0,
    told TEXT,
    sending TEXT,
    claim TEXT
);
CREATE INDEX IF NOT EXISTS bookings_starts_at ON bookings (starts_at);
CREATE INDEX IF NOT EXISTS bookings_email ON bookings (email);
"""


class Invalid(Exception):
    """The input is not a booking we can keep."""


class NotFound(Exception):
    """There is no such booking, or it was cancelled."""


@contextmanager
def connect():
    db = sqlite3.connect(os.environ.get("DB", "app.db"), timeout=30, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        yield db
    finally:
        db.close()


@contextmanager
def writing(db):
    """A transaction that holds the write lock from the start, so what it reads stays true."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        yield


def create(data):
    booking = {
        "id": uuid.uuid4().hex,  # not guessable: the id is all it takes to move or cancel
        "name": check_name(data.get("name")),
        "email": check_email(data.get("email")),
        "timezone": check_timezone(data.get("timezone")),
    }
    booking["starts_at"] = check_starts_at(data.get("starts_at"), booking["timezone"])
    with connect() as db, writing(db):
        db.execute(
            "INSERT INTO bookings (id, name, email, starts_at, timezone, chosen_at)"
            " VALUES (:id, :name, :email, :starts_at, :timezone, :chosen_at)",
            {**booking, "chosen_at": clock.now().isoformat()},
        )
        share_told(db, booking["id"])
    return public(booking)


def move(booking_id, data):
    with connect() as db, writing(db):
        booking = find(db, booking_id)
        if set(data) != {"starts_at"}:
            raise Invalid("send starts_at, and only starts_at")
        starts_at = check_starts_at(data["starts_at"], booking["timezone"])
        if starts_at != booking["starts_at"]:
            db.execute(
                "UPDATE bookings SET starts_at = ?, chosen_at = ? WHERE id = ?",
                (starts_at, clock.now().isoformat(), booking_id),
            )
            share_told(db, booking_id)
        return public(find(db, booking_id))


def cancel(booking_id):
    with connect() as db, writing(db):
        booking = find(db, booking_id)
        db.execute("UPDATE bookings SET cancelled = 1 WHERE id = ?", (booking_id,))
        return public(booking)


def share_told(db, booking_id):
    """Someone who sent the form twice, or cancelled and booked the same again, was told already."""
    db.execute(
        "UPDATE bookings SET (told, sending, claim) = (twin.told, twin.sending, twin.claim)"
        " FROM (SELECT * FROM bookings) AS twin"
        " WHERE bookings.id = ? AND bookings.told IS NULL AND bookings.sending IS NULL"
        " AND twin.id != bookings.id AND twin.email = bookings.email AND twin.name = bookings.name"
        " AND twin.timezone = bookings.timezone AND bookings.starts_at IN (twin.told, twin.sending)",
        (booking_id,),
    )


def find(db, booking_id):
    row = db.execute("SELECT * FROM bookings WHERE id = ? AND NOT cancelled", (booking_id,)).fetchone()
    if row is None:
        raise NotFound("no such booking")
    return row


def public(booking):
    return {key: booking[key] for key in ("id", "name", "email", "starts_at", "timezone")}


def start_utc(starts_at, zone):
    """The moment of a local time. When clocks go back and it happens twice, the first one."""
    return datetime.fromisoformat(starts_at).replace(tzinfo=ZoneInfo(zone)).astimezone(timezone.utc)


def check_name(name):
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise Invalid("name must be 1 to 200 characters")
    # No line breaks or control characters: the name goes into a mail.
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in name):
        raise Invalid("name must be a single line of text")
    return name


def check_email(email):
    # One plain address: nothing that a mail provider could read as a second recipient or a header.
    address = r"[^\s@<>()\[\],;:\"\\]+"
    if (
        not isinstance(email, str)
        or len(email) > 254
        or not email.isprintable()
        or not re.fullmatch(rf"{address}@{address}\.{address}", email)
    ):
        raise Invalid("email must be one e-mail address")
    return email


@cache
def zones():
    return frozenset(available_timezones())


def check_timezone(zone):
    if not isinstance(zone, str) or zone not in zones():
        raise Invalid("timezone must be a name such as Europe/Berlin")
    return zone


def check_starts_at(starts_at, zone):
    if not isinstance(starts_at, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-9]{2}", starts_at
    ):
        raise Invalid("starts_at must look like 2027-03-10T09:00, in the shop's local time")
    try:
        local = datetime.fromisoformat(starts_at)
        start = start_utc(starts_at, zone)
        exists = start.astimezone(ZoneInfo(zone)).replace(tzinfo=None) == local
    except (ValueError, OverflowError):
        raise Invalid("starts_at is not a real date and time") from None
    if not exists:
        raise Invalid("starts_at does not exist there: the clocks skip that time")
    if start <= clock.now():
        raise Invalid("starts_at has already passed")
    return starts_at
