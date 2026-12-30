"""Many people working at once, on three copies of the app that share one database (docs/deploy.md)."""
import sqlite3
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from unittest import mock

from helper import ROOT, AppTest

sys.path.insert(0, str(ROOT))
import app  # noqa: E402
import db  # noqa: E402


class Busy(AppTest):
    workers = 3

    def at_once(self, calls):
        """Send every call while the database is locked for writing, then let them all go together.

        Code that reads before it takes the write lock has then read old values, every time."""
        lock = sqlite3.connect(self.db, timeout=20, isolation_level=None)
        self.addCleanup(lock.close)
        with ThreadPoolExecutor(len(calls)) as pool:
            lock.execute("BEGIN IMMEDIATE")
            answers = [pool.submit(self.send, i % self.workers, *call) for i, call in enumerate(calls)]
            time.sleep(1)
            lock.execute("COMMIT")
            return [a.result() for a in answers]

    def send(self, worker, method, path, data, who):
        return self.call(method, path, data, who, worker=worker)

    def order(self, who, *lines):
        data = {"customer": "Kim", "lines": [{"product_id": p, "qty": q} for p, q in lines]}
        return "POST", "/api/orders", data, who

    def stock(self, product_id):
        return self.sql("SELECT stock FROM products WHERE id = ?", product_id)[0]["stock"]

    def numbers(self, org_id):
        return [r["number"] for r in self.sql("SELECT number FROM orders WHERE org_id = ? ORDER BY number", org_id)]

    def test_orders_never_oversell(self):
        maya = self.login("maya")
        statuses = [s for s, _ in self.at_once([self.order(maya, (3, 1)) for _ in range(12)])]
        self.assertEqual(sorted(statuses), [200] * 3 + [409] * 9)
        self.assertEqual(self.stock(3), 0)
        self.assertEqual(self.numbers(1), [1, 2, 3, 4, 5])

    def test_numbers_run_on_in_each_organisation(self):
        maya, gus = self.login("maya"), self.login("gus")
        answers = self.at_once([self.order(maya, (1, 1)), self.order(gus, (4, 1))] * 8)
        self.assertEqual({s for s, _ in answers}, {200})
        self.assertEqual(self.numbers(1), list(range(1, 11)))
        self.assertEqual(self.numbers(2), list(range(1, 10)))

    def test_mixed_work_keeps_the_count(self):
        ada = self.login("ada")
        ids = [self.send(0, *self.order(ada, (1, 2)))[1]["id"] for _ in range(4)]
        calls = [self.order(ada, (1, 3)) for _ in range(6)]
        calls += [("POST", "/api/products/1/receive", {"qty": 5}, ada)] * 6
        calls += [("POST", f"/api/orders/{i}/cancel", None, ada) for i in ids[:2]]
        calls += [("POST", "/api/orders/cancel", {"ids": ids[2:]}, ada)]
        self.assertEqual({s for s, _ in self.at_once(calls)}, {200})
        self.assertEqual(self.stock(1), 100 - 6 * 3 + 6 * 5)

    def test_an_order_is_cancelled_once(self):
        ada = self.login("ada")
        calls = [("POST", "/api/orders/1/cancel", None, ada)] * 6 + [("POST", "/api/orders/cancel", {"ids": [1]}, ada)] * 3
        statuses = [s for s, _ in self.at_once(calls)]
        self.assertLessEqual(set(statuses), {200, 409})
        self.assertEqual(self.stock(1), 102)

    def test_removing_a_person_who_is_working(self):
        ada, maya = self.login("ada"), self.login("maya")
        self.sql("UPDATE sessions SET is_admin = 1")
        calls = [("DELETE", "/api/team/2", None, ada)] + [("POST", "/api/keys", None, maya)] * 8
        calls += [("GET", "/dev/login?as=maya", None, "")] * 4
        self.assertLessEqual({s for s, _ in self.at_once(calls)}, {200, 303, 400, 401})
        self.assertEqual(self.sql("SELECT 1 FROM users WHERE id = 2"), [])


class WholeOrders(AppTest):
    def everything(self):
        return [[tuple(r) for r in self.sql(f"SELECT * FROM {t} ORDER BY id")] for t in ("products", "orders", "order_lines")]

    def create(self, *lines):
        return self.call("POST", "/api/orders", {"customer": "Kim", "lines": [{"product_id": p, "qty": q} for p, q in lines]},
                         self.login("maya"))

    def test_the_same_product_on_two_lines(self):
        self.assertEqual(self.create((1, 20), (1, 5))[0], 200)
        self.assertEqual(self.sql("SELECT stock FROM products WHERE id = 1")[0]["stock"], 75)

    def test_an_order_that_cannot_be_filled_takes_nothing(self):
        before = self.everything()
        for lines in ([(1, 1), (3, 4)], [(3, 2), (3, 2)]):
            status, body = self.create(*lines)
            self.assertEqual((status, body["error"]), (409, "Only 3 of CAP left"))
        self.assertEqual(self.everything(), before)

    def test_bulk_cancel_with_an_unknown_order_cancels_nothing(self):
        before = self.everything()
        self.assertEqual(self.call("POST", "/api/orders/cancel", {"ids": [1, 999]}, self.login("ada"))[0], 404)
        self.assertEqual(self.everything(), before)


class OldDatabase(AppTest):
    workers = 3

    def before_start(self):
        con = sqlite3.connect(self.db)
        con.executescript(db.SCHEMA + db.SEED + "UPDATE orders SET number = 1041 WHERE org_id = 1;")
        con.close()

    def test_repeated_numbers_stay_and_new_ones_go_on(self):
        for _ in range(2):
            self.assertEqual([r["number"] for r in self.sql("SELECT number FROM orders ORDER BY id")], [1041, 1041, 1])
            self.stop()
            for _ in range(self.workers):
                self.start()
            for port in self.ports:
                self.wait_for(port)
        data = {"customer": "Kim", "lines": [{"product_id": 1, "qty": 1}]}
        self.assertEqual(self.call("POST", "/api/orders", data, self.login("maya"))[1]["number"], 1042)


class LockedTooLong(AppTest):
    def start(self):
        """Serve from this process, so the wait can be made short."""
        for change in (mock.patch.object(db, "DB", self.db), mock.patch.object(db, "WAIT", 0.1),
                       mock.patch.object(app.traceback, "print_exc")):
            change.start()
            self.addCleanup(change.stop)
        db.init_db()
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.ports.append(server.server_port)

    def test_says_try_again_and_saves_nothing(self):
        ada = self.login("ada")
        lock = sqlite3.connect(self.db, isolation_level=None)
        lock.execute("BEGIN IMMEDIATE")
        self.assertEqual(self.call("POST", "/api/products/1/receive", {"qty": 5}, ada)[0], 503)
        lock.execute("COMMIT")
        lock.close()
        self.assertEqual(self.call("POST", "/api/products/1/receive", {"qty": 5}, ada)[1]["stock"], 105)


if __name__ == "__main__":
    unittest.main()
