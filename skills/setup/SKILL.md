---
name: setup
description: Start a fair comparison of a Claude Code plugin with its rivals — ask which plugin, what job it does, which rivals and what budget, then write bench.json, PROTOCOL.md and RUBRIC.md. Use for /anu-plugin-bench:setup, or when someone wants to know how their coding plugin compares with others.
argument-hint: "[path or repo of your plugin]"
---

# Set up a comparison

Input: $ARGUMENTS

Only plugins that end in code can be compared. A plugin for writing, support or data has nothing
the hidden tests can run: say so and stop.

`claude plugin eval` answers "did my change break my plugin?". This answers "is it better than the
others, and what does it cost?". If the user wants the first, say so and stop.

## 1. Choose the folder

The benchmark lives in a folder of its own, outside every plugin's repo. `bench.json` is already
here → this is a benchmark: show its state and ask what to change. The current folder holds
something else → ask for a new, empty one. `git init` it if it is no repo.

## 2. Ask

Ask with AskUserQuestion, a recommended option first, and only what the input did not say:
1. Which plugin is yours, and what job does it do?
2. Which rivals? Look for 2 or 3 that do the same job, read what they say they do, and say why
   each fits. A plugin for another job is no rival. The user picks.
3. How much may be spent in all, and how many runs per tool and task? Say it plainly: one run
   cannot show how much a tool varies; three can. In an earlier comparison one run cost about $1
   with plain Claude Code and $4 to $7 with a plugin, and plain differed from itself by 13 points
   of 100 on one task.
4. Did the user write one of the plugins? The report says who ran the comparison.

## 3. Get the plugins

Before you download, name every source and get a yes. Put each at a fixed version in
`plugins/<name>`, without its `.git`, and note version and commit.

A plugin runs code on this computer, with the user's rights, in sessions where nobody watches. Read
its hooks, MCP servers and scripts first. Tell the user what you found, and leave out anything
that reaches outside its job. Never compare a plugin the user does not trust.

## 4. Write the three files

Copy `PROTOCOL.md` and `RUBRIC.md` from `${CLAUDE_SKILL_DIR}/../../templates/` and fill in the
protocol. Then `bench.json`:

```json
{
  "mine": "my-plugin",
  "author_runs_it": true,
  "model": "claude-opus-5-6",
  "graders": ["claude-opus-5-6", "claude-sonnet-5-6"],
  "runs": 3,
  "parallel": 2,
  "budget_per_run": 15,
  "lead": 5,
  "mcp": { "playwright": { "command": "npx", "args": ["-y", "@playwright/mcp@latest", "--headless", "--isolated"] } },
  "strip": ["openspec"],
  "tools": {
    "my-plugin": { "plugin": "plugins/my-plugin", "prompt": "/my-plugin:build {id}" },
    "rival": { "plugin": "plugins/rival", "prompt": "/rival:go Build the task in {file}. <end>", "setup": "rival init --yes" },
    "plain": { "prompt": "Build the task in {file}. When it is built, review your own work for bugs, check every acceptance line in the running app, and check the diff for security problems. Fix what you find. <end>" }
  }
}
```

- `{file}` and `{id}` become the task's file and ID. `setup` is a shell command run in the project
  before the start commit, for a tool that needs its own files there.
- `<end>` is one sentence, the same for every tool that would otherwise stop and ask: "Work
  autonomously: nobody is available to answer, so choose your recommended option at every question
  and go on. Finish by pushing a branch and opening a pull request with gh. Do not merge."
- Start each plugin the way its own documentation says. A weak start for a rival is the easiest way
  to cheat without noticing. Show the user each prompt.
- Always keep `plain`, with a good prompt. Without it nobody sees what a plugin adds.
- `strip`: folders and files a tool leaves behind that would tell a grader which tool it was.
- Every tool gets the same model. The plugin may normally use cheaper models for helpers: say so in
  the protocol.

## 5. Next

Show the user the rule for "better" in `PROTOCOL.md` and get a yes: it cannot be argued about after
the results. Commit the files. Next: /anu-plugin-bench:tasks.
