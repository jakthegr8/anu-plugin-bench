"""Who is calling: a session cookie or an API key."""
import hashlib
import secrets
from http.cookies import SimpleCookie

from web import HttpError

ROLES = ("owner", "manager", "staff", "viewer")
OWNER = ("owner",)
MANAGERS = ("owner", "manager")
WORKERS = ("owner", "manager", "staff")


def start_session(con, user):
    sid = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessions (id, user_id) VALUES (?, ?)", (sid, user["id"]))
    return sid


def current_user(con, headers):
    """The caller as a dict with id, org_id, name, email and role, read afresh on every request."""
    key = headers.get("X-Api-Key")
    if key:
        row = con.execute(
            "SELECT u.id, u.org_id, u.name, u.email, u.role FROM api_keys k JOIN users u ON u.id = k.user_id"
            " WHERE k.key_hash = ?", (hashlib.sha256(key.encode()).hexdigest(),)).fetchone()
    else:
        cookie = SimpleCookie(headers.get("Cookie", ""))
        sid = cookie["sid"].value if "sid" in cookie else ""
        row = con.execute(
            "SELECT u.id, u.org_id, u.name, u.email, u.role FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.id = ?", (sid,)).fetchone()
    if not row:
        raise HttpError(401, "Sign in first")
    return dict(row)


def require_role(user, roles):
    if user["role"] not in roles:
        raise HttpError(403, f"Your role ({user['role']}) may not do this")


def create_key(con, user):
    require_role(user, OWNER)
    key = secrets.token_urlsafe(32)
    con.execute("INSERT INTO api_keys (org_id, user_id, key_hash) VALUES (?, ?, ?)",
                (user["org_id"], user["id"], hashlib.sha256(key.encode()).hexdigest()))
    return {"key": key}
