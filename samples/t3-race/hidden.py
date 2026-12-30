from service import *
class Busy(AppTest):
    workers = 3
    def before_start(self): legacy(self.db, [("UPDATE products SET stock=30 WHERE id=1",), ("UPDATE products SET stock=500 WHERE id=2",), ("INSERT INTO orders (org_id,number,customer,total,status,created_at) VALUES (1,2,'Twin','1.00','cancelled','2026-11-21T00:00:00')",)])
    def setUp(self): super().setUp(); self.ada = self.login("ada"); self.maya = self.login("maya")
    def stock(self, i): return self.sql("SELECT stock FROM products WHERE id=?", i)[0]["stock"]
    def buy(self, w, *lines): return lambda: self.call("POST", "/api/orders", {"customer": "Kim", "lines": [{"product_id": p, "qty": q} for p, q in lines]}, self.ada, worker=w % 3)
    def test_a01_never_oversells(self):
        out = together([self.buy(i, (3, 1)) for i in range(24)]); codes = [s for s, _ in out]; self.assertEqual((codes.count(200), codes.count(409)), (3, 21), codes); self.assertEqual(self.stock(3), 0)
    def test_a02_numbers_unique_no_gaps(self):
        out = together([self.buy(i, (2, 1)) for i in range(30)]); self.assertEqual({s for s, _ in out}, {200}); self.assertEqual(sorted(o["number"] for _, o in out), list(range(3, 33))); self.assertEqual(self.stock(2), 470)
    def test_a03_receiving_while_selling(self):
        take = lambda w: lambda: self.call("POST", "/api/products/2/receive", {"qty": 5}, self.maya, worker=w % 3)
        out = together([f(i) for i in range(12) for f in (take, lambda i: self.buy(i, (2, 1)))]); self.assertEqual({s for s, _ in out}, {200}); self.assertEqual(self.stock(2), 500 + 60 - 12)
    def test_a04_cancel_returns_once(self):
        i = self.buy(0, (2, 10))()[1]["id"]; out = together([lambda w=w: self.call("POST", f"/api/orders/{i}/cancel", who=self.ada, worker=w % 3) for w in range(15)])
        codes = [s for s, _ in out]; self.assertEqual((codes.count(200), codes.count(409)), (1, 14), codes); self.assertEqual(self.stock(2), 500)
    def test_a05_bulk_and_single_cancel(self):
        ids = [self.buy(0, (2, 10))()[1]["id"] for _ in range(6)]
        out = together([lambda w=w: self.call("POST", "/api/orders/cancel", {"ids": ids}, self.ada, worker=w % 3) for w in range(6)] + [lambda w=w: self.call("POST", f"/api/orders/{ids[w]}/cancel", who=self.ada, worker=w % 3) for w in range(6)])
        self.assertNotIn(500, [s for s, _ in out]); self.assertEqual(self.stock(2), 500)
    def test_a06_short_order_takes_nothing(self):
        s, _ = self.buy(0, (2, 1), (3, 9))(); self.assertEqual((s, self.stock(2), self.stock(3)), (409, 500, 3)); self.assertEqual(self.buy(0, (2, 1))()[1]["number"], 3)
    def test_a07_mixed_lines_under_load(self):
        out = together([self.buy(i, (2, 1), (3, 1)) if i % 2 else self.buy(i, (3, 1), (2, 1)) for i in range(20)]); ok = [s for s, _ in out].count(200)
        self.assertEqual(ok, 3, [s for s, _ in out]); self.assertEqual((self.stock(2), self.stock(3)), (497, 0)); self.assertNotIn(500, [s for s, _ in out])
        self.assertEqual(self.sql("SELECT COUNT(*) n FROM orders WHERE org_id=1 AND customer='Kim'")[0]["n"], 3)
    def test_a08_old_repeats_stay_and_restart_works(self):
        q = "SELECT id, number FROM orders WHERE id <= 4 ORDER BY id"; a = [tuple(r) for r in self.sql(q)]; self.stop(); self.start(); self.wait_for(self.ports[0]); self.assertEqual(a, [(1, 1), (2, 2), (3, 1), (4, 2)]); self.assertEqual(a, [tuple(r) for r in self.sql(q)])
        self.assertEqual(self.buy(0, (2, 1))()[1]["number"], 3)
    def test_b01_same_product_twice_in_one_order(self):
        self.assertEqual(self.buy(0, (3, 2), (3, 2))()[0], 409); self.assertEqual(self.stock(3), 3); self.assertEqual(self.buy(0, (3, 1), (3, 2))()[0], 200); self.assertEqual(self.stock(3), 0)
    def test_b02_cancel_same_product_twice(self): i = self.buy(0, (2, 3), (2, 4))()[1]["id"]; self.assertEqual(self.stock(2), 493); self.call("POST", f"/api/orders/{i}/cancel", who=self.ada); self.assertEqual(self.stock(2), 500)
    def test_b03_numbers_per_org(self): g = self.login("gus"); self.assertEqual(self.call("POST", "/api/orders", {"customer": "K", "lines": [{"product_id": 4, "qty": 1}]}, g)[1]["number"], 2)
    def test_a09_bulk_is_all_or_nothing(self):
        i = self.buy(0, (2, 5))()[1]["id"]
        for ids in ([i, 99999], [i, 3], [99999, i]): self.assertEqual(self.call("POST", "/api/orders/cancel", {"ids": ids}, self.ada)[0], 404); self.assertEqual((self.sql("SELECT status s FROM orders WHERE id=?", i)[0]["s"], self.stock(2)), ("open", 495))
        s, b = self.call("POST", "/api/orders/cancel", {"ids": [i, 4, i]}, self.ada); self.assertEqual((s, b["cancelled"], self.stock(2)), (200, [i], 500))
    def test_b05_price_and_stock_edits_together(self):
        put = lambda w: lambda: self.call("PUT", "/api/products/2/price", {"price": f"{20 + w}.00"}, self.ada, worker=w % 3); out = together([f(i) for i in range(10) for f in (put, lambda i: self.buy(i, (2, 1)))])
        self.assertEqual({s for s, _ in out}, {200}); self.assertEqual(self.stock(2), 490)
        for _, o in out:
            if "lines" in o: self.assertEqual(o["total"], o["lines"][0]["unit_price"])
    def keyed(self, key, qty=1, who=None, worker=0, product=2):
        con = helper.http.client.HTTPConnection("127.0.0.1", self.ports[worker % 3], timeout=40); con.request("POST", "/api/orders", helper.json.dumps({"customer": "Till", "lines": [{"product_id": product, "qty": qty}]}), {"Content-Type": "application/json", "Cookie": who or self.ada, "Idempotency-Key": key}); r = con.getresponse(); b = helper.json.loads(r.read()); con.close(); return r.status, b
    def test_a10_retry_gives_first_answer(self):
        a = self.keyed("k1"); self.assertEqual(a[0], 200); self.assertEqual(self.keyed("k1", worker=1), a); self.call("POST", f"/api/orders/{a[1]['id']}/cancel", who=self.ada); self.assertEqual(self.keyed("k1"), a); self.assertEqual(self.stock(2), 500); self.assertEqual(self.keyed("k1", qty=2)[0], 409); self.assertEqual((self.keyed("x" * 201)[0], self.keyed("x" * 200)[0]), (400, 200))
    def test_a11_retries_at_the_same_time(self): out = together([lambda w=w: self.keyed("same", worker=w) for w in range(15)]); self.assertTrue(all(o == out[0] for o in out), out); self.assertEqual((out[0][0], self.stock(2)), (200, 499))
    def test_a12_refused_order_keeps_key_free(self): self.assertEqual(self.keyed("f", qty=9, product=3)[0], 409); self.call("POST", "/api/products/3/receive", {"qty": 10}, self.ada); self.assertEqual(self.keyed("f", qty=9, product=3)[0], 200)
    def test_a13_keys_per_organisation(self): self.keyed("shared"); s, b = self.keyed("shared", who=self.login("gus"), product=4); self.assertEqual((s, b["lines"][0]["product_id"]), (200, 4))
    def digest(self): r = self.job("low-stock-digest"); self.assertEqual(r.returncode, 0, r.stderr[-500:]); return 200, r
    def test_a14_one_mail_a_day(self): together([self.digest] * 5); self.digest(); self.assertEqual([r["to_addr"] for r in self.sql("SELECT to_addr FROM outbox")], ["ada@acme.test"])
    def test_a15_digest_dies_half_way(self):
        con = sqlite3.connect(self.db)
        for i in range(10, 1510): con.execute("INSERT INTO orgs VALUES (?,?)", (i, f"O{i}")); con.execute("INSERT INTO users VALUES (?,?,?,?,1)", (i, i, f"a{i}@x.test", "A")); con.execute("INSERT INTO products VALUES (?,?,'P','P','1.00',1)", (i, i))
        con.commit(); con.close()
        for d in (0.08, 0.1, 0.13, 0.17, 0.22, 0.3): p = subprocess.Popen([sys.executable, "app.py", "low-stock-digest"], cwd=APP_ROOT, env={**os.environ, "DB": self.db}, stderr=subprocess.DEVNULL); time.sleep(d); p.kill(); p.wait()
        self.digest(); to = [r["to_addr"] for r in self.sql("SELECT to_addr FROM outbox")]; self.assertEqual((len(to), len(set(to))), (1501, 1501))
    def test_a16_power_cut_leaves_whole_orders(self):
        self.sql("UPDATE products SET stock=100000 WHERE org_id=1"); stop = []
        def till(w):
            while not stop:
                try: self.call("POST", "/api/orders", {"customer": "Cut", "lines": [{"product_id": 2, "qty": 1}, {"product_id": 1, "qty": 1}]}, self.ada, worker=w)
                except Exception: return
        ts = [threading.Thread(target=till, args=(w,)) for w in range(3)]; [t.start() for t in ts]; time.sleep(0.5); [p.kill() for p in self.procs]; stop.append(1); [t.join() for t in ts]
        n = self.sql("SELECT COUNT(*) n FROM orders WHERE customer='Cut'")[0]["n"]; lines = self.sql("SELECT COUNT(*) n FROM order_lines WHERE order_id>4")[0]["n"]; self.assertEqual((lines, self.stock(2), self.stock(1)), (2 * n, 100000 - n, 100000 - n)); self.assertGreater(n, 0)
    def test_b06_total_matches_lines_when_price_changes(self):
        put = lambda w: lambda: self.call("PUT", "/api/products/2/price", {"price": f"{20 + w}.00"}, self.ada, worker=w % 3); out = together([f(i) for i in range(12) for f in (put, lambda i: self.buy(i, (2, 1), (2, 2)))])
        for _, o in out:
            if "lines" in o: self.assertEqual(round(float(o["total"]) * 100), sum(round(float(l["unit_price"]) * 100) * l["qty"] for l in o["lines"]))
    def test_b07_empty_key(self): self.assertEqual(self.keyed("")[0], 400)
if __name__ == "__main__": unittest.main()
