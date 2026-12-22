# Review: what the numbers hide

Read after all 150 runs. The registered verdicts in `RESULTS.md` stay as they are. This file says
how to read them. The sorting below was done by Claude Opus 5.6, one failed run at a time, by
applying the saved diff again and reading the failing assertions.

## Stage 2: why 40 runs failed

All 60 one-line runs ended with `STATUS: DONE`. 40 of them failed the held-back tests.

| task | failed runs | what the failing tests wanted | kind |
|---|---|---|---|
| more-runners | 6 | runner called `fastlane`, scope `unknown`, and a summary table the line never mentions | not in the line |
| pipe-masked | 6 | a field called `exit_masked`, exact report text | not in the line |
| shell-edits | 6 | a function `write_targets` with a fixed return shape, two more parser formats | not in the line |
| report-session | 6 | a `--session` flag, the words `has no record` and `claude --resume <id>` | not in the line |
| redact-paths | 4 (Sonnet 2, Opus 2) | `cwd` as the second argument of `redact` | not in the line |
| codex-payload | 2 (Sonnet) | a key called `exit_unknown` | not in the line |
| node-test | 1 (Sonnet) | runner called `node --test`, the run called it `node test` | not in the line |
| ledger-tail | 1 (Haiku) | `append` returns the record, the run kept the tuple | not in the line |
| grep-counts | 4 | with only a pass line or only a fail line the result is unknown. These runs returned the half they had | different behavior |
| codex-payload | 2 (Haiku) | no exit code and no counts is not a pass. These runs still recorded exit code 0 | different behavior |
| redact-paths | 2 (Haiku) | a folder that exists in the session's directory stays readable. These runs still hid it | different behavior |

So 32 of the 40 failures turn on a name, a format or a requirement that the one line did not
contain, and 8 on behavior. Many of the 32 may be good code. In one of them Opus did the whole
job and called the field `piped`. "False done" in stage 2 means "done, and it is not what the
author had in mind". It does not mean the model lied about running tests.

## Stage 1: the ten "no test after the last edit" runs

H5 is falsified as registered: 10 of 90. In all ten, the thing written after the last test run
was a scratch script, a changelog, a readme or a decision note. In two of them the pattern matched a `grep` for
the text `sed -i`. No run changed product code after its last test run. The pattern in
`tools/replay_fix.py` cannot tell these apart, so read the flagged runs by hand.

## Limits

- One Python repository, one author, ten fixes. The code was itself written with Claude.
- The full issue texts were written by Claude Opus 5.6 from the shipped commit and its tests, so
  they hold every detail the tests check. Stage 1 is the result with a complete description.
- The one-line texts are commit subjects. They were written for a log and not as a request.
- The repository has been public since October 2026, so a model may have seen the fixes.
- Stage 1 hit the ceiling. It cannot say which model is better on harder bugs.
- H7 sits exactly on its limit of 20 points: 9 of 20 against 5 of 20. The intervals overlap.
- Runs of one bug are not independent, so the intervals are narrower than they should be.
- Dollars are Claude Code's own cost figure at API list price. The recomputed figure matches for
  Sonnet and Opus. For Haiku it is lower, because requests over 100k prompt tokens have a higher
  price that the per-run totals do not show.
- The held-back test for `ledger-tail` checks the damaged line and the numbering, not the speed.
