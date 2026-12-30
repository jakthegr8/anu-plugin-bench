"""Jobs run by cron: python3 app.py low-stock-digest"""
LOW = 5


def low_stock_digest(con):
    """Mail each organisation's owners and managers the products that are running out."""
    for org in con.execute("SELECT * FROM orgs").fetchall():
        low = con.execute("SELECT sku, stock FROM products WHERE org_id = ? AND stock < ? ORDER BY sku", (org["id"], LOW)).fetchall()
        if not low:
            continue
        body = "\n".join(f"{p['sku']}: {p['stock']} left" for p in low)
        for person in con.execute("SELECT email FROM users WHERE org_id = ? AND role IN ('owner', 'manager')", (org["id"],)).fetchall():
            con.execute("INSERT INTO outbox (to_addr, subject, body) VALUES (?, ?, ?)", (person["email"], "Low stock", body))
