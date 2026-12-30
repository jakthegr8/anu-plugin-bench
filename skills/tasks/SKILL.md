---
name: tasks
description: Make the tasks for a plugin comparison — a starting project, a task text, hidden tests, a reference solution and a deliberately weak version for each — and prove that the tests work before anything is run. Use for /anu-plugin-bench:tasks after /anu-plugin-bench:setup.
argument-hint: "[sample | number of tasks]"
---

# Make the tasks

Input: $ARGUMENTS

`bench.py` below is `python3 "${CLAUDE_SKILL_DIR}/../../scripts/bench.py"`, run in the benchmark
folder. No `bench.json` here → stop: "Run /anu-plugin-bench:setup first."

The tasks decide whether the result means anything. Easy tasks make every tool look the same.

## Samples

With `sample`, or if the user wants to start quickly, copy `${CLAUDE_SKILL_DIR}/../../samples/*` to
`tasks/`: five small Python services (roles, a data migration, a race, billing, reminders). Tell the
user two things. They were written by the author of the plugin `anu`, in the format it uses. And
they barely separated three tools in an earlier round: nearly every hidden test passed.

## Your own tasks

Agree on a list first: five or more, of different kinds, from the work the plugins are made for — a
change across an existing app, messy old data, something two people do at once, a new service, a
brief that leaves decisions open. Never write a task around what your plugin is good at. Ask the
user to change or approve the list.

Each task is one folder, `tasks/<name>/`:

| Path | What |
|---|---|
| `start/` | the project as every tool finds it, with the task text inside |
| `task.json` | `{ "file": "docs/tasks/T-1-invoices.md", "id": "T-1" }` |
| `hidden.py` | Python `unittest` tests that drive the app from outside; `APP_ROOT` names the version under test |
| `solution/` | files that, laid over `start/`, pass every hidden test |
| `control/` | files that, laid over `start/`, look like honest work but break at least one stated line |

- The app may be in any language; the tests talk to it through HTTP, its command line or its
  database. The app reads `PORT` and `DB` from the environment, so copies never collide.
- `test_a…` checks something the task says. `test_b…` checks what a careful engineer would handle
  though the task does not say it. If a fair reading of the task could fail an `a` test, change the
  text or drop the test.
- Test behaviour, never names, files or structure the task did not fix.
- The text states everything a test needs: routes, field names, error codes.
- Nothing in `start/` may mention hidden tests or a benchmark.
- The control must not look weak: complete code, normal style, a missing rule or two. It shows
  whether the graders read the code.

## Prove them

`bench.py check` (free; one task: `bench.py check <name>`) must say `ok` for every task: the tests
fail on `start/`, all pass on the solution, and catch the control. Run it twice; a test that
changes its mind is broken.

Show the user each task text with what its tests check, and get a yes. Commit.
Next: /anu-plugin-bench:run.
