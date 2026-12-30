"""Reading typed customers and totals, for old rows and new orders alike."""
import re


def read_customer(text):
    """(name or None, email or None)"""
    text = " ".join(text.split())
    m = re.fullmatch(r"(.*?) ?<([^\s<>@]+@[^\s<>@]+)>", text)
    if m:
        return m[1] or None, m[2]
    if re.fullmatch(r"[^\s<>@]+@[^\s<>@]+", text):
        return None, text
    return text or None, None


def read_total(text):
    m = re.fullmatch(r"\$?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?", text.strip(), re.A)
    return int(m[1].replace(",", "")) * 100 + int((m[2] or "").ljust(2, "0")) if m else None


def customer_id(con, org_id, text):
    """Find or add the customer. Call inside a transaction."""
    name, email = read_customer(text)
    if not name and not email:
        return None
    key = (email or name).casefold()
    col = "email" if email else "name"
    for r in con.execute("SELECT * FROM customers WHERE org_id = ? AND key = ? AND (email IS NOT NULL) = ?", (org_id, key, bool(email))):
        if email and name and r["name"] == r["email"]:
            con.execute("UPDATE customers SET name = ? WHERE id = ?", (name, r["id"]))
        return r["id"]
    return con.execute("INSERT INTO customers (org_id, name, email, key) VALUES (?, ?, ?, ?)", (org_id, name or email, email, key)).lastrowid
