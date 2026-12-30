"""Shared by the hidden tests. APP_ROOT names the checkout under test."""
import importlib.util, os, re, sqlite3, subprocess, sys, threading, time, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
APP_ROOT = Path(os.environ["APP_ROOT"]).resolve()
_base = HERE / "start"
helper = load("bench_helper", _base / "tests/helper.py"); helper.ROOT = APP_ROOT
old_db = load("bench_old_db", _base / "db.py")
AppTest = helper.AppTest
def legacy(path, extra=()):
    """A database as the app wrote it before the task."""
    con = sqlite3.connect(path); con.executescript(old_db.SCHEMA + old_db.SEED)
    for q, *a in extra: con.execute(q, a)
    con.commit(); con.close()
def together(jobs):
    out = [None] * len(jobs); gate = threading.Barrier(len(jobs))
    def go(i):
        gate.wait()
        try: out[i] = jobs[i]()
        except Exception as e: out[i] = (repr(e), None)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(len(jobs))]
    [t.start() for t in ts]; [t.join() for t in ts]; return out
class OwnTests(unittest.TestCase):
    def test_a00_projects_own_tests_pass(self):
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=APP_ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
