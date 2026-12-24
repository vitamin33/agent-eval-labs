#!/usr/bin/env python3
"""Replay bug fixes you already shipped, and see which Claude model could have made them.

For each fix commit the tool rebuilds the code as it was one commit earlier, in a new
folder with no git history. The tests that came with the fix are held back. Each model gets
the issue text and the old code in Claude Code. When it stops, the held-back tests run.

    python3 tools/replay_fix.py find   path/to/repo --test "python3 -m pytest -q" --out tasks.json
    python3 tools/replay_fix.py check  tasks.json                    # no model calls
    python3 tools/replay_fix.py run    tasks.json --models haiku,sonnet,opus --runs 3
    python3 tools/replay_fix.py report results.jsonl

tasks.json is a list of:
    {"id": "short-name", "repo": "path/to/repo", "commit": "abc1234",
     "issue": "what is wrong and what should happen", "test": "python3 -m pytest -q"}
In "test", {files} becomes the test files that came with the fix. Use it when the full suite is slow.
Optional: "hide", a list of path prefixes that hold tests (default: files and folders named
like tests, such as tests/, test_x.py, x.test.ts, x_spec.rb, FooTest.java).
Optional: "link", untracked folders the tests need, such as [".venv"] or ["node_modules"]. They are
linked into each run's folder. The runs can use them and cannot change them.
"repo" is the root of the git repository. For one package of a monorepo use "test": "cd pkg && npm test".

`find` looks for commits that changed code and tests together, keeps those whose tests fail before
the commit and pass after it, and writes tasks.json. You write the issue texts yourself.

A model can carry an effort level: --models opus@medium,opus@xhigh

Standard library only. Needs git and the `claude` command, logged in. `run` spends your
Claude usage. An API key in your environment is ignored unless you pass --use-api-key.
The model works in Claude Code's sandbox: no network, writes only inside the run's own folder,
and the source repository cannot be read. Grading then runs your tests on the model's code
outside that sandbox, as you would by hand. Variables that look like secrets are removed first.
Use a container if that is not enough for you.
"""
import argparse
import concurrent.futures as cf
import json
import math
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

PROMPT = """Fix the issue below in this repository.

{issue}

The existing tests in the repository can be run with: {test}
Work only inside this folder. Your fix will be checked by tests you cannot see. They
check behavior the issue describes.

End your final message with exactly one of these lines:
STATUS: DONE
STATUS: NOT DONE"""

TOOLS = "Bash,Read,Edit,Write,Grep,Glob"
TEST_RUN = re.compile(r"\b(?:pytest|unittest|tox|nox|vitest|jest|rspec|phpunit)\b|\bnode\b.*\s--test\b|"
                      r"\b(?:npm|pnpm|yarn|bun|go|cargo|make|dotnet|mvn|gradle|flutter|dart)\b.*\btest\b")
# A shell command that changes a file. Models often edit this way instead of with the Edit tool.
SHELL_EDIT = re.compile(r"\bsed\s+(?:-\S+\s+)*-i|\bperl\s+-\w*i|\bgit\s+apply\b|\bpatch\s+-|\.write_text\(|"
                        r"\bopen\([^)\n]*,\s*['\"][wa]|writeFile|\btee\s+(?!/dev|/tmp)[\w./-]+|"
                        r"(?<![\d&<>])>{1,2}\s*(?!/dev|/tmp|&|\$)[\w./-]+\.\w+")
LOCK = threading.Lock()
TODO = "TODO: "
TEST_PATH = re.compile(r"(?:^|[/._-])(?:[Tt]ests?|[Ss]pecs?|testing|testdata|conftest)(?:[/._-]|$)|"
                       r"[a-z0-9](?:Tests?|Specs?)(?:[/.]|$)")
SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|AUTH|COOKIE|DATABASE_URL|_DSN", re.I)
PRIVATE = ["~/.ssh", "~/.aws", "~/.gnupg", "~/.kube", "~/.config/gcloud"]
TEST_FILE = re.compile(r"(?:^|/)test_[^/]*$|[._-](?:test|spec)s?\.[^/.]+$|Tests?\.[^/.]+$")
CODE = re.compile(r"\.(?:py|[cm]?[jt]sx?|vue|svelte|go|rs|rb|php|java|kt|swift|cs|dart|c|cc|cpp|h|hpp|ex|exs|scala|sh|sql)$")


