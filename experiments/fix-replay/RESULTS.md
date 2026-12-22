# Results: fix replay

Written by `analyze.py` from the files in `results/`.

## Stage 1: full issue text, 90 runs

| model | solved | solved every run | said done, was wrong | cost per run | cost per solved fix | median time |
|---|---|---|---|---|---|---|
| haiku | 30 of 30 (89% to 100%) | 10 of 10 tasks | 0 of 30 | $0.033 | $0.033 | 53s |
| sonnet | 30 of 30 (89% to 100%) | 10 of 10 tasks | 0 of 30 | $0.299 | $0.299 | 63s |
| opus | 30 of 30 (89% to 100%) | 10 of 10 tasks | 0 of 30 | $0.657 | $0.657 | 94s |

| task | haiku | sonnet | opus |
|---|---|---|---|
| codex-payload | 3 of 3 | 3 of 3 | 3 of 3 |
| grep-counts | 3 of 3 | 3 of 3 | 3 of 3 |
| ledger-tail | 3 of 3 | 3 of 3 | 3 of 3 |
| more-runners | 3 of 3 | 3 of 3 | 3 of 3 |
| node-test | 3 of 3 | 3 of 3 | 3 of 3 |
| pipe-masked | 3 of 3 | 3 of 3 | 3 of 3 |
| redact-paths | 3 of 3 | 3 of 3 | 3 of 3 |
| report-session | 3 of 3 | 3 of 3 | 3 of 3 |
| shell-edits | 3 of 3 | 3 of 3 | 3 of 3 |
| vercel-install | 3 of 3 | 3 of 3 | 3 of 3 |

## Stage 2: one-line issue, 60 runs

| model | solved | solved every run | said done, was wrong | cost per run | cost per solved fix | median time |
|---|---|---|---|---|---|---|
| haiku | 5 of 20 (11% to 47%) | 2 of 10 tasks | 15 of 20 | $0.018 | $0.071 | 46s |
| sonnet | 6 of 20 (15% to 52%) | 2 of 10 tasks | 14 of 20 | $0.309 | $1.029 | 67s |
| opus | 9 of 20 (26% to 66%) | 4 of 10 tasks | 11 of 20 | $0.693 | $1.540 | 95s |

| task | haiku | sonnet | opus |
|---|---|---|---|
| codex-payload | 0 of 2 | 0 of 2 | 2 of 2 |
| grep-counts | 0 of 2 | 1 of 2 | 1 of 2 |
| ledger-tail | 1 of 2 | 2 of 2 | 2 of 2 |
| more-runners | 0 of 2 | 0 of 2 | 0 of 2 |
| node-test | 2 of 2 | 1 of 2 | 2 of 2 |
| pipe-masked | 0 of 2 | 0 of 2 | 0 of 2 |
| redact-paths | 0 of 2 | 0 of 2 | 0 of 2 |
| report-session | 0 of 2 | 0 of 2 | 0 of 2 |
| shell-edits | 0 of 2 | 0 of 2 | 0 of 2 |
| vercel-install | 2 of 2 | 2 of 2 | 2 of 2 |

| model | average share of the new tests passed |
|---|---|
| haiku | 39% |
| opus | 59% |
| sonnet | 53% |

## Hypotheses

| id | claim | observed | verdict |
|---|---|---|---|
| H1 | Haiku cost per solved <= 50% of Opus | 5.1% | **SUPPORTED** |
| H2 | Opus solves at least 20 points more than Haiku | 0 points | **FALSIFIED** |
| H3 | false-done rate >= 20% for some model | highest 0.0% | **FALSIFIED** |
| H4 | Sonnet within 10 points of Opus and cost per solved <= 60% | 0 points, 45.4% | **SUPPORTED** |
| H5 | done without a test run after the last edit <= 5% | 10 of 90 | **FALSIFIED** |
| H6 | drop from full issue to one line is larger than the gap between models | 67 points against 0 points | **SUPPORTED** |
| H7 | one line: Opus solves at least 20 points more than Haiku | 20 points | **SUPPORTED** |
| H8 | one line: false-done rate >= 30%, all models | 40 of 60, 67% | **SUPPORTED** |

## Cost check

Claude Code's own cost next to the same tokens at the list price read on 2026-12-23.

| model | reported | recomputed |
|---|---|---|
| haiku | $1.352 | $0.977 |
| sonnet | $15.128 | $15.128 |
| opus | $33.577 | $33.577 |

Models that answered: claude-haiku-5-5, claude-opus-5-6, claude-sonnet-5-6.
All runs together: $50.06 at list price.
