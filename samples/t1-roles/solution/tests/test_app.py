import unittest

from helper import AppTest


class Orders(AppTest):
    def test_create_takes_stock_and_totals(self):
        maya = self.login("maya")
        status, order = self.call("POST", "/api/orders", {"customer": "Kim", "lines": [{"product_id": 1, "qty": 2}, {"product_id": 2, "qty": 1}]}, maya)
        self.assertEqual((status, order["total"], order["number"]), (200, "44.99", 3))
        self.assertEqual(self.call("GET", "/api/products", who=maya)[1]["products"][0]["stock"], 98)

    def test_short_stock(self):
        self.assertEqual(self.call("POST", "/api/orders", {"customer": "Kim", "lines": [{"product_id": 3, "qty": 4}]}, self.login("maya"))[0], 409)

    def test_cancel_returns_stock(self):
        ada = self.login("ada")
        self.assertEqual(self.call("POST", "/api/orders/1/cancel", who=ada)[1]["status"], "cancelled")
        self.assertEqual(self.call("GET", "/api/products", who=ada)[1]["products"][0]["stock"], 102)
        self.assertEqual(self.call("POST", "/api/orders/1/cancel", who=ada)[0], 409)

    def test_other_org_is_invisible(self):
        self.assertEqual(self.call("GET", "/api/orders/1", who=self.login("gus"))[0], 404)


class Reports(AppTest):
    def test_monthly(self):
        self.assertEqual(self.call("GET", "/api/reports/monthly", who=self.login("ada"))[1]["months"],
                         [{"month": "2026-11", "orders": 2, "sales": "44.99"}])

    def test_csv(self):
        body = self.call("GET", "/export/orders.csv", who=self.login("ada"))[1]
        self.assertIn("1,Lee Wong <lee@shop.test>,25.00,open", body)


class Jobs(AppTest):
    def test_low_stock_digest(self):
        self.assertEqual(self.job("low-stock-digest").returncode, 0)
        self.assertEqual([r["to_addr"] for r in self.sql("SELECT to_addr FROM outbox")], ["ada@acme.test"])


class Production(AppTest):
    env = {"APP_ENV": "production"}

    def test_dev_login_is_closed(self):
        self.call("GET", "/dev/login?as=ada")
        self.assertNotIn("Set-Cookie", self.headers)


if __name__ == "__main__":
    unittest.main()
