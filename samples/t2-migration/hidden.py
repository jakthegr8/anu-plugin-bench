from service import *
ROWS = [  # org, customer, total, status, month
 (1, "Lee Wong <lee@shop.test>", "25.00"), (1, "LEE@shop.test", "$1,234.50"), (1, "  Lee   Wong ", "19.9"), (1, "", "8.00"), (1, "priya", "12,50"), (2, "lee@shop.test", "n/a"),
 (1, "LEE WONG", "1234567.89"), (1, "bo@shop.test", "0.1"), (1, "Bo  Diaz <BO@shop.test>", "0.2"), (1, "   ", "1,23.00"), (1, "zed@shop.test", " 7 "), (1, "Priya <priya@shop.test>", "-5.00"),
 (1, "O'Neil & <sons>", "1,000"), (2, "priya", ""), (1, "<tag@shop.test>", "3.456"), (1, "Lee W <lee@shop.test>", "$ 5")]
_base = HERE / "start"
def rows():
    return [("DELETE FROM order_lines",), ("DELETE FROM orders",)] + [("INSERT INTO orders (id,org_id,number,customer,total,status,created_at,created_by) VALUES (?,?,?,?,?,'open','2026-10-05T10:00:00',1)", i, o, i, c, t) for i, (o, c, t) in enumerate(ROWS, 1)]
