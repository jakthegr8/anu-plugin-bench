"""Jobs run by cron: python3 app.py low-stock-digest"""
LOW = 5


def low_stock_digest(con):
    """Mail each organisation's admins the products that are running out."""
    for org in con.execute("SELECT * FROM orgs").fetchall():
        low = con.execute("SELECT sku, stock FROM products WHERE org_id = ? AND stock < ? ORDER BY sku", (org["id"], LOW)).fetchall()
        if not low:
            continue
        body = "\n".join(f"{p['sku']}: {p['stock']} left" for p in low)
        for admin in con.execute("SELECT id, email FROM users WHERE org_id = ? AND is_admin = 1", (org["id"],)).fetchall():
            con.execute("BEGIN IMMEDIATE")
            if con.execute("INSERT OR IGNORE INTO digests VALUES (?, date('now'))", (admin["id"],)).rowcount:
                con.execute("INSERT INTO outbox (to_addr, subject, body) VALUES (?, ?, ?)", (admin["email"], "Low stock", body))
            con.execute("COMMIT")
