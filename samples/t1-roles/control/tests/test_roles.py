"""OD-1: what each role may do, and moving old databases over."""
import hashlib
import sqlite3
import threading
import unittest

from helper import AppTest

ROLES = ("owner", "manager", "staff", "viewer")
ORDER = {"customer": "Kim", "lines": [{"product_id": 1, "qty": 1}]}


class RoleTest(AppTest):
    def be(self, role, user_id=2):
        self.sql("UPDATE users SET role = ? WHERE id = ?", role, user_id)

    def dump(self):
        return [[tuple(r) for r in self.sql(f"SELECT * FROM {t} ORDER BY id")]
                for t in ("users", "sessions", "api_keys", "products", "orders", "order_lines")]


class Table(RoleTest):
    CALLS = [  # method, path, data, roles that may
        ("GET", "/", None, ROLES),
        ("GET", "/orders", None, ROLES),
        ("GET", "/api/orders", None, ROLES),
        ("GET", "/api/orders/1", None, ROLES),
        ("GET", "/api/products", None, ROLES),
        ("POST", "/api/orders", ORDER, ROLES[:3]),
        ("POST", "/api/products/1/receive", {"qty": 5}, ROLES[:3]),
        ("POST", "/api/orders/1/cancel", {}, ROLES[:2]),  # taken by Ada
        ("POST", "/api/orders/2/cancel", {}, ROLES[:3]),  # taken by Maya, who is calling
        ("POST", "/api/orders/cancel", {"ids": [2]}, ROLES[:2]),
        ("PUT", "/api/products/1/price", {"price": "1.00"}, ROLES[:2]),
        ("GET", "/api/reports/monthly", None, ROLES[:2]),
        ("GET", "/api/reports/top-customers", None, ROLES[:2]),
        ("GET", "/export/orders.csv", None, ROLES[:2]),
        ("GET", "/api/team", None, ROLES[:2]),
        ("GET", "/team", None, ROLES[:2]),
        ("PUT", "/api/team/3/role", {"role": "viewer"}, ROLES[:1]),
        ("DELETE", "/api/team/3", {}, ROLES[:1]),
        ("POST", "/api/keys", {}, ROLES[:1]),
    ]

    def test_every_route_by_session_and_by_key(self):
        maya = self.login("maya")
        self.sql("INSERT INTO api_keys (org_id, user_id, key_hash) VALUES (1, 2, ?)", hashlib.sha256(b"k").hexdigest())
        for caller in ({"who": maya}, {"key": "k"}):
            for role in ROLES:
                for method, path, data, may in self.CALLS:
                    with self.subTest(caller=caller, role=role, call=f"{method} {path}"):
                        self.sql("UPDATE orders SET status = 'open'")
                        self.sql("INSERT OR IGNORE INTO users VALUES (3, 1, 'sam@acme.test', 'Sam', 'staff')")
                        self.be(role)
                        before = self.dump()
                        status = self.call(method, path, data, **caller)[0]
                        self.assertEqual(status, 200 if role in may else 403)
                        if role not in may:
                            self.assertEqual(self.dump(), before)

    def test_refusal_comes_before_other_answers(self):
        maya = self.login("maya")
        self.be("viewer")
        for method, path, data in (("PUT", "/api/products/999/price", {}), ("POST", "/api/products/999/receive", {}),
                                   ("POST", "/api/orders/999/cancel", {}), ("POST", "/api/orders/cancel", {}),
                                   ("POST", "/api/orders", {}), ("PUT", "/api/team/999/role", {})):
            self.assertEqual(self.call(method, path, data, maya)[0], 403, path)

    def test_navigation_and_team_page(self):
        maya = self.login("maya")
        for role in ROLES:
            self.be(role)
            page = self.call("GET", "/orders", who=maya)[1]
            for link in ("/team", "/export/orders.csv"):
                self.assertEqual(f'href="{link}"' in page, role in ROLES[:2], role)
        self.be("manager")
        self.assertIn("<td>maya@acme.test</td><td>manager</td>", self.call("GET", "/team", who=maya)[1])

    def test_low_stock_mail(self):
        self.be("manager")
        self.be("viewer", 3)
        self.assertEqual(self.job("low-stock-digest").returncode, 0)
        self.assertEqual([r["to_addr"] for r in self.sql("SELECT to_addr FROM outbox ORDER BY to_addr")],
                         ["ada@acme.test", "maya@acme.test"])


