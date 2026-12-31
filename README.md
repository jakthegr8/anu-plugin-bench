# anu-plugin-bench

Find out honestly whether your Claude Code plugin beats its rivals, and what it costs.

Every tool gets the same tasks, model and budget, in a clean folder. Hidden tests, a bug hunt and two
graders judge the code without knowing which tool wrote it. The verdict is ahead, level or behind, by
a rule you lock before the first run.

For plugins that end in code. To check whether a change broke your own plugin, use
`claude plugin eval` instead.

**[Watch the demo](docs/demo.mp4)** (4 minutes, [subtitles](docs/demo.srt)): from install to report. The
screens are drawn, not recorded. The numbers come from one real round on 29 December 2026, run by the
author of anu, one of the plugins compared, with the scripts this plugin grew from. Each tool ran once
per task, so the results prove no lead.

## Install

```
claude plugin marketplace add jakthegr8/anu-plugin-bench
claude plugin install anu-plugin-bench@anu-plugin-bench
```

## Use

Start `claude` in a new, empty folder and type these in order. The [user guide](docs/user-guide.md)
explains every step, the settings and what to do when something stops.

| Command | What it does | Costs money |
|---|---|---|
| `/anu-plugin-bench:setup` | asks for your plugin, its rivals and the budget; writes the rules | no |
| `/anu-plugin-bench:tasks` | makes the tasks and hidden tests, and proves the tests work; `sample` copies five ready ones | no |
| `/anu-plugin-bench:run` | locks the rules, one trial per tool, shows the bill, then the full round | yes, asks first |
| `/anu-plugin-bench:grade` | hidden tests, bug hunt with proof scripts, two blind graders | yes, asks first |
| `/anu-plugin-bench:report` | writes the result, what you may and may not claim, and what to improve in each plugin | no |

"No" means no benchmark sessions; the conversation itself uses your plan as usual.

Needs Python 3.9 or newer, `git`, `lsof`, and macOS or Linux. `jq` if a tool uses `gh --jq`.

## What keeps it fair

- **Plain Claude Code always takes part**, with a good prompt. It shows what a plugin adds.
- **Locked rules.** A change to rules, tasks or plugins stops the runs until you give a reason. The
  report lists every reason.
- **A weak control version** sits among the graded ones. A grader who does not notice it is named in the report.
- **Bugs need proof.** Every bug comes with a script that is run again on every version.
- **A spending limit** is required. A session starts only if its whole budget still fits.
- **Leak check.** A run whose transcript mentions the benchmark folder or the hidden tests is flagged.

## What it cannot do

- Make good tasks. Easy ones make every tool look the same, and the sample tasks are on the easy side.
- Prove anything with one run per tool. Use three or more.
- Replace a person: the graders are Claude models too. A blind pack for a person is made for you.
- Protect your computer. The plugins run with your rights, in auto mode, not in a sandbox. Compare only
  plugins you have read and trust.

The rules are generic, but the author also wrote the plugin `anu`, and the sample tasks use its task format.

## Change it

All logic is in `scripts/bench.py` (standard library only); the commands are in `skills/`. The tests use
a stand-in for Claude Code and cost nothing: `python3 -m unittest discover -s tests`. To prove the sample
tasks again, copy them into a benchmark folder and run `bench.py check`.

MIT licence.
