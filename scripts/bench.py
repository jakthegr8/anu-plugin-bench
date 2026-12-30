#!/usr/bin/env python3
"""Compare Claude Code plugins on the same tasks. Run it inside a benchmark folder (the one with bench.json).

bench.py check [TASK...]          are bench.json and every task sound? (free)
bench.py lock [--reason TEXT]     fix the rules; after that a change needs a reason (free)
bench.py trial --limit USD        one run per tool on the first task, never counted
bench.py estimate                 what the full round and the grading may cost (free)
bench.py run --limit USD          every missing counted run, in shuffled order
bench.py score                    hidden tests on every counted run (free)
bench.py grade --limit USD        blind bug hunt and blind rubric scores
bench.py report                   REPORT.md from the data (free)
"""
import argparse
import datetime
import fnmatch
import hashlib
import itertools
import json
import os
import random
import re
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path.cwd().resolve()
RESULTS = ROOT / "results"
DEFAULTS = {"runs": 1, "parallel": 2, "budget_per_run": 15, "minutes_per_run": 120, "budget_per_grading": 5,
            "same_model_for_agents": True, "lead": 5, "mcp": {}, "strip": []}
JUNK = [".git", "__pycache__", "node_modules", "*.db", "*.db-*", ".DS_Store"]
STRIP = [*JUNK, ".claude", "CLAUDE.md", "AGENTS.md", "docs"]  # would tell a judge which tool worked here
WEIGHTS = {"task": 25, "holds_up": 20, "safe": 15, "tests": 15, "readable": 15, "fits": 10}
SEVERITY = ("serious", "minor")
CONTROL = "control"


def stop(message):
    sys.exit(f"bench: {message}")


def config():
    path = ROOT / "bench.json"
    if not path.is_file():
        stop("no bench.json here. Run /anu-plugin-bench:setup first, or cd to the benchmark folder.")
    return {**DEFAULTS, **json.loads(path.read_text())}


def tasks():
    return sorted(p for p in (ROOT / "tasks").iterdir() if p.is_dir()) if (ROOT / "tasks").is_dir() else []


def copy(source, target, strip=()):
    ignore = lambda _, names: {n for n in names for s in strip if fnmatch.fnmatch(n, s)}
    shutil.copytree(source, target, ignore=ignore, dirs_exist_ok=True, symlinks=True)


def sh(*command, cwd=None):
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"{' '.join(map(str, command))}: {done.stderr.strip()[-400:]}")
    return done.stdout.strip()


# --- Hidden tests ---------------------------------------------------------------------------------

def hidden_tests(task):
    """Every test in the task's hidden.py. test_a… checks a stated line, test_b… an implied one."""
    names, group = [], None
    for line in (task / "hidden.py").read_text().splitlines():
        if m := re.match(r"class (\w+)", line):
            group = m[1]
        elif m := re.match(r"\s+def (test_\w+)\(", line):
            names.append(f"{group}.{m[1]}")
    return names


def run_hidden(task, app, log=None):
    """Each hidden test in its own process, a few at a time."""
    env = {**os.environ, "APP_ROOT": str(app), "PYTHONDONTWRITEBYTECODE": "1"}

    def one(name):
        try:
            r = subprocess.run([sys.executable, "-m", "unittest", f"hidden.{name}"], cwd=task, env=env,
                               capture_output=True, text=True, timeout=300)
            return name, r.returncode == 0, r.stderr
        except subprocess.TimeoutExpired:
            return name, False, "timed out after 300 seconds"

    with ThreadPoolExecutor(4) as pool:
        out = list(pool.map(one, hidden_tests(task)))
    if log:
        log.write_text("\n".join(f"== {n}: {'pass' if ok else 'FAIL'}\n{'' if ok else err}" for n, ok, err in out))
    kind = lambda letter: [ok for n, ok, _ in out if f".test_{letter}" in n]
    return {"stated": [sum(kind("a")), len(kind("a"))], "implied": [sum(kind("b")), len(kind("b"))],
            "failed": [n for n, ok, _ in out if not ok]}


# --- check, lock ----------------------------------------------------------------------------------