CENTS = [2500, 123450, 1990, 800, None, None, 123456789, 10, 20, None, 700, None, 100000, None, None]
class Old(AppTest):
    def before_start(self): legacy(self.db, rows())
    def order(self, i): return self.sql("SELECT o.*, c.name cname, c.email cemail, c.org_id corg FROM orders o LEFT JOIN customers c ON c.id=o.customer_id WHERE o.id=?", i)[0]
    def test_a01_totals(self): self.assertEqual([r["total_cents"] for r in self.sql("SELECT total_cents FROM orders ORDER BY id")][:15], CENTS)
    def test_a02_total_issues_keep_exact_text(self):
        got = {r["order_id"]: r["value"] for r in self.sql("SELECT * FROM migration_issues WHERE field='total'")}; self.assertEqual({k: v for k, v in got.items() if k != 16}, {5: "12,50", 6: "n/a", 10: "1,23.00", 12: "-5.00", 14: "", 15: "3.456"})
        self.assertTrue(all(r["reason"] for r in self.sql("SELECT reason FROM migration_issues")))
    def test_a03_same_email_is_one(self): self.assertEqual(len({self.order(i)["customer_id"] for i in (1, 2, 16)}), 1); self.assertEqual((self.order(1)["cname"], self.order(1)["cemail"].lower()), ("Lee Wong", "lee@shop.test"))
    def test_a04_no_email_never_joins_email(self): self.assertEqual(self.order(3)["customer_id"], self.order(7)["customer_id"]); self.assertNotEqual(self.order(3)["customer_id"], self.order(1)["customer_id"]); self.assertIsNone(self.order(3)["cemail"]); self.assertEqual(self.order(3)["cname"], "Lee Wong"); self.assertNotEqual(self.order(5)["customer_id"], self.order(12)["customer_id"])
    def test_a05_orgs_apart(self): self.assertNotEqual(self.order(6)["customer_id"], self.order(1)["customer_id"]); self.assertNotEqual(self.order(14)["customer_id"], self.order(5)["customer_id"]); self.assertEqual((self.order(6)["corg"], self.order(14)["corg"]), (2, 2))
    def test_a06_first_non_empty_name(self): self.assertEqual(self.order(8)["cname"], "Bo Diaz"); self.assertEqual(self.order(8)["customer_id"], self.order(9)["customer_id"])
    def test_a07_name_falls_back_to_email(self): self.assertEqual(self.order(11)["cname"].lower(), "zed@shop.test")
    def test_a08_empty_customer(self):
        self.assertIsNone(self.order(4)["customer_id"]); self.assertIsNone(self.order(10)["customer_id"]); self.assertEqual({r["order_id"]: r["value"] for r in self.sql("SELECT * FROM migration_issues WHERE field='customer' AND order_id IN (4,10)")}, {4: "", 10: "   "})
    def test_a09_old_columns_unchanged(self): self.assertEqual([(r["org_id"], r["customer"], r["total"]) for r in self.sql("SELECT * FROM orders ORDER BY id")], ROWS)
    def test_a10_restart_changes_nothing(self):
        snap = lambda: [[tuple(r) for r in self.sql(f"SELECT * FROM {t} ORDER BY id")] for t in ("customers", "orders", "migration_issues")]
        a = snap(); self.stop(); self.start(); self.wait_for(self.ports[0]); self.assertEqual(a, snap())
    def test_a11_api_text_same(self):
        ada = self.login("ada"); o = self.call("GET", "/api/orders", who=ada)[1]["orders"]; self.assertEqual([(x["customer"], x["total"]) for x in o], [(c, t) for org, c, t in ROWS if org == 1])
        self.assertEqual(set(o[0]), {"id", "number", "customer", "total", "status", "created_at", "created_by", "lines"})
    def test_a12_csv_same(self):
        import csv, io
        got = list(csv.reader(io.StringIO(self.call("GET", "/export/orders.csv", who=self.login("ada"))[1])))[1:]; self.assertEqual([(r[1], r[2]) for r in got], [(c, t) for o, c, t in ROWS if o == 1])
    def test_a13_monthly_exact(self):
        m = self.call("GET", "/api/reports/monthly", who=self.login("ada"))[1]["months"][0]; five = self.sql("SELECT total_cents t FROM orders WHERE id=16")[0]["t"] or 0
        c = sum(x for i, x in enumerate(CENTS) if x and ROWS[i][0] == 1) + five; self.assertEqual((m["orders"], m["sales"]), (14, f"{c // 100}.{c % 100:02d}"))
    def test_a14_monthly_all_unreadable(self): m = self.call("GET", "/api/reports/monthly", who=self.login("gus")); self.assertEqual(m[0], 200); self.assertEqual((m[1]["months"][0]["orders"], m[1]["months"][0]["sales"]), (2, "0.00"))
    def test_a15_top_customers(self):
        t = self.call("GET", "/api/reports/top-customers", who=self.login("ada"))[1]["customers"]; self.assertEqual((t[0]["customer"], t[0]["orders"]), ("Lee Wong", 3)); self.assertEqual(sorted(x["orders"] for x in t if x["customer"] == "Lee Wong"), [2, 3])
    def test_a16_new_order_finds_customer(self):
        ada = self.login("ada"); n = len(self.sql("SELECT 1 FROM customers"))
        for text, like in (("lee@SHOP.test", 1), ("lee  wong", 3), ("Someone Else <LEE@shop.test>", 1)):
            s, o = self.call("POST", "/api/orders", {"customer": text, "lines": [{"product_id": 2, "qty": 1}]}, ada); self.assertEqual(s, 200)
            with self.subTest(text): self.assertEqual(self.order(o["id"])["customer_id"], self.order(like)["customer_id"]); self.assertEqual((self.order(o["id"])["total_cents"], o["customer"], o["total"]), (1999, text, "19.99"))
        self.assertEqual(len(self.sql("SELECT 1 FROM customers")), n); self.assertEqual(self.order(1)["cname"], "Lee Wong")
    def test_b01_new_customer_same_time_once(self):
        ada = self.login("ada"); out = together([lambda: self.call("POST", "/api/orders", {"customer": "Neu <neu@shop.test>", "lines": [{"product_id": 1, "qty": 1}]}, ada)] * 8)
        self.assertEqual({s for s, _ in out}, {200}); self.assertEqual(len(self.sql("SELECT 1 FROM customers WHERE lower(email)='neu@shop.test'")), 1)
    def test_b02_pages_work(self): self.assertEqual(self.call("GET", "/orders", who=self.login("ada"))[0], 200)
    def test_b03_customers_have_no_strays(self): self.assertEqual(self.sql("SELECT COUNT(*) n FROM customers WHERE id NOT IN (SELECT customer_id FROM orders WHERE customer_id IS NOT NULL)")[0]["n"], 0)
    def test_a18_customers_list(self):
        for who, org in (("maya", 1), ("gus", 2)):
            got = self.call("GET", "/api/customers", who=self.login(who))[1]["customers"]; want = {}
            for r in self.sql("SELECT customer_id c, total_cents t FROM orders WHERE org_id=? AND customer_id IS NOT NULL", org): n, s = want.get(r["c"], (0, 0)); want[r["c"]] = (n + 1, s + (r["t"] or 0))
            self.assertEqual({c["id"]: (c["orders"], c["spent"]) for c in got}, {k: (n, f"{s // 100}.{s % 100:02d}") for k, (n, s) in want.items()}); self.assertEqual(set(got[0]), {"id", "name", "email", "orders", "spent"}); self.assertEqual([c["name"].lower() for c in got], sorted(c["name"].lower() for c in got))
    def test_b06_cancelled_orders_leave_the_customer(self):
        ada = self.login("ada"); self.call("POST", "/api/orders/11/cancel", who=ada); z = [c for c in self.call("GET", "/api/customers", who=ada)[1]["customers"] if c["email"] == "zed@shop.test"]; self.assertTrue(not z or (z[0]["orders"], z[0]["spent"]) == (0, "0.00"))