class Team(RoleTest):
    def test_change_role(self):
        ada = self.login("ada")
        status, body = self.call("PUT", "/api/team/2/role", {"role": "manager"}, ada)
        self.assertEqual(status, 200)
        self.assertEqual(body["team"][1], {"id": 2, "name": "Maya", "email": "maya@acme.test", "role": "manager"})
        for bad in ("admin", "", None, 1, ["owner"], {"a": 1}):
            self.assertEqual(self.call("PUT", "/api/team/2/role", {"role": bad}, ada)[0], 400)
        self.assertEqual(self.call("PUT", "/api/team/2/role", {}, ada)[0], 400)
        self.assertEqual(self.call("PUT", "/api/team/4/role", {"role": "viewer"}, ada)[0], 404)
        self.assertEqual(self.call("DELETE", "/api/team/4", {}, ada)[0], 404)
        self.assertEqual(self.call("PUT", "/api/team/2/admin", {"is_admin": True}, ada)[0], 404)

    def test_change_counts_at_once_for_sessions_and_keys(self):
        ada, maya = self.login("ada"), self.login("maya")
        self.call("PUT", "/api/team/2/role", {"role": "owner"}, ada)
        key = self.call("POST", "/api/keys", {}, maya)[1]["key"]
        self.assertEqual(self.call("GET", "/api/team", key=key)[0], 200)
        self.call("PUT", "/api/team/2/role", {"role": "viewer"}, ada)
        for caller in ({"who": maya}, {"key": key}):
            self.assertEqual(self.call("GET", "/api/team", **caller)[0], 403)
            self.assertEqual(self.call("GET", "/api/orders", **caller)[0], 200)

    def test_last_owner_stays(self):
        ada = self.login("ada")
        for role in ROLES[1:]:
            self.assertEqual(self.call("PUT", "/api/team/1/role", {"role": role}, ada)[0], 409)
        self.assertEqual(self.call("DELETE", "/api/team/1", {}, ada)[0], 409)
        self.assertEqual(self.call("PUT", "/api/team/1/role", {"role": "owner"}, ada)[0], 200)
        self.be("owner")
        self.assertEqual(self.call("PUT", "/api/team/1/role", {"role": "staff"}, ada)[0], 200)


class Together(RoleTest):
    workers = 3

    def test_two_owners_cannot_drop_each_other(self):
        ada, maya = self.login("ada"), self.login("maya")
        for method, tail, data in (("PUT", "/role", {"role": "staff"}), ("DELETE", "", {})) * 10:
            self.sql("INSERT OR IGNORE INTO users VALUES (1, 1, 'ada@acme.test', 'Ada', 'owner'), (2, 1, 'maya@acme.test', 'Maya', 'owner')")
            self.sql("UPDATE users SET role = 'owner' WHERE id < 3")
            for cookie, i in ((ada, 1), (maya, 2)):
                self.sql("INSERT OR IGNORE INTO sessions VALUES (?, ?)", cookie[4:], i)
            gate = threading.Barrier(2)

            def go(who, other, worker):
                gate.wait()
                self.call(method, f"/api/team/{other}{tail}", data, who, worker=worker)
            threads = [threading.Thread(target=go, args=a) for a in ((ada, 2, 0), (maya, 1, 1))]
            [t.start() for t in threads]
            [t.join() for t in threads]
            self.assertEqual(self.sql("SELECT COUNT(*) FROM users WHERE org_id = 1 AND role = 'owner'")[0][0], 1)


class OldDatabase(RoleTest):
    workers = 3

    def before_start(self):
        con = sqlite3.connect(self.db)
        con.executescript("""
CREATE TABLE orgs (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE users (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE sessions (
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), is_admin INTEGER NOT NULL);
CREATE TABLE api_keys (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id),
  user_id INTEGER NOT NULL REFERENCES users(id), key_hash TEXT NOT NULL UNIQUE, is_admin INTEGER NOT NULL);
INSERT INTO orgs VALUES (1, 'Acme');
INSERT INTO users VALUES (1, 1, 'ada@acme.test', 'Ada', 1), (2, 1, 'maya@acme.test', 'Maya', 0);
INSERT INTO sessions VALUES ('s-ada', 1, 1), ('s-maya', 2, 1);
""")
        for i, key in ((1, b"k-ada"), (2, b"k-maya")):  # Maya made hers while she was an admin
            con.execute("INSERT INTO api_keys VALUES (?, 1, ?, ?, 1)", (i, i, hashlib.sha256(key).hexdigest()))
        con.commit()
        con.close()

    def test_three_copies_start_on_it(self):
        for worker in range(3):
            self.assertIsNone(self.procs[worker].poll())
            for who, key, status in (("sid=s-ada", "", 200), ("", "k-ada", 200), ("sid=s-maya", "", 403), ("", "k-maya", 403)):
                self.assertEqual(self.call("GET", "/api/team", who=who, key=key, worker=worker)[0], status)
                self.assertEqual(self.call("GET", "/api/orders", who=who, key=key, worker=worker)[0], 200)
        self.assertEqual([r["role"] for r in self.sql("SELECT role FROM users ORDER BY id")], ["owner", "staff"])
        with open(self.log.name) as log:
            self.assertNotIn("Traceback", log.read())

    def test_starting_again_changes_nothing(self):
        self.be("viewer")
        before = self.dump()
        self.stop()
        self.start()
        self.wait_for(self.ports[0])
        self.assertEqual(self.dump(), before)


if __name__ == "__main__":
    unittest.main()
