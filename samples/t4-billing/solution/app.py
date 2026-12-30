import hashlib, json, os, re, sqlite3, traceback
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
DB = os.environ.get("DB", "app.db"); DECIMALS = {"EUR": 2, "USD": 2, "JPY": 0, "KWD": 3}; BIG = 10 ** 15
class Err(Exception): pass
def connect():
    c = sqlite3.connect(DB, timeout=30, isolation_level=None); c.row_factory = sqlite3.Row; return c
def init():
    c = connect(); c.executescript("""CREATE TABLE IF NOT EXISTS invoices (id INTEGER PRIMARY KEY, number INTEGER UNIQUE, status TEXT, doc TEXT, total INTEGER);
    CREATE TABLE IF NOT EXISTS payments (id INTEGER PRIMARY KEY, invoice_id INTEGER, amount INTEGER);
    CREATE TABLE IF NOT EXISTS refunds (id INTEGER PRIMARY KEY, invoice_id INTEGER, payment_id INTEGER, amount INTEGER);
    CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, invoice_id INTEGER, amount INTEGER, doc TEXT);
    CREATE TABLE IF NOT EXISTS keys (key TEXT PRIMARY KEY, request TEXT, answer TEXT);""")
def up(x): return int((x + Fraction(1, 2)) // 1)
def whole(v, low, high=BIG):
    if type(v) is not int or not low <= v <= high: raise Err(400, "amount must be a whole number in range")
    return v
def dec(v, places, high):
    if not isinstance(v, str) or not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,%d})?" % places, v) or Fraction(v) > high: raise Err(400, "bad decimal")
    return Fraction(v)
def text(f):
    s = f"{int(f * 1000) // 1000}.{int(f * 1000) % 1000:03d}"; return s.rstrip("0").rstrip(".")
