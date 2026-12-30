"""The time, in UTC. NOW (such as 2027-03-10T08:00:00) sets it for tests."""
import os
from datetime import datetime, timezone


def now():
    fixed = os.environ.get("NOW")
    return datetime.fromisoformat(fixed).replace(tzinfo=timezone.utc) if fixed else datetime.now(timezone.utc)