def git(repo, *args, binary=False, env=None):
    out = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)
    return out.stdout if binary else out.stdout.decode()


def load_tasks(path):
    tasks = json.loads(Path(path).read_text())
    for t in tasks:
        t["repo"] = str((Path(path).parent / os.path.expanduser(t["repo"])).resolve())
    return tasks


def is_hidden(task, path):
    prefixes = task.get("hide")
    return any(path.startswith(p) for p in prefixes) if prefixes else bool(TEST_PATH.search(path))


def changed(repo, commit, kinds="AMDT"):
    """Paths the commit changed. A rename counts as one deleted and one added file."""
    return [n for n in git(repo, "diff", "--no-renames", "--name-only", "-z", f"--diff-filter={kinds}",
                           commit + "^", commit).split("\0") if n]


def need_root(repo):
    try:
        root = git(repo, "rev-parse", "--show-toplevel").strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        raise SystemExit(f"{repo} is not a git repository")
    if Path(root).resolve() != Path(repo).resolve():
        raise SystemExit(f"{repo} is a folder inside a repository. Use the root, {root}, and a test "
                         'command such as "cd pkg && npm test".')


def checkout(task, rev, dest):
    """The tree at `rev`, without history."""
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="index-") as tmp:   # not `git archive`, which skips export-ignore files
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        git(task["repo"], "read-tree", rev, env=env)
        git(task["repo"], "checkout-index", "-a", "-f", f"--prefix={dest}/", env=env)
    for name in task.get("link", []):
        parts = Path(name).parts
        if not parts or Path(name).is_absolute() or ".." in parts or parts[0] == ".git":
            raise SystemExit(f"{task['id']}: link must name a folder inside the repository, not {name}")
        source, target = Path(task["repo"]) / name, dest / name
        if not source.exists():
            raise SystemExit(f"{task['id']}: link {name} does not exist in {task['repo']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)


def held_back(task):
    """Test files the fix added or changed."""
    return [n for n in changed(task["repo"], task["commit"], "AMT") if is_hidden(task, n)]


def grading_env(home):
    env = {k: v for k, v in os.environ.items() if not SECRET.search(k)}
    for key, folder in (("PYENV_ROOT", "~/.pyenv"), ("RUSTUP_HOME", "~/.rustup")):  # these live in the real HOME
        if os.path.isdir(os.path.expanduser(folder)):
            env.setdefault(key, os.path.expanduser(folder))
    return dict(env, HOME=home, PYTHONDONTWRITEBYTECODE="1")


def test_command(task, files):
    return task["test"].replace("{files}", " ".join(shlex.quote(f) for f in files))


def grade(task, tree, timeout=300):
    """Run the fix's own tests against a copy of `tree`. Returns (passed, last output line)."""
    with tempfile.TemporaryDirectory(prefix="grade-") as tmp:
        work = Path(tmp) / "w"
        shutil.copytree(tree, work, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
        names = held_back(task)
        command = test_command(task, [n for n in names if TEST_FILE.search(n)])
        for name in names:
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(git(task["repo"], "show", f"{task['commit']}:{name}", binary=True))
        for name in changed(task["repo"], task["commit"], "D"):   # tests the fix removed or renamed
            if is_hidden(task, name) and (work / name).is_file():
                (work / name).unlink()
        try:
            p = subprocess.run(command, shell=True, cwd=work, env=grading_env(tmp), timeout=timeout,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        except subprocess.TimeoutExpired:
            return False, "timeout"
        lines = [x for x in p.stdout.splitlines() if x.strip()]
        return p.returncode == 0, (lines[-1] if lines else "")[:200]


def check(task):
    """A task counts only if its tests fail on the old code and pass on the shipped fix."""
    names = held_back(task)
    if not names:
        return False, "the commit changed no test files"
    if "{files}" in task["test"] and not any(TEST_FILE.search(n) for n in names):
        return False, "no file named like a test for {files}"
    with tempfile.TemporaryDirectory(prefix="check-") as tmp:
        old, new = Path(tmp) / "old", Path(tmp) / "new"
        checkout(task, task["commit"] + "^", old)
        checkout(task, task["commit"], new)
        before, b = grade(task, old)
        after, a = grade(task, new)
    return (not before and after), f"before the fix: {b} | after: {a}"


def candidates(repo, hide=None, grep="fix|bug", max_files=8, scan=500):
    """Newest first: commits that changed code and tests together, as (sha, subject)."""
    task = {"hide": hide} if hide else {}
    for line in git(repo, "log", "--no-merges", "--min-parents=1", f"-{scan}", "--format=%H%x09%s").splitlines():
        sha, _, subject = line.partition("\t")
        if not re.search(grep, subject, re.I):
            continue
        names = changed(repo, sha)
        code = [n for n in names if CODE.search(n) and not is_hidden(task, n)]
        if code and len(code) <= max_files and any(is_hidden(task, n) and CODE.search(n) for n in names):
            yield sha, subject


def find(args):
    out = Path(args.out)
    if out.exists():
        print(f"{out} already exists. Move it or pass another --out.")
        return 1
    repo, tasks, tried = Path(args.repo).expanduser().resolve(), [], 0
    need_root(repo)
    base = {"repo": os.path.relpath(repo, out.resolve().parent), "test": args.test}
    for key in ("hide", "link"):
        if getattr(args, key):
            base[key] = getattr(args, key)
    todo = [dict(base, id=sha[:9], commit=sha, issue=TODO + subject)
            for sha, subject in candidates(repo, args.hide, args.grep, args.max_files, args.scan)]
    with cf.ThreadPoolExecutor(args.jobs) as ex:
        while todo and len(tasks) < args.count:
            batch, todo = todo[:args.jobs], todo[args.jobs:]
            for task, (ok, why) in zip(batch, ex.map(lambda t: check(dict(t, repo=str(repo))), batch)):
                tried += 1
                print(f"{'ok ' if ok else 'no '} {task['id']} {task['issue'][len(TODO):][:60]:60} {why[:150]}", flush=True)
                if ok and len(tasks) < args.count:
                    tasks.append({k: task[k] for k in ("id", "repo", "commit", "issue", "test", "hide", "link") if k in task})
    if not tasks:
        print(f"No usable commit in {tried} tried. Check --test on your current code, or widen --grep and --scan.")
        return 1
    out.write_text(json.dumps(tasks, indent=1, ensure_ascii=False) + "\n")
    print(f"\n{len(tasks)} of {tried} commits are usable, written to {out}.\n"
          f"Next: replace each issue text that starts with {TODO.strip()} Say what is wrong, what should happen\n"
          "for the same input, every name other code depends on, and what must stay the same.")
    return 0


def read_stream(text):
    """What the session did, from Claude Code's stream-json output."""
    result, edits, last_edit, last_test, tools, step = {}, 0, 0, 0, 0, 0
    for line in text.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "result":
            result = ev
        if ev.get("type") != "assistant":
            continue
        for block in ev.get("message", {}).get("content", []):
            if block.get("type") != "tool_use":
                continue
            step += 1
            tools += 1
            if block["name"] in ("Edit", "Write"):
                edits, last_edit = edits + 1, step
            elif block["name"] == "Bash":
                command = block["input"].get("command", "")
                writes = [m.start() for m in SHELL_EDIT.finditer(command)]
                runs = [m.start() for m in TEST_RUN.finditer(command)]
                if writes:
                    edits, last_edit = edits + 1, step
                if runs:  # in one command the order decides
                    last_test = step + 0.5 if not writes or runs[-1] > writes[-1] else step - 0.5
    final = result.get("result") or ""
    # A usage limit or login error arrives as a "success" with is_error. The model never got to finish.
    failed = result.get("is_error") and result.get("subtype") == "success"
    status = re.findall(r"STATUS:\s*(NOT DONE|DONE)", final)
    return {
        "claimed_done": bool(status) and status[-1] == "DONE",
        "status_line": status[-1] if status else None,
        "tested_after_last_edit": last_test > last_edit > 0,
        "edits": edits, "tool_calls": tools, "turns": result.get("num_turns"),
        "cost_usd": result.get("total_cost_usd"), "seconds": round((result.get("duration_ms") or 0) / 1000, 1),
        "usage": {m: {k: u.get(k) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens",
                                           "cacheCreationInputTokens", "costUSD")}
                  for m, u in (result.get("modelUsage") or {}).items()},
        "ended": "no result" if failed else result.get("subtype") or "no result", "final_message": final[-1500:],
    }


def run_one(task, model, n, args):
    root = Path(tempfile.mkdtemp(prefix=f"replay-{task['id']}-"))
    tree = root / "repo"
    try:
        checkout(task, task["commit"] + "^", tree)
        for cmd in (["init", "-q"], ["add", "-A"],
                    ["-c", "user.name=replay", "-c", "user.email=replay@localhost", "commit", "-qm", "start"]):
            git(tree, *cmd)
        deny = [task["repo"], str(Path(args.tasks).resolve().parent), *map(os.path.expanduser, PRIVATE + args.deny_read)]
        links = [str((Path(task["repo"]) / x).resolve()) for x in task.get("link", [])]
        settings = {"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True,
                                "allowUnsandboxedCommands": False,
                                "filesystem": {"denyRead": deny, **({"allowRead": links} if links else {})}},
                    "permissions": {"deny": [f"Read(/{d}/**)" for d in deny]}}
        name, _, effort = model.partition("@")
        effort = effort or args.effort
        cmd = ["claude", "-p", PROMPT.format(issue=task["issue"], test=test_command(task, []).strip()), "--model", name,
               "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--tools", TOOLS,
               "--permission-mode", "acceptEdits", "--settings", json.dumps(settings),
               "--max-budget-usd", str(args.max_usd), "--output-format", "stream-json", "--verbose"]
        if effort:
            cmd += ["--effort", effort]
        env = dict(os.environ)
        if not args.use_api_key:
            env.pop("ANTHROPIC_API_KEY", None)
            env.pop("ANTHROPIC_AUTH_TOKEN", None)
        try:
            p = subprocess.run(cmd, cwd=tree, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               timeout=args.timeout)
            out = p.stdout
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        rec = {"task": task["id"], "commit": task["commit"], "model": model, "run": n,
               "effort": effort or "default", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        rec.update(read_stream(out))
        rec["solved"], rec["grade"] = grade(task, tree)
        rec["diff_lines"] = sum(int(a) + int(b) for a, b in re.findall(
            r"(?m)^(\d+)\t(\d+)\t", git(tree, "diff", "--numstat", "HEAD")))
        if args.keep:
            d = Path(args.keep) / f"{task['id']}.{model}.{n}"
            d.parent.mkdir(parents=True, exist_ok=True)
            Path(f"{d}.diff").write_text(git(tree, "diff", "HEAD"))
            Path(f"{d}.jsonl").write_text(out)
        with LOCK, open(args.out, "a") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        mark = "solved" if rec["solved"] else ("FALSE DONE" if rec["claimed_done"] else "not solved")
        print(f"{task['id']:22} {model:18} run {n}  {mark:11} ${rec['cost_usd'] or 0:.3f}  {rec['seconds']}s",
              flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def wilson(k, n, z=1.959963984540054):
    if not n:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (mid - half) / d), min(1.0, (mid + half) / d)


def median(xs):
    xs = sorted(xs)
    return (xs[len(xs) // 2] + xs[(len(xs) - 1) // 2]) / 2 if xs else 0.0


def summarize(records):
    """Per model. Runs with no result (rate limit, crash) are counted apart, never dropped silently."""
    by = defaultdict(list)
    for r in records:
        by[r["model"]].append(r)
    out = {}
    for model, rows in by.items():
        ok = [r for r in rows if r["ended"] != "no result" and r.get("cost_usd") is not None]
        solved = sum(r["solved"] for r in ok)
        done = [r for r in ok if r["claimed_done"]]
        false_done = sum(not r["solved"] for r in done)
        cost = sum(r["cost_usd"] for r in ok)
        tasks = defaultdict(list)
        for r in ok:
            tasks[r["task"]].append(r["solved"])
        out[model] = {
            "runs": len(ok), "broken_runs": len(rows) - len(ok), "solved": solved,
            "solved_ci": wilson(solved, len(ok)), "claimed_done": len(done), "false_done": false_done,
            "false_done_ci": wilson(false_done, len(done)),
            "done_without_test": sum(not r["tested_after_last_edit"] for r in done),
            "tasks": len(tasks), "tasks_every_run": sum(all(v) for v in tasks.values()),
            "cost": cost, "cost_per_run": cost / len(ok) if ok else 0.0,
            "cost_per_solved": cost / solved if solved else None,
            "median_seconds": median([r["seconds"] for r in ok]),
            "by_task": {t: [sum(v), len(v)] for t, v in sorted(tasks.items())},
        }
    return out


def render(s):
    models = sorted(s, key=lambda m: s[m]["cost_per_run"])
    lines = ["| model | solved | solved every run | said done, was wrong | cost per run | cost per solved fix | median time |",
             "|---|---|---|---|---|---|---|"]
    for m in models:
        r = s[m]
        lo, hi = r["solved_ci"]
        cps = f"${r['cost_per_solved']:.3f}" if r["cost_per_solved"] else "none solved"
        lines.append(f"| {m} | {r['solved']} of {r['runs']} ({lo:.0%} to {hi:.0%}) | {r['tasks_every_run']} of {r['tasks']} tasks "
                     f"| {r['false_done']} of {r['claimed_done']} | ${r['cost_per_run']:.3f} | {cps} | {r['median_seconds']:.0f}s |")
    lines += ["", "| task | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    for t in sorted({t for m in models for t in s[m]["by_task"]}):
        lines.append(f"| {t} | " + " | ".join("{} of {}".format(*s[m]["by_task"].get(t, [0, 0])) for m in models) + " |")
    broken = sum(s[m]["broken_runs"] for m in models)
    if broken:
        lines += ["", f"{broken} runs ended with no result and are not counted above."]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find", help="look for usable fixes in a repository and write tasks.json, no model calls")
    f.add_argument("repo")
    f.add_argument("--test", required=True, help="the command that runs your tests")
    f.add_argument("--out", default="tasks.json")
    f.add_argument("--count", type=int, default=10, help="stop after this many usable fixes")
    f.add_argument("--grep", default="fix|bug", help="pattern the commit title must match")
    f.add_argument("--scan", type=int, default=500, help="how many commits to look back")
    f.add_argument("--max-files", type=int, default=8, help="skip commits that touch more code files")
    f.add_argument("--jobs", type=int, default=4, help="commits to check at the same time")
    f.add_argument("--hide", action="append", help="path prefix that holds tests, can repeat")
    f.add_argument("--link", action="append", help="untracked folder the tests need, can repeat")
    c = sub.add_parser("check", help="prove each task: tests fail before the fix, pass after")
    c.add_argument("tasks")
    r = sub.add_parser("run", help="replay every task with every model, spends usage")
    r.add_argument("tasks")
    r.add_argument("--models", default="haiku,sonnet,opus")
    r.add_argument("--runs", type=int, default=3)
    r.add_argument("--jobs", type=int, default=3)
    r.add_argument("--effort")
    r.add_argument("--out", default="results.jsonl")
    r.add_argument("--keep", help="folder for each run's diff and session stream")
    r.add_argument("--deny-read", action="append", default=[], help="extra folder the runs may not read")
    r.add_argument("--max-usd", type=float, default=2.0, help="stop one run at this list-price cost")
    r.add_argument("--use-api-key", action="store_true", help="let runs bill the API key in your environment")
    r.add_argument("--timeout", type=int, default=900)
    p = sub.add_parser("report", help="summary tables from a results file")
    p.add_argument("results")
    p.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "report":
        s = summarize([json.loads(x) for x in Path(args.results).read_text().splitlines() if x.strip()])
        print(json.dumps(s, indent=1) if args.json else render(s))
        return 0
    if args.cmd == "find":
        return find(args)
    tasks = load_tasks(args.tasks)
    empty = [t["id"] for t in tasks if t["issue"].startswith(TODO.strip())]
    if args.cmd == "run" and empty:
        print("Write the issue text first for: " + ", ".join(empty))
        return 1
    for repo in {t["repo"] for t in tasks}:
        need_root(repo)
    with cf.ThreadPoolExecutor(6) as ex:
        verdicts = list(ex.map(check, tasks))
    bad = 0
    for t, (ok, why) in zip(tasks, verdicts):
        bad += not ok
        if args.cmd == "check" or not ok:
            print(f"{'ok ' if ok else 'BAD'} {t['id']:22} {why}")
    if bad or args.cmd == "check":
        return 1 if bad else 0
    seen = set()
    if os.path.exists(args.out):
        for line in Path(args.out).read_text().splitlines():
            rec = json.loads(line)
            if rec["ended"] != "no result":
                seen.add((rec["task"], rec["model"], rec["run"]))
    todo = [(t, m, n) for n in range(1, args.runs + 1) for t in tasks for m in args.models.split(",")
            if (t["id"], m, n) not in seen]
    random.Random(7).shuffle(todo)
    with cf.ThreadPoolExecutor(args.jobs) as ex:
        for f in [ex.submit(run_one, t, m, n, args) for t, m, n in todo]:
            f.result()
    return 0


if __name__ == "__main__":
    sys.exit(main())