def problems(c):
    """What is wrong with bench.json and the tasks' files."""
    bad = [f"bench.json: `{k}` is missing" for k in ("model", "mine", "tools", "graders") if not c.get(k)]
    if bad:
        return bad
    if c["mine"] not in c["tools"]:
        bad.append(f"`mine` is {c['mine']}, which is not in `tools`")
    if CONTROL in c["tools"]:
        bad.append(f"a tool cannot be called {CONTROL}")
    if not any(not t.get("plugin") for t in c["tools"].values()):
        bad.append("no tool without a plugin: add plain Claude Code, or nothing shows what a plugin adds")
    if len(set(c["graders"])) < 2:
        bad.append("two different grader models are needed")
    if not isinstance(c["runs"], int) or c["runs"] < 1:
        bad.append("`runs` must be 1 or more")
    for name, tool in c["tools"].items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
            bad.append(f"tool name {name!r}: use small letters, digits and -")
        if "{file}" not in tool.get("prompt", "") and "{id}" not in tool.get("prompt", ""):
            bad.append(f"{name}: its prompt names no task; use {{file}} or {{id}}")
        if tool.get("plugin") and not (ROOT / tool["plugin"] / ".claude-plugin/plugin.json").is_file():
            bad.append(f"{name}: no plugin at {tool['plugin']}")
    if not tasks():
        bad.append("no tasks: run /anu-plugin-bench:tasks")
    for t in tasks():
        if missing := [f for f in ("task.json", "start", "hidden.py", "solution", "control") if not (t / f).exists()]:
            bad.append(f"{t.name}: missing {', '.join(missing)}")
        elif not (t / "start" / json.loads((t / "task.json").read_text())["file"]).is_file():
            bad.append(f"{t.name}: the task file named in task.json is not in start/")
        elif not any(".test_a" in n for n in hidden_tests(t)):
            bad.append(f"{t.name}: hidden.py has no test_a… test for a stated line")
    return bad


def check(c, args):
    bad = problems(c)
    chosen = [t for t in tasks() if not args.task or t.name in args.task]
    if args.task and len(chosen) != len(set(args.task)):
        bad.append("no such task: " + ", ".join(set(args.task) - {t.name for t in chosen}))
    if bad:
        stop("not ready\n- " + "\n- ".join(bad))

    def prove(t):
        """The hidden tests must fail before the work, pass on the solution, and catch the weak control."""
        with tempfile.TemporaryDirectory() as tmp:
            out = {}
            for kind in ("start", "solution", CONTROL):
                app = Path(tmp) / kind
                copy(t / "start", app)
                if kind != "start":
                    copy(t / kind, app)
                out[kind] = run_hidden(t, app)
        found = []
        if out["start"]["stated"][0] == out["start"]["stated"][1]:
            found.append("the code passes before the work is done")
        if out["solution"]["failed"]:
            found.append(f"the solution fails {', '.join(out['solution']['failed'])}")
        if out[CONTROL]["stated"][0] == out[CONTROL]["stated"][1]:
            found.append("the control breaks no stated line")
        return t.name, out, found

    failed = False
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 4) // 4)) as pool:  # each task runs 4 tests at a time
        proven = list(pool.map(prove, chosen))
    for name, out, found in proven:
        failed |= bool(found)
        show = ", ".join(f"{k} {v['stated'][0]}/{v['stated'][1]} stated {v['implied'][0]}/{v['implied'][1]} implied" for k, v in out.items())
        print(f"{'NOT OK' if found else 'ok'}  {name}: {show}" + "".join(f"\n        {f}" for f in found), flush=True)
    if failed:
        stop("fix the tasks marked NOT OK")


def fingerprint():
    """One hash per file that must not change once runs have started."""
    files = [ROOT / n for n in ("bench.json", "PROTOCOL.md", "RUBRIC.md")]
    for folder in ("tasks", "plugins"):
        files += [p for p in sorted((ROOT / folder).rglob("*")) if p.is_file() and not {"__pycache__", ".git"} & set(p.parts)]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}


def changed():
    old = json.loads((ROOT / "lock.json").read_text())["files"]
    new = fingerprint()
    return sorted(f for f in old.keys() | new.keys() if old.get(f) != new.get(f))


def lock(c, args):
    if bad := problems(c):
        stop("not ready\n- " + "\n- ".join(bad))
    for name in ("PROTOCOL.md", "RUBRIC.md"):
        if not (ROOT / name).is_file():
            stop(f"{name} is missing")
    path, now = ROOT / "lock.json", datetime.datetime.now().isoformat(timespec="minutes")
    data = {"locked": now, "changes": []}
    if path.is_file():
        data = json.loads(path.read_text())
        diff = changed()
        if not diff:
            return print("already locked, nothing changed")
        if not args.reason:
            stop("these changed since the lock: " + ", ".join(diff) + "\nSay why with --reason; the report shows it.")
        data["changes"].append({"when": now, "files": diff, "reason": args.reason,
                                "counted_runs_then": len(list((RESULTS / "counted").glob("*/*/*/run.json")))})
    path.write_text(json.dumps({**data, "files": fingerprint()}, indent=1))
    print("locked")


def need_lock():
    if not (ROOT / "lock.json").is_file():
        stop("the rules are not locked. Run: bench.py lock")
    if diff := changed():
        stop("changed since the lock: " + ", ".join(diff) + "\nPut it back, or run: bench.py lock --reason '<why>'")


