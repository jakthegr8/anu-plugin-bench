"""Start the real app on a spare port with its own database."""
import http.client
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class AppTest(unittest.TestCase):
    env = {}
    workers = 1

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "t.db")
        self.procs, self.ports = [], []
        self.before_start()
        for _ in range(self.workers):
            self.start()
        for port in self.ports:
            self.wait_for(port)

    def before_start(self):
        """Override to prepare the database file."""

    def start(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.log = open(os.path.join(self.tmp.name, "log.txt"), "a")
        self.addCleanup(self.log.close)
        self.procs.append(subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, stdout=self.log, stderr=self.log,
                                           env={**os.environ, "PORT": str(port), "DB": self.db, **self.env}))
        self.ports.append(port)

    def wait_for(self, port):
        for _ in range(200):
            try:
                return socket.create_connection(("127.0.0.1", port), 1).close()
            except OSError:
                time.sleep(0.05)
        self.fail("the app did not start: " + open(os.path.join(self.tmp.name, "log.txt")).read()[-1500:])

    def stop(self):
        for proc in self.procs:
            proc.kill()
            proc.wait()
        self.procs, self.ports = [], []

    def tearDown(self):
        self.stop()
        self.tmp.cleanup()

    def call(self, method, path, data=None, who="", key="", worker=0):
        con = http.client.HTTPConnection("127.0.0.1", self.ports[worker], timeout=40)
        headers = {"Content-Type": "application/json"}
        if who:
            headers["Cookie"] = who
        if key:
            headers["X-Api-Key"] = key
        con.request(method, path, json.dumps(data or {}) if method != "GET" else None, headers)
        res = con.getresponse()
        body = res.read().decode()
        self.headers = dict(res.getheaders())
        con.close()
        return res.status, json.loads(body) if self.headers.get("Content-Type") == "application/json" else body

    def login(self, name):
        self.call("GET", f"/dev/login?as={name}")
        return self.headers["Set-Cookie"].split(";")[0]

    def sql(self, query, *args):
        con = sqlite3.connect(self.db, timeout=20)
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute(query, args).fetchall()
            con.commit()
            return rows
        finally:
            con.close()

    def job(self, name):
        return subprocess.run([sys.executable, "app.py", name], cwd=ROOT, capture_output=True, text=True,
                              env={**os.environ, "DB": self.db, **self.env})
