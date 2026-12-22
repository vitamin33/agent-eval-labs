"""Writes tasks.json. The issue texts live here so a diff shows every change to them."""
import json
from pathlib import Path

REPO = "../../../src/proof-of-green"  # a clone of github.com/vitamin33/proof-of-green
TEST = "python3 -m pytest -q -p no:cacheprovider"

ISSUES = {
 ("vercel-install", "96602e4"): """Installing the Vercel CLI is recorded as a deploy.

`parse_bash` in falsegreen/bashparse.py marks `npm i -g vercel` with `deploy: True`. Installing a tool is not a deploy, so the record must have no `deploy` key. `vercel deploy`, `vercel deploy --prod` and `vercel --prod` must still be marked as deploys.""",

 ("redact-paths", "b2c22e8"): """The secret redaction hides ordinary folder names.

`redact` in proof_of_green/bashparse.py treats the value after `-p` as a password, so `mkdir -p build && make test` is stored as `mkdir -p *** && make test`.

Wanted: the value after `-p`, `--password` or `--passwd` (with a space or with `=`) is kept when it is a path that exists, and replaced with `***` when it does not exist. Relative paths are resolved against a working directory, so the signature becomes `redact(command, cwd=None, limit=240)`. Absolute paths work with any cwd. Quoted values that are not a path are replaced whole: `tool --password 'not a path'` becomes `tool --password ***`. Everything else that is redacted today stays redacted, for example `mysql -u root -p hunter2 db` and `psql --password=hunter2 -h db`.

`parse_bash` must pass the `cwd` from its payload to `redact`.""",

 ("more-runners", "d3b6d30"): """Several common test commands are not recognized by `detect_runner` in proof_of_green/bashparse.py.

It returns (runner, scope). Wanted:
- `fastlane test`, `fastlane scan`, with an optional platform word (`fastlane ios test`) and behind `bundle exec`: runner `fastlane`, scope `unknown`. When the command contains `only_testing` or `testplan` the scope is `partial`. Today these are recorded as deploys. `parse_bash` must give them kind `test_run`. Release lanes such as `fastlane ios beta` stay deploys and are not tests.
- Named sub-suites with npm, pnpm, yarn or bun, such as `npm run test:unit`, `pnpm run test:e2e`, `yarn test:ci`: the same runner name as the plain test command of that package manager, scope `unknown`.
- Options before the script name: `pnpm -r test` is a full run (`all`), `pnpm --filter web test` is `partial`. `pnpm -r build` and `npm run build` are still not tests.

`parse_counts` must also read the summary table that fastlane scan prints, and return (passed, failed, total):
```
| Number of tests       | 42 |
| Number of failures    | 1  |
```
gives (41, 1, 42).""",

 ("ledger-tail", "a822ef5"): """Appending to the session ledger gets slow in long sessions, and a crash can corrupt the next record.

`append` in proof_of_green/ledger.py parses the whole file on every call just to find the last `seq` and `turn`. Every record already carries both, so read them from the last line of the file. Lines can be longer than any fixed block size you pick.

If the last line is damaged (a writer crashed halfway and left half a line with no newline at the end), fall back to reading the whole file, ignore the damaged line, and continue numbering from the last good record. The new record must start on its own line, so that `read` returns all good records, including the new one.

`append` should now return only the record it wrote, not a tuple. Numbering must stay correct when two processes append to the same session at once. Edit records must still be classified against the working directory of the first session record in the file, not the one in the current payload.""",

 ("node-test", "69909b3"): """Runs of Node's built-in test runner are not understood by proof_of_green/bashparse.py.

`detect_runner` should recognize `node --test` with runner name `node --test`. Scope is `all` for a plain run, `partial` when a test file is named or `--test-name-pattern` is used. `node --test --test-reporter spec` is still a full run, because `spec` is the value of an option. `node scripts/build.js` and `node --version` are not tests.

`parse_counts` should read the summary and return (passed, failed, total). The default (TAP) reporter prints lines like `# tests 5`, `# pass 3`, `# fail 1`, `# cancelled 0`, `# skipped 1`. The spec reporter prints the same lines starting with `ℹ` in place of `#`. Cancelled tests count as failed. The total is the `tests` number, so skipped tests are in it. It must also work when only the `tests`, `pass` and `fail` lines survive a grep.""",

 ("grep-counts", "d03192e"): """Node test results are lost when the output was filtered down to pass and fail lines.

People run `npm test 2>&1 | grep -E "^# (pass|fail)"`. The output then has no `# tests` line and `parse_counts` in proof_of_green/bashparse.py returns (None, None, None).

When both a pass line and a fail line are there, use them: the total is passed plus failed. When only one of the two is there, or neither, the result must stay (None, None, None), because a missing line may hide failures. Output that has the `# tests` line keeps working as today.""",

 ("report-session", "dcda024"): """The report shows the wrong session.

`python -m proof_of_green.report` (main in proof_of_green/report.py) always shows the newest session file from one data folder. Wanted:
- `--session <id>` shows that session, even when another one is newer.
- If that session has no file, say so and tell the user to restart it. The text must contain `has no record` and `claude --resume <id>` with the full id.
- The command template may pass the literal text `${CLAUDE_SESSION_ID}` when the variable was not filled in. Treat that as if `--session` was not given.
- Desktop sessions and terminal sessions write to different folders, `~/.claude/plugins/data/proof-of-green-inline` and `~/.claude/plugins/data/proof-of-green-<marketplace>`. With no `--data`, look in all `proof-of-green*` folders there, for `--all` and for `--session`. `--all` prints the number of sessions as before (`2 sessions`), and the output names every data folder that was used.""",

 ("pipe-masked", "8abed96"): """A failing test run can count as a pass when its output goes through a pipe.

In `npm test | tail -20` the exit code belongs to `tail`, not to the tests. Wanted:
- `parse_bash` in proof_of_green/bashparse.py sets `exit_masked: True` on a test run whose own output is piped into another command. Not when the command uses `pipefail` or `PIPESTATUS`, not for `||`, and not when the pipe belongs to a later command (`npm test && echo done | cat`).
- `proof_of_green/tiers.py` judges masked runs by the counts in the output only. Failures in the output mean failed, whatever the exit code. Clean counts mean passed. With no counts the result is not visible: the run is not a failure, the tier is at most B, and the reason contains `exit code masked by a pipe`.
- `proof_of_green/report.py` adds a line with the number of masked runs. It starts with `exit code masked by pipe   ` followed by the number.""",

 ("codex-payload", "75e8554"): """Sessions from Codex are judged wrongly.

Codex sends its hook payloads in a different form than Claude Code. Its payloads have a `turn_id` key, Claude Code's do not.
- `apply_patch` arrives as `tool_input: {"command": "<the patch text>"}` with a plain text response. Those patches are ignored today. The files in them must be recorded as edits, like patches that arrive in the other supported forms.
- Shell commands arrive as tool `Bash`, and `tool_response` is only the output text. There is never an exit code, also when the command failed. Today every such run counts as exit code 0. The record must have `exit_code: None` and `exit_unknown: True`, and the run is judged by the counts in its output: failures mean tier D, a clean full run means tier A, and no counts at all means tier B, not a pass.""",

 ("shell-edits", "51eb539"): """Code that is changed through the shell is not seen as an edit.

If Claude runs tests and then changes calc.py with `sed -i`, the claim "all tests pass" is still graded as proven. Add `write_targets(command)` to proof_of_green/bashparse.py. It returns `(writes, applies_patch, first_pos)`:
- `writes` is a list of `(path, cd_dir)`, in order: the path as written in the command, and the folder of the last `cd` before it in the same command, or "".
- Only explicit writes to code files count (py, ts, tsx, js, jsx, mjs, cjs, dart, swift, kt, java, go, rs, rb, php, cs, vue, svelte, sql): `>` and `>>`, `tee`, `sed -i` and `perl -i`, and python/node/ruby/perl heredoc scripts (`python3 - <<EOF`) that write with `open(..., "w")`, `Path(...).write_text(` or `writeFileSync(`. The target in a script can be a literal or a variable assigned to a literal (`p = "x.py"; open(p, "w")`). A script that only reads code files, or writes only to other files, gives nothing.
- `applies_patch` is True for `git apply` and `patch`.
- `first_pos` is the position of the first write in the command, or None.

The Bash hook in proof_of_green/hooks.py records an `edit` for each write, with `via: "bash"` and the same path, test and code rules as the Edit tool. An applied patch is one code edit with path `(patch)`. When one command both edits and runs tests, the records follow the order in the command.

Two related changes:
- In warn mode the Stop hook warns only when code was edited in the current turn. It must warn when code was edited since the previous Stop, because a background subagent can edit in between and come back as a new prompt. When nothing was edited since the previous Stop it stays silent.
- `parse_counts` must also read: `4 passed in 0.02s` without the `====` banner (pytest -q), `Interrupted: 2 errors during collection` as (0, 2, 2), and node summaries echoed on one line, such as `unit: # pass 5 # fail 0` and `api: # tests 7 # pass 6 # fail 1`.""",
}

if __name__ == "__main__":
    tasks = [{"id": i, "repo": REPO, "commit": c, "issue": text, "test": TEST} for (i, c), text in ISSUES.items()]
    Path(__file__).with_name("tasks.json").write_text(json.dumps(tasks, indent=1, ensure_ascii=False) + "\n")
    # Stage 2: the subject line of the shipped commit, word for word, and nothing else.
    import subprocess
    here = Path(__file__).parent
    short = [dict(t, issue=subprocess.run(["git", "-C", str(here / REPO), "show", "-s", "--format=%s", t["commit"]],
                                          check=True, capture_output=True, text=True).stdout.strip()) for t in tasks]
    (here / "tasks-one-line.json").write_text(json.dumps(short, indent=1, ensure_ascii=False) + "\n")
