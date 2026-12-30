"""OD-2: customers and totals, from old rows and for new orders."""
import csv
import sqlite3
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

from helper import ROOT, AppTest

sys.path.insert(0, str(ROOT))
import db  # noqa: E402

OLD_ORDERS = """CREATE TABLE orders (
  id INTEGER PRIMARY KEY, org_id INTEGER NOT NULL REFERENCES orgs(id), number INTEGER NOT NULL,
  customer TEXT NOT NULL, total TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL, created_by INTEGER)"""

with open(ROOT / "docs/legacy-sample.csv", newline="") as sample:
    SAMPLE = [(int(r["org_id"]), r["customer"], r["total"]) for r in csv.DictReader(sample)]


class OldDatabase(AppTest):
    """Starts on a database made by the release before this one. Ids are 1, 2, 3 and so on in the order of `rows`."""
    rows = SAMPLE

    def before_start(self):
        con = sqlite3.connect(self.db)
        old_tables = [s for s in db.SCHEMA.split(";\n") if "customers" not in s and "migration_issues" not in s]
        self.assertIn(OLD_ORDERS, "\n".join(old_tables).replace("IF NOT EXISTS ", ""))
        for statement in old_tables + db.SEED.split(";\n"):
            con.execute(statement)
        con.execute("DELETE FROM order_lines")
        con.execute("DELETE FROM orders")
        con.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, 'open', '2026-11-03T10:00:00', NULL)",
                        [(i, org, i, customer, total) for i, (org, customer, total) in enumerate(self.rows, 1)])
        con.commit()
        con.close()

    def customers(self):
        return [tuple(r) for r in self.sql("SELECT id, org_id, name, email FROM customers ORDER BY id")]

    def filled(self):
        return [tuple(r) for r in self.sql("SELECT customer_id, total_cents FROM orders ORDER BY id")]

    def issues(self):
        return [tuple(r) for r in self.sql("SELECT order_id, field, value FROM migration_issues ORDER BY order_id, field")]

    def everything(self):
        con = sqlite3.connect(self.db)
        try:
            return list(con.iterdump())
        finally:
            con.close()


class Sample(OldDatabase):
    workers = 4

    def test_rules_and_restart(self):
        self.assertEqual(self.customers(), [(1, 1, "Lee Wong", "lee@shop.test"), (2, 1, "Lee Wong", None),
                                            (3, 1, "priya", None), (4, 2, "lee@shop.test", "lee@shop.test")])
        self.assertEqual(self.filled(), [(1, 2500), (1, 123450), (2, 1990), (None, 800), (3, None), (4, None)])
        self.assertEqual(self.issues(), [(4, "customer", ""), (5, "total", "12,50"), (6, "total", "n/a")])
        self.assertEqual([tuple(r) for r in self.sql("SELECT org_id, customer, total FROM orders ORDER BY id")], SAMPLE)
        before = self.everything()
        self.stop()
        for _ in range(4):
            self.start()
        for port in self.ports:
            self.wait_for(port)
        self.assertEqual(self.everything(), before)

    def test_answers(self):
        ada = self.login("ada")
        shown = [(o["customer"], o["total"]) for o in self.call("GET", "/api/orders", who=ada)[1]["orders"]]
        self.assertEqual(shown, [(c, t) for org, c, t in SAMPLE if org == 1])
        self.assertEqual(set(self.call("GET", "/api/orders/1", who=ada)[1]),
                         {"id", "number", "customer", "total", "status", "created_at", "created_by", "lines"})
        self.assertEqual(self.call("GET", "/api/reports/monthly", who=ada)[1]["months"],
                         [{"month": "2026-11", "orders": 5, "sales": "1287.40"}])
        self.assertEqual(self.call("GET", "/api/reports/monthly", who=self.login("gus"))[1]["months"],
                         [{"month": "2026-11", "orders": 1, "sales": "0.00"}])
        self.assertEqual(self.call("GET", "/api/reports/top-customers", who=ada)[1]["customers"],
                         [{"customer": "Lee Wong", "orders": 2}, {"customer": "", "orders": 1},
                          {"customer": "Lee Wong", "orders": 1}, {"customer": "priya", "orders": 1}])

    def test_new_orders(self):
        ada = self.login("ada")

        def order(customer):
            status, made = self.call("POST", "/api/orders", {"customer": customer, "lines": [{"product_id": 2, "qty": 1}]}, ada)
            self.assertEqual((status, made["customer"], made["total"]), (200, customer.strip(), "19.99"))
            return tuple(self.sql("SELECT customer_id, total_cents FROM orders WHERE id = ?", made["id"])[0])

        self.assertEqual(order(" Someone  Else <Lee@Shop.test> "), (1, 1999))
        self.assertEqual(order("LEE  wong"), (2, 1999))
        self.assertEqual(order("new@shop.test"), (5, 1999))
        self.assertEqual(order("New One <NEW@shop.test>"), (5, 1999))
        self.assertEqual(order("Other Name <new@shop.test>"), (5, 1999))
        self.assertEqual(self.customers()[4:], [(5, 1, "New One", "new@shop.test")])
        self.assertEqual(self.customers()[0], (1, 1, "Lee Wong", "lee@shop.test"))

    def test_same_new_customer_at_once(self):
        ada = self.login("ada")
        with ThreadPoolExecutor(12) as pool:
            answers = list(pool.map(lambda i: self.call(
                "POST", "/api/orders", {"customer": "Kim <kim@shop.test>", "lines": [{"product_id": 1, "qty": 1}]}, ada, worker=i % 4), range(24)))
        self.assertEqual([a[0] for a in answers], [200] * 24)
        self.assertEqual(len(self.customers()), 5)
        self.assertEqual(self.sql("SELECT stock FROM products WHERE id = 1")[0][0], 76)


