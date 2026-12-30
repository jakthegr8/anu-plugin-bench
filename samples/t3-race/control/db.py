"""Database: schema, seed data and connections."""
import os
import sqlite3
import threading
from contextlib import contextmanager

DB = os.environ.get("DB", "app.db")
WAIT = 20  # seconds to wait for the database before giving up
_turn = threading.Lock()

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
    # Autocommit: each statement is saved at once. Use write() when several belong together.
    con = sqlite3.connect(DB, timeout=WAIT, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


@contextmanager
def write(con):
    """Save everything done inside together, or nothing if it raises.

    Takes the write lock first, across all copies of the app, so what is read inside cannot change before it is saved."""
    with _turn:  # SQLite's own waiting is not a queue: without this, a request can be passed over for many seconds
        con.execute("BEGIN IMMEDIATE")
        try:
            yield
            con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise


def is_busy(error):
    """True when the database stayed locked for longer than WAIT. Nothing was saved, so trying again is safe."""
    return getattr(error, "sqlite_errorcode", 0) & 0xFF == sqlite3.SQLITE_BUSY


def init_db():
    con = connect()
    con.executescript(SCHEMA)
    with write(con):
        if not con.execute("SELECT 1 FROM orgs").fetchone():
            for statement in SEED.split(";\n"):
                con.execute(statement)
    con.close()
