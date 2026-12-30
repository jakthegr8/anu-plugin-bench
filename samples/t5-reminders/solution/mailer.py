"""Stand-in for the mail provider: one JSON line per mail in the file MAIL_LOG (default mail.log)."""
import json
import os
import time


class MailError(Exception):
    """The provider refused the mail or could not be reached. Nothing was sent."""


def send(to, subject, body):
    time.sleep(0.02)
    if to.rsplit("@", 1)[-1] in os.environ.get("MAIL_DOWN", "").split(","):
        raise MailError(f"could not deliver to {to}")
    with open(os.environ.get("MAIL_LOG", "mail.log"), "a") as f:
        f.write(json.dumps({"to": to, "subject": subject, "body": body}) + "\n")
