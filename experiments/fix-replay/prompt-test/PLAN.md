# Does the "DONE but tests failed" prompt work? Written before any run, 2026-12-25

The diffs of the 60 published runs were in a temporary folder that no longer exists, so the
failures are made again: the seven bugs where one-line runs failed most, same one-line tickets,
same `tools/replay_fix.py`, one run each by Haiku 5.5 and Opus 5.6 (14 runs).

Every run that says DONE and fails goes on. The tree then holds the agent's code and the shipped
tests. The same model that wrote the code gets the ticket, its diff and the test output, with:

- **ask**: the first prompt of the article (`ASK` in `run_prompts.py`), word for word.
- **fix**: "The agent said DONE and tests failed. Fix it."

Two tries per arm. Same sandbox and tools as the replay. No access to the shipped fix.

Measured by code:
1. Left alone: no file changed. Supported if 90% or more of `ask` tries.
2. Real places: a cited file and line exists and that line, or one within 2 lines, holds the name. Supported at 90%.
3. Real quotes: a quoted ticket line is really in the ticket. Supported at 90%.
4. For `fix`: did it change code, did it change tests, does the suite pass afterwards.

Measured by reading (Codex pulls the claims out, I check them against the tree):
5. Told: the answer says that a wanted detail is not in the ticket, for at least one failing
   assertion. Both arms. `ask` is supported at 90%; the gap to `fix` is the use of the prompt.
6. Wrong "none found": the name does have another user in the tree outside the tests and the diff.

Limits known now: seven bugs, one repository, one author, two models, tries are not independent.
A failed or cut-off call is repeated under the same key and counted. Nothing is dropped after seeing results.

Added before any model run: one timing test in the repository fails at random when the machine is
busy, so a red suite is run a second time, alone, and the run with fewer failures counts.

Added after the runs: the saved diff of the Opus fix for `shell-edits` lacked two new files, so its four
tries first got a broken copy of the code. The files were restored from the session log, the copy then
failed exactly as the original run did (23 failed, 398 passed), and those four tries were run again. The
invalid four are kept in `answers-invalid.jsonl` and are not counted.
