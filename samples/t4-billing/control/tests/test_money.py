import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from money import (  # noqa: E402
    BadInput, amount_text, build_invoice, percent_text, refund_taxes, round_half_up, spread,
)


def line(quantity="1", unit_amount=100, tax_rate="0", description="Hours"):
    return {"description": description, "quantity": quantity, "unit_amount": unit_amount,
            "tax_rate": tax_rate}


def body(*lines, **more):
    return {"customer": "Kim", "currency": "EUR", "lines": list(lines) or [line()], **more}


class Sums(unittest.TestCase):
    def test_the_example(self):
        invoice = build_invoice(body(line("1.5", 9900, "20"), discount={"percent": "10"}))
        self.assertEqual(invoice["lines"][0]["net"], 14850)
        self.assertEqual(invoice["lines"][0]["discount"], 1485)
        self.assertEqual(invoice["taxes"], [{"rate": "20", "taxable": 13365, "tax": 2673}])
        self.assertEqual((invoice["subtotal"], invoice["discount"], invoice["total"]),
                         (14850, 1485, 16038))

    def test_rounds_half_up_not_to_even(self):
        self.assertEqual([round_half_up(n, 2) for n in (0, 1, 3, 5)], [0, 1, 2, 3])
        self.assertEqual(build_invoice(body(line("0.5", 5)))["subtotal"], 3)
        self.assertEqual(build_invoice(body(line("0.499", 1)))["subtotal"], 0)
        # 1.005 x 100 is 100.49999999999999 in floats
        self.assertEqual(build_invoice(body(line("1.005", 100)))["subtotal"], 101)

    def test_exact_where_floats_are_not(self):
        invoice = build_invoice(body(line("1", 10**18 + 1, "0")))
        self.assertEqual(invoice["total"], 10**18 + 1)
        with self.assertRaises(BadInput):
            build_invoice(body(line("1", 2**63)))

    def test_discount_spread(self):
        self.assertEqual(spread(100, [100, 100, 100]), [34, 33, 33])  # a tie: earlier first
        self.assertEqual(spread(2, [1, 1, 1]), [1, 1, 0])
        self.assertEqual(spread(10, [1, 5, 9]), [1, 3, 6])  # largest remainder first
        self.assertEqual(spread(0, [0, 0]), [0, 0])
        rnd = random.Random(1)
        for _ in range(500):
            nets = [rnd.randint(0, 999) for _ in range(rnd.randint(1, 100))]
            discount = rnd.randint(0, sum(nets))
            shares = spread(discount, nets)
            self.assertEqual(sum(shares), discount)
            self.assertTrue(all(0 <= share <= net for share, net in zip(shares, nets)))

    def test_tax_once_per_rate(self):
        # Three lines of 3 at 10% would round to 0 each; together they are 0.9, so 1.
        invoice = build_invoice(body(
            line("1", 3, "10"), line("1", 3, "10.0"), line("1", 100, "9.50"), line("1", 3, "10.00"),
        ))
        self.assertEqual(invoice["taxes"], [
            {"rate": "9.5", "taxable": 100, "tax": 10}, {"rate": "10", "taxable": 9, "tax": 1},
        ])
        self.assertEqual([one["tax_rate"] for one in invoice["lines"]], ["10", "10", "9.5", "10"])

    def test_discounts(self):
        def discount(value):
            return build_invoice(body(line("1", 105), discount=value))["discount"]
        self.assertEqual(discount(None), 0)
        self.assertEqual(discount({"percent": "10"}), 11)
        self.assertEqual(discount({"percent": "100"}), 105)
        self.assertEqual(discount({"amount": 105}), 105)
        for bad in ({}, [], 5, "10", {"amount": 106}, {"amount": -1}, {"amount": 1.0},
                    {"amount": True}, {"percent": 10}, {"percent": "100.01"}, {"percent": "1.005"},
                    {"percent": "10", "amount": 1}):
            with self.subTest(bad), self.assertRaises(BadInput):
                discount(bad)

    def test_text(self):
        self.assertEqual([amount_text(16038, c) for c in ("EUR", "USD", "JPY", "KWD")],
                         ["160.38", "160.38", "16038", "16.038"])
        self.assertEqual([amount_text(5, c) for c in ("EUR", "JPY", "KWD")], ["0.05", "5", "0.005"])
        self.assertEqual([percent_text(n) for n in (0, 5, 50, 1000, 10000)],
                         ["0", "0.05", "0.5", "10", "100"])

    def test_bad_input(self):
        bad = [None, [], {}, body(customer=""), body(customer=5), body(currency="GBP"),
               body(currency=["EUR"]), body(lines=[]), body(lines={}), body(lines=[line()] * 101),
               body(lines=[None])]
        bad += [body(line(quantity=q)) for q in
                ("0", "0.000", "-1", "1.0001", "1e3", "", ".5", "1.", " 1", "1\n", "١", "NaN", 1,
                 None, "9" * 5000)]
        bad += [body(line(unit_amount=u)) for u in (-1, 1.0, "1", True, None)]
        bad += [body(line(tax_rate=r)) for r in ("-1", "100.01", "1.234", 20, None, "20%")]
        bad += [body(line(description=d)) for d in (None, 5, "")]
        for one in bad:
            with self.subTest(str(one)[:100]), self.assertRaises(BadInput):
                build_invoice(one)
        build_invoice(body(lines=[line()] * 100))


class RefundTaxes(unittest.TestCase):
    def run_refunds(self, taxes, total, amounts):
        given, refunded = [0] * len(taxes), 0
        for amount in amounts:
            parts = refund_taxes(taxes, given, total, refunded, amount)
            for part, tax in zip(parts, taxes):
                self.assertGreaterEqual(part, 0)
                self.assertLessEqual(abs(part * total - tax * amount), total)
            self.assertLessEqual(sum(parts), amount)
            given = [a + b for a, b in zip(given, parts)]
            refunded += amount
        self.assertEqual(refunded, total)
        self.assertEqual(given, taxes)

    def test_one_unit_at_a_time(self):
        self.run_refunds([2673], 16038, [1] * 16038)

    def test_no_more_tax_than_money(self):
        # Both rates pass a half at the second unit, which can only hold one of them.
        self.run_refunds([1, 1], 4, [1, 1, 1, 1])
        self.run_refunds([1] * 100, 200, [1] * 200)

    def test_any_parts(self):
        rnd = random.Random(2)
        for _ in range(400):
            nets = [rnd.randint(1, rnd.choice([1, 5, 500])) for _ in range(rnd.randint(1, 20))]
            taxes = [rnd.randint(0, net) for net in nets]
            total, amounts = sum(nets) + sum(taxes), []
            largest = rnd.randint(1, total)
            while sum(amounts) < total:
                amounts.append(rnd.randint(1, min(largest, total - sum(amounts))))
            self.run_refunds(taxes, total, amounts)


if __name__ == "__main__":
    unittest.main()