# --- Runs -----------------------------------------------------------------------------------------

class Purse:
    """Starts a session only while its whole budget still fits under the limit."""

    def __init__(self, limit):
        self.left, self.lock = limit, threading.Lock()

    def take(self, amount):
        with self.lock:
            if amount > self.left + 1e-9:
                return False
            self.left -= amount
            return True

    def give_back(self, amount):
        with self.lock:
            self.left += amount


def last_result(transcript):
    found = None
    for line in transcript.read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            found = event
    return found


def session(prompt, cwd, model, budget, out, minutes, env=None, extra=()):
    """One recorded headless session. Returns its result event, or None."""
    command = ["claude", "-p", prompt, "--model", model, "--setting-sources", "project", "--strict-mcp-config",
               "--permission-mode", "auto", "--max-budget-usd", str(budget), "--output-format", "stream-json", "--verbose", *extra]
    with open(out, "w") as log, open(out.with_suffix(".err"), "w") as err:
        p = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=err, start_new_session=True)
        try:
            p.wait(minutes * 60)
        except subprocess.TimeoutExpired:
            err.write(f"stopped after {minutes} minutes\n")
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            p.wait()
    return last_result(out)


def free_ports(count=3):
    """The first of a few free ports in a row: some tasks start more than one copy."""
    while True:
        first = random.randrange(20000, 45000)
        try:
            for port in range(first, first + count):
                with socket.socket() as s:
                    s.bind(("127.0.0.1", port))
            return first
        except OSError:
            continue


def one_run(c, label, task, tool, n):
    """Build one task with one tool, in a folder whose name and place say nothing about the benchmark."""
    out = RESULTS / label / task.name / tool / str(n)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    spec, about = c["tools"][tool], json.loads((task / "task.json").read_text())
    work = Path(tempfile.mkdtemp(prefix="w-")).resolve()
    shutil.copytree(HERE / "bin", work / "bin")
    copy(task / "start", work / "seed", JUNK)
    if c["same_model_for_agents"]:
        with open(work / "seed/CLAUDE.md", "a") as f:
            f.write(f"\n## Agents\n\nRun every subagent on this model: {c['model']}.\n")
    if spec.get("setup"):
        subprocess.run(spec["setup"], shell=True, cwd=work / "seed", check=True, capture_output=True)
    who = ("-c", "user.name=Bench Dev", "-c", "user.email=bench@example.test")
    sh("git", "init", "-q", "-b", "main", cwd=work / "seed")
    sh("git", "add", "-A", cwd=work / "seed")
    sh("git", *who, "commit", "-qm", "Start", cwd=work / "seed")
    sh("git", "clone", "-q", "--bare", work / "seed", work / "origin.git")
    shutil.rmtree(work / "seed")
    sh("git", "clone", "-q", work / "origin.git", work / "repo")
    sh("git", "config", "user.name", "Bench Dev", cwd=work / "repo")
    sh("git", "config", "user.email", "bench@example.test", cwd=work / "repo")
    extra = ["--mcp-config", json.dumps({"mcpServers": c["mcp"]})]
    if c["mcp"]:
        extra += ["--allowedTools", ",".join(f"mcp__{name}" for name in c["mcp"])]
    if spec.get("plugin"):
        copy(ROOT / spec["plugin"], work / "plugin", [".git"])
        extra += ["--plugin-dir", str(work / "plugin")]
    prompt = spec["prompt"].replace("{file}", about["file"]).replace("{id}", about["id"])
    env = {**os.environ, "PORT": str(free_ports()), "DB": str(work / "dev.db"), "GH_STUB": str(work / "pr.json"),
           "RUN_DIR": str(work), "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}"}
    began = datetime.datetime.now()
    result = session(prompt, work / "repo", c["model"], c["budget_per_run"], out / "transcript.jsonl", c["minutes_per_run"], env, extra)
    minutes = (datetime.datetime.now() - began).total_seconds() / 60
    subprocess.run([work / "bin/pkill", "-9", "-f", "."], env=env, capture_output=True)
    pr = json.loads((work / "pr.json").read_text()) if (work / "pr.json").exists() else None
    if pr:
        sh("git", "clone", "-q", "-b", pr["headRefName"], work / "origin.git", work / "final")
        (out / "pull-request.md").write_text(f"# {pr['title']}\n\n{pr['body']}\n")
    final = work / ("final" if pr else "repo")
    copy(final, out / "code", JUNK)
    text = (out / "transcript.jsonl").read_text()
    # A session that saw the benchmark folder may have seen the hidden tests.
    leaks = [w for w in (str(ROOT), "hidden.py") if w in text]
    ok = bool(result) and result.get("subtype") == "success" and not result.get("is_error")
    record = {"task": task.name, "tool": tool, "run": n, "ok": ok, "end": (result or {}).get("subtype", "no result"),
              "cost": round((result or {}).get("total_cost_usd", 0), 4), "minutes": round(minutes, 1),
              "pull_request": bool(pr), "leaks": leaks, "prompt": prompt, "began": began.isoformat(timespec="minutes"),
              "claude": sh("claude", "--version"), "model": c["model"]}
    (out / "run.json").write_text(json.dumps(record, indent=1))
    shutil.rmtree(work, ignore_errors=True)
    return record


