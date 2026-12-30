"""Order desk. Serve: python3 app.py. Job: python3 app.py low-stock-digest"""
import json
import os
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import auth
import db
import jobs
import orders
import pages
import products
import reports
import team
from web import HttpError

PORT = int(os.environ.get("PORT", "8100"))
PRODUCTION = os.environ.get("APP_ENV") == "production"

# method, path, function(con, user, *ids[, data]), kind of answer
ROUTES = [
    ("GET", r"/api/orders", orders.list_orders, "json"),
    ("POST", r"/api/orders", orders.create_order, "json"),
    ("POST", r"/api/orders/cancel", orders.cancel_many, "json"),
    ("GET", r"/api/orders/(\d{1,15})", orders.get_order, "json"),
    ("POST", r"/api/orders/(\d{1,15})/cancel", lambda con, user, i, data: orders.cancel_order(con, user, i), "json"),
    ("GET", r"/api/products", products.list_products, "json"),
    ("PUT", r"/api/products/(\d{1,15})/price", products.set_price, "json"),
    ("POST", r"/api/products/(\d{1,15})/receive", products.receive_stock, "json"),
    ("GET", r"/api/reports/monthly", reports.monthly, "json"),
    ("GET", r"/api/reports/top-customers", reports.top_customers, "json"),
    ("GET", r"/export/orders.csv", reports.orders_csv, "csv"),
    ("GET", r"/api/team", team.list_team, "json"),
    ("PUT", r"/api/team/(\d{1,15})/admin", team.set_admin, "json"),
    ("DELETE", r"/api/team/(\d{1,15})", lambda con, user, i, data: team.remove(con, user, i), "json"),
    ("POST", r"/api/keys", lambda con, user, data: auth.create_key(con, user), "json"),
    ("GET", r"/(?:orders)?", pages.orders_page, "html"),
    ("GET", r"/team", pages.team_page, "html"),
]
KINDS = {"json": "application/json", "csv": "text/csv; charset=utf-8", "html": "text/html; charset=utf-8", "css": "text/css"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, status, body, kind="json", headers=()):
        data = (json.dumps(body) if kind == "json" else body).encode()
        self.send_response(status)
        self.send_header("Content-Type", KINDS[kind])
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 200_000))
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise HttpError(415, "Send JSON")
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise HttpError(400, "Send a JSON object")
        return data

    def handle_request(self):
        url = urlsplit(self.path)
        con = db.connect()
        try:
            if url.path == "/static/style.css":
                with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "style.css")) as f:
                    return self.answer(200, f.read(), "css")
            if url.path == "/dev/login" and not PRODUCTION:
                return self.dev_login(con, parse_qs(url.query))
            data = [] if self.command == "GET" else [self.body()]
            user = auth.current_user(con, self.headers)
            for method, pattern, run, kind in ROUTES:
                match = re.fullmatch(pattern, url.path)
                if match and method == self.command:
                    ids = map(int, match.groups())
                    if self.command == "GET":
                        return self.answer(200, run(con, user, *ids), kind)
                    with db.write(con):
                        # Ask again: the caller may have been removed while we waited for the lock.
                        result = run(con, auth.current_user(con, self.headers), *ids, *data)
                    return self.answer(200, result, kind)
            raise HttpError(404, "Not found")
        except HttpError as e:
            self.answer(e.status, {"error": e.message})
        except Exception as e:
            traceback.print_exc()
            if db.is_busy(e):
                self.answer(503, {"error": "Very busy right now. Nothing was saved, try again"})
            else:
                self.answer(500, {"error": "Something went wrong"})
        finally:
            con.close()

    do_GET = do_POST = do_PUT = do_DELETE = handle_request

    def dev_login(self, con, query):
        """Sign in without a password, on a developer's machine only."""
        name, target = query.get("as", [""])[0], query.get("next", ["/orders"])[0]
        with db.write(con):
            user = con.execute("SELECT * FROM users WHERE email LIKE ? || '@%'", (name,)).fetchone() if name.isalpha() else None
            if not user or not target.startswith("/") or target.startswith(("//", "/\\")):
                raise HttpError(400, "Unknown user or bad next path")
            sid = auth.start_session(con, user)
        self.answer(303, "", "html", [("Location", target), ("Set-Cookie", f"sid={sid}; HttpOnly; SameSite=Lax; Path=/")])


if __name__ == "__main__":
    db.init_db()
    if sys.argv[1:] == ["low-stock-digest"]:
        jobs.low_stock_digest(db.connect())
    elif sys.argv[1:]:
        sys.exit(__doc__)
    else:
        print(f"http://127.0.0.1:{PORT}", flush=True)
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
