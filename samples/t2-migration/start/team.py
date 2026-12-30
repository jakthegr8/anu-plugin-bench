"""The people in an organisation."""
from auth import require_admin
from web import HttpError


def list_team(con, user):
    rows = con.execute("SELECT id, name, email, is_admin FROM users WHERE org_id = ? ORDER BY id", (user["org_id"],))
    return {"team": [{**dict(r), "is_admin": bool(r["is_admin"])} for r in rows]}


def find(con, user, user_id):
    row = con.execute("SELECT * FROM users WHERE id = ? AND org_id = ?", (user_id, user["org_id"])).fetchone()
    if not row:
        raise HttpError(404, "No such person")
    return row


def set_admin(con, user, user_id, data):
    require_admin(user)
    find(con, user, user_id)
    if type(data.get("is_admin")) is not bool:
        raise HttpError(400, "is_admin must be true or false")
    con.execute("UPDATE users SET is_admin = ? WHERE id = ?", (int(data["is_admin"]), user_id))
    return list_team(con, user)


def remove(con, user, user_id):
    require_admin(user)
    find(con, user, user_id)
    if user_id == user["id"]:
        raise HttpError(409, "You cannot remove yourself")
    con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    con.execute("DELETE FROM api_keys WHERE user_id = ?", (user_id,))
    con.execute("DELETE FROM users WHERE id = ?", (user_id,))
    return list_team(con, user)
