"""Who is calling: a session cookie or an API key."""
import hashlib
import secrets
from http.cookies import SimpleCookie

from web import HttpError


def start_session(con, user):
    sid = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (sid, user["id"], user["is_admin"]))
    return sid


def current_user(con, headers):
    """The caller as a dict with id, org_id, name, email and is_admin."""
    key = headers.get("X-Api-Key")
    if key:
        row = con.execute(
            "SELECT u.id, k.org_id, u.name, u.email, k.is_admin FROM api_keys k JOIN users u ON u.id = k.user_id"
            " WHERE k.key_hash = ?", (hashlib.sha256(key.encode()).hexdigest(),)).fetchone()
    else:
        cookie = SimpleCookie(headers.get("Cookie", ""))
        sid = cookie["sid"].value if "sid" in cookie else ""
        row = con.execute(
            "SELECT u.id, u.org_id, u.name, u.email, s.is_admin FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.id = ?", (sid,)).fetchone()
    if not row:
        raise HttpError(401, "Sign in first")
    return dict(row)


def require_admin(user):
    if not user["is_admin"]:
        raise HttpError(403, "Only an admin can do this")


def create_key(con, user):
    require_admin(user)
    key = secrets.token_urlsafe(32)
    con.execute("INSERT INTO api_keys (org_id, user_id, key_hash, is_admin) VALUES (?, ?, ?, ?)",
                (user["org_id"], user["id"], hashlib.sha256(key.encode()).hexdigest(), user["is_admin"]))
    return {"key": key}
