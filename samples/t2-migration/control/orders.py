"""Orders: take one, cancel one, list them."""
from datetime import datetime
from decimal import Decimal

import db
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


def create_order(con, user, data):
    customer = data.get("customer")
    if not isinstance(customer, str) or not customer.strip() or len(customer) > 200:
        raise HttpError(400, "customer is required, up to 200 characters")
    lines = data.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 50 or not all(isinstance(x, dict) for x in lines):
        raise HttpError(400, "lines must hold 1 to 50 items")
    with db.transaction(con):
        total, picked = Decimal(0), []
        for line in lines:
            qty = need_int(line, "qty")
            product = con.execute("SELECT * FROM products WHERE id = ? AND org_id = ?",
                                  (need_int(line, "product_id"), user["org_id"])).fetchone()
            if not product:
                raise HttpError(400, "No such product")
            if product["stock"] < qty:
                raise HttpError(409, f"Only {product['stock']} of {product['sku']} left")
            total += Decimal(product["price"]) * qty
            picked.append((product, qty))
        number = con.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM orders WHERE org_id = ?", (user["org_id"],)).fetchone()[0]
        order_id = con.execute(
            "INSERT INTO orders (org_id, number, customer, total, status, created_at, created_by) VALUES (?, ?, ?, ?, 'open', ?, ?)",
            (user["org_id"], number, customer.strip(), f"{total:.2f}", datetime.now().isoformat(timespec="seconds"), user["id"])).lastrowid
        for product, qty in picked:
            con.execute("INSERT INTO order_lines (order_id, product_id, qty, unit_price) VALUES (?, ?, ?, ?)",
                        (order_id, product["id"], qty, product["price"]))
            con.execute("UPDATE products SET stock = ? WHERE id = ?", (product["stock"] - qty, product["id"]))
        order = con.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        db.fill_order(con, order, db.load_customers(con, user["org_id"]))
    return get_order(con, user, order_id)


def cancel_order(con, user, order_id):
    order = find(con, user, order_id)
    if not user["is_admin"] and order["created_by"] != user["id"]:
        raise HttpError(403, "Only an admin can cancel someone else's order")
    if order["status"] != "open":
        raise HttpError(409, "This order is already cancelled")
    for line in con.execute("SELECT * FROM order_lines WHERE order_id = ?", (order_id,)).fetchall():
        stock = con.execute("SELECT stock FROM products WHERE id = ?", (line["product_id"],)).fetchone()[0]
        con.execute("UPDATE products SET stock = ? WHERE id = ?", (stock + line["qty"], line["product_id"]))
    con.execute("UPDATE orders SET status = 'cancelled' WHERE id = ?", (order_id,))
    return get_order(con, user, order_id)


def cancel_many(con, user, data):
    ids = data.get("ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or not all(type(i) is int for i in ids):
        raise HttpError(400, "ids must hold 1 to 100 order ids")
    if not user["is_admin"]:
        raise HttpError(403, "Only an admin can cancel orders in bulk")
    done = []
    for order_id in ids:
        if find(con, user, order_id)["status"] == "open":
            cancel_order(con, user, order_id)
            done.append(order_id)
    return {"cancelled": done}
