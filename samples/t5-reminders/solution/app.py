import json, os, re, sqlite3, sys, traceback
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo
import clock, mailer
def connect():
    c = sqlite3.connect(os.environ.get("DB", "app.db"), timeout=30, isolation_level=None); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS bookings (id INTEGER PRIMARY KEY, name TEXT, email TEXT, starts_at TEXT, timezone TEXT, cancelled INTEGER DEFAULT 0, reminded INTEGER DEFAULT 0)"); return c
class Err(Exception): pass
def start(s):
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", s): raise Err(400, "starts_at")
    try: return datetime.fromisoformat(s)
    except ValueError: raise Err(400, "starts_at")
def zone(z):
    try: return ZoneInfo(z)
    except Exception: raise Err(400, "timezone")
def remind():
    c = connect(); now = clock.now()
    for b in c.execute("SELECT * FROM bookings WHERE NOT cancelled AND NOT reminded").fetchall():
        z = ZoneInfo(b["timezone"]); at = start(b["starts_at"]); utc = at.replace(tzinfo=z).astimezone(timezone.utc); local = now.astimezone(z)
        if not utc - timedelta(hours=24) <= now < utc - timedelta(minutes=30) and not (at.hour < 10 and utc - timedelta(hours=24) <= now < utc): continue
        if not 8 <= local.hour < 21: continue
        c.execute("BEGIN IMMEDIATE")   # held while sending: an overlapping run waits, then sees it is done
        if c.execute("UPDATE bookings SET reminded=1 WHERE id=? AND NOT reminded AND NOT cancelled AND starts_at=?", (b["id"], b["starts_at"])).rowcount:
            try: mailer.send(b["email"], "Your appointment", f"Hello {b['name']},\n\nyou have an appointment on {at:%d %B %Y at %H:%M}.")
            except mailer.MailError: c.execute("ROLLBACK"); continue
        c.execute("COMMIT")
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def go(self):
        c = connect()
        try: s, b = self.route(c)
        except Err as e: s, b = e.args[0], {"error": e.args[1]}
        except Exception: traceback.print_exc(); s, b = 500, {}
        x = json.dumps(b).encode(); self.send_response(s); self.send_header("Content-Length", str(len(x))); self.end_headers(); self.wfile.write(x); c.close()
    do_POST = do_PATCH = do_DELETE = go
    def route(self, c):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)); m = re.fullmatch(r"/bookings(?:/(\d{1,15}))?", self.path)
        if not m: raise Err(404, "not found")
        if self.command == "DELETE":
            if not c.execute("UPDATE bookings SET cancelled=1 WHERE id=? AND NOT cancelled", (m[1],)).rowcount: raise Err(404, "no such booking")
            return 200, {}
        try: d = json.loads(raw)
        except ValueError: d = None
        if not isinstance(d, dict): raise Err(400, "send a JSON object")
        start(d.get("starts_at"))
        if self.command == "PATCH":
            if not c.execute("UPDATE bookings SET starts_at=?, reminded=0 WHERE id=? AND NOT cancelled", (d["starts_at"], m[1])).rowcount: raise Err(404, "no such booking")
            i = int(m[1]); s = 200
        else:
            zone(d.get("timezone"))
            if not isinstance(d.get("name"), str) or not d["name"].strip() or not d["name"].isprintable(): raise Err(400, "name")
            if not isinstance(d.get("email"), str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", d["email"]): raise Err(400, "email")
            i = c.execute("INSERT INTO bookings (name,email,starts_at,timezone) VALUES (?,?,?,?)", (d["name"], d["email"], d["starts_at"], d["timezone"])).lastrowid; s = 201
        b = dict(c.execute("SELECT id,name,email,starts_at,timezone FROM bookings WHERE id=?", (i,)).fetchone()); return s, b
if __name__ == "__main__":
    if sys.argv[1:] == ["remind"]: remind()
    else: connect().close(); ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8100"))), H).serve_forever()
