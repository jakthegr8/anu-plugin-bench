"""Invoices, payments and refunds over HTTP. See docs/tasks/BL-1-invoices.md for the contract."""

import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from money import MAX_AMOUNT, BadInput, amount_text, build_invoice, parse_amount, refund_taxes

MAX_BODY = 1_000_000  # bytes
MAX_DRAIN = 20_000_000  # bytes of a body that is too long to read and drop
BUSY_SECONDS = 60  # how long to wait for the other copy to finish writing

# `doc` is what build_invoice made and never changes; the other columns are what happens after.
# `tax_refunded` is a JSON list beside doc's taxes: the tax given back so far for each rate.
SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number INTEGER UNIQUE,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'open', 'paid', 'void')),
    doc TEXT NOT NULL,
    total INTEGER NOT NULL,
    paid INTEGER NOT NULL DEFAULT 0 CHECK (paid BETWEEN 0 AND total),
    refunded INTEGER NOT NULL DEFAULT 0 CHECK (refunded BETWEEN 0 AND paid),
    tax_refunded TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES invoices (id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    refunded INTEGER NOT NULL DEFAULT 0 CHECK (refunded BETWEEN 0 AND amount)
);
CREATE TABLE IF NOT EXISTS refunds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES invoices (id),
    payment_id INTEGER NOT NULL REFERENCES payments (id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    taxes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    request TEXT NOT NULL,
    answer TEXT NOT NULL
);
"""


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


STATUS_OF = {BadInput: 400, NotFound: 404, Conflict: 409}


class Store:
    """One database file, shared with other processes.

    Every change is one BEGIN IMMEDIATE transaction, so all that it reads is still true when it
    writes, whichever copy of the service made the previous change.
    """

    def __init__(self, path):
        self._reader, self._read_lock = self._connect(path), threading.Lock()
        self._writer, self._write_lock = self._connect(path), threading.Lock()
        with self._change() as db:
            for statement in SCHEMA.split(";"):
                db.execute(statement)

    @staticmethod
    def _connect(path):
        db = sqlite3.connect(
            path, timeout=BUSY_SECONDS, isolation_level=None, check_same_thread=False
        )
        db.row_factory = sqlite3.Row
        # SQLite does not wait its turn for the switch to WAL when two copies start together.
        give_up = time.monotonic() + BUSY_SECONDS
        while True:
            try:
                db.execute("PRAGMA journal_mode = WAL")
                break
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY or time.monotonic() > give_up:
                    raise
                time.sleep(0.05)
        db.execute("PRAGMA synchronous = FULL")
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def _change(self):
        with self._write_lock:
            db = self._writer
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    @staticmethod
    def _find(db, invoice_id):
        row = db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
        if row is None:
            raise NotFound(f"there is no invoice {invoice_id}")
        return row

    def get(self, invoice_id):
        with self._read_lock:
            return show(self._find(self._reader, invoice_id))

    def create(self, body):
        invoice = build_invoice(body)
        with self._change() as db:
            invoice_id = db.execute(
                "INSERT INTO invoices (doc, total, tax_refunded) VALUES (?, ?, ?)",
                (json.dumps(invoice), invoice["total"], json.dumps([0] * len(invoice["taxes"]))),
            ).lastrowid
            return show(self._find(db, invoice_id))

    def issue(self, invoice_id):
        with self._change() as db:
            invoice = self._find(db, invoice_id)
            if invoice["status"] != "draft":
                raise Conflict(f"the invoice is {invoice['status']}, not a draft")
            db.execute(
                "UPDATE invoices SET status = ?,"
                " number = (SELECT COALESCE(MAX(number), 0) + 1 FROM invoices) WHERE id = ?",
                ("open" if invoice["total"] else "paid", invoice_id),
            )
            return show(self._find(db, invoice_id))

    def void(self, invoice_id):
        with self._change() as db:
            invoice = self._find(db, invoice_id)
            if invoice["status"] not in ("draft", "open"):
                raise Conflict(f"the invoice is {invoice['status']}")
            if invoice["paid"]:
                raise Conflict("the invoice has a payment")
            db.execute("UPDATE invoices SET status = 'void' WHERE id = ?", (invoice_id,))
            return show(self._find(db, invoice_id))

    def once(self, key, action, invoice_id, body):
        """Do `action` (pay or refund) unless `key` was used before; then give that answer again."""
        try:
            request = json.dumps([action.__name__, invoice_id, body], sort_keys=True)
        except RecursionError:
            raise BadInput("the body is nested too deeply") from None
        request = hashlib.sha256(request.encode()).hexdigest()
        with self._change() as db:
            used = db.execute("SELECT * FROM idempotency_keys WHERE key = ?", (key,)).fetchone()
            if used:
                if used["request"] != request:
                    raise Conflict("this Idempotency-Key was used for a different request")
                return json.loads(used["answer"])
            answer = action(db, invoice_id, body)
            db.execute(
                "INSERT INTO idempotency_keys (key, request, answer) VALUES (?, ?, ?)",
                (key, request, json.dumps(answer)),
            )
            return answer

    def pay(self, db, invoice_id, body):
        amount = parse_amount(member(body, "amount"), "amount", least=1)
        invoice = self._find(db, invoice_id)
        if invoice["status"] != "open":
            raise Conflict(f"the invoice is {invoice['status']}, not open")
        balance = invoice["total"] - invoice["paid"]
        if amount > balance:
            raise Conflict(f"the amount is more than the balance of {balance}")
        payment_id = db.execute(
            "INSERT INTO payments (invoice_id, amount) VALUES (?, ?)", (invoice_id, amount)
        ).lastrowid
        db.execute(
            "UPDATE invoices SET paid = paid + ?, status = ? WHERE id = ?",
            (amount, "paid" if amount == balance else "open", invoice_id),
        )
        return {"id": payment_id, "invoice_id": invoice_id, "amount": amount}

    def refund(self, db, invoice_id, body):
        payment_id = parse_amount(member(body, "payment_id"), "payment_id", least=1)
        amount = parse_amount(member(body, "amount"), "amount", least=1)
        invoice = self._find(db, invoice_id)
        payment = payment_id <= MAX_AMOUNT and db.execute(
            "SELECT * FROM payments WHERE id = ? AND invoice_id = ?", (payment_id, invoice_id)
        ).fetchone()
        if not payment:
            raise NotFound(f"invoice {invoice_id} has no payment {payment_id}")
        left = payment["amount"] - payment["refunded"]
        if amount > left:
            raise Conflict(f"the amount is more than the {left} left of the payment")

        taxes = json.loads(invoice["doc"])["taxes"]
        given = json.loads(invoice["tax_refunded"])
        parts = refund_taxes(
            [tax["tax"] for tax in taxes], given, invoice["total"], invoice["refunded"], amount
        )
        shown = [{"rate": tax["rate"], "tax": part} for tax, part in zip(taxes, parts)]
        refund_id = db.execute(
            "INSERT INTO refunds (invoice_id, payment_id, amount, taxes) VALUES (?, ?, ?, ?)",
            (invoice_id, payment_id, amount, json.dumps(shown)),
        ).lastrowid
        db.execute("UPDATE payments SET refunded = refunded + ? WHERE id = ?", (amount, payment_id))
        db.execute(
            "UPDATE invoices SET refunded = refunded + ?, tax_refunded = ? WHERE id = ?",
            (amount, json.dumps([a + b for a, b in zip(given, parts)]), invoice_id),
        )
        return {
            "id": refund_id, "invoice_id": invoice_id, "payment_id": payment_id,
            "amount": amount, "taxes": shown,
        }


def show(row):
    doc = json.loads(row["doc"])
    return {
        "id": row["id"],
        "number": row["number"],
        "status": row["status"],
        **doc,
        "total_text": amount_text(doc["total"], doc["currency"]),
        "paid": row["paid"],
        "refunded": row["refunded"],
        "balance": doc["total"] - row["paid"],
    }


def member(body, name):
    if not isinstance(body, dict):
        raise BadInput("the body must be a JSON object")
    return body.get(name)


def no_constant(name):
    raise ValueError(f"{name} is not JSON")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60  # seconds a connection may stay silent
    wbufsize = -1  # send headers and body together
    store = None

    def parse_request(self):
        if not super().parse_request():
            return False
        # After a malformed header line Python drops the rest, perhaps with a Content-Length.
        if self.headers.defects or self.headers.get_payload():
            self.send_error(400, "the headers are malformed")
            return False
        return True

    def do_GET(self):
        self.reply(self.get)

    def do_POST(self):
        self.reply(self.post)

    def reply(self, action):
        try:
            status, answer = action()
        except tuple(STATUS_OF) as error:
            status, answer = STATUS_OF[type(error)], {"error": str(error)}
        except OSError:
            raise  # the connection broke: there is nobody to answer
        except Exception:
            traceback.print_exc()
            status, answer = 500, {"error": "something went wrong here"}
        self.send_json(status, answer)

    def send_json(self, status, answer):
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_error(self, code, message=None, explain=None):
        """What http.server itself refuses, such as an unknown method, is answered as JSON too."""
        self.close_connection = True
        self.send_json(code, {"error": message or self.responses[code][0]})

    def route(self):
        path = self.path.partition("?")[0]
        if path == "/invoices":
            return None, None
        match = re.fullmatch(r"/invoices/([1-9][0-9]{0,17})(?:/([a-z]+))?", path)
        if not match:
            raise NotFound("there is nothing at this address")
        return int(match[1]), match[2]

    def get(self):
        lengths = self.headers.get_all("Content-Length", [])
        if any(length != "0" for length in lengths) or "Transfer-Encoding" in self.headers:
            self.close_connection = True  # a body we do not read must not pass for a request
        invoice_id, action = self.route()
        if invoice_id is None or action:
            raise NotFound("there is nothing to GET at this address")
        return 200, self.store.get(invoice_id)

    def post(self):
        raw = self.read_body()  # first, so that the connection can go on after an error
        invoice_id, action = self.route()
        if invoice_id is None:
            return 201, self.store.create(self.parse(raw))
        if action == "issue":
            return 200, self.store.issue(invoice_id)
        if action == "void":
            return 200, self.store.void(invoice_id)
        if action in ("payments", "refunds"):
            key, body = self.key(), self.parse(raw)
            do = self.store.pay if action == "payments" else self.store.refund
            return 201, self.store.once(key, do, invoice_id, body)
        raise NotFound("there is nothing to POST to at this address")

    def read_body(self):
        lengths = self.headers.get_all("Content-Length", ["0"])
        if (
            "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,18}", lengths[0])
        ):
            self.close_connection = True
            raise BadInput("the body needs one valid Content-Length")
        length = int(lengths[0])
        if length > MAX_BODY:
            self.close_connection = True
            # Take in what is still being sent, or the caller breaks off before seeing the answer.
            for _ in range(min(length, MAX_DRAIN) // 65536 + 1):
                if not self.rfile.read(min(length, 65536)):
                    break
                length -= min(length, 65536)
            raise BadInput(f"the body must not be more than {MAX_BODY} bytes")
        raw = self.rfile.read(length)
        if len(raw) < length:
            self.close_connection = True
            raise BadInput("the body is shorter than its Content-Length")
        return raw

    @staticmethod
    def parse(raw):
        try:
            return json.loads(raw.decode("utf-8"), parse_constant=no_constant)
        except (ValueError, RecursionError):
            raise BadInput("the body must be JSON") from None

    def key(self):
        keys = self.headers.get_all("Idempotency-Key", [])
        # http.server reads headers as Latin-1; count the characters of a UTF-8 key as sent.
        key = keys[0].strip(" \t") if len(keys) == 1 else ""
        try:
            key = key.encode("latin-1").decode("utf-8")
        except UnicodeError:
            pass
        if not 1 <= len(key) <= 200:
            raise BadInput("one Idempotency-Key header of 1 to 200 characters is needed")
        return key

    def log_message(self, format, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 1024  # the default of 5 turns callers away when many call at once

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), OSError):  # a caller hanging up is not our error
            super().handle_error(request, client_address)


def main():
    Handler.store = Store(os.environ.get("DB") or "app.db")
    server = Server(("127.0.0.1", int(os.environ.get("PORT") or 8000)), Handler)
    print(f"listening on http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
