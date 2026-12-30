"""The running service: two copies of app.py on one database file."""

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def start(db):
    copy = subprocess.Popen(
        [sys.executable, "app.py"], cwd=ROOT, env={**os.environ, "DB": db, "PORT": "0"},
        stdout=subprocess.PIPE, text=True,
    )
    return copy


def port_of(copy):
    return int(copy.stdout.readline().rsplit(":", 1)[1])


def stop(copy):
    copy.kill()
    copy.wait()
    copy.stdout.close()


class Service(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = os.path.join(folder.name, "test.db")
        copies = [start(self.db), start(self.db)]  # together, on a file that is not there yet
        for copy in copies:
            self.addCleanup(stop, copy)
        self.ports = [port_of(copy) for copy in copies]

    def call(self, method, path, body=None, key=None, copy=0, raw=None):
        link = http.client.HTTPConnection("127.0.0.1", self.ports[copy], timeout=60)
        try:
            data = raw if raw is not None else None if body is None else json.dumps(body)
            link.request(method, path, data, {} if key is None else {"Idempotency-Key": key})
            answer = link.getresponse()
            self.assertEqual(answer.headers["Content-Type"], "application/json")
            result = json.loads(answer.read())
            if answer.status >= 400:
                self.assertEqual(list(result), ["error"])
            return answer.status, result
        finally:
            link.close()

    def invoice(self, unit_amount=1000, tax_rate="20", issue=True, **more):
        status, made = self.call("POST", "/invoices", {
            "customer": "Kim", "currency": "EUR", "lines": [
                {"description": "Hours", "quantity": "1", "unit_amount": unit_amount,
                 "tax_rate": tax_rate}], **more})
        self.assertEqual(status, 201)
        if issue:
            self.assertEqual(self.call("POST", f"/invoices/{made['id']}/issue")[0], 200)
        return made["id"]

    def show(self, invoice_id, copy=0):
        status, invoice = self.call("GET", f"/invoices/{invoice_id}", copy=copy)
        self.assertEqual(status, 200)
        return invoice

    def test_the_example(self):
        sent = {"customer": "Kim", "currency": "EUR",
                "lines": [{"description": "Hours", "quantity": "1.5", "unit_amount": 9900,
                           "tax_rate": "20"}],
                "discount": {"percent": "10"}}
        expected = {
            "id": 1, "number": None, "status": "draft", "customer": "Kim", "currency": "EUR",
            "lines": [{"description": "Hours", "quantity": "1.5", "unit_amount": 9900,
                       "tax_rate": "20", "net": 14850, "discount": 1485}],
            "subtotal": 14850, "discount": 1485,
            "taxes": [{"rate": "20", "taxable": 13365, "tax": 2673}],
            "total": 16038, "total_text": "160.38", "paid": 0, "refunded": 0, "balance": 16038}
        self.assertEqual(self.call("POST", "/invoices", sent), (201, expected))
        self.assertEqual(self.call("GET", "/invoices/1", copy=1), (200, expected))

    def test_issue_and_void(self):
        draft, first, free = self.invoice(issue=False), self.invoice(), self.invoice(0)
        self.assertEqual((self.show(first)["number"], self.show(first)["status"]), (1, "open"))
        self.assertEqual((self.show(free)["number"], self.show(free)["status"]), (2, "paid"))
        self.assertEqual(self.call("POST", f"/invoices/{first}/issue")[0], 409)
        for one in (draft, first):
            status, invoice = self.call("POST", f"/invoices/{one}/void")
            self.assertEqual((status, invoice["status"]), (200, "void"))
            self.assertEqual(self.call("POST", f"/invoices/{one}/void")[0], 409)
            self.assertEqual(self.call("POST", f"/invoices/{one}/issue")[0], 409)
            self.assertEqual(
                self.call("POST", f"/invoices/{one}/payments", {"amount": 1}, f"v{one}")[0], 409)
        self.assertEqual(self.call("POST", f"/invoices/{free}/void")[0], 409)
        self.assertEqual(self.show(self.invoice())["number"], 3)  # a voided number stays used

    def test_payments(self):
        one = self.invoice(1000, "20")
        path = f"/invoices/{one}/payments"
        self.assertEqual(self.call("POST", path, {"amount": 700}, "a"),
                         (201, {"id": 1, "invoice_id": one, "amount": 700}))
        self.assertEqual(self.call("POST", path, {"amount": 501}, "b")[0], 409)
        self.assertEqual(self.call("POST", f"/invoices/{one}/void")[0], 409)
        invoice = self.show(one)
        self.assertEqual((invoice["status"], invoice["paid"], invoice["balance"]), ("open", 700, 500))
        # The failed request did not use up its key.
        self.assertEqual(self.call("POST", path, {"amount": 500}, "b")[0], 201)
        invoice = self.show(one)
        self.assertEqual((invoice["status"], invoice["paid"], invoice["balance"]), ("paid", 1200, 0))
        self.assertEqual(self.call("POST", path, {"amount": 1}, "c")[0], 409)
        draft = self.invoice(issue=False)
        self.assertEqual(self.call("POST", f"/invoices/{draft}/payments", {"amount": 1}, "d")[0], 409)

    def test_retries(self):
        one, other = self.invoice(), self.invoice()
        pay = f"/invoices/{one}/payments"
        first = self.call("POST", pay, {"amount": 1200}, "k")
        self.assertEqual(first[0], 201)
        # Now paid, so a new payment would fail: the retry must answer as before, on either copy.
        self.assertEqual(self.call("POST", pay, raw=b' {"amount":1200 } ', key="k", copy=1), first)
        for path, body in ((pay, {"amount": 1199}), (pay, {"amount": -1}), (pay, {"amount": 1200.0}),
                           (f"/invoices/{other}/payments", {"amount": 1200}),
                           (f"/invoices/{one}/refunds", {"payment_id": 1, "amount": 1200})):
            self.assertEqual(self.call("POST", path, body, "k")[0], 409)
        back = {"payment_id": 1, "amount": 600}
        first = self.call("POST", f"/invoices/{one}/refunds", back, "r")
        self.assertEqual(self.call("POST", f"/invoices/{one}/refunds", back, "r", copy=1), first)
        invoice = self.show(one)
        self.assertEqual((invoice["paid"], invoice["refunded"]), (1200, 600))
        self.assertEqual(self.show(other)["paid"], 0)

    def test_keys(self):
        path = f"/invoices/{self.invoice()}/payments"
        self.assertEqual(self.call("POST", path, {"amount": 1})[0], 400)
        self.assertEqual(self.call("POST", path, {"amount": 1}, "")[0], 400)
        self.assertEqual(self.call("POST", path, {"amount": 1}, "x" * 201)[0], 400)
        self.assertEqual(self.call("POST", path, {"amount": 1}, "x" * 200)[0], 201)
        self.assertEqual(self.call("POST", path, {"amount": 1}, ("à" * 200).encode())[0], 201)

    def test_refunds(self):
        one, other = self.invoice(1000, "20"), self.invoice()
        for key, amount in (("a", 500), ("b", 300)):
            self.call("POST", f"/invoices/{one}/payments", {"amount": amount}, key)
        path = f"/invoices/{one}/refunds"
        self.assertEqual(self.call("POST", path, {"payment_id": 1, "amount": 300}, "c"), (201, {
            "id": 1, "invoice_id": one, "payment_id": 1, "amount": 300,
            "taxes": [{"rate": "20", "tax": 50}]}))
        self.assertEqual(self.call("POST", path, {"payment_id": 1, "amount": 201}, "d")[0], 409)
        self.assertEqual(self.call("POST", path, {"payment_id": 9, "amount": 1}, "d")[0], 404)
        self.assertEqual(self.call("POST", path, {"payment_id": 10**30, "amount": 1}, "d")[0], 404)
        self.assertEqual(self.call(
            "POST", f"/invoices/{other}/refunds", {"payment_id": 1, "amount": 1}, "d")[0], 404)
        for bad in ({"payment_id": 1}, {"payment_id": 1, "amount": 0}, {"amount": 1},
                    {"payment_id": "1", "amount": 1}, []):
            self.assertEqual(self.call("POST", path, bad, "d")[0], 400)
        invoice = self.show(one)
        self.assertEqual([invoice[name] for name in ("status", "paid", "refunded", "balance")],
                         ["open", 800, 300, 400])

    def test_refunding_everything_gives_back_exactly_the_tax(self):
        lines = [{"description": "x", "quantity": "1", "unit_amount": amount, "tax_rate": rate}
                 for amount, rate in ((33, "7"), (41, "19"), (7, "5.5"), (3, "0"))]
        one = self.invoice(lines=lines)
        invoice = self.show(one)
        total, given = invoice["total"], {}
        self.call("POST", f"/invoices/{one}/payments", {"amount": 20}, "p1")
        self.call("POST", f"/invoices/{one}/payments", {"amount": total - 20}, "p2")
        asks = [(1, 1)] * 20 + [(2, 7)] * ((total - 20) // 7) + [(2, 1)] * ((total - 20) % 7)
        for number, (payment, amount) in enumerate(asks):
            status, refund = self.call("POST", f"/invoices/{one}/refunds",
                                       {"payment_id": payment, "amount": amount}, f"r{number}")
            self.assertEqual(status, 201)
            for tax in refund["taxes"]:
                given[tax["rate"]] = given.get(tax["rate"], 0) + tax["tax"]
        self.assertEqual(given, {tax["rate"]: tax["tax"] for tax in invoice["taxes"]})
        after = self.show(one)
        self.assertEqual((after["status"], after["refunded"], after["balance"]), ("paid", total, 0))

    def test_bad_requests(self):
        for raw in (b"", b"{", b"\xff", b"[" * 100000, b'{"a": NaN}', b"9" * 5000, b"null"):
            with self.subTest(raw[:20]):
                self.assertEqual(self.call("POST", "/invoices", raw=raw)[0], 400)
        self.assertEqual(self.call("POST", "/invoices", raw=b" " * 1_000_001)[0], 400)
        for method, path in (("GET", "/"), ("GET", "/invoices"), ("GET", "/invoices/1"),
                             ("GET", "/invoices/x"), ("GET", "/invoices/" + "9" * 30),
                             ("POST", "/invoices/1/issue"), ("POST", "/invoices/1/void"),
                             ("POST", "/invoices/1/other"), ("POST", "/other")):
            with self.subTest(path):
                self.assertEqual(self.call(method, path)[0], 404)
        for path in ("payments", "refunds"):
            self.assertEqual(self.call("POST", f"/invoices/1/{path}",
                                       {"payment_id": 1, "amount": 1}, "k")[0], 404)

    def test_deep_nesting(self):
        path = f"/invoices/{self.invoice()}/payments"
        for depth in (1000, 50000, 80000, 110000):  # some parse but cannot be written again
            raw = b'{"x":' + b'{"a":' * depth + b"1" + b"}" * depth + b"}"
            with self.subTest(depth):
                self.assertEqual(self.call("POST", path, raw=raw, key="deep")[0], 400)

    def test_a_connection_goes_on_after_an_error(self):
        link = http.client.HTTPConnection("127.0.0.1", self.ports[0], timeout=60)
        self.addCleanup(link.close)
        for _ in range(3):
            link.request("POST", "/nowhere", b'{"a": 1}')
            answer = link.getresponse()
            answer.read()
            self.assertEqual(answer.status, 404)

    def test_an_unreadable_body_ends_the_connection(self):
        for header in (b"Content-Length: -1", b"Transfer-Encoding: chunked", b"Content-Length : 9",
                       b"Content-Length: 1\r\nContent-Length: 2"):
            with self.subTest(header), socket.create_connection(
                    ("127.0.0.1", self.ports[0]), timeout=60) as link:
                link.sendall(b"POST /invoices HTTP/1.1\r\nHost: x\r\n" + header + b"\r\n\r\n")
                with link.makefile("rb") as answer:
                    self.assertTrue(answer.readline().startswith(b"HTTP/1.1 400 "))
                    answer.read()  # returns only when the service closes the connection

    def test_a_body_on_a_get_is_not_a_second_request(self):
        hidden = b"GET /hidden HTTP/1.1\r\nHost: x\r\n\r\n"
        with socket.create_connection(("127.0.0.1", self.ports[0]), timeout=60) as link:
            link.sendall(b"GET /invoices/1 HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\n"
                         b"Content-Length: %d\r\n\r\n" % len(hidden) + hidden)
            with link.makefile("rb") as answer:
                self.assertEqual(answer.read().count(b"HTTP/1.1 "), 1)

    def test_many_calls_at_once(self):
        with ThreadPoolExecutor(40) as pool:
            def every(call, count):
                return list(pool.map(call, range(count)))

            # Numbers have no gaps, though the two copies hand them out together.
            drafts = [self.invoice(issue=False) for _ in range(60)]
            issued = every(lambda i: self.call(
                "POST", f"/invoices/{drafts[i // 2]}/issue", copy=i % 2), 120)
            self.assertEqual(sorted(status for status, _ in issued), [200] * 60 + [409] * 60)
            numbers = [invoice["number"] for status, invoice in issued if status == 200]
            self.assertEqual(sorted(numbers), list(range(1, 61)))

            # One key sent many times is one payment and one answer.
            one = drafts[0]
            same = every(lambda i: self.call(
                "POST", f"/invoices/{one}/payments", {"amount": 200}, "same", copy=i % 2), 60)
            self.assertEqual({json.dumps(answer) for answer in same}, {json.dumps(same[0])})
            self.assertEqual(self.show(one)["paid"], 200)

            # Different keys: 1000 left, so exactly 10 payments of 100.
            many = every(lambda i: self.call(
                "POST", f"/invoices/{one}/payments", {"amount": 100}, f"p{i}", copy=i % 2), 60)
            self.assertEqual(sorted(status for status, _ in many), [201] * 10 + [409] * 50)
            self.assertEqual((self.show(one)["paid"], self.show(one)["status"]), (1200, "paid"))

            # And refunds: never more than the payment, and the whole tax once all is given back.
            refunds = every(lambda i: self.call(
                "POST", f"/invoices/{one}/refunds", {"payment_id": same[0][1]["id"], "amount": 7},
                f"r{i}", copy=i % 2), 60)
            self.assertEqual(sorted(status for status, _ in refunds), [201] * 28 + [409] * 32)

    def test_void_against_pay(self):
        with ThreadPoolExecutor(20) as pool:
            invoices = [self.invoice() for _ in range(20)]
            paid = [pool.submit(self.call, "POST", f"/invoices/{one}/payments", {"amount": 1},
                                f"p{one}", 0) for one in invoices]
            voided = [pool.submit(self.call, "POST", f"/invoices/{one}/void", None, None, 1)
                      for one in invoices]
            for one, pay, void in zip(invoices, paid, voided):
                self.assertEqual({pay.result()[0], void.result()[0]} & {200, 201},
                                 {201} if self.show(one)["paid"] else {200})


if __name__ == "__main__":
    unittest.main()
