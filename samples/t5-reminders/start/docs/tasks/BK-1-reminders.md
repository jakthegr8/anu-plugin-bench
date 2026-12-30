# BK-1 Remind people of their appointment

ID: BK-1
Brief: docs/briefs/2026-12-29-reminders.md
Sketches: none — no screen
Size: M
Blocked by: none

## What and why
A small service, `app.py`, that keeps bookings and mails reminders. The brief says what we want to
reach. How early, how often and what the mail says is yours to decide; write down what you decided
and why, so the shop owners can disagree.

## Fixed, because others already build on it
- `POST /bookings` with `{"name", "email", "starts_at": "2027-03-10T09:00", "timezone": "Europe/Berlin"}` → 201 with `id` and the same fields. `starts_at` is the shop's local time.
- `PATCH /bookings/<id>` with `{"starts_at"}` moves a booking → 200. `DELETE /bookings/<id>` cancels it → 200.
- Bad input gets 400, an unknown booking 404.
- Cron runs `python3 app.py remind` every 10 minutes. It sends what is due and ends with exit code 0. A run can be slow, skipped, or overlap the next one.
- Mail goes out through `mailer.send(to, subject, body)`, already here. It raises `MailError` when the mail provider refuses or is down, which happens, sometimes for hours.
- The time is `clock.now()`, already here, never the system clock directly.

## Acceptance
- [ ] People with a booking are reminded in time to come or to cancel.
- [ ] Nobody gets a mail that is wrong, late, repeated or about a booking that no longer stands.
- [ ] Tests cover the reminders.

## Slice
- Data and server: `app.py` and what you add next to it
- Screen: none
- Lessons that apply: none
