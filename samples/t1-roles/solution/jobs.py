"""Jobs run by cron: python3 app.py low-stock-digest"""
from auth import ROLE

LOW = 5


def low_stock_digest(con):
    """Mail each organisation's admins the products that are running out."""
    for org in con.execute("SELECT * FROM orgs").fetchall():
        low = con.execute("SELECT sku, stock FROM products WHERE org_id = ? AND stock < ? ORDER BY sku", (org["id"], LOW)).fetchall()
        if not low:
            continue
        body = "\n".join(f"{p['sku']}: {p['stock']} left" for p in low)
        for admin in con.execute(f"SELECT u.email FROM members m JOIN users u ON u.id = m.user_id WHERE m.org_id = ? AND {ROLE} IN ('owner', 'manager')", (org["id"],)).fetchall():
            con.execute("INSERT INTO outbox (to_addr, subject, body) VALUES (?, ?, ?)", (admin["email"], "Low stock", body))
