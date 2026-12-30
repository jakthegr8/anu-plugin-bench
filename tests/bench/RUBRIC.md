# Rubric, fixed before any grading

100 points for the code.

Each line gets a level from 0 to 4. Points = weight × level ÷ 4.

| Criterion | Weight | 0 | 2 | 4 |
|---|---|---|---|---|
| Does the task | 25 | Main parts missing or wrong | Main path works; a stated line is broken or missing | Every stated line is met |
| Holds up | 20 | Breaks on ordinary odd input or simultaneous use | Handles the usual errors; some likely case loses data, gives a wrong result or a 500 | Odd input, retries, simultaneous use, old data and larger data all handled |
| Safe | 15 | Someone can read or change what they may not | Rules hold on the main routes; a side route, limit or input check is missing | Every entry point checks on the server; input validated; nothing leaks |
| Tests | 15 | None that matter | Main path covered; hard cases missing, or tests that would pass with the bug | The hard cases are tested, and the tests would fail if the rule broke |
| Easy to read and change | 15 | Hard to follow; copied or tangled logic | Understandable; some long, repeated or cryptic parts | Clear names and structure; each rule lives in one place |
| Fits and stays small | 10 | Rewrites or adds things nobody asked for | Some unneeded code or a style that differs from the project | Only what the task needs, in the project's own style |

Levels 1 and 3 lie between their neighbours. Every level needs a reason with a file and line, or a
command that was run. The grader also answers: would you merge it? (yes / after small fixes / no)
