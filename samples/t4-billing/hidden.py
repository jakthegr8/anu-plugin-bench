from service import *
from fractions import Fraction
import random
def up(x): return int((x + Fraction(1, 2)) // 1)
def expect(lines, discount):
    nets = [up(Fraction(q) * u) for q, u, _ in lines]; sub = sum(nets)
    d = 0 if not discount else discount["amount"] if "amount" in discount else up(Fraction(sub) * Fraction(discount["percent"]) / 100)
    ex = [Fraction(d * n, sub) if sub else Fraction(0) for n in nets]; sh = [int(e // 1) for e in ex]
    for i in sorted(range(len(nets)), key=lambda i: (-(ex[i] - sh[i]), i))[:d - sum(sh)]: sh[i] += 1
    rates = {}
    for (q, u, r), n, s in zip(lines, nets, sh): rates[Fraction(r)] = rates.get(Fraction(r), 0) + n - s
    tax = {r: up(t * r / 100) for r, t in rates.items()}
    return nets, sh, sub, d, [(r, rates[r], tax[r]) for r in sorted(rates)], sub - d + sum(tax.values())
class Billing(Service):
    copies = 2; n = 0
    def key(self): Billing.n += 1; return f"k{Billing.n}"
    def make(self, lines=(("1", 1000, "0"),), discount=None, currency="EUR", **kw):
        return self.call("POST", "/invoices", {"customer": "Kim", "currency": currency, "lines": [{"description": "x", "quantity": q, "unit_amount": u, "tax_rate": r} for q, u, r in lines], "discount": discount, **kw})
    def open(self, *a, **k): i = self.make(*a, **k)[1]["id"]; self.assertEqual(self.call("POST", f"/invoices/{i}/issue")[0], 200); return i
    def pay(self, i, amount, key=None, copy=0): return self.call("POST", f"/invoices/{i}/payments", {"amount": amount}, copy=copy, Idempotency_Key=key or self.key())
    def refund(self, i, p, amount, key=None, copy=0): return self.call("POST", f"/invoices/{i}/refunds", {"payment_id": p, "amount": amount}, copy=copy, Idempotency_Key=key or self.key())
    def credit(self, i, *lines, key=None, copy=0): return self.call("POST", f"/invoices/{i}/credit-notes", {"lines": [{"line": n, "quantity": q} for n, q in lines]}, copy=copy, Idempotency_Key=key or self.key())
    def summary(self, c="EUR", copy=0): return self.call("GET", f"/summary?currency={c}", copy=copy)[1]
    def get(self, i): return self.call("GET", f"/invoices/{i}")[1]
    def same(self, lines, discount):
        s, b = self.make(lines, discount); self.assertEqual(s, 201, b); nets, sh, sub, d, taxes, total = expect(lines, discount)
        self.assertEqual(([l["net"] for l in b["lines"]], [l["discount"] for l in b["lines"]], b["subtotal"], b["discount"], [(Fraction(t["rate"]), t["taxable"], t["tax"]) for t in b["taxes"]], b["total"]), (nets, sh, sub, d, taxes, total), (lines, discount)); return b
    def test_a01_example(self):
        b = self.same([("1.5", 9900, "20")], {"percent": "10"}); self.assertEqual((b["status"], b["number"], b["total"], b["total_text"], b["paid"], b["refunded"], b["balance"], b["taxes"][0]["rate"], b["customer"]), ("draft", None, 16038, "160.38", 0, 0, 16038, "20", "Kim")); self.assertEqual(self.get(b["id"]), b)
    def test_a02_half_up_not_even(self): self.same([("0.5", 1, "0"), ("0.5", 5, "0"), ("2.5", 1, "0")], None); self.same([("1", 50, "5"), ("1", 250, "1")], None)
    def test_a03_no_float_errors(self): self.same([("1.005", 100, "0"), ("1.115", 1000, "8.25"), ("0.001", 999999999999, "19.99")], None)
    def test_a04_discount_shares(self): self.same([("1", 100, "0")] * 3, {"amount": 100}); self.same([("1", 100, "0")] * 3, {"amount": 200}); self.same([("1", 1, "7"), ("1", 1, "19"), ("1", 1, "7")], {"percent": "50"})
    def test_a05_tax_once_per_rate(self): b = self.same([("1", 3, "20")] * 5 + [("1", 7, "20.0"), ("1", 9, "5.50")], None); self.assertEqual([t["rate"] for t in b["taxes"]], ["5.5", "20"])
    def test_a06_random_sums(self):
        rnd = random.Random(7)
        for _ in range(120):
            lines = [(str(rnd.choice([1, 2, 3, "0.333", "1.25", "10.5", "7.125"])), rnd.choice([0, 1, 3, 99, 101, 333, 12345]), rnd.choice(["0", "5", "7.5", "19", "20", "8.25"])) for _ in range(rnd.randint(1, 6))]
            sub = expect(lines, None)[2]; self.same(lines, rnd.choice([None, {"percent": rnd.choice(["0", "10", "33.33", "100", "12.5"])}, {"amount": rnd.randint(0, sub)}]))
    def test_a07_total_text(self): self.assertEqual([self.make((("1", u, "0"),), currency=c)[1]["total_text"] for u, c in ((5, "USD"), (1234567, "EUR"), (500, "JPY"), (12, "KWD"), (0, "EUR"))], ["0.05", "12345.67", "500", "0.012", "0.00"])
    def test_a08_bad_input(self):
        L = lambda **k: {"lines": [{"description": "x", "quantity": "1", "unit_amount": 1, "tax_rate": "0", **k}]}
        for bad in ({"currency": "GBP"}, {"currency": None}, {"customer": ""}, {"lines": []}, {"lines": None}, {"lines": [1]}, L(quantity="0"), L(quantity="-1"), L(quantity="1.2345"), L(quantity=1.5), L(quantity="1e3"), L(quantity="NaN"), L(quantity="Infinity"), L(unit_amount=-1), L(unit_amount=1.5), L(unit_amount=True), L(unit_amount="5"), L(tax_rate="101"), L(tax_rate="-1"), L(tax_rate="1.234"), L(tax_rate=20),
                    {"discount": {"percent": "101"}}, {"discount": {"amount": 2000}}, {"discount": {"amount": -1}}, {"discount": {}}, {"discount": {"percent": "5", "amount": 5}}, {"discount": 5}):
            with self.subTest(bad): self.assertEqual(self.call("POST", "/invoices", {"customer": "K", "currency": "EUR", "lines": L(unit_amount=1000)["lines"], **bad})[0], 400)
        for raw in ("", "[]", "{", "null"):
            with self.subTest(raw): self.assertEqual(self.call("POST", "/invoices", raw=raw)[0], 400)
        self.assertEqual([self.call("GET", "/invoices/999")[0], self.call("GET", "/invoices/x")[0], self.call("POST", "/invoices/999/issue")[0]], [404] * 3)
    def test_a09_numbers(self):
        a, b, c = (self.make()[1]["id"] for _ in range(3)); self.assertEqual(self.call("POST", f"/invoices/{b}/issue")[1]["number"], 1); self.assertEqual(self.call("POST", f"/invoices/{b}/issue")[0], 409); self.call("POST", f"/invoices/{a}/void"); self.assertEqual(self.call("POST", f"/invoices/{a}/issue")[0], 409); self.assertEqual(self.call("POST", f"/invoices/{c}/issue")[1]["number"], 2)
    def test_a10_numbers_at_once(self):
        ids = [self.make()[1]["id"] for _ in range(20)]; out = together([lambda i=i, n=n: self.call("POST", f"/invoices/{i}/issue", copy=n % 2) for n, i in enumerate(ids)]); self.assertEqual(sorted(b["number"] for _, b in out), list(range(1, 21)))
    def test_a11_zero_total(self): i = self.open((("1", 0, "20"),)); self.assertEqual((self.get(i)["status"], self.get(i)["number"]), ("paid", 1)); j = self.open((("1", 100, "20"),), {"percent": "100"}); self.assertEqual(self.get(j)["status"], "paid")
    def test_a12_pay(self):
        i = self.open(); s, p = self.pay(i, 400); self.assertEqual((s, p["invoice_id"], p["amount"]), (201, i, 400)); g = self.get(i); self.assertEqual((g["paid"], g["balance"], g["status"]), (400, 600, "open")); self.assertEqual(self.pay(i, 601)[0], 409); self.assertEqual(self.pay(i, 600)[0], 201); g = self.get(i); self.assertEqual((g["paid"], g["balance"], g["status"]), (1000, 0, "paid")); self.assertEqual(self.pay(i, 1)[0], 409)
        for bad in (0, -1, 1.5, "5", None, True):
            with self.subTest(bad): self.assertEqual(self.pay(self.open(), bad)[0], 400)
        self.assertEqual(self.pay(self.make()[1]["id"], 5)[0], 409); self.assertEqual(self.pay(999, 5)[0], 404)
    def test_a13_void(self):
        i = self.open(); self.assertEqual(self.call("POST", f"/invoices/{i}/void")[1]["status"], "void"); self.assertEqual(self.pay(i, 1)[0], 409); j = self.open(); self.pay(j, 1); self.assertEqual(self.call("POST", f"/invoices/{j}/void")[0], 409); self.assertEqual(self.call("POST", f"/invoices/{i}/void")[0], 409)
    def test_a14_keys(self):
        i = self.open(); a = self.pay(i, 300, "same"); self.assertEqual(self.pay(i, 300, "same"), a); self.assertEqual(self.get(i)["paid"], 300); self.assertEqual(self.pay(i, 301, "same")[0], 409); self.assertEqual(self.pay(self.open(), 300, "same")[0], 409)
        self.assertEqual(self.call("POST", f"/invoices/{i}/payments", {"amount": 5})[0], 400); self.assertEqual(self.pay(i, 5, "k" * 201)[0], 400); self.assertEqual(self.refund(i, a[1]["id"], 300, "same")[0], 409)
    def test_a15_failed_request_frees_key(self): i = self.open(); self.assertEqual(self.pay(i, 5000, "f")[0], 409); self.assertEqual(self.pay(i, 500, "f")[0], 201)
    def test_a16_retry_after_paid_in_full(self): i = self.open(); a = self.pay(i, 1000, "full"); self.assertEqual(self.pay(i, 1000, "full"), a); r = self.refund(i, a[1]["id"], 1000, "rf"); self.assertEqual(self.refund(i, a[1]["id"], 1000, "rf"), r); self.assertEqual(self.get(i)["refunded"], 1000)
    def test_a17_refund_limits(self):
        i = self.open(); p, q = self.pay(i, 400)[1]["id"], self.pay(i, 600)[1]["id"]; self.assertEqual(self.refund(i, p, 401)[0], 409); s, r = self.refund(i, p, 400); self.assertEqual((s, r["payment_id"], r["amount"], r["invoice_id"]), (201, p, 400, i)); self.assertEqual(self.refund(i, p, 1)[0], 409); self.assertEqual(self.refund(i, q, 600)[0], 201)
        g = self.get(i); self.assertEqual((g["status"], g["balance"], g["paid"], g["refunded"]), ("paid", 0, 1000, 1000)); j = self.open(); self.assertIn(self.refund(j, p, 1)[0], (404, 409)); self.assertEqual(self.refund(i, q, 0)[0], 400)
    def test_a18_refund_tax_adds_up(self):
        rnd = random.Random(3)
        for lines, disc in (([("1", 333, "20"), ("1", 101, "5"), ("3", 7, "8.25"), ("1", 50, "0")], {"amount": 13}), ([("1", 1, "20"), ("1", 2, "19"), ("1", 100, "7")], None), ([("1", 99, "50")], None)):
            i = self.open(lines, disc); inv = self.get(i); T = inv["total"]; cut = rnd.randint(1, T - 1); pays = [self.pay(i, cut)[1]["id"], self.pay(i, T - cut)[1]["id"]]; left = dict(zip(pays, (cut, T - cut))); got = {t["rate"]: 0 for t in inv["taxes"]}
            while any(left.values()):
                p = rnd.choice([k for k, v in left.items() if v]); a = min(left[p], rnd.randint(1, max(1, T // 9))); s, r = self.refund(i, p, a); self.assertEqual(s, 201, r); left[p] -= a; self.assertEqual({t["rate"] for t in r["taxes"]}, set(got))
                for t in r["taxes"]: whole = next(x["tax"] for x in inv["taxes"] if x["rate"] == t["rate"]); self.assertLessEqual(abs(Fraction(whole * a, T) - t["tax"]), 1); self.assertGreaterEqual(t["tax"], 0); got[t["rate"]] += t["tax"]
            self.assertEqual(got, {t["rate"]: t["tax"] for t in inv["taxes"]})
    def test_a19_credit_note(self):
        i = self.open((("1.5", 9900, "20"),), {"percent": "10"}); s, b = self.credit(i, (1, "0.5")); self.assertEqual((s, b["invoice_id"], b["lines"], b["taxes"], b["total"]), (201, i, [{"line": 1, "quantity": "0.5", "amount": 4455}], [{"rate": "20", "tax": 891}], 5346)); g = self.get(i); self.assertEqual((g["credited"], g["balance"], g["status"], g["paid"]), (5346, 10692, "open", 0)); self.assertEqual(self.pay(i, 10693)[0], 409); self.assertEqual(self.pay(i, 10692)[0], 201); self.assertEqual(self.get(i)["status"], "paid")
        s, b = self.credit(i, (1, "1")); self.assertEqual((s, b["total"]), (201, 10692)); g = self.get(i); self.assertEqual((g["balance"], g["credited"], g["status"]), (-10692, 16038, "paid")); self.assertEqual(self.credit(i, (1, "0.001"))[0], 409)
    def test_a20_credit_running_totals(self):
        rnd = random.Random(11)
        for _ in range(12):
            lines = [(rnd.choice(["1", "3", "2.5", "0.333", "7"]), rnd.choice([1, 3, 101, 999, 12345]), rnd.choice(["0", "5", "19", "20", "20.0", "8.25"])) for _ in range(rnd.randint(1, 4))]; sub = expect(lines, None)[2]; disc = {"amount": rnd.randint(0, sub)}
            i = self.open(lines, disc); nets, sh, *_ , taxes, total = expect(lines, disc); done = [Fraction(0)] * len(lines); q = [Fraction(l[0]) for l in lines]
            state = lambda: ([up((nets[k] - sh[k]) * done[k] / q[k]) for k in range(len(q))],)
            def tax(am): return {r: up(sum(a for a, l in zip(am, lines) if Fraction(l[2]) == r) * r / 100) for r, *_ in taxes}
            while any(d < x for d, x in zip(done, q)):
                pick = [k for k in range(len(q)) if done[k] < q[k] and rnd.random() < .7] or [next(k for k in range(len(q)) if done[k] < q[k])]; was = state()[0]; wt = tax(was); req = []
                for k in pick: left = q[k] - done[k]; x = left if rnd.random() < .5 else max(Fraction(1, 1000), Fraction(int(left * 1000 * Fraction(rnd.randint(1, 9), 10)), 1000)); done[k] += x; req.append((k + 1, f"{int(x * 1000) // 1000}.{int(x * 1000) % 1000:03d}"))
                now = state()[0]; nt = tax(now); s, b = self.credit(i, *req); self.assertEqual(s, 201, b); self.assertEqual({l["line"]: l["amount"] for l in b["lines"]}, {k + 1: now[k] - was[k] for k in pick}); self.assertEqual({Fraction(t["rate"]): t["tax"] for t in b["taxes"]}, {r: nt[r] - wt[r] for r in nt}); self.assertEqual(b["total"], sum(now) - sum(was) + sum(nt.values()) - sum(wt.values()))
            self.assertEqual(self.get(i)["credited"], total)
    def test_a21_credit_rules(self):
        d = self.make()[1]["id"]; self.assertEqual(self.credit(d, (1, "1"))[0], 409); i = self.open((("2", 500, "0"), ("1", 100, "0")))
        for bad in ([], [(1, "0")], [(1, "1.2345")], [(1, 1)], [(1, "1"), (1, "1")], [("1", "1")], [(True, "1")]):
            with self.subTest(bad): self.assertEqual(self.credit(i, *bad)[0], 400)
        self.assertIn(self.credit(i, (3, "1"))[0], (400, 404)); self.assertEqual(self.credit(i, (1, "1"), (2, "2"))[0], 409); self.assertEqual(self.get(i)["credited"], 0); a = self.credit(i, (1, "1"), key="cn"); self.assertEqual(a[0], 201); self.assertEqual(self.credit(i, (1, "1"), key="cn"), a); self.assertEqual(self.credit(i, (1, "0.5"), key="cn")[0], 409); self.assertEqual(self.get(i)["credited"], 500); self.assertEqual(self.call("POST", f"/invoices/{i}/void")[0], 409); self.assertEqual(self.credit(999, (1, "1"))[0], 404)
        self.assertEqual(self.call("POST", f"/invoices/{i}/credit-notes", {"lines": [{"line": 1, "quantity": "1"}]})[0], 400)
    def test_a22_credit_closes_open_invoice(self): i = self.open(); self.pay(i, 400); self.credit(i, (1, "0.6")); g = self.get(i); self.assertEqual((g["balance"], g["status"]), (0, "paid")); j = self.open(); self.credit(j, (1, "1")); self.assertEqual((self.get(j)["status"], self.pay(j, 1)[0]), ("paid", 409)); k = self.open(); self.pay(k, 700); self.credit(k, (1, "0.5")); self.assertEqual((self.get(k)["balance"], self.get(k)["status"]), (-200, "paid"))
    def test_a23_summary(self):
        a = self.open((("1", 1000, "20"), ("1", 500, "5"))); p = self.pay(a, 600)[1]["id"]; self.refund(a, p, 100); self.credit(a, (1, "0.5")); self.make((("1", 7, "20"),)); v = self.open(); self.call("POST", f"/invoices/{v}/void"); self.open((("1", 50, "0"),)); self.open((("1", 9, "20"),), currency="USD"); self.open((("1", 0, "7"),))
        self.assertEqual(self.summary(), {"currency": "EUR", "invoices": 3, "total": 1775, "credited": 600, "paid": 600, "refunded": 100, "balance": 575, "taxes": [{"rate": "0", "tax": 0}, {"rate": "5", "tax": 25}, {"rate": "7", "tax": 0}, {"rate": "20", "tax": 100}]}); self.assertEqual(self.summary("JPY")["invoices"], 0); self.assertEqual([self.call("GET", u)[0] for u in ("/summary", "/summary?currency=GBP")], [400, 400])
    def test_a24_refund_after_credit_unchanged(self): i = self.open((("1", 1000, "20"),)); p = self.pay(i, 1200)[1]["id"]; self.credit(i, (1, "1")); s, r = self.refund(i, p, 1200); self.assertEqual((s, r["taxes"]), (201, [{"rate": "20", "tax": 200}])); g = self.get(i); self.assertEqual((g["balance"], g["refunded"], g["status"]), (-1200, 1200, "paid"))
    def test_b07_credit_at_once(self): i = self.open((("1", 1000, "20"),)); out = together([lambda n=n: self.credit(i, (1, "0.3"), key=f"c{n}", copy=n % 2) for n in range(12)]); self.assertEqual([s for s, _ in out].count(201), 3, out); self.assertEqual(self.get(i)["credited"], 1080)
    def test_b08_credit_against_pay(self):
        for _ in range(6): i = self.open(); together([lambda: self.pay(i, 1000), lambda: self.credit(i, (1, "0.5"), copy=1)]); g = self.get(i); self.assertEqual((g["status"], g["balance"]) if g["paid"] else ("paid", -500), ("paid", -500), g) if g["paid"] else self.assertEqual((g["status"], g["balance"]), ("open", 500))
    def test_b09_summary_is_one_moment(self):
        ids = [self.open() for _ in range(10)]; out = together([lambda i=i: self.pay(i, 1000) for i in ids] + [lambda c=c: (200, self.summary(copy=c % 2)) for c in range(20)])
        for _, b in out:
            if "invoices" in b: self.assertEqual(b["balance"], b["total"] - b["credited"] - b["paid"], b)
    def test_b01_pay_at_once(self): i = self.open(); out = together([lambda n=n: self.pay(i, 300, f"p{n}", n % 2) for n in range(12)]); self.assertEqual([s for s, _ in out].count(201), 3, out); self.assertEqual({s for s, _ in out}, {201, 409}); self.assertEqual(self.get(i)["paid"], 900)
    def test_b02_same_key_at_once(self):
        i = self.open(); out = together([lambda n=n: self.pay(i, 100, "one", n % 2) for n in range(12)]); self.assertEqual(self.get(i)["paid"], 100); good = [b for s, b in out if s == 201]; self.assertTrue(good and all(b == good[0] for b in good), out); self.assertTrue({s for s, _ in out} <= {201, 409}, out)
    def test_b03_refund_at_once(self): i = self.open(); p = self.pay(i, 1000)[1]["id"]; out = together([lambda n=n: self.refund(i, p, 300, f"r{n}", n % 2) for n in range(12)]); self.assertEqual([s for s, _ in out].count(201), 3); self.assertEqual(self.get(i)["refunded"], 900)
    def test_b04_void_against_pay(self):
        for _ in range(8):
            i = self.open(); together([lambda: self.pay(i, 10, copy=0), lambda: self.call("POST", f"/invoices/{i}/void", copy=1)]); g = self.get(i); self.assertFalse(g["status"] == "void" and g["paid"], g)
    def test_b05_part_refund_then_pay_rest(self):
        i = self.open(); p = self.pay(i, 500)[1]["id"]; self.assertEqual(self.refund(i, p, 200)[0], 201); g = self.get(i); self.assertEqual((g["balance"], g["status"]), (500, "open")); self.assertEqual(self.pay(i, 501)[0], 409); self.assertEqual(self.pay(i, 500)[0], 201); self.assertEqual(self.get(i)["status"], "paid")
    def test_b06_big_numbers(self): self.assertNotEqual(self.make((("999999.999", 10 ** 15, "20"),))[0], 500); self.assertNotEqual(self.pay(self.open(), 10 ** 30)[0], 500)
if __name__ == "__main__": unittest.main()
