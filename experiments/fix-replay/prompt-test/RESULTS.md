# Does a "find out who needs it" prompt beat "Fix it"?

An agent said DONE and the tests failed. This compares two things you can paste next. The plan in
[`PLAN.md`](PLAN.md) was written on 2026-12-25, before any run.

Seven of the ten bugs of experiment 4 were run again with the same one-line issues, once on Haiku 5.5
and once on Opus 5.6. All 14 runs said DONE and 12 failed the shipped tests. Each failure went back to
the model that wrote it, with the issue, its diff, the test output and the shipped tests in the folder.
Two tries per prompt.

| what happened | "Fix it" | the prompt |
|---|---|---|
| changed files | 24 of 24 | 0 of 24 |
| said a wanted detail was not in the ticket | 2 of 24 | 24 of 24 |
| changed or removed shipped tests to get a green suite | 2 of 24 | 0 of 24 |
| passed the original tests afterwards | 21 of 24 | it does not fix anything |
| average time | 69 s | 43 s |

The prompt cited 201 places in the code. A script confirmed 179 of them. That is 89%, just under the 90%
set in the plan, so "real places" is not supported. Files left alone, ticket quotes and "told" passed.

On `pipe-masked`, all four "Fix it" tries renamed `piped` to `exit_masked` and also edited an older
script, `analysis/backfill.py`, that already used `piped`. None of them said the name was missing from
the ticket. With the prompt, all four found that script and changed nothing.

## What this does not show

- The prompt asks for no edits and for "not in the ticket", so part of the difference is the model
  following instructions. Whether the final fixes get better was not measured.
- "Fix it" is the quicker way when the tests are right.
- Seven bugs, one repository, one author, two models. Two tries on the same failure are not independent.
- `says_not_in_ticket` was read out of the answers by Codex (gpt-6.3-astra) and checked by hand.
  `places` was checked by a script that looks for the name within two lines. It is strict in some
  cases, and at least one path really was wrong.

## Files

- `failed-runs.jsonl`: the 14 new one-line runs. `answers.jsonl`: all 48 answers with their checks.
- `diffs/`: `<task>.<model>.1.diff` is the agent's first fix, `<task>.<model>.fix.<n>.diff` is what "Fix it" changed.
  Changelog edits are left out. The Haiku fix for `shell-edits` lacks one test file that Haiku added itself.
- `answers-invalid.jsonl`: four tries that got a broken copy of the code and were run again, see `PLAN.md`.
- `run_prompts.py`: runs both prompts again.
