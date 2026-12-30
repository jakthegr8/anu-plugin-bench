"""Products: list, price and stock."""
import re

from auth import MANAGERS, WORKERS, require_role
from web import HttpError, need_int


def as_json(row):
    return {k: row[k] for k in ("id", "sku", "name", "price", "stock")}


def list_products(con, user):
    rows = con.execute("SELECT * FROM products WHERE org_id = ? ORDER BY id", (user["org_id"],))
    return {"products": [as_json(row) for row in rows]}


def find(con, user, product_id):
    row = con.execute("SELECT * FROM products WHERE id = ? AND org_id = ?", (product_id, user["org_id"])).fetchone()
    if not row:
        raise HttpError(404, "No such product")
    return row


def set_price(con, user, product_id, data):
    require_role(user, MANAGERS)
    find(con, user, product_id)
    price = data.get("price")
    if not isinstance(price, str) or not re.fullmatch(r"\d{1,7}\.\d{2}", price):
        raise HttpError(400, "price must look like 12.50")
    con.execute("UPDATE products SET price = ? WHERE id = ?", (price, product_id))
    return as_json(find(con, user, product_id))


def receive_stock(con, user, product_id, data):
    """Goods came in: add them to the shelf count."""
    require_role(user, WORKERS)
    product = find(con, user, product_id)
    stock = product["stock"] + need_int(data, "qty")
    con.execute("UPDATE products SET stock = ? WHERE id = ?", (stock, product_id))
    return as_json(find(con, user, product_id))