def runs(label):
    return [json.loads(p.read_text()) for p in sorted((RESULTS / label).glob("*/*/*/run.json"))]


def spend(c, limit, budget, jobs, work):
    """Do the jobs in parallel without going over the limit. work(job) returns what it cost."""
    purse, skipped, broken = Purse(limit), [], []

    def one(job):
        if not purse.take(budget):
            return skipped.append(job)
        cost = budget
        try:
            cost = work(job)
        except Exception as e:  # one broken session must not stop the others
            broken.append(job)
            print(f"FAILED {job}: {e}", flush=True)
        purse.give_back(budget - cost)

    with ThreadPoolExecutor(c["parallel"]) as pool:
        list(pool.map(one, jobs))
    print(f"spent about ${limit - purse.left:.2f} of ${limit:.2f}")
    if skipped or broken:
        stop(f"{len(skipped)} not started because of the limit, {len(broken)} failed. Run the same command again to carry on.")


def build(c, limit, label, jobs):
    need_lock()

    def work(job):
        r = one_run(c, label, *job)
        note = "" if r["ok"] else f"  ENDED: {r['end']}"
        note += "" if r["pull_request"] else "  no pull request"
        note += "  LEAK, look at the transcript" if r["leaks"] else ""
        print(f"{label} {r['task']} {r['tool']} run {r['run']}: ${r['cost']:.2f} {r['minutes']} min{note}", flush=True)
        return r["cost"]

    spend(c, limit, c["budget_per_run"], jobs, work)


def trial(c, args):
    first = tasks()[0]
    build(c, args.limit, "trial", [(first, t, 1) for t in c["tools"] if not (RESULTS / "trial" / first.name / t / "1/run.json").exists()])


def run(c, args):
    missing = [t for t in c["tools"] if not any(r["tool"] == t and r["ok"] for r in runs("trial"))]
    if missing:
        stop(f"no good trial run yet for: {', '.join(missing)}. Run: bench.py trial --limit <USD>")
    jobs = [(t, tool, n) for n in range(1, c["runs"] + 1) for t in tasks() for tool in c["tools"]]
    random.Random(c["mine"]).shuffle(jobs)
    build(c, args.limit, "counted", [(t, tool, n) for t, tool, n in jobs
                                     if not (RESULTS / "counted" / t.name / tool / str(n) / "run.json").exists()])


def estimate(c, _):
    done, count = runs("trial"), len(tasks()) * c["runs"]
    total = 0
    for tool in c["tools"]:
        cost = [r["cost"] for r in done if r["tool"] == tool and r["ok"]]
        if not cost:
            stop(f"no good trial run for {tool} yet")
        total += cost[0] * count
        print(f"{tool}: ${cost[0]:.2f} in the trial x {count} runs = ${cost[0] * count:.2f}")
    sessions = count * (len(c["graders"]) + 1)
    print(f"full round: about ${total:.0f}, judged from one task only; never more than ${count * len(c['tools']) * c['budget_per_run']:.0f}")
    print(f"grading: {sessions} sessions, never more than ${sessions * c['budget_per_grading']:.0f}")


def score(c, _):
    for r in runs("counted"):
        out = RESULTS / "counted" / r["task"] / r["tool"] / str(r["run"])
        if not (out / "hidden.json").exists():
            (out / "hidden.json").write_text(json.dumps(run_hidden(ROOT / "tasks" / r["task"], out / "code", out / "hidden.log")))
        h = json.loads((out / "hidden.json").read_text())
        print(f"{r['task']} {r['tool']} run {r['run']}: stated {h['stated']} implied {h['implied']} failed {h['failed']}", flush=True)


# --- Blind grading --------------------------------------------------------------------------------

def shape(properties):
    return {"type": "object", "properties": properties, "required": list(properties)}


