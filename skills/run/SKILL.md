---
name: run
description: Run the plugin comparison — lock the rules, do one trial run per tool, show what the full round may cost, wait for a yes, then run every tool on every task in isolation and record everything. Spends real money. Use for /anu-plugin-bench:run after /anu-plugin-bench:tasks.
disable-model-invocation: true
---

# Run the comparison

`bench.py` below is `python3 "${CLAUDE_SKILL_DIR}/../../scripts/bench.py"`, run in the benchmark
folder. Start the long commands in the background; they can take hours. Every command carries on
where it stopped, so after a break run it again.

1. **Lock.** `bench.py check`, then `bench.py lock`. From here a change to the rules, tasks or
   plugins stops every run until it is locked again with `--reason`, and the report lists it. Never
   edit `lock.json`.
2. **Trial.** Ask first: one run per tool on the first task, at most `budget_per_run` each. Then
   `bench.py trial --limit <that sum>`. A trial never counts.
3. **Look at each trial.** Read the end of `results/trial/<task>/<tool>/1/transcript.jsonl` and the
   code. Did the plugin's own commands really start? Did it stop at a question? Is there a pull
   request? Fix the prompt or setup in `bench.json`, lock with a reason, delete that trial's folder and
   repeat it. A rival that failed because of our setup is our mistake, not its result.
4. **Too easy?** `plain` passes every hidden test in the trial → say so. The tasks may be made harder
   once, before any counted run. Never choose changes from what a tool got wrong.
5. **The bill.** `bench.py estimate`. Show the user the expected and the highest cost, and the
   time. Wait for a clear yes to an amount. That amount is `--limit`, never more.
6. **Run.** `bench.py run --limit <USD>`. A new session starts only while its whole budget still fits
   under the limit, so the limit must be at least `budget_per_run`.
7. **Check.** `LEAK` on a run → read the transcript: did it see the hidden tests? If so the run is
   void. Only a run stopped by something outside the tool (usage limit, network, the computer) may
   be repeated: move its folder to `results/void/` and add the reason to `PROTOCOL.md`. A bad
   result is a result. Never repeat it.

Say how many runs finished, what they cost and what was odd. Do not name a winner yet.
Next: /anu-plugin-bench:grade.
