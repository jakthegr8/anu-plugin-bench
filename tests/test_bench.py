import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import bench  # noqa: E402


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "b"
        shutil.copytree(REPO / "tests/bench", self.root)

    def bench(self, *args, ok=True):
        env = {**os.environ, "PATH": f"{REPO / 'tests/fake'}{os.pathsep}{os.environ['PATH']}"}
        r = subprocess.run([sys.executable, str(REPO / "scripts/bench.py"), *args], cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def counted(self):
        return len(list((self.root / "results/counted").glob("*/*/*/run.json")))

    def edit(self, **changes):
        path = self.root / "bench.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))

    def test_whole_round(self):
        self.bench("check")
        self.bench("lock")
        self.bench("trial", "--limit", "2")
        self.assertIn("full round: about $2", self.bench("estimate"))
        self.assertIn("2 not started", self.bench("run", "--limit", "2", ok=False))  # $1 set aside, $0.50 spent each
        self.assertEqual(self.counted(), 2)
        self.bench("run", "--limit", "2")
        self.assertEqual(self.counted(), 4)
        self.assertIn("mine run 1: stated [1, 1] implied [1, 1]", self.bench("score"))
        self.assertIn("2 bugs proven, 2 reported but not proven", self.bench("grade", "--limit", "9"))
        out = self.bench("report")
        self.assertIn("mine is ahead of plain", out)
        text = (self.root / "REPORT.md").read_text()
        self.assertIn("Proven serious bugs: 0 against 2", text)
        self.assertIn("| Hidden tests, implied | 2 of 2 | 0 of 2 |", text)
        self.assertIn("Nothing unusual was found", text)
        for blind in (self.root / "results/blind").iterdir():
            self.assertFalse((blind / "K/docs").exists())

    def test_nothing_runs_on_changed_rules(self):
        self.assertIn("not locked", self.bench("trial", "--limit", "9", ok=False))
        self.bench("lock")
        (self.root / "RUBRIC.md").write_text("easier")
        self.assertIn("RUBRIC.md", self.bench("trial", "--limit", "9", ok=False))
        self.bench("lock", ok=False)
        self.bench("lock", "--reason", "typo")
        self.bench("trial", "--limit", "9")
        self.assertEqual(json.loads((self.root / "lock.json").read_text())["changes"][0]["reason"], "typo")

    def test_no_counted_run_without_a_trial(self):
        self.bench("lock")
        self.assertIn("no good trial", self.bench("run", "--limit", "9", ok=False))

    def test_check_finds_bad_setups(self):
        tools = json.loads((self.root / "bench.json").read_text())["tools"]
        self.edit(tools={"mine": tools["mine"]})
        self.assertIn("without a plugin", self.bench("check", ok=False))
        self.edit(tools=tools)
        shutil.copy(self.root / "tasks/adder/solution/add.py", self.root / "tasks/adder/control/add.py")
        self.assertIn("the control breaks no stated line", self.bench("check", ok=False))


class Verdict(unittest.TestCase):
    def judge(self, mine, other):
        """mine, other: {task: (first grader, second grader)}"""
        rows = [{"tool": t, "task": k, "grader": g, "points": p} for t, s in (("m", mine), ("o", other)) for k, both in s.items() for g, p in zip("ab", both)]
        return bench.verdict(rows, ["a", "b"], "m", "o", 5)

    def test_ahead_and_behind(self):
        a, b = {"x": (90, 90), "y": (90, 90)}, {"x": (80, 80), "y": (80, 80)}
        self.assertEqual((self.judge(a, b)["word"], self.judge(b, a)["word"]), ("ahead", "behind"))
        self.assertEqual(self.judge(a, b)["fragile"], [])

    def test_level_when_small_or_graders_disagree(self):
        self.assertEqual(self.judge({"x": (84, 84)}, {"x": (80, 80)})["word"], "level")
        self.assertEqual(self.judge({"x": (99, 79)}, {"x": (80, 80)})["word"], "level")

    def test_fragile_when_one_task_makes_the_lead(self):
        got = self.judge({"x": (100, 100), "y": (80, 80)}, {"x": (70, 70), "y": (80, 80)})
        self.assertEqual((got["word"], got["fragile"]), ("ahead", ["x"]))


class Purse(unittest.TestCase):
    def test_never_promises_more_than_the_limit(self):
        p = bench.Purse(10)
        self.assertEqual([p.take(6), p.take(6)], [True, False])
        p.give_back(4)
        self.assertTrue(p.take(6))


class Pkill(unittest.TestCase):
    def test_stops_only_processes_of_its_own_run(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            ours, other = (subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], cwd=d) for d in (a, b))
            self.addCleanup(other.wait)
            self.addCleanup(other.kill)
            subprocess.run([REPO / "scripts/bin/pkill", "-9", "-f", "."], env={**os.environ, "RUN_DIR": a})
            self.assertEqual(ours.wait(5), -9)
            self.assertIsNone(other.poll())


if __name__ == "__main__":
    unittest.main()