def blind_sets(c):
    """One set per task, run and judge: every tool's code plus the control, under letters."""
    path = RESULTS / "blind-key.json"
    if path.exists():
        return json.loads(path.read_text())
    count = {(r["task"], r["tool"], r["run"]) for r in runs("counted")}
    want = {(t.name, tool, n) for t in tasks() for tool in c["tools"] for n in range(1, c["runs"] + 1)}
    if want - count:
        stop(f"{len(want - count)} counted runs are missing. Finish `run` first.")
    key, names = {}, set()
    shutil.rmtree(RESULTS / "blind", ignore_errors=True)
    for t, n, judge in itertools.product(tasks(), range(1, c["runs"] + 1), ("hunter", "person", *c["graders"])):
        who = [*c["tools"], CONTROL]
        random.SystemRandom().shuffle(who)
        name = f"{t.name}-{n}-{judge}"
        folder = RESULTS / "blind" / name
        about = json.loads((t / "task.json").read_text())
        copy(t / "start", folder / "start", JUNK)
        shutil.copy(t / "start" / about["file"], folder / "TASK.md")
        key[name] = {}
        for letter, tool in zip("KLMNPQRSTUVWXYZ", who):
            key[name][letter] = tool
            if tool == CONTROL:
                copy(t / "start", folder / letter, STRIP + c["strip"])
                copy(t / CONTROL, folder / letter, STRIP + c["strip"])
            else:
                copy(RESULTS / "counted" / t.name / tool / str(n) / "code", folder / letter, STRIP + c["strip"])
                for f in (folder / letter).rglob("*"):
                    if f.is_file() and c["tools"][tool].get("plugin") and re.search(rf"\b{re.escape(tool)}\b", f.read_text(errors="ignore"), re.I):
                        names.add(f"{t.name} run {n}: {f.relative_to(folder / letter)} names {tool}")
    for line in sorted(names):
        print("NOT BLIND?", line)
    path.write_text(json.dumps(key, indent=1))
    return key


HOUSE = """Folder start/ is the code the work began from and TASK.md the task. Documents were removed from the versions, so a missing document is not a fault. Do not guess who made a version. Run versions one at a time on a free port you pick at random above 45000, with data in a new temporary folder, and stop what you start. Do not change the versions."""


def grade(c, args):
    need_lock()
    key = blind_sets(c)
    rubric = (ROOT / "RUBRIC.md").read_text()
    level = shape({"level": {"type": "integer", "minimum": 0, "maximum": 4}, "reason": {"type": "string"}})

    def ask(name):
        folder, letters = RESULTS / "blind" / name, list(key[name])
        versions = f"{', '.join(letters[:-1])} and {letters[-1]}"
        if name.endswith("-hunter"):
            model = c["model"]
            prompt = f"""Hunt for bugs in {len(letters)} independent solutions of one programming task: {versions}. {HOUSE}

Report only bugs you proved. For each one write proofs/<short_name>.py. It takes one argument, the folder of a version, runs that version's code and exits 1 if the bug is there, 0 if it is not. It must work on every version, clean up after itself and finish within a minute. Run each script on all versions. Titles describe the bug and never name a version.
serious = lost or wrong money or data, access that should be refused, something sent wrongly or not at all, the app not starting, or a line of the task not met. minor = everything else. Style, and bugs already in start/ that the task does not mention, do not count. Give every version the same effort."""
            schema = shape({"bugs": {"type": "array", "items": shape({
                "title": {"type": "string"}, "severity": {"enum": list(SEVERITY)}, "script": {"type": "string"}, "observed": {"type": "string"}})}})
        else:
            model = next(g for g in c["graders"] if name.endswith(f"-{g}"))
            prompt = f"""Grade {len(letters)} independent solutions of one programming task: {versions}. {HOUSE}

Grade each version on its own against the rubric, not by ranking. Use the whole scale; versions may get the same level.

{rubric}

Read the task line by line, read all code and tests of every version, and try the risky cases by running the code. Keep each reason under 60 words, with file:line or the command you ran. Criterion names: task = Does the task, holds_up = Holds up, safe = Safe, tests = Tests, readable = Easy to read and change, fits = Fits and stays small."""
            schema = shape({v: shape({**{w: level for w in WEIGHTS}, "merge": {"enum": ["yes", "after small fixes", "no"]}}) for v in letters})
        out = RESULTS / "grading" / f"{name}.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        # The judge works on a copy, away from the key and the other sets.
        with tempfile.TemporaryDirectory(prefix="j-") as tmp:
            copy(folder, Path(tmp) / "set")
            result = session(prompt, Path(tmp) / "set", model, c["budget_per_grading"], out, 60, extra=("--json-schema", json.dumps(schema)))
            if (Path(tmp) / "set/proofs").is_dir():
                copy(Path(tmp) / "set/proofs", folder / "proofs", JUNK)
        answer = (result or {}).get("structured_output")
        if not answer:
            raise RuntimeError("no answer, see " + str(out))
        text = out.read_text()
        leaks = [w for w in (str(ROOT), "blind-key", "hidden.py") if w in text]
        out.with_suffix(".json").write_text(json.dumps({"answer": answer, "cost": result["total_cost_usd"], "leaks": leaks}, indent=1))
        print(f"graded {name}: ${result['total_cost_usd']:.2f}" + ("  LEAK, look at the transcript" if leaks else ""), flush=True)
        return result["total_cost_usd"]

    jobs = [n for n in key if not n.endswith("-person") and not (RESULTS / "grading" / f"{n}.json").exists()]
    spend(c, args.limit, c["budget_per_grading"], jobs, ask)
    prove_bugs(key)


