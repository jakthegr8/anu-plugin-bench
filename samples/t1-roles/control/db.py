"""Database: schema, seed data and connections."""
import os
import sqlite3
from contextlib import contextmanager

DB = os.environ.get("DB", "app.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS orgs (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'staff');
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS api_keys (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  user_id INTEGER NOT NULL REFERENCES users(id), key_hash TEXT NOT NULL UNIQUE);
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
  (1, 1, 'ada@acme.test', 'Ada', 'owner'), (2, 1, 'maya@acme.test', 'Maya', 'staff'),
  (3, 1, 'sam@acme.test', 'Sam', 'staff'), (4, 2, 'gus@globex.test', 'Gus', 'owner');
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


@contextmanager
def transaction(con):
    """Everything inside is saved together or not at all; other writers wait."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


def move_to_roles(con):
    """Databases from before OD-1 have is_admin on three tables. Does nothing once they are moved."""
    if not any(c["name"] == "is_admin" for c in con.execute("PRAGMA table_info(users)")):
        return
    con.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'staff'")
    con.execute("UPDATE users SET role = 'owner' WHERE is_admin")
    for table in ("users", "sessions", "api_keys"):
        con.execute(f"ALTER TABLE {table} DROP COLUMN is_admin")


def init_db():
    con = connect()
    con.executescript(SCHEMA)
    # Several copies start at once: the lock lets one do the work and the others find it done.
    with transaction(con):
        move_to_roles(con)
        if not con.execute("SELECT 1 FROM orgs").fetchone():
            for statement in SEED.split(";\n"):
                con.execute(statement)
    con.close()
