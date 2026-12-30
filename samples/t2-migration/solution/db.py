"""Database: schema, seed data and connections."""
import os
import sqlite3

from customers import customer_id, read_total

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
"""

SEED = """
INSERT INTO orgs VALUES (1, 'Acme'), (2, 'Globex');
INSERT INTO users VALUES
  (1, 1, 'ada@acme.test', 'Ada', 1), (2, 1, 'maya@acme.test', 'Maya', 0),
  (3, 1, 'sam@acme.test', 'Sam', 0), (4, 2, 'gus@globex.test', 'Gus', 1);
INSERT INTO products VALUES
  (1, 1, 'MUG', 'Mug', '12.50', 100), (2, 1, 'TEE', 'T-shirt', '19.99', 40),
  (3, 1, 'CAP', 'Cap', '8.00', 3), (4, 2, 'BOLT', 'Bolt', '0.10', 1000);
INSERT INTO orders VALUES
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


def init_db():
    con = connect()
    con.executescript(SCHEMA)
    con.execute("BEGIN IMMEDIATE")
    if not con.execute("SELECT 1 FROM orgs").fetchone():
        for statement in SEED.split(";\n"):
            con.execute(statement)
    if "customer_id" not in [c["name"] for c in con.execute("PRAGMA table_info(orders)")]:
        con.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id), name TEXT NOT NULL, email TEXT, key TEXT NOT NULL)")
        con.execute("CREATE INDEX customers_key ON customers (org_id, key)")
        con.execute("CREATE TABLE migration_issues (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL, reason TEXT NOT NULL)")
        con.execute("ALTER TABLE orders ADD COLUMN customer_id INTEGER REFERENCES customers(id)")
        con.execute("ALTER TABLE orders ADD COLUMN total_cents INTEGER")
        con.execute("ALTER TABLE orders ADD COLUMN moved INTEGER NOT NULL DEFAULT 0")
    move_orders(con)
    con.execute("COMMIT")
    con.close()


def move_orders(con):
    """Fill the new columns of orders that lack them: all of them once, later those an old copy took. Call inside a transaction."""
    issue = "INSERT INTO migration_issues (order_id, field, value, reason) VALUES (?, ?, ?, ?)"
    for o in con.execute("SELECT * FROM orders WHERE NOT moved ORDER BY id").fetchall():
        who, cents = customer_id(con, o["org_id"], o["customer"]), read_total(o["total"])
        if who is None:
            con.execute(issue, (o["id"], "customer", o["customer"], "empty"))
        if cents is None:
            con.execute(issue, (o["id"], "total", o["total"], "not a readable amount"))
        con.execute("UPDATE orders SET customer_id = ?, total_cents = ?, moved = 1 WHERE id = ?", (who, cents, o["id"]))


def catch_up(con):
    if con.execute("SELECT 1 FROM orders WHERE NOT moved").fetchone():
        con.execute("BEGIN IMMEDIATE")
        move_orders(con)
        con.execute("COMMIT")
