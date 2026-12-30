# Protocol, fixed before the first counted run

Written <date>. Every later change goes at the end, with its reason.

## Question
Given the same model and the same task, does <my plugin> leave better code than <rivals> and than plain
Claude Code asked to check its own work, and at what cost?

## Tools
| Tool | How it is started | Version, commit |
|---|---|---|

Run by: <author of my plugin, or someone else>. What may favour one tool: <task format, who wrote the tasks>.

## Same for every run
- One model for the main agent and every helper. Real costs can be lower where a plugin normally uses
  cheaper helpers: <which>.
- A clean project folder, no personal settings, the same tools, the same budget and time limit, and an
  offline stand-in for GitHub. The runs share this computer; they are not in a sandbox.
- Shuffled order.

## What is measured
1. Rubric points from two graders who do not know the tools (`RUBRIC.md`).
2. Bugs proven by a script, serious and minor.
3. Hidden tests: lines the task states, and what a careful engineer would add.
4. Cost and minutes. They are never mixed into the points.

## What counts as better
- **Ahead:** at least 5 rubric points more than the other tool, and both graders put it first.
- **Behind:** the same the other way round.
- **Level:** everything else. Level at a higher cost means: no claim about better code.
- A lead that disappears when one task is left out is called fragile.
- Ahead on points with more serious bugs is no lead in quality.

## Runs that do not count
Only a run stopped by something outside the tool is repeated. It is kept in `results/void` and listed
here. Reaching the budget or time limit counts as it is.

## Changes after the lock
