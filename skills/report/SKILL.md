---
name: report
description: Turn a graded plugin comparison into REPORT.md — who is ahead, level or behind, at what cost, how fragile the lead is, where each plugin is weak and how to improve it, and what may and may not be claimed. Use for /anu-plugin-bench:report after /anu-plugin-bench:grade.
---

# Report the result

`bench.py` below is `python3 "${CLAUDE_SKILL_DIR}/../../scripts/bench.py"`, run in the benchmark folder.

1. `bench.py report` writes `REPORT.md` and `results/scores.json` from the data. The verdict follows
   the rule locked before the runs. Do not change its words, numbers or tables.
2. Read "Look at this first" and check each line in the files it names.
3. Write `CLAIMS.md`:
   - **You can say**, each with the number behind it, the number of runs and the cost.
   - **You cannot say**, above all what the user hoped for and the data does not show.
4. Write `IMPROVEMENTS.md`, one section per plugin, the user's own first. Plain Claude Code gets none.
   Start from "Strong and weak areas" in `REPORT.md`. Then look for the cause in the graders' reasons
   (`results/grading/*.json`; `results/blind-key.json` says which letter is which tool), the proof
   scripts, the transcripts and the plugin's own files.
   - **Strong areas**: what to keep, with the number.
   - **Weak areas**: a table, most important first, with these columns:
     - **Weak area** and **Evidence**: the number, and the task and run it was seen in.
     - **Cause**: the skill, agent or step behind it, as file:line. Write "likely" unless the transcript
       shows it, and "not found" when nothing does. Never guess.
     - **Suggestion**: one change to the plugin, small enough to test alone.
     - **Priority**: high = a serious bug, a stated line not met, or seen in most runs; medium = seen
       more than once, or it only costs time or money; low = the rest.
     - **Test again**: the task or eval case that would show the change worked.
   A weak area seen in one run is a lead to follow, not a finding; say so. Never suggest a change that
   only fits these tasks or their hidden tests.
5. Tell the user the verdict in the first sentence, then the first weak area of their plugin. Level or behind is a full answer; say it as
   plainly as ahead.

Rules for claims:
- "Level" on quality at a higher cost means: do not claim better code.
- One run per task, or a lead smaller than the difference between two runs of one tool: never "proven".
- Name the rivals' versions and the date. They will change.

Publish, push or send nothing. If the user wants to share it, look for names, email addresses and
home folder paths in the files first; the transcripts are full of them, so leave those out.
