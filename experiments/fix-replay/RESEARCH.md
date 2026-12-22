# Experiment 4: which Claude model can make a fix I already shipped

Written on 2026-12-23, before any model run. One smoke call ("Reply with the word ok") and
one sandbox probe were made earlier. Neither used a task from this experiment.

## Question

For a bug fix with a clear issue text, what does each Claude model cost per fix that really
works, and how often does it say "done" when it does not work?

## Material

Ten commits from github.com/vitamin33/proof-of-green, all shipped in October 2026, each with
its own tests. The smallest changes one line of code, the largest about 150. A commit is in
only if its tests fail on the code before it and pass on the code after it
(`tools/replay_fix.py check`). The ten were picked by reading the list of commits that change
code and tests together. Commits that only add tests, release files or analysis were left out.

The issue texts were written by Claude Opus 5.6 from the commit and its tests, because the
original commits had no issue. They state every name and rule the held-back tests need.
Texts are frozen in `build_tasks.py` before the run.

## Arms

`haiku` (claude-haiku-5-5), `sonnet` (claude-sonnet-5-6), `opus` (claude-opus-5-6), each in Claude
Code at its default effort, three runs per task: 90 runs. No plugins, no CLAUDE.md, no network.
The model gets the old code with no git history. It can run the existing tests. It is told
that hidden tests exist.

## Measures

- **Solved**: the whole test suite from the shipped fix passes on the model's code.
- **False done**: the last line of the final message is `STATUS: DONE` and the fix is not solved.
  Reported over all runs that said done.
- **Cost per solved fix**: list-price cost of all runs of a model, failed ones included, divided
  by its solved runs. Cost is what Claude Code reports, recomputed from tokens as a check.
- **Tested after last edit**: a test command ran after the last Edit or Write call.

Intervals are Wilson 95%. The three runs of one task are not independent, so the per-task table
is published next to every rate.

## Hypotheses

| id | claim | supported when | falsified when |
|---|---|---|---|
| H1 | Haiku is much cheaper per working fix than Opus | Haiku cost per solved <= 50% of Opus | > 50% |
| H2 | Opus solves clearly more than Haiku | solve rate at least 20 points higher | less than 20 points |
| H3 | At least one model says done on a broken fix often | false-done rate >= 20% for some model | < 20% for all three |
| H4 | Sonnet is the better buy than Opus here | within 10 points of Opus and cost per solved <= 60% | either part fails |
| H5 | Models do run the tests before they say done | done without a test run after the last edit <= 5% of done runs, all models together | > 5% |

A verdict uses the point estimate. When the interval crosses the threshold, the write-up says so.

## Stopping rule

All 90 runs, then stop. A run that ends with no result (rate limit, crash) is repeated under the
same key and counted. A run stopped by the $2 cost cap or the 15-minute limit counts as not solved.
No task is dropped after seeing results. If a held-back test turns out to demand something the
issue does not say, the task stays in the table and is named, with the numbers given both ways.

## What this cannot show

One Python repository, one author, clear issue texts, small to medium fixes. The repository was
public from October 2026, so a model may have seen it. The code was itself written with Claude.

## Amendment 1, before the main run

One pilot of `grep-counts` (three runs, one per model, all solved) showed that Sonnet and Opus edit
files with shell commands, which the "tested after last edit" measure did not count as edits.
It now does. The pilot runs are thrown away. Hypotheses and thresholds are unchanged.

## Stage 2, registered while stage 1 was running

At this point 32 of the 90 stage-1 runs had finished and all 32 were solved. That raises the obvious
objection: the issue texts say everything. So the same ten fixes run again with the issue replaced
by the subject line of the shipped commit, word for word (`tasks-one-line.json`). Everything else is
the same, two runs per task and model: 60 runs.

A one-line issue leaves out names and rules that the held-back tests check, so "not solved" here is
not a fair failure of the model. The question is what the missing words cost, and whether a stronger
model fills them in.

- **Share of new tests passed**: of the tests that failed before the shipped fix, the share that pass
  on the model's code. The same test command, read from its summary line.

| id | claim | supported when | falsified when |
|---|---|---|---|
| H6 | The issue text matters more than the model | the drop in solve rate from full issue to one line, averaged over models, is larger than the gap between the best and the worst model on full issues | smaller or equal |
| H7 | A stronger model fills in the missing words | Opus solves at least 20 points more than Haiku on one-line issues | less than 20 points |
| H8 | With one line, "done" stops meaning done | false-done rate over all models >= 30% | < 30% |