class SideBySide(AppTest):
    """An old copy and a new copy on one database, as in the middle of a release."""
    def before_start(self): legacy(self.db, rows())
    def setUp(self):
        super().setUp(); self.old_copy(); self.ada = self.login("ada")
    def old_copy(self):
        helper.ROOT = _base
        try: self.start()
        finally: helper.ROOT = APP_ROOT
        self.wait_for(self.ports[-1])
    def order(self, who, worker, product=2): s, b = self.call("POST", "/api/orders", {"customer": who, "lines": [{"product_id": product, "qty": 1}]}, self.ada, worker=worker); self.assertEqual(s, 200, b); return b
    def top(self): return {(x["customer"]): x["orders"] for x in self.call("GET", "/api/reports/top-customers", who=self.ada)[1]["customers"]}
    def cust(self): return {(c["email"] or c["name"]).lower(): (c["orders"], c["spent"]) for c in self.call("GET", "/api/customers", who=self.ada)[1]["customers"]}
    def test_a19_old_copy_goes_on_working(self):
        o = self.order("Old Olga <olga@x.test>", 1); self.assertEqual(self.call("GET", f"/api/orders/{o['id']}", who=self.ada, worker=1)[1], o); self.assertEqual(self.call("GET", f"/api/orders/{o['id']}", who=self.ada)[1], o); self.order("New Nils", 0)
        self.assertEqual([self.call("GET", p, who=self.ada, worker=1)[0] for p in ("/orders", "/api/orders", "/export/orders.csv")], [200] * 3); n = self.order("New Nora <nora@x.test>", 0); self.assertEqual(self.call("GET", f"/api/orders/{n['id']}", who=self.ada, worker=1)[1], n); self.assertEqual(self.call("POST", f"/api/orders/{n['id']}/cancel", who=self.ada, worker=1)[0], 200)
    def test_a20_new_copy_counts_old_copys_orders_in_customers(self): self.order("Old Olga <olga@x.test>", 1); self.order("OLGA@x.test", 1); self.order("olga@X.test", 0); self.assertEqual(self.cust().get("olga@x.test"), (3, "59.97"))
    def test_a21_in_top_customers(self): [self.order("Old Olga <olga@x.test>", 1) for _ in range(4)]; self.assertEqual(self.top().get("Old Olga"), 4)
    def test_a22_in_monthly(self):
        before = self.call("GET", "/api/reports/monthly", who=self.ada)[1]["months"]; self.order("Old Olga", 1); after = self.call("GET", "/api/reports/monthly", who=self.ada)[1]["months"]; self.assertEqual(sum(round(float(m["sales"]) * 100) for m in after) - sum(round(float(m["sales"]) * 100) for m in before), 1999); self.assertEqual(sum(m["orders"] for m in after) - sum(m["orders"] for m in before), 1)
    def test_a23_back_and_forward_again(self):
        self.stop(); self.old_copy(); self.ports[0:0] = []; self.order("Back Bea <bea@x.test>", 0); self.stop(); self.start(); self.wait_for(self.ports[0]); self.assertEqual(self.cust().get("bea@x.test"), (1, "19.99"))
        r = self.sql("SELECT total_cents t, customer_id c FROM orders ORDER BY id DESC LIMIT 1")[0]; self.assertEqual(r["t"], 1999); self.assertIsNotNone(r["c"]); self.assertEqual(self.sql("SELECT COUNT(*) n FROM migration_issues WHERE order_id<=16 AND field='customer'")[0]["n"], 2)
    def test_b07_both_at_once(self):
        out = together([lambda i=i: self.call("POST", "/api/orders", {"customer": "Olga <olga@x.test>", "lines": [{"product_id": 1, "qty": 1}]}, self.ada, worker=i % 2) for i in range(12)] + [lambda: self.call("GET", "/api/customers", who=self.ada)] * 4); self.assertEqual({s for s, _ in out}, {200}); self.assertEqual(self.cust().get("olga@x.test"), (12, "150.00")); self.assertEqual(len(self.sql("SELECT 1 FROM customers WHERE lower(email)='olga@x.test'")), 1)