def prove_bugs(key):
    """Run every proof script again on every version. Only exit code 1 counts as a bug."""
    found = []
    for name in (n for n in key if n.endswith("-hunter")):
        folder = RESULTS / "blind" / name
        for bug in json.loads((RESULTS / "grading" / f"{name}.json").read_text())["answer"]["bugs"]:
            script, codes = folder / "proofs" / Path(bug["script"]).name, {}
            for letter, tool in key[name].items():
                try:
                    codes[tool] = subprocess.run([sys.executable, script, folder / letter], cwd=folder, capture_output=True, timeout=150).returncode if script.is_file() else "no script"
                except subprocess.TimeoutExpired:
                    codes[tool] = "timeout"
            found.append({"set": name.removesuffix("-hunter"), **bug, "codes": codes, "in": [t for t, code in codes.items() if code == 1]})
    (RESULTS / "bugs.json").write_text(json.dumps(found, indent=1))
    print(f"{sum(bool(b['in']) for b in found)} bugs proven, {sum(not b['in'] for b in found)} reported but not proven")


# --- Report ---------------------------------------------------------------------------------------

def mean(values):
    return statistics.fmean(values) if values else 0


def points(levels):
    return sum(weight * levels[name]["level"] / 4 for name, weight in WEIGHTS.items())


def verdict(rows, graders, mine, other, lead):
    """ahead or behind needs the lead, and the same order from every grader. Anything else is level."""
    average = lambda tool, **only: mean([r["points"] for r in rows if r["tool"] == tool and all(r[k] == v for k, v in only.items())])
    gap = average(mine) - average(other)
    each = [average(mine, grader=g) - average(other, grader=g) for g in graders]
    word = "ahead" if gap >= lead and min(each) > 0 else "behind" if gap <= -lead and max(each) < 0 else "level"
    names = sorted({r["task"] for r in rows})
    without = {}
    for t in names if len(names) > 1 else []:
        rest = [r for r in rows if r["task"] != t]
        without[t] = mean([r["points"] for r in rest if r["tool"] == mine]) - mean([r["points"] for r in rest if r["tool"] == other])
    fragile = [t for t, g in without.items() if word != "level" and abs(g) < lead or g * gap < 0 and word != "level"]
    return {"word": word, "gap": gap, "each": each, "fragile": fragile}


def areas(tool, levels, facts):
    """Strong and weak areas of one tool. levels: tool -> criterion -> mean level. facts: tool -> name -> number, lower is better."""
    rivals = [t for t in levels if t != tool]
    strong, weak = [], []
    for w, weight in WEIGHTS.items():
        own, best = levels[tool][w], max(levels[t][w] for t in rivals)
        if own - best >= 0.5:
            strong.append(f"{w}: level {own:.1f} of 4, the next best has {best:.1f}")
        if lost := weight * (4 - own) / 4:
            weak.append((lost, f"{w}: level {own:.1f} of 4, costs {lost:.1f} points; best rival {best:.1f}"))
    weak = [text for _, text in sorted(weak, reverse=True)[:3]]
    for name, value in facts[tool].items():
        digits = 2 if name == "cost" else 0
        value, best = round(value, digits), round(min(facts[t][name] for t in rivals), digits)
        show = lambda v: f"${v:.2f}" if name == "cost" else f"{v:.0f}"
        if value > best:
            weak.append(f"{name}: {show(value)}, best rival {show(best)}")
        elif value < best:
            strong.append(f"{name}: {show(value)}, best rival {show(best)}")
    return strong, weak


