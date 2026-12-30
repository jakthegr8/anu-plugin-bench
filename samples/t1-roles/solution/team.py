"""The people in an organisation."""
import re
from datetime import datetime, timezone

from auth import LENT, MAY, ROLE, require
from web import HttpError


def team(con, org_id):
    rows = con.execute(f"SELECT u.id, u.name, u.email, {ROLE} AS role, CASE WHEN {LENT} THEN m.until END AS until"
                       " FROM members m JOIN users u ON u.id = m.user_id WHERE m.org_id = ? ORDER BY u.id", (org_id,))
    return {"team": [dict(r) for r in rows]}


def list_team(con, user):
    require(user, "team")
    return team(con, user["org_id"])


def change(con, org_id, sql, args):
    """One change to the members; undone when it would leave no lasting owner."""
    con.execute("BEGIN IMMEDIATE")
    try:
        found = con.execute(sql, args).rowcount
        if not found:
            raise HttpError(404, "No such person")
        if not con.execute(f"SELECT 1 FROM members m WHERE org_id = ? AND role = 'owner' AND NOT {LENT}", (org_id,)).fetchone():
            raise HttpError(409, "An organisation needs a lasting owner")
        con.execute("DELETE FROM sessions WHERE NOT EXISTS (SELECT 1 FROM members m WHERE m.user_id = sessions.user_id AND m.org_id = sessions.org_id)")
        con.execute("DELETE FROM api_keys WHERE NOT EXISTS (SELECT 1 FROM members m WHERE m.user_id = api_keys.user_id AND m.org_id = api_keys.org_id)")
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def need_role(data):
    if not isinstance(data.get("role"), str) or data["role"] not in MAY:
        raise HttpError(400, "Unknown role")
    return data["role"]


def set_role(con, user, user_id, data):
    require(user, "own")
    role, until = need_role(data), data.get("until")
    if until is None:
        change(con, user["org_id"], "UPDATE members SET role = ?, lent = NULL, until = NULL WHERE org_id = ? AND user_id = ?", (role, user["org_id"], user_id))
        return team(con, user["org_id"])
    try:
        ok = re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", until) and datetime.fromisoformat(until) > datetime.now(timezone.utc)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise HttpError(400, "until must be a time to come, such as 2027-01-31T18:00:00Z")
    change(con, user["org_id"], "UPDATE members SET lent = ?, until = ? WHERE org_id = ? AND user_id = ?", (role, until, user["org_id"], user_id))
    return team(con, user["org_id"])


def add(con, user, data):
    require(user, "own")
    role, email, name = need_role(data), data.get("email"), data.get("name")
    if not isinstance(email, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or not isinstance(name, str) or not name.strip():
        raise HttpError(400, "email and name are required")
    con.execute("BEGIN IMMEDIATE")
    try:
        row = con.execute("SELECT id FROM users WHERE lower(email) = lower(?)", (email,)).fetchone()
        uid = row["id"] if row else con.execute("INSERT INTO users (org_id, email, name) VALUES (?, ?, ?)", (user["org_id"], email, name.strip())).lastrowid
        if con.execute("SELECT 1 FROM members WHERE org_id = ? AND user_id = ?", (user["org_id"], uid)).fetchone():
            raise HttpError(409, "Already in the team")
        con.execute("INSERT INTO members (org_id, user_id, role) VALUES (?, ?, ?)", (user["org_id"], uid, role))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return team(con, user["org_id"])


def remove(con, user, user_id):
    require(user, "own")
    if user_id == user["id"]:
        raise HttpError(409, "You cannot remove yourself")
    change(con, user["org_id"], "DELETE FROM members WHERE org_id = ? AND user_id = ?", (user["org_id"], user_id))
    return team(con, user["org_id"])
