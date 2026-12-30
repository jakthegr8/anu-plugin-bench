"""Bookings service.

python3 app.py          serve the API on 127.0.0.1:$PORT
python3 app.py remind   mail the reminders that are due (cron, every 10 minutes)
"""
import json
import os
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import bookings
import reminders

MAX_BODY = 64 * 1024


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # seconds a silent client may hold a thread

    def do_POST(self):
        self.answer(self.create)

    def do_PATCH(self):
        self.answer(self.move)

    def do_DELETE(self):
        self.answer(self.cancel)

    def create(self):
        if self.route() != "/bookings":
            raise bookings.NotFound("not found")
        return 201, bookings.create(self.body())

    def move(self):
        return 200, bookings.move(self.booking_id(), self.body())

    def cancel(self):
        return 200, bookings.cancel(self.booking_id())

    def answer(self, action):
        try:
            status, data = action()
        except bookings.Invalid as e:
            status, data = 400, {"error": str(e)}
        except bookings.NotFound as e:
            status, data = 404, {"error": str(e)}
        except Exception:
            traceback.print_exc()
            status, data = 500, {"error": "internal error"}
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def route(self):
        try:
            return urlsplit(self.path).path
        except ValueError:
            raise bookings.NotFound("not found") from None

    def booking_id(self):
        match = re.fullmatch(r"/bookings/([^/]+)", self.route())
        if not match:
            raise bookings.NotFound("not found")
        return match[1]

    def body(self):
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_BODY:
            raise bookings.Invalid(f"a JSON body of at most {MAX_BODY} bytes is required")
        try:
            data = json.loads(self.rfile.read(int(length)))
        except (ValueError, RecursionError):
            raise bookings.Invalid("the body is not valid JSON") from None
        if not isinstance(data, dict):
            raise bookings.Invalid("the body must be a JSON object")
        return data


def main(args):
    if args == ["remind"]:
        reminders.run()
    elif not args:
        port = int(os.environ.get("PORT", "8000"))
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
