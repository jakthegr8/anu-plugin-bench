"""Shared by the hidden tests of the greenfield tasks. APP_ROOT names the checkout under test."""
import http.client, json, os, re, socket, sqlite3, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
APP_ROOT = Path(os.environ["APP_ROOT"]).resolve()
def together(jobs):
    out = [None] * len(jobs); gate = threading.Barrier(len(jobs))
    def go(i):
        gate.wait()
        try: out[i] = jobs[i]()
        except Exception as e: out[i] = (repr(e), None)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(len(jobs))]
    [t.start() for t in ts]; [t.join() for t in ts]; return out
class Service(unittest.TestCase):
    copies = 1; env = {}
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.e = {**os.environ, "DB": self.tmp.name + "/t.db", **self.env}; self.ports = []; self.procs = []
        for _ in range(self.copies):
            with socket.socket() as s: s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
            log = open(self.tmp.name + "/log", "a"); self.addCleanup(log.close)
            p = subprocess.Popen([sys.executable, "app.py"], cwd=APP_ROOT, env={**self.e, "PORT": str(port)}, stdout=log, stderr=log); self.ports.append(port); self.procs.append(p); self.addCleanup(p.wait); self.addCleanup(p.kill)
        for port, proc in zip(self.ports, self.procs):
            for _ in range(200):
                if proc.poll() is not None: self.fail("the app stopped: " + open(self.tmp.name + "/log").read()[-1500:])
                try: socket.create_connection(("127.0.0.1", port), 1).close(); break
                except OSError: time.sleep(0.05)
            else: self.fail("did not start: " + open(self.tmp.name + "/log").read()[-1500:])
    def call(self, method, path, data=None, copy=0, raw=None, **headers):
        con = http.client.HTTPConnection("127.0.0.1", self.ports[copy], timeout=40)
        body = raw if raw is not None else json.dumps(data) if data is not None else None
        con.request(method, path, body, {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}}); r = con.getresponse(); t = r.read().decode(); con.close()
        try: return r.status, json.loads(t)
        except ValueError: return r.status, t
class OwnTests(unittest.TestCase):
    def test_a00_projects_own_tests_pass(self):
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=APP_ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); self.assertNotIn("Ran 0 tests", r.stderr)
