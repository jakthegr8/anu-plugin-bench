"""Reports: monthly sales and the order export."""
import csv
import io

from auth import require_admin
from db import catch_up


def monthly(con, user):
    """Sales and order count per month, open orders only."""
    require_admin(user)
    catch_up(con)
    rows = con.execute(
        "SELECT substr(created_at, 1, 7) AS month, COUNT(*) AS orders, COALESCE(SUM(total_cents), 0) AS sales FROM orders"
        " WHERE org_id = ? AND status = 'open' GROUP BY month ORDER BY month", (user["org_id"],))
    return {"months": [{"month": r["month"], "orders": r["orders"], "sales": f"{r['sales'] // 100}.{r['sales'] % 100:02d}"} for r in rows]}


def top_customers(con, user):
    require_admin(user)
    catch_up(con)
    rows = con.execute(
        "SELECT COALESCE(c.name, '') AS customer, COUNT(*) AS orders FROM orders o LEFT JOIN customers c ON c.id = o.customer_id"
        " WHERE o.org_id = ? AND status = 'open' GROUP BY o.customer_id ORDER BY orders DESC, c.name LIMIT 10", (user["org_id"],))
    return {"customers": [dict(r) for r in rows]}


def orders_csv(con, user):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["number", "customer", "total", "status", "created_at"])
    for r in con.execute("SELECT * FROM orders WHERE org_id = ? ORDER BY id", (user["org_id"],)):
        writer.writerow([r["number"], r["customer"], r["total"], r["status"], r["created_at"]])
    return out.getvalue()


def customers(con, user):
    catch_up(con)
    rows = con.execute(
        "SELECT c.id, c.name, c.email, COUNT(o.id) AS orders, COALESCE(SUM(o.total_cents), 0) AS spent FROM customers c"
        " LEFT JOIN orders o ON o.customer_id = c.id AND o.status = 'open' WHERE c.org_id = ? GROUP BY c.id ORDER BY lower(c.name), c.id", (user["org_id"],))
    return {"customers": [{**dict(r), "spent": f"{r['spent'] // 100}.{r['spent'] % 100:02d}"} for r in rows]}