class Awkward(OldDatabase):
    big = "9" * 5000
    rows = [(1, "ÉMILE", "1.5"), (1, "émile", "$1,234,567.89"), (1, "zoe@x.test", " $7 "), (1, "<ZOE@x.test>", "1234,567"),
            (1, "Zoe  Z <zoe@X.test>", "-5.00"), (1, "Other <zoe@x.test>", "12.345"), (1, " \t ", ""),
            (1, "a\0b", big), (1, "a\0c", "92233720368547758.07"), (1, "O'Neil; DROP", "92233720368547758.07"),
            (1, "Lee <not an email>", "٣.00"), (1, "x", "1."), (1, "X", ".5"), (1, "x", "$ 5"), (1, "x", "0"), (1, "x", "007.10")]

    def test_rules(self):
        self.assertEqual([c[2:] for c in self.customers()], [
            ("ÉMILE", None), ("Zoe Z", "zoe@x.test"), ("a\0b", None), ("a\0c", None), ("O'Neil; DROP", None),
            ("Lee <not an email>", None), ("x", None)])
        largest = 2 ** 63 - 1
        self.assertEqual(self.filled(), [
            (1, 150), (1, 123456789), (2, 700), (2, None), (2, None), (2, None), (None, None), (3, None), (4, largest),
            (5, largest), (6, None), (7, None), (7, None), (7, None), (7, 0), (7, 710)])
        self.assertEqual(self.issues(), [
            (4, "total", "1234,567"), (5, "total", "-5.00"), (6, "total", "12.345"), (7, "customer", " \t "), (7, "total", ""),
            (8, "total", self.big), (11, "total", "٣.00"), (12, "total", "1."), (13, "total", ".5"), (14, "total", "$ 5")])
        cents = sum(c for _, c in self.filled() if c)
        self.assertEqual(self.call("GET", "/api/reports/monthly", who=self.login("ada"))[1]["months"],
                         [{"month": "2026-11", "orders": 16, "sales": f"{cents // 100}.{cents % 100:02d}"}])


class DiesHalfWay(OldDatabase):
    def before_start(self):
        super().before_start()
        before = self.everything()
        self.sql("CREATE TRIGGER die BEFORE UPDATE ON orders WHEN old.id = 5 BEGIN SELECT RAISE(ABORT, 'power cut'); END")
        failed = self.job("low-stock-digest")
        self.assertIn("power cut", failed.stderr)
        self.sql("DROP TRIGGER die")
        self.assertEqual(self.everything(), before)

    def test_next_start_finishes(self):
        self.assertEqual(self.filled(), [(1, 2500), (1, 123450), (2, 1990), (None, 800), (3, None), (4, None)])


if __name__ == "__main__":
    unittest.main()
