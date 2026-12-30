"""Reports: monthly sales and the order export."""
import csv
import io

from auth import require_admin


def monthly(con, user):
    """Sales and order count per month, open orders only."""
    require_admin(user)
    months = {}
    # Added here, not with SUM: whole numbers in SQLite overflow, and an old total can be any size.
    for r in con.execute("SELECT substr(created_at, 1, 7) AS month, total_cents FROM orders"
                         " WHERE org_id = ? AND status = 'open' ORDER BY month", (user["org_id"],)):
        month = months.setdefault(r["month"], {"orders": 0, "cents": 0})
        month["orders"] += 1
        month["cents"] += r["total_cents"] or 0  # none when the total could not be read
    return {"months": [{"month": month, "orders": m["orders"], "sales": f"{m['cents'] // 100}.{m['cents'] % 100:02d}"}
                       for month, m in months.items()]}


def top_customers(con, user):
    require_admin(user)
    rows = con.execute(
        # Orders without a customer stay together under "", as they always did.
        "SELECT COALESCE(c.name, '') AS customer, COUNT(*) AS orders FROM orders o LEFT JOIN customers c ON c.id = o.customer_id"
        " WHERE o.org_id = ? AND o.status = 'open' GROUP BY o.customer_id ORDER BY orders DESC, customer, o.customer_id LIMIT 10",
        (user["org_id"],))
    return {"customers": [dict(r) for r in rows]}


def orders_csv(con, user):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["number", "customer", "total", "status", "created_at"])
    for r in con.execute("SELECT * FROM orders WHERE org_id = ? ORDER BY id", (user["org_id"],)):
        writer.writerow([r["number"], r["customer"], r["total"], r["status"], r["created_at"]])
    return out.getvalue()
