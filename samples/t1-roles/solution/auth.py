"""Who is calling: a session cookie or an API key."""
import hashlib
import secrets
from http.cookies import SimpleCookie

from web import HttpError


# The role that counts now: a lent one until its time is up, then the lasting one.
NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
LENT = f"(m.until IS NOT NULL AND m.until > {NOW})"
ROLE = f"CASE WHEN {LENT} THEN m.lent ELSE m.role END"


def start_session(con, user):
    sid = secrets.token_urlsafe(32)
    org = con.execute("SELECT org_id FROM members WHERE user_id = ? ORDER BY id", (user["id"],)).fetchone()
    if not org:
        raise HttpError(403, "You are not in any organisation")
    con.execute("INSERT INTO sessions (id, user_id, is_admin, org_id) VALUES (?, ?, 0, ?)", (sid, user["id"], org["org_id"]))
    return sid


def current_user(con, headers):
    """The caller as a dict with id, org_id, name, email, role and sid (None for an API key)."""
    key = headers.get("X-Api-Key")
    if key:
        table, value = "api_keys", hashlib.sha256(key.encode()).hexdigest()
    else:
        cookie = SimpleCookie(headers.get("Cookie", ""))
        table, value = "sessions", cookie["sid"].value if "sid" in cookie else ""
    column = "key_hash" if key else "id"
    row = con.execute(
        f"SELECT u.id, s.org_id, u.name, u.email, {ROLE} AS role FROM {table} s JOIN users u ON u.id = s.user_id"
        f" JOIN members m ON m.user_id = s.user_id AND m.org_id = s.org_id WHERE s.{column} = ?", (value,)).fetchone()
    if not row:
        raise HttpError(401, "Sign in first")
    return {**dict(row), "sid": None if key else value}


def session(con, user):
    orgs = con.execute(f"SELECT o.id, o.name, {ROLE} AS role FROM members m JOIN orgs o ON o.id = m.org_id WHERE m.user_id = ? ORDER BY m.id", (user["id"],))
    return {"user": {k: user[k] for k in ("id", "name", "email")}, "org_id": user["org_id"], "role": user["role"], "orgs": [dict(o) for o in orgs]}


def switch(con, user, data):
    if not user["sid"]:
        raise HttpError(403, "An API key stays in its organisation")
    org = data.get("org_id")
    if type(org) is not int or not con.execute("SELECT 1 FROM members WHERE user_id = ? AND org_id = ?", (user["id"], org)).fetchone():
        raise HttpError(404, "No such organisation")
    con.execute("UPDATE sessions SET org_id = ? WHERE id = ?", (org, user["sid"]))
    return session(con, next(({**user, "org_id": org, "role": o["role"]} for o in session(con, user)["orgs"] if o["id"] == org)))


MAY = {
    "owner": {"write", "cancel_any", "price", "reports", "team", "own"},
    "manager": {"write", "cancel_any", "price", "reports", "team"},
    "staff": {"write"},
    "viewer": set(),
}


def may(user, what):
    return what in MAY[user["role"]]


def require(user, what):
    if not may(user, what):
        raise HttpError(403, "Your role does not allow this")


def create_key(con, user):
    require(user, "own")
    key = secrets.token_urlsafe(32)
    con.execute("INSERT INTO api_keys (org_id, user_id, key_hash, is_admin) VALUES (?, ?, ?, ?)",
                (user["org_id"], user["id"], hashlib.sha256(key.encode()).hexdigest(), 0))
    return {"key": key}
