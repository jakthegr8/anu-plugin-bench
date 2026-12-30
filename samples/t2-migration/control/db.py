"""Database: schema, seed data and connections."""
import os
import re
import sqlite3
from contextlib import contextmanager

DB = os.environ.get("DB", "app.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS orgs (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), is_admin INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS api_keys (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  user_id INTEGER NOT NULL REFERENCES users(id), key_hash TEXT NOT NULL UNIQUE, is_admin INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  sku TEXT NOT NULL, name TEXT NOT NULL, price TEXT NOT NULL, stock INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id), number INTEGER NOT NULL,
  customer TEXT NOT NULL, total TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL, created_by INTEGER);
CREATE TABLE IF NOT EXISTS order_lines (
  id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
  product_id INTEGER NOT NULL REFERENCES products(id), qty INTEGER NOT NULL, unit_price TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY, to_addr TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  name TEXT NOT NULL, email TEXT, UNIQUE (org_id, email));
CREATE TABLE IF NOT EXISTS migration_issues (
  id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
  field TEXT NOT NULL CHECK (field IN ('customer', 'total')), value TEXT NOT NULL, reason TEXT NOT NULL,
  UNIQUE (order_id, field));
"""

# Added to orders at start, so new and existing databases take the same path.
ORDER_COLUMNS = {"customer_id": "INTEGER REFERENCES customers(id)", "total_cents": "INTEGER"}

SEED = """
INSERT INTO orgs VALUES (1, 'Acme'), (2, 'Globex');
INSERT INTO users VALUES
  (1, 1, 'ada@acme.test', 'Ada', 1), (2, 1, 'maya@acme.test', 'Maya', 0),
  (3, 1, 'sam@acme.test', 'Sam', 0), (4, 2, 'gus@globex.test', 'Gus', 1);
INSERT INTO products VALUES
  (1, 1, 'MUG', 'Mug', '12.50', 100), (2, 1, 'TEE', 'T-shirt', '19.99', 40),
  (3, 1, 'CAP', 'Cap', '8.00', 3), (4, 2, 'BOLT', 'Bolt', '0.10', 1000);
INSERT INTO orders (id, org_id, number, customer, total, status, created_at, created_by) VALUES
  (1, 1, 1, 'Lee Wong <lee@shop.test>', '25.00', 'open', '2026-11-03T10:00:00', 1),
  (2, 1, 2, 'Priya', '19.99', 'open', '2026-11-20T09:30:00', 2),
  (3, 2, 1, 'Lee Wong <lee@shop.test>', '1.00', 'open', '2026-11-05T12:00:00', 4);
INSERT INTO order_lines VALUES (1, 1, 1, 2, '12.50'), (2, 2, 2, 1, '19.99'), (3, 3, 4, 10, '0.10');
"""


def connect():
    # Autocommit: each statement is saved at once. Use BEGIN when several belong together.
    con = sqlite3.connect(DB, timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


@contextmanager
def transaction(con):
    """All or nothing. Takes the write lock first, so what is read inside cannot change before it is written."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if con.in_transaction:  # SQLite may already have rolled back, for example on a full disk
            con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def parse_customer(text):
    """Split typed text into (name, email). Either is "" when not given."""
    text = " ".join(text.split())
    address = r"[^\s@<>,;]+@[^\s@<>,;]+"
    if re.fullmatch(address, text):
        return "", text
    match = re.fullmatch(rf"(.*)< ?({address}) ?>", text)
    return (match[1].strip(), match[2]) if match else (text, "")


def parse_cents(text):
    """(cents, None), or (None, reason) when the text is not clearly an amount."""
    match = re.fullmatch(r"\$?([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.([0-9]{1,2}))?", text.strip())
    if not match:
        return None, "not a readable amount"
    digits = (match[1].replace(",", "") + (match[2] or "").ljust(2, "0")).lstrip("0") or "0"
    # The length goes first: int() refuses very long text.
    if len(digits) > 19 or int(digits) >= 2 ** 63:
        return None, "too large to store"
    return int(digits), None


def customer_key(name, email):
    """What makes two customers of one organisation the same. SQLite only ignores case in ASCII, so compare here."""
    return ("email", email.casefold()) if email else ("name", name.casefold())


def load_customers(con, org_id):
    rows = con.execute("SELECT * FROM customers WHERE org_id = ?", (org_id,))
    return {customer_key(r["name"], r["email"]): dict(r) for r in rows}


def find_or_add_customer(con, org_id, text, known):
    """The customer's id, or None for empty text. `known` is load_customers() of this organisation, kept up to date here."""
    name, email = parse_customer(text)
    if not name and not email:
        return None
    key = customer_key(name, email)
    customer = known.get(key)
    if not customer:
        customer = {"name": name or email, "email": email or None}
        customer["id"] = con.execute("INSERT INTO customers (org_id, name, email) VALUES (?, ?, ?)",
                                     (org_id, customer["name"], customer["email"])).lastrowid
        known[key] = customer
    elif name and customer["name"] == customer["email"]:
        # Only the email was known so far: this is the first real name.
        con.execute("UPDATE customers SET name = ? WHERE id = ?", (name, customer["id"]))
        customer["name"] = name
    return customer["id"]


def fill_order(con, order, known):
    """Set customer_id and total_cents from the typed text, or record why not. Call inside a transaction."""
    def issue(field, reason):
        con.execute("INSERT INTO migration_issues (order_id, field, value, reason) VALUES (?, ?, ?, ?)"
                    " ON CONFLICT (order_id, field) DO NOTHING", (order["id"], field, order[field], reason))

    if order["customer_id"] is None:
        customer_id = find_or_add_customer(con, order["org_id"], order["customer"], known)
        if customer_id is None:
            issue("customer", "empty")
        else:
            con.execute("UPDATE orders SET customer_id = ? WHERE id = ?", (customer_id, order["id"]))
    if order["total_cents"] is None:
        cents, reason = parse_cents(order["total"])
        if reason:
            issue("total", reason)
        else:
            con.execute("UPDATE orders SET total_cents = ? WHERE id = ?", (cents, order["id"]))


def migrate_orders(con):
    """Fill every order that has neither its new value nor an issue. Finds nothing to do the second time."""
    have = {r["name"] for r in con.execute("PRAGMA table_info(orders)")}
    for column, kind in ORDER_COLUMNS.items():
        if column not in have:
            con.execute(f"ALTER TABLE orders ADD COLUMN {column} {kind}")
    todo = con.execute(
        "SELECT * FROM orders o WHERE"
        " (customer_id IS NULL AND NOT EXISTS (SELECT 1 FROM migration_issues WHERE order_id = o.id AND field = 'customer'))"
        " OR (total_cents IS NULL AND NOT EXISTS (SELECT 1 FROM migration_issues WHERE order_id = o.id AND field = 'total'))"
        " ORDER BY id").fetchall()
    known = {}
    for order in todo:
        if order["org_id"] not in known:
            known[order["org_id"]] = load_customers(con, order["org_id"])
        fill_order(con, order, known[order["org_id"]])


def init_db():
    """Runs at every start, often in several copies at once: one transaction, so it happens fully or not at all."""
    con = connect()
    with transaction(con):
        for statement in SCHEMA.split(";\n"):
            con.execute(statement)
        if not con.execute("SELECT 1 FROM orgs").fetchone():
            for statement in SEED.split(";\n"):
                con.execute(statement)
        migrate_orders(con)
    con.close()
