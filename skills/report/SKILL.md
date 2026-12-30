---
name: report
description: Turn a graded plugin comparison into REPORT.md — who is ahead, level or behind, at what cost, how fragile the lead is, and what may and may not be claimed. Use for /anu-plugin-bench:report after /anu-plugin-bench:grade.
---

# Report the result

`bench.py` below is `python3 "${CLAUDE_SKILL_DIR}/../../scripts/bench.py"`, run in the benchmark folder.

1. `bench.py report` writes `REPORT.md` and `results/scores.json` from the data. The verdict follows
   the rule locked before the runs. Do not change its words, numbers or tables.
2. Read "Look at this first" and check each line in the files it names.
3. Write `CLAIMS.md`:
   - **You can say**, each with the number behind it, the number of runs and the cost.
   - **You cannot say**, above all what the user hoped for and the data does not show.
   - **What to improve in your plugin**: the bugs it left, the lowest rubric lines, where its cost went.
4. Tell the user the verdict in the first sentence. Level or behind is a full answer; say it as
   plainly as ahead.

Rules for claims:
- "Level" on quality at a higher cost means: do not claim better code.
- One run per task, or a lead smaller than the difference between two runs of one tool: never "proven".
- Name the rivals' versions and the date. They will change.

Publish, push or send nothing. If the user wants to share it, look for names, email addresses and
home folder paths in the files first; the transcripts are full of them, so leave those out.