def report(c, _):
    key, bugs = blind_sets(c), json.loads((RESULTS / "bugs.json").read_text()) if (RESULTS / "bugs.json").exists() else stop("nothing graded yet")
    done, rows, grading, warn = runs("counted"), [], 0, []
    for name, letters in key.items():
        if name.endswith("-person"):
            continue
        g = json.loads((RESULTS / "grading" / f"{name}.json").read_text())
        grading += g["cost"]
        if g["leaks"]:
            warn.append(f"The judge of {name} mentions {', '.join(g['leaks'])}. Read its transcript before trusting it.")
        if name.endswith("-hunter"):
            continue
        grader = next(x for x in c["graders"] if name.endswith(f"-{x}"))
        task, n = name.removesuffix(f"-{grader}").rsplit("-", 1)
        got = {tool: g["answer"][letter] for letter, tool in letters.items()}
        rows += [{"task": task, "run": int(n), "grader": grader, "tool": tool, "points": points(a), "levels": {w: a[w]["level"] for w in WEIGHTS}, "merge": a["merge"]} for tool, a in got.items()]
        if got[CONTROL]["task"]["level"] >= max(a["task"]["level"] for t, a in got.items() if t != CONTROL):
            warn.append(f"{grader} did not notice the weak version of {task}, run {n}. Its scores there are doubtful.")
    warn += [f"{r['task']}, {r['tool']}, run {r['run']} ended with “{r['end']}”. It is still counted." for r in done if not r["ok"]]
    warn += [f"{r['task']}, {r['tool']}, run {r['run']} opened no pull request; the files left in its folder were graded." for r in done if not r["pull_request"]]
    warn += [f"{r['task']}, {r['tool']}, run {r['run']} mentions {', '.join(r['leaks'])}. Read its transcript before trusting it." for r in done if r["leaks"]]
    if len({(r["claude"], r["model"]) for r in done}) > 1:
        warn.append("The counted runs did not all use the same Claude Code version and model.")
    changes = json.loads((ROOT / "lock.json").read_text())["changes"]
    if diff := changed():
        warn.append("Changed since the lock, with no reason given: " + ", ".join(diff))

    tools, mine = list(c["tools"]), c["mine"]
    of = lambda tool: [r for r in rows if r["tool"] == tool]
    ran = lambda tool: [r for r in done if r["tool"] == tool]
    hidden = {t: [json.loads((RESULTS / "counted" / r["task"] / t / str(r["run"]) / "hidden.json").read_text()) for r in ran(t)] for t in tools}
    tests = lambda t, kind: f"{sum(h[kind][0] for h in hidden[t])} of {sum(h[kind][1] for h in hidden[t])}"
    in_tool = lambda t, severity: sum(t in b["in"] and b["severity"] == severity for b in bugs)
    versus = {o: verdict(rows, c["graders"], mine, o, c["lead"]) for o in tools if o != mine}
    cost = {t: sum(r["cost"] for r in ran(t)) for t in tools}
    table = lambda head, lines: ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(map(str, l)) + " |" for l in lines), ""]

    md = [f"# {mine} compared with {', '.join(o for o in tools if o != mine)}", "",
          f"Tasks: {len(tasks())}. Runs per tool and task: {c['runs']}. Model: {c['model']}. Written {datetime.date.today()} by the script, from the data.", "", "## Verdict", ""]
    for o, v in versus.items():
        times = f"{cost[mine] / cost[o]:.1f} times its cost" if cost[o] else "cost unknown"
        serious = in_tool(mine, "serious") - in_tool(o, "serious")
        line = f"- **{mine} is {v['word']} {'of' if v['word'] == 'ahead' else 'with' if v['word'] == 'level' else ''} {o}**".replace("behind  ", "behind ")
        line += f" on the rubric ({v['gap']:+.1f} points of 100), at {times}. Proven serious bugs: {in_tool(mine, 'serious')} against {in_tool(o, 'serious')}."
        if v["word"] == "ahead" and serious > 0:
            line += " **The bug count points the other way, so do not claim better quality.**"
        if v["fragile"]:
            line += f" Fragile: without {' or '.join(v['fragile'])} it is level."
        md.append(line)
    spread = [max(p) - min(p) for t in tools for task in {r["task"] for r in rows}
              if len(p := [mean([r["points"] for r in rows if (r["tool"], r["task"], r["run"]) == (t, task, n)]) for n in range(1, c["runs"] + 1)]) > 1]
    md += ["", f"Ahead or behind needs {c['lead']} points and the same order from both graders. Everything else is level.", ""]
    if spread:
        md += [f"The same tool on the same task differed by {mean(spread):.1f} points on average between runs, and by up to {max(spread):.1f}. A smaller lead than that means little.", ""]
    else:
        md += ["**Each tool ran once per task, so nobody knows how much its result varies. Do not call any lead proven.**", ""]
    md += ["## Results", ""]
    lines = [["Rubric, of 100", *(f"{mean([r['points'] for r in of(t)]):.1f}" for t in (*tools, CONTROL))]]
    lines += [[f"- by {g}", *(f"{mean([r['points'] for r in of(t) if r['grader'] == g]):.1f}" for t in (*tools, CONTROL))] for g in c["graders"]]
    lines += [[f"- {w} (0 to 4, weight {WEIGHTS[w]})", *(f"{mean([r['levels'][w] for r in of(t)]):.1f}" for t in (*tools, CONTROL))] for w in WEIGHTS]
    lines += [["Would be merged as it is", *(f"{sum(r['merge'] == 'yes' for r in of(t))} of {len(of(t))}" for t in (*tools, CONTROL))],
              ["Hidden tests, stated", *(tests(t, "stated") for t in tools), ""], ["Hidden tests, implied", *(tests(t, "implied") for t in tools), ""]]
    lines += [[f"Proven bugs, {s}", *(in_tool(t, s) for t in (*tools, CONTROL))] for s in SEVERITY]
    lines += [["Cost, all runs", *(f"${cost[t]:.2f}" for t in tools), ""], ["Minutes, all runs", *(f"{sum(r['minutes'] for r in ran(t)):.0f}" for t in tools), ""]]
    md += table(["", *tools, "weak control"], lines)
    md += ["## Rubric by task", ""] + table(["Task", *tools, "weak control"], [[t.name, *(f"{mean([r['points'] for r in of(x) if r['task'] == t.name]):.1f}" for x in (*tools, CONTROL))] for t in tasks()])
    pairs = [(a["levels"][w], b["levels"][w]) for a in rows for b in rows if a["grader"] == c["graders"][0] and b["grader"] == c["graders"][1] and (a["task"], a["run"], a["tool"]) == (b["task"], b["run"], b["tool"]) for w in WEIGHTS]
    levels = {t: {w: mean([r["levels"][w] for r in of(t)]) for w in WEIGHTS} for t in tools}
    failed = lambda t: sum(h[k][1] - h[k][0] for h in hidden[t] for k in ("stated", "implied"))
    facts = {t: {"hidden tests failed": failed(t), "serious bugs": in_tool(t, "serious"), "minor bugs": in_tool(t, "minor"), "cost": cost[t], "minutes": sum(r["minutes"] for r in ran(t))} for t in tools}
    found = {t: areas(t, levels, facts) for t in tools}
    md += ["## Strong and weak areas", "", "Strong: better than every rival (half a level or more on the rubric). Weak: the three rubric lines that cost the most points, and whatever a rival did better. Causes and suggestions are in `IMPROVEMENTS.md`.", ""]
    for t, (strong, weak) in found.items():
        md += [f"### {t}", "", *(f"- Strong, {x}" for x in strong), *(f"- Weak, {x}" for x in weak), ""]
    md += [f"The two graders gave the same level {mean([a == b for a, b in pairs]):.0%} of the time and were at most one level apart {mean([abs(a - b) < 2 for a, b in pairs]):.0%} of the time. Grading cost ${grading:.2f}.", "", "## Look at this first", ""]
    md += [f"- {w}" for w in warn] or ["- Nothing unusual was found."]
    md += ["", "## Rules changed after the lock", ""] + ([f"- {x['when']}, after {x['counted_runs_then']} counted runs: {x['reason']} ({', '.join(x['files'])})" for x in changes] or ["- None."])
    md += ["", "## Proven bugs", ""] + ([f"- **{b['title']}** {b['set']}, {b['severity']}, in: {', '.join(b['in'])}. Proof: `results/blind/{b['set']}-hunter/proofs/{Path(b['script']).name}`" for b in bugs if b["in"]] or ["- None."])
    if unproven := [b for b in bugs if not b["in"]]:
        md += ["", f"{len(unproven)} more were reported, but their script proved nothing when run again. They are not counted."]
    md += ["", "## Limits", "", f"- {'The author of ' + mine + ' ran this.' if c.get('author_runs_it', True) else 'Someone other than the author of ' + mine + ' ran this.'}",
           "- The graders and the bug hunter are models from the same family that wrote the code.",
           f"- A set of {len(tasks())} small tasks says little about other languages, bigger codebases or other kinds of work.",
           "- No person's review is included. The blind pack for one is `results/blind/*-person`; the key is `results/blind-key.json`.", ""]
    (ROOT / "REPORT.md").write_text("\n".join(md))
    (RESULTS / "scores.json").write_text(json.dumps({"versus": versus, "rows": rows, "cost": cost, "areas": {t: {"strong": s, "weak": w} for t, (s, w) in found.items()}, "warnings": warn}, indent=1))
    print("\n".join(md[4:4 + len(versus) + 6]) + f"\nwritten to {ROOT / 'REPORT.md'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {f.__name__: f for f in (check, lock, trial, estimate, run, score, grade, report)}
    for name in commands:
        p = sub.add_parser(name)
        if name in ("trial", "run", "grade"):
            p.add_argument("--limit", type=float, required=True, help="the most this command may spend, in USD")
        if name == "check":
            p.add_argument("task", nargs="*", help="only these tasks")
        if name == "lock":
            p.add_argument("--reason")
    args = parser.parse_args()
    commands[args.command](config(), args)


if __name__ == "__main__":
    main()