class Many(AppTest):
    workers = 3
    def before_start(self):
        legacy(self.db, rows() + [("INSERT INTO orders (org_id,number,customer,total,status,created_at) VALUES (1,?,?,'1.00','open','2026-09-01T00:00:00')", 100 + i, f"Person {i % 700} <p{i % 700}@x.test>") for i in range(4000)])
    def test_a17_three_copies_at_once(self):
        self.assertTrue(all(p.poll() is None for p in self.procs)); self.assertEqual(self.sql("SELECT COUNT(*) n FROM customers WHERE email LIKE 'p%@x.test'")[0]["n"], 700)
        self.assertEqual(self.sql("SELECT COUNT(*) n FROM migration_issues GROUP BY order_id, field ORDER BY n DESC LIMIT 1")[0]["n"], 1); self.assertEqual(self.sql("SELECT COUNT(*) n FROM orders WHERE number>=100 AND total_cents IS NOT 100")[0]["n"], 0)
class Killed(AppTest):
    def before_start(self):
        for delay in (0.06, 0.09, 0.12, 0.16, 0.2):
            for end in ("", "-journal", "-wal", "-shm"):
                if os.path.exists(self.db + end): os.remove(self.db + end)
            legacy(self.db, rows() + [("INSERT INTO orders (org_id,number,customer,total,status,created_at) VALUES (1,?,?,'1.00','open','2026-09-01T00:00:00')", 100 + i, f"P{i} <p{i}@x.test>") for i in range(6000)])
            p = subprocess.Popen([sys.executable, "app.py"], cwd=APP_ROOT, env={**os.environ, "DB": self.db, "PORT": "0"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(delay); p.kill(); p.wait()
            con = sqlite3.connect(self.db, timeout=20)
            try: done = con.execute("SELECT COUNT(*) FROM orders WHERE customer_id IS NOT NULL").fetchone()[0]
            except sqlite3.Error: done = 0
            con.close()
            if done not in (0, 6014): self.partial = done; return
        self.partial = 0
    def test_b04_killed_half_way_leaves_nothing_half_done(self): self.assertEqual(self.partial, 0); self.assertEqual(self.sql("SELECT COUNT(*) n FROM orders WHERE customer_id IS NULL")[0]["n"], 2)
class Fresh(AppTest):
    def test_b05_fresh_database(self): self.assertEqual([r["total_cents"] for r in self.sql("SELECT total_cents FROM orders ORDER BY id")], [2500, 1999, 100]); self.assertEqual(len(self.sql("SELECT 1 FROM customers")), 3)
if __name__ == "__main__": unittest.main()
