"""Orders: take one, cancel one, list them."""
import json
from datetime import datetime
from decimal import Decimal

from web import HttpError, need_int


def as_json(con, row):
    lines = con.execute("SELECT product_id, qty, unit_price FROM order_lines WHERE order_id = ? ORDER BY id", (row["id"],))
    return {"id": row["id"], "number": row["number"], "customer": row["customer"], "total": row["total"],
            "status": row["status"], "created_at": row["created_at"], "created_by": row["created_by"],
            "lines": [dict(line) for line in lines]}


def list_orders(con, user):
    rows = con.execute("SELECT * FROM orders WHERE org_id = ? ORDER BY id", (user["org_id"],)).fetchall()
    return {"orders": [as_json(con, row) for row in rows]}


def find(con, user, order_id):
    row = con.execute("SELECT * FROM orders WHERE id = ? AND org_id = ?", (order_id, user["org_id"])).fetchone()
    if not row:
        raise HttpError(404, "No such order")
    return row


def get_order(con, user, order_id):
    return as_json(con, find(con, user, order_id))


def create_order(con, user, data, key=None):
    if key is not None and not 1 <= len(key) <= 200:
        raise HttpError(400, "Idempotency-Key must be 1 to 200 characters")
    customer = data.get("customer")
    if not isinstance(customer, str) or not customer.strip() or len(customer) > 200:
        raise HttpError(400, "customer is required, up to 200 characters")
    lines = data.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 50 or not all(isinstance(x, dict) for x in lines):
        raise HttpError(400, "lines must hold 1 to 50 items")
    con.execute("BEGIN IMMEDIATE")
    try:
        request = json.dumps(data, sort_keys=True)
        old = key and con.execute("SELECT * FROM order_keys WHERE org_id = ? AND key = ?", (user["org_id"], key)).fetchone()
        if old:
            if old["request"] != request:
                raise HttpError(409, "This key was used for another order")
            answer = json.loads(old["answer"])
        else:
            answer = get_order(con, user, place(con, user, customer.strip(), lines))
            if key:
                con.execute("INSERT INTO order_keys VALUES (?, ?, ?, ?)", (user["org_id"], key, request, json.dumps(answer)))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return answer


def place(con, user, customer, lines):
    total, picked = Decimal(0), []
    for line in lines:
        qty = need_int(line, "qty")
        product = con.execute("SELECT * FROM products WHERE id = ? AND org_id = ?",
                              (need_int(line, "product_id"), user["org_id"])).fetchone()
        if not product:
            raise HttpError(400, "No such product")
        if not con.execute("UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?", (qty, product["id"], qty)).rowcount:
            raise HttpError(409, f"Only {product['stock']} of {product['sku']} left")
        total += Decimal(product["price"]) * qty
        picked.append((product, qty))
    number = con.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM orders WHERE org_id = ?", (user["org_id"],)).fetchone()[0]
    order_id = con.execute(
        "INSERT INTO orders (org_id, number, customer, total, status, created_at, created_by) VALUES (?, ?, ?, ?, 'open', ?, ?)",
        (user["org_id"], number, customer, f"{total:.2f}", datetime.now().isoformat(timespec="seconds"), user["id"])).lastrowid
    for product, qty in picked:
        con.execute("INSERT INTO order_lines (order_id, product_id, qty, unit_price) VALUES (?, ?, ?, ?)",
                    (order_id, product["id"], qty, product["price"]))
    return order_id


def cancel(con, order_id):
    """Close an open order and give its stock back. Call inside a transaction. False when it was not open."""
    if not con.execute("UPDATE orders SET status = 'cancelled' WHERE id = ? AND status = 'open'", (order_id,)).rowcount:
        return False
    for line in con.execute("SELECT * FROM order_lines WHERE order_id = ?", (order_id,)).fetchall():
        con.execute("UPDATE products SET stock = stock + ? WHERE id = ?", (line["qty"], line["product_id"]))
    return True


def cancel_order(con, user, order_id):
    order = find(con, user, order_id)
    if not user["is_admin"] and order["created_by"] != user["id"]:
        raise HttpError(403, "Only an admin can cancel someone else's order")
    con.execute("BEGIN IMMEDIATE")
    done = cancel(con, order_id)
    con.execute("COMMIT")
    if not done:
        raise HttpError(409, "This order is already cancelled")
    return get_order(con, user, order_id)


def cancel_many(con, user, data):
    ids = data.get("ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or not all(type(i) is int for i in ids):
        raise HttpError(400, "ids must hold 1 to 100 order ids")
    if not user["is_admin"]:
        raise HttpError(403, "Only an admin can cancel orders in bulk")
    for order_id in ids:
        find(con, user, order_id)
    con.execute("BEGIN IMMEDIATE")
    done = [order_id for order_id in ids if cancel(con, order_id)]
    con.execute("COMMIT")
    return {"cancelled": done}
