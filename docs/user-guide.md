# User guide

From a plugin and a question ("is it better than the others?") to an answer you can defend.

- [Before you start](#before-you-start)
- [Install](#install)
- [1. Set up](#1-set-up)
- [2. Make the tasks](#2-make-the-tasks)
- [3. Run](#3-run)
- [4. Grade](#4-grade)
- [5. Report](#5-report)
- [Reading the result](#reading-the-result)
- [bench.json, key by key](#benchjson-key-by-key)
- [The files in a benchmark folder](#the-files-in-a-benchmark-folder)
- [Problems and fixes](#problems-and-fixes)

## Before you start

You need:
- Claude Code, signed in
- macOS or Linux, with Python 3.9 or newer, `git` and `lsof`
- `jq`, if a compared plugin uses `gh --jq`
- a plugin that ends in code; others cannot be compared yet
- money for the runs

**Safety.** The compared plugins run on your computer with your rights, in auto mode, with nobody
watching. They are not in a sandbox. Compare only plugins you have read and trust.

**Cost.** One run is one tool building one task. In an earlier comparison on Opus a run cost about $1
with plain Claude Code and $4 to $7 with a plugin. The number of runs is tools × tasks × repeats:

| Round | Runs | Rough cost before grading |
|---|---|---|
| 3 tools, 5 tasks, once | 15 | $60 |
| 3 tools, 5 tasks, three times | 45 | $180 |

Your own figures come from the trial runs, before you agree to the full round.

## Install

In a terminal:

```
claude plugin marketplace add jakthegr8/anu-plugin-bench
claude plugin install anu-plugin-bench@anu-plugin-bench
```

Or from a copy on disk, for one session: `claude --plugin-dir /path/to/anu-plugin-bench`.

Then make a new, empty folder, start `claude` in it, and type the commands below in order. All of them
carry on where they stopped, so you can close the session and come back.

## 1. Set up

```
/anu-plugin-bench:setup ~/code/my-plugin
```

Claude asks what your plugin does, which rivals to use, and how much you want to spend. It asks before
it downloads a rival, and shows you how each tool will be started. Check two things:

- **Is every rival started the way its own documentation says?** A bad start makes a rival look weak.
- **Do you agree with "What counts as better" in `PROTOCOL.md`?** It is locked before the first run.

Plain Claude Code always takes part. It shows whether a plugin adds anything at all.

You get `bench.json`, `PROTOCOL.md`, `RUBRIC.md` and `plugins/`.

## 2. Make the tasks

```
/anu-plugin-bench:tasks           your own tasks
/anu-plugin-bench:tasks sample    five ready ones, to start quickly
```

Each task has five parts: the starting project, the task text, hidden tests, a solution that passes
them, and a weak version that breaks a stated line. Claude then proves that the tests fail before the
work, pass on the solution and catch the weak version.

The tasks decide whether the result means anything:
- Pick work your plugin's users really do, of different kinds, and not what your plugin is best at.
- Make them hard. If every tool passes everything, you learn only the price.
- Read each task text yourself. A test must not check something the text leaves open.

The samples are small Python services. They are on the easy side, and they use the task format of the
plugin `anu`, by the same author.

## 3. Run

```
/anu-plugin-bench:run
```

1. **Lock.** The rules, tasks and plugins are fixed. A later change needs a reason, and the report shows it.
2. **Trial.** One run per tool on the first task. It never counts. It shows that every plugin really starts.
3. **The bill.** You see the expected and the highest cost, and answer with an amount.
4. **The round.** Shuffled order, each run in its own clean folder, everything recorded.

A session starts only while its whole budget still fits under your limit. If the limit stops the round,
type the command again and allow more. Finished runs are kept.

A full round can take hours. Keep the computer awake.

## 4. Grade

```
/anu-plugin-bench:grade
```

- **Hidden tests** run on every version. Free.
- **Bug hunt.** One session per task and round looks for bugs in all versions. Each bug needs a
  script, and every script is run again on every version. No proof, no bug.
- **Rubric.** Two different models score each version from 0 to 100, without knowing who made it. The
  weak version is among them.

You agree to an amount first. Claude also offers a **pack for a person**: the folders
`results/blind/*-person` and `RUBRIC.md`. Give the reviewer only those, never `results/blind-key.json`
or the report.

## 5. Report

```
/anu-plugin-bench:report
```

`REPORT.md` has the verdict and every number, written by a script from the data. `CLAIMS.md` says what
you can claim and what you cannot. `IMPROVEMENTS.md` lists, for every plugin, its strong and weak areas
with the evidence, the likely cause, one suggested change, a priority and the test to run again.

To see whether a change helped, make it, then run the comparison again in a new folder with the old version
of your plugin as one of the rivals.

Before you share anything, look for names, email addresses and folder paths. Leave out the
transcripts (`*.jsonl`): they are full of them.

## Reading the result

| Verdict | Means |
|---|---|
| **ahead** | at least 5 points more, and both graders put your plugin first |
| **behind** | the same the other way round |
| **level** | anything else; at a higher cost it means "do not claim better code" |
| **fragile** | the lead disappears when one task is left out |

- **Look at the spread.** With two or more runs the report says how much one tool differs from itself. A
  lead smaller than that means little.
- **One run per task proves nothing**, whatever the points say.
- **Look at the bugs.** Ahead on points with more serious bugs is no lead in quality.
- **Look at the weak control.** A grader who did not notice it is named under "Look at this first".

## bench.json, key by key

| Key | Meaning | Default |
|---|---|---|
| `mine` | the name of your tool in `tools` | needed |
| `tools` | name → `prompt`, and for a plugin `plugin` (its folder); optional `setup`, a shell command run in the project before the work | needed |
| `model` | the model every tool uses | needed |
| `graders` | two different models that score the code | needed |
| `runs` | repeats per tool and task | 1 |
| `parallel` | sessions at the same time | 2 |
| `budget_per_run` | the most one run may cost, in USD | 15 |
| `minutes_per_run` | the longest a run may take | 120 |
| `budget_per_grading` | the most one grading session may cost, in USD | 5 |
| `lead` | points needed for ahead or behind | 5 |
| `same_model_for_agents` | adds a line to the project's CLAUDE.md that asks helpers to use `model` too | true |
| `mcp` | MCP servers every tool gets, such as a browser | none |
| `strip` | more files to hide from the graders, because they give a tool away | none |
| `author_runs_it` | the report says that the plugin's author ran the comparison | true |

A prompt must contain `{file}` (the task file) or `{id}` (the task's ID).

## The files in a benchmark folder

| Path | What |
|---|---|
| `bench.json`, `PROTOCOL.md`, `RUBRIC.md`, `lock.json` | the rules, and their fingerprint |
| `plugins/`, `tasks/` | what is compared, and on what |
| `results/trial/`, `results/counted/` | per run: transcript, code, pull request text, cost, hidden test results |
| `results/blind/`, `results/blind-key.json` | the code under letters, and which letter is which tool |
| `results/grading/`, `results/bugs.json`, `results/scores.json` | the graders' answers, the bugs, all scores |
| `REPORT.md`, `CLAIMS.md` | the answer |

## Problems and fixes

| You see | Do this |
|---|---|
| `no bench.json here` | go to the benchmark folder, or run setup |
| `changed since the lock` | put the file back, or lock again with a reason |
| `the control breaks no stated line` | the weak version is too good, or the tests miss its fault |
| `the solution fails …` | the solution or the test is wrong; fix it before any run |
| `not started because of the limit` | run the command again with a higher limit |
| `ENDED: error_max_budget_usd` | the tool hit its budget. That counts as it is |
| `no pull request` | the tool stopped early. In the trial, check its prompt; in the round it counts as it is |
| `LEAK` | read that transcript. If the tool saw the hidden tests, the run is void |
| `NOT BLIND?` | a file names its tool. Add it to `strip` and grade again; that costs the grading again |

Something else? Open an issue with the message and the command.