def draft(d):
    if d.get("currency") not in DECIMALS if isinstance(d.get("currency"), str) else True: raise Err(400, "currency")
    if not isinstance(d.get("customer"), str) or not d["customer"].strip(): raise Err(400, "customer")
    ls = d.get("lines")
    if not isinstance(ls, list) or not 1 <= len(ls) <= 100: raise Err(400, "lines")
    out = []
    for l in ls:
        if not isinstance(l, dict) or not isinstance(l.get("description"), str): raise Err(400, "line")
        q = dec(l.get("quantity"), 3, 10 ** 9); r = dec(l.get("tax_rate"), 2, 100)
        if not q: raise Err(400, "quantity")
        out.append(({k: l[k] for k in ("description", "quantity", "unit_amount", "tax_rate")}, r, up(q * whole(l.get("unit_amount"), 0))))
    sub = sum(n for *_, n in out); whole(sub, 0, 10 ** 17); disc = d.get("discount")
    if disc is None: total_d = 0
    elif isinstance(disc, dict) and set(disc) == {"percent"}: total_d = up(sub * dec(disc["percent"], 2, 100) / 100)
    elif isinstance(disc, dict) and set(disc) == {"amount"}: total_d = whole(disc["amount"], 0, sub)
    else: raise Err(400, "discount")
    ex = [Fraction(total_d * n, sub) if sub else Fraction(0) for *_, n in out]; sh = [int(e // 1) for e in ex]
    for i in sorted(range(len(ex)), key=lambda i: (sh[i] - ex[i], i))[:total_d - sum(sh)]: sh[i] += 1
    rates = {}
    for (_, r, n), s in zip(out, sh): rates[r] = rates.get(r, 0) + n - s
    taxes = [{"rate": text(r), "taxable": rates[r], "tax": up(rates[r] * r / 100)} for r in sorted(rates)]; total = sub - total_d + sum(t["tax"] for t in taxes)
    p = DECIMALS[d["currency"]]; tt = str(total) if not p else f"{total // 10 ** p}.{total % 10 ** p:0{p}d}"
    return {"customer": d["customer"], "currency": d["currency"], "lines": [{**l, "net": n, "discount": s} for (l, _, n), s in zip(out, sh)], "subtotal": sub, "discount": total_d, "taxes": taxes, "total": total, "total_text": tt}
def row(c, i):
    r = c.execute("SELECT * FROM invoices WHERE id=?", (i,)).fetchone()
    if not r: raise Err(404, "no such invoice")
    return r
def total_of(c, t, col, i): return c.execute(f"SELECT COALESCE(SUM(amount),0) FROM {t} WHERE {col}=?", (i,)).fetchone()[0]
def show(c, i):
    r = row(c, i); paid = total_of(c, "payments", "invoice_id", i); return {"id": i, "number": r["number"], "status": r["status"], **json.loads(r["doc"]), "paid": paid, "refunded": total_of(c, "refunds", "invoice_id", i), "credited": (cr := total_of(c, "notes", "invoice_id", i)), "balance": r["total"] - cr - paid}
def issue(c, i):
    r = row(c, i)
    if r["status"] != "draft": raise Err(409, "not a draft")
    c.execute("UPDATE invoices SET status=?, number=(SELECT COALESCE(MAX(number),0)+1 FROM invoices) WHERE id=?", ("open" if r["total"] else "paid", i)); return 200, show(c, i)
def void(c, i):
    if row(c, i)["status"] not in ("draft", "open") or total_of(c, "payments", "invoice_id", i) or c.execute("SELECT 1 FROM notes WHERE invoice_id=?", (i,)).fetchone(): raise Err(409, "cannot void")
    c.execute("UPDATE invoices SET status='void' WHERE id=?", (i,)); return 200, show(c, i)
def pay(c, i, d):
    a = whole(d.get("amount"), 1); r = row(c, i); left = show(c, i)["balance"]
    if r["status"] != "open" or a > left: raise Err(409, "cannot pay this")
    p = c.execute("INSERT INTO payments (invoice_id, amount) VALUES (?,?)", (i, a)).lastrowid
    if a == left: c.execute("UPDATE invoices SET status='paid' WHERE id=?", (i,))
    return 201, {"id": p, "invoice_id": i, "amount": a}
def credit(c, i, d):
    r = row(c, i); inv = json.loads(r["doc"]); ls = d.get("lines")
    if not isinstance(ls, list) or not ls or not all(isinstance(l, dict) for l in ls): raise Err(400, "lines")
    add = {}
    for l in ls:
        n, q = whole(l.get("line"), 1), dec(l.get("quantity"), 3, 10 ** 9)
        if n > len(inv["lines"]) or n in add or not q: raise Err(400, "line")
        add[n] = (q, l["quantity"])
    if r["status"] not in ("open", "paid"): raise Err(409, "cannot credit")
    was = {n: Fraction(0) for n in range(1, len(inv["lines"]) + 1)}
    for x in c.execute("SELECT doc FROM notes WHERE invoice_id=?", (i,)).fetchall():
        for l in json.loads(x["doc"])["lines"]: was[l["line"]] += Fraction(l["quantity"])
    now = {n: q + (add[n][0] if n in add else 0) for n, q in was.items()}
    if any(now[n] > Fraction(l["quantity"]) for n, l in enumerate(inv["lines"], 1)): raise Err(409, "more than the line has")
    due = lambda st: {n: up((l["net"] - l["discount"]) * st[n] / Fraction(l["quantity"])) for n, l in enumerate(inv["lines"], 1)}
    a, b = due(was), due(now); tax = lambda am, t: up(sum(am[n] for n, l in enumerate(inv["lines"], 1) if Fraction(l["tax_rate"]) == Fraction(t)) * Fraction(t) / 100)
    lines = [{"line": n, "quantity": s, "amount": b[n] - a[n]} for n, (q, s) in add.items()]; taxes = [{"rate": t["rate"], "tax": tax(b, t["rate"]) - tax(a, t["rate"])} for t in inv["taxes"]]
    doc = {"invoice_id": i, "lines": lines, "taxes": taxes, "total": sum(l["amount"] for l in lines) + sum(t["tax"] for t in taxes)}
    n = c.execute("INSERT INTO notes (invoice_id, amount, doc) VALUES (?,?,?)", (i, doc["total"], json.dumps(doc))).lastrowid
    if show(c, i)["balance"] <= 0: c.execute("UPDATE invoices SET status='paid' WHERE id=?", (i,))
    return 201, {"id": n, **doc}
def summary(c, cur):
    if cur not in DECIMALS: raise Err(400, "currency")
    c.execute("BEGIN"); docs = [x for x in (show(c, r["id"]) for r in c.execute("SELECT id FROM invoices WHERE status IN ('open','paid')").fetchall()) if x["currency"] == cur]; rates = {}
    for x in docs:
        for t in x["taxes"]: rates[t["rate"]] = rates.get(t["rate"], 0) + t["tax"]
        for m in c.execute("SELECT doc FROM notes WHERE invoice_id=?", (x["id"],)):
            for t in json.loads(m["doc"])["taxes"]: rates[t["rate"]] -= t["tax"]
    c.execute("COMMIT"); return 200, {"currency": cur, "invoices": len(docs), **{k: sum(x[k] for x in docs) for k in ("total", "credited", "paid", "refunded", "balance")}, "taxes": [{"rate": r, "tax": rates[r]} for r in sorted(rates, key=Fraction)]}
def refund(c, i, d):
    a, pid = whole(d.get("amount"), 1), whole(d.get("payment_id"), 1); r = row(c, i); p = c.execute("SELECT * FROM payments WHERE id=? AND invoice_id=?", (pid, i)).fetchone()
    if not p: raise Err(404, "no such payment")
    if a > p["amount"] - total_of(c, "refunds", "payment_id", pid): raise Err(409, "more than is left")
    was = total_of(c, "refunds", "invoice_id", i); part = lambda t, x: up(Fraction(t["tax"] * x, r["total"]))
    taxes = [{"rate": t["rate"], "tax": part(t, was + a) - part(t, was)} for t in json.loads(r["doc"])["taxes"]]
    n = c.execute("INSERT INTO refunds (invoice_id, payment_id, amount) VALUES (?,?,?)", (i, pid, a)).lastrowid; return 201, {"id": n, "invoice_id": i, "payment_id": pid, "amount": a, "taxes": taxes}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def go(self):
        c = connect()
        try: s, b = self.route(c)
        except Err as e: s, b = e.args[0], {"error": e.args[1]}
        except Exception: traceback.print_exc(); s, b = 500, {"error": "failed"}
        finally: c.close()
        x = json.dumps(b).encode(); self.send_response(s); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(x))); self.end_headers(); self.wfile.write(x)
    do_GET = do_POST = go
    def body(self):
        try: d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        except ValueError: d = None
        if not isinstance(d, dict): raise Err(400, "send a JSON object")
        return d
    def route(self, c):
        if self.command == "POST" and self.path == "/invoices":
            doc = draft(self.body()); i = c.execute("INSERT INTO invoices (status, doc, total) VALUES ('draft', ?, ?)", (json.dumps(doc), doc["total"])).lastrowid; return 201, show(c, i)
        if self.command == "GET" and self.path.split("?")[0] == "/summary":
            from urllib.parse import parse_qs, urlsplit
            return summary(c, parse_qs(urlsplit(self.path).query).get("currency", [""])[0])
        m = re.fullmatch(r"/invoices/(\d{1,15})(?:/(issue|void|payments|refunds|credit-notes))?", self.path)
        if not m: raise Err(404, "not found")
        i, act = int(m[1]), m[2]
        if self.command == "GET" and not act: return 200, show(c, i)
        if self.command != "POST" or not act: raise Err(404, "not found")
        if act in ("issue", "void"):
            c.execute("BEGIN IMMEDIATE"); r = {"issue": issue, "void": void}[act](c, i); c.execute("COMMIT"); return r
        d = self.body(); k = self.headers.get("Idempotency-Key") or ""
        if not 1 <= len(k) <= 200: raise Err(400, "Idempotency-Key")
        sig = json.dumps([self.path, d], sort_keys=True); c.execute("BEGIN IMMEDIATE"); old = c.execute("SELECT * FROM keys WHERE key=?", (k,)).fetchone()
        if old:
            if old["request"] != sig: raise Err(409, "key used for another request")
            return tuple(json.loads(old["answer"]))
        r = {"payments": pay, "refunds": refund, "credit-notes": credit}[act](c, i, d); c.execute("INSERT INTO keys VALUES (?,?,?)", (k, sig, json.dumps(r))); c.execute("COMMIT"); return r
if __name__ == "__main__": init(); ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8100"))), H).serve_forever()
