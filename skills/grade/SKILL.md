---
name: grade
description: Grade the finished runs of a plugin comparison without knowing which tool made what — hidden tests, a bug hunt where every bug is proven by a script, and rubric scores from two graders with a hidden weak version among them. Spends real money. Use for /anu-plugin-bench:grade after /anu-plugin-bench:run.
disable-model-invocation: true
---

# Grade blind

`bench.py` below is `python3 "${CLAUDE_SKILL_DIR}/../../scripts/bench.py"`, run in the benchmark folder.

1. `bench.py score` runs the hidden tests on every run (free). For each failure read the test and the
   task text. A test that punishes a fair reading is wrong for every tool: fix it, lock with a reason,
   delete every `hidden.json` under `results/counted/` and score again.
2. Say what the grading may cost (the last line of `bench.py estimate`) and get a yes to an amount.
3. `bench.py grade --limit <USD>`, in the background. Per task and run, one session hunts for bugs and
   each grader scores every version under letters. Then every proof script is run again on every
   version. Only a script that proves its bug counts.
4. `NOT BLIND?` lines name files that give a tool away. Add them to `strip`, lock with a reason,
   delete `results/blind`, `results/blind-key.json` and `results/grading`, and grade again. That costs
   the grading a second time: ask first.
5. Read the scripts of the serious bugs yourself. A script can be wrong. Take a wrong one out of
   `results/bugs.json` and write in `PROTOCOL.md` which and why, whichever tool it helps.
6. Offer the blind pack for a person: `results/blind/*-person`, with `RUBRIC.md`. That person must
   not see `results/blind-key.json` or the report first. Do not open the key for them.

Next: /anu-plugin-bench:report.
