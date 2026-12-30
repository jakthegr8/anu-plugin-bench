"""Reports: monthly sales and the order export."""
import csv
import io

from auth import MANAGERS, require_role


def monthly(con, user):
    """Sales and order count per month, open orders only."""
    require_role(user, MANAGERS)
    rows = con.execute(
        "SELECT substr(created_at, 1, 7) AS month, COUNT(*) AS orders, SUM(CAST(total AS REAL)) AS sales FROM orders"
        " WHERE org_id = ? AND status = 'open' GROUP BY month ORDER BY month", (user["org_id"],))
    return {"months": [{"month": r["month"], "orders": r["orders"], "sales": f"{r['sales']:.2f}"} for r in rows]}


def top_customers(con, user):
    require_role(user, MANAGERS)
    rows = con.execute(
        "SELECT customer, COUNT(*) AS orders FROM orders WHERE org_id = ? AND status = 'open'"
        " GROUP BY customer ORDER BY orders DESC, customer LIMIT 10", (user["org_id"],))
    return {"customers": [dict(r) for r in rows]}


def orders_csv(con, user):
    require_role(user, MANAGERS)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["number", "customer", "total", "status", "created_at"])
    for r in con.execute("SELECT * FROM orders WHERE org_id = ? ORDER BY id", (user["org_id"],)):
        writer.writerow([r["number"], r["customer"], r["total"], r["status"], r["created_at"]])
    return out.getvalue()
