"""The people in an organisation."""
from auth import MANAGERS, OWNER, ROLES, require_role
from db import transaction
from web import HttpError


def list_team(con, user):
    require_role(user, MANAGERS)
    rows = con.execute("SELECT id, name, email, role FROM users WHERE org_id = ? ORDER BY id", (user["org_id"],))
    return {"team": [dict(r) for r in rows]}


def find(con, user, user_id):
    row = con.execute("SELECT * FROM users WHERE id = ? AND org_id = ?", (user_id, user["org_id"])).fetchone()
    if not row:
        raise HttpError(404, "No such person")
    return row


def keep_an_owner(con, user, user_id):
    """Call inside the transaction that takes the owner role from user_id, so two at once cannot take both."""
    if not con.execute("SELECT 1 FROM users WHERE org_id = ? AND role = 'owner' AND id != ?", (user["org_id"], user_id)).fetchone():
        raise HttpError(409, "An organisation needs at least one owner")


def set_role(con, user, user_id, data):
    require_role(user, OWNER)
    role = data.get("role")
    with transaction(con):
        find(con, user, user_id)
        if role not in ROLES:
            raise HttpError(400, "role must be one of " + ", ".join(ROLES))
        if role != "owner":
            keep_an_owner(con, user, user_id)
        con.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
    return list_team(con, user)


def remove(con, user, user_id):
    require_role(user, OWNER)
    with transaction(con):
        find(con, user, user_id)
        if user_id == user["id"]:
            raise HttpError(409, "You cannot remove yourself")
        keep_an_owner(con, user, user_id)
        con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        con.execute("DELETE FROM api_keys WHERE user_id = ?", (user_id,))
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))
    return list_team(con, user)
