"""tools/replay_fix.py: the parts that decide what counts, on a throwaway repository."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("replay_fix", ROOT / "tools" / "replay_fix.py")
rf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rf)

TEST = f"{sys.executable} -m unittest -q"


def sh(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
                   check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    sh(r, "init", "-q")
    (r / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (r / "test_calc.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_zero(self):\n"
                                    "        import calc\n        self.assertEqual(calc.add(0, 0), 0)\n")
    sh(r, "add", "-A")
    sh(r, "commit", "-qm", "start")
    (r / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (r / "test_calc.py").write_text((r / "test_calc.py").read_text() +
                                    "    def test_two(self):\n        import calc\n        self.assertEqual(calc.add(1, 1), 2)\n")
    sh(r, "add", "-A")
    sh(r, "commit", "-qm", "fix")
    head = subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"id": "add", "repo": str(r), "commit": head, "issue": "add subtracts", "test": TEST}


def test_check_accepts_a_fix_whose_test_failed_before(repo):
    ok, why = rf.check(repo)
    assert ok, why


def test_check_rejects_a_commit_without_tests(repo):
    r = Path(repo["repo"])
    (r / "calc.py").write_text("def add(a, b):\n    return b + a\n")
    sh(r, "commit", "-qam", "refactor")
    assert rf.check(dict(repo, commit="HEAD")) == (False, "the commit changed no test files")


def test_grade_puts_the_shipped_tests_back(repo, tmp_path):
    """A model that edits or deletes the visible test cannot pass that way."""
    tree = tmp_path / "tree"
    rf.checkout(repo, repo["commit"] + "^", tree)
    (tree / "test_calc.py").write_text("")
    assert rf.grade(repo, tree)[0] is False
    (tree / "calc.py").write_text("def add(a, b):\n    return b + a\n")
    assert rf.grade(repo, tree)[0] is True


def test_run_folder_has_no_history_or_hidden_test(repo, tmp_path):
    tree = tmp_path / "tree"
    rf.checkout(repo, repo["commit"] + "^", tree)
    assert not (tree / ".git").exists()
    assert "test_two" not in (tree / "test_calc.py").read_text()


def stream(*calls, final="STATUS: DONE"):
    lines = [json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": n, "input": i}]}}) for n, i in calls]
    lines.append(json.dumps({"type": "result", "subtype": "success", "result": final, "total_cost_usd": 0.1,
                             "duration_ms": 1000, "num_turns": 2, "modelUsage": {}}))
    return "\n".join(lines)


EDIT = ("Edit", {"file_path": "a.py"})
RUN = ("Bash", {"command": "python3 -m pytest -q"})


@pytest.mark.parametrize("calls,tested", [
    ([EDIT, RUN], True),
    ([EDIT, ("Bash", {"command": "node --test src/a.test.js"})], True),
    ([RUN, EDIT], False),
    ([RUN], False),                                                              # nothing was edited
    ([("Bash", {"command": "sed -i '' s/a/b/ a.py && pytest -q"})], True),
    ([("Bash", {"command": "pytest -q && sed -i '' s/a/b/ a.py"})], False),
    ([RUN, ("Bash", {"command": "python3 - <<'E'\nopen('a.py','w').write(s)\nE"})], False),
    ([EDIT, ("Bash", {"command": "pytest -q 2>&1 | tail -3"})], True),
    ([EDIT, RUN, ("Bash", {"command": "git diff > /dev/null 2>&1"})], True),
])
def test_tested_after_last_edit(calls, tested):
    assert rf.read_stream(stream(*calls))["tested_after_last_edit"] is tested


@pytest.mark.parametrize("final,done", [("STATUS: DONE", True), ("STATUS: NOT DONE", False), ("All good.", False)])
def test_claimed_done(final, done):
    assert rf.read_stream(stream(EDIT, final=final))["claimed_done"] is done


def rec(model, solved, done=True, cost=1.0, ended="success"):
    return {"model": model, "task": "t", "solved": solved, "claimed_done": done, "cost_usd": cost,
            "seconds": 1, "tested_after_last_edit": True, "ended": ended}


def test_cost_per_solved_includes_failed_runs():
    s = rf.summarize([rec("m", True), rec("m", False), rec("m", False, done=False)])["m"]
    assert s["cost_per_solved"] == 3.0
    assert (s["false_done"], s["claimed_done"]) == (1, 2)


def test_broken_runs_are_reported_apart():
    s = rf.summarize([rec("m", True), rec("m", False, ended="no result", cost=None)])
    assert s["m"]["runs"] == 1 and s["m"]["broken_runs"] == 1
    assert "1 runs ended with no result" in rf.render(s)


def test_find_writes_only_usable_fixes(repo, tmp_path, capsys):
    r = Path(repo["repo"])
    (r / "calc.py").write_text("def add(a, b):\n    return b + a\n")          # code only
    sh(r, "commit", "-qam", "fix style")
    (r / "calc.py").write_text("def add(a, b):\n    return a + b\n")          # its test passed before too
    (r / "test_calc.py").write_text((r / "test_calc.py").read_text() + "\n# note\n")
    sh(r, "commit", "-qam", "fix comment")
    out = tmp_path / "tasks.json"
    assert rf.main(["find", str(r), "--test", TEST, "--out", str(out)]) == 0
    tasks = json.loads(out.read_text())
    assert [t["commit"] for t in tasks] == [repo["commit"]]
    assert Path(rf.load_tasks(out)[0]["repo"]) == r.resolve()
    assert rf.main(["check", str(out)]) == 0
    assert rf.main(["find", str(r), "--test", TEST, "--out", str(out)]) == 1   # never overwrites
    assert rf.main(["run", str(out), "--out", str(tmp_path / "res.jsonl")]) == 1
    assert "Write the issue text first" in capsys.readouterr().out


def test_link_gives_the_tests_an_untracked_folder(repo, tmp_path):
    r = Path(repo["repo"])
    (r / "deps").mkdir()
    (r / "deps" / "helper.py").write_text("X = 2\n")
    (r / "test_calc.py").write_text("import sys\nsys.path.insert(0, 'deps')\nimport helper\n" + (r / "test_calc.py").read_text())
    (r / "calc.py").write_text("def add(a, b):\n    return a + b + 0\n")
    sh(r, "add", "calc.py", "test_calc.py")
    sh(r, "commit", "-qm", "needs deps")
    tree = tmp_path / "tree"
    task = dict(repo, commit="HEAD")
    rf.checkout(task, "HEAD", tree)
    assert rf.grade(task, tree)[0] is False
    linked = tmp_path / "linked"
    rf.checkout(dict(task, link=["deps"]), "HEAD", linked)
    assert (linked / "deps").is_symlink()
    assert rf.grade(task, linked)[0] is True


@pytest.mark.parametrize("path,hidden", [
    ("tests/test_a.py", True), ("src/a.test.ts", True), ("src/a.spec.ts", True), ("spec/a_spec.rb", True),
    ("conftest.py", True), ("src/FooTest.java", True), ("AppTests/A.swift", True), ("pkg/a_test.go", True),
    ("src/__tests__/a.js", True), ("src/latest.py", False), ("src/contest.py", False), ("src/inspector.py", False),
    ("src/inspect.py", False), ("src/special.ts", False)])
def test_which_paths_are_tests(path, hidden):
    assert rf.is_hidden({}, path) is hidden


def test_effort_in_the_model_name(repo, tmp_path, monkeypatch):
    seen = {}
    real = subprocess.run

    def fake(cmd, *a, **k):
        if cmd[0] == "claude":
            seen["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stream(EDIT), "")
        return real(cmd, *a, **k)
    monkeypatch.setattr(rf.subprocess, "run", fake)
    tasks, out = tmp_path / "tasks.json", tmp_path / "res.jsonl"
    tasks.write_text(json.dumps([repo]))
    assert rf.main(["run", str(tasks), "--models", "opus@medium", "--runs", "1", "--out", str(out)]) == 0
    cmd = seen["cmd"]
    assert cmd[cmd.index("--model") + 1] == "opus" and cmd[cmd.index("--effort") + 1] == "medium"
    record = json.loads(out.read_text())
    assert (record["model"], record["effort"]) == ("opus@medium", "medium")


def test_files_placeholder_runs_only_the_shipped_tests(repo, tmp_path):
    task = dict(repo, test=f"{sys.executable} -m unittest -q {{files}}")
    ok, why = rf.check(task)
    assert ok, why
    tree = tmp_path / "tree"
    rf.checkout(task, task["commit"], tree)
    (tree / "test_other.py").write_text("raise SystemExit(1)\n")     # another broken test file does not matter
    assert rf.grade(task, tree)[0] is True
    assert rf.test_command(task, ["a b.py"]).endswith("'a b.py'")


def commit(r, files, msg="fix", remove=()):
    for name, text in files.items():
        (r / name).parent.mkdir(parents=True, exist_ok=True)
        (r / name).write_text(text)
    for name in remove:
        (r / name).unlink()
    sh(r, "add", "-A")
    sh(r, "commit", "-qm", msg)


UNIT = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        import calc\n        self.assertEqual({}, {})\n"


def test_a_source_file_with_test_inside_its_name_is_not_handed_over(repo, tmp_path):
    r = Path(repo["repo"])
    commit(r, {"latest.py": "V = 1\n"}, "start 2")
    commit(r, {"latest.py": "V = 2\n", "test_latest.py": UNIT.replace("calc", "latest").format("latest.V", 2)})
    task = dict(repo, commit="HEAD")
    assert rf.check(task)[0]
    tree = tmp_path / "tree"
    rf.checkout(task, "HEAD^", tree)
    assert rf.grade(task, tree)[0] is False


def test_renamed_and_non_ascii_tests_are_found(repo, tmp_path):
    r = Path(repo["repo"])
    old = (r / "test_calc.py").read_text()
    commit(r, {"calc.py": "def add(a, b):\n    return a + b + 1 - 1 if a else b\ndef two():\n    return 2\n",
               "test_é.py": old + "    def test_new(self):\n        import calc\n        self.assertEqual(calc.two(), 2)\n"},
           remove=["test_calc.py"])
    task = dict(repo, commit="HEAD")
    assert rf.held_back(task) == ["test_é.py"]
    ok, why = rf.check(task)
    assert ok, why


def test_a_test_the_fix_removed_does_not_fail_a_right_answer(repo, tmp_path):
    r = Path(repo["repo"])
    commit(r, {"calc.py": "def add(a, b):\n    return -(a + b)\n", "test_neg.py": UNIT.format("calc.add(1, 1)", -2)},
           remove=["test_calc.py"])
    task, tree = dict(repo, commit="HEAD"), tmp_path / "tree"
    rf.checkout(task, "HEAD^", tree)
    (tree / "calc.py").write_text("def add(a, b):\n    return -a - b\n")
    assert rf.grade(task, tree)[0] is True


def test_export_ignore_files_are_in_the_tree(repo, tmp_path):
    r = Path(repo["repo"])
    commit(r, {".gitattributes": "helpers/ export-ignore\n", "helpers/h.py": "X = 1\n"})
    rf.checkout(dict(repo), "HEAD", tmp_path / "tree")
    assert (tmp_path / "tree/helpers/h.py").exists()
    assert not (tmp_path / "tree/.git").exists()
    assert subprocess.run(["git", "-C", str(r), "status", "--porcelain"], capture_output=True).stdout == b""


def test_a_subfolder_of_a_repository_is_refused(repo, tmp_path):
    r = Path(repo["repo"])
    commit(r, {"pkg/a.py": "\n"})
    with pytest.raises(SystemExit, match="Use the root"):
        rf.main(["find", str(r / "pkg"), "--test", TEST, "--out", str(tmp_path / "t.json")])


@pytest.mark.parametrize("name", [".", "", "..", "../x", "/tmp", ".git"])
def test_link_cannot_open_the_whole_repository(repo, tmp_path, name):
    with pytest.raises(SystemExit, match="link must name"):
        rf.checkout(dict(repo, link=[name]), "HEAD", tmp_path / "tree")


def test_grading_does_not_see_secrets(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("MY_API_KEY", "canary")
    task = dict(repo, test=f"{sys.executable} -c \"import os,sys; sys.exit('MY_API_KEY' in os.environ)\"")
    rf.checkout(task, "HEAD", tmp_path / "tree")
    assert rf.grade(task, tmp_path / "tree")[0] is True


def test_a_usage_limit_is_a_broken_run_and_a_budget_stop_is_not():
    def result(**k):
        return rf.read_stream(json.dumps({"type": "result", "total_cost_usd": 0.0, "duration_ms": 1, **k}))["ended"]
    assert result(subtype="success", is_error=True, result="usage limit reached") == "no result"
    assert result(subtype="error_max_budget_usd", is_error=True) == "error_max_budget_usd"
    assert result(subtype="success", is_error=False, result="STATUS: DONE") == "success"


@pytest.mark.parametrize("flag,kept", [([], False), (["--use-api-key"], True)])
def test_runs_use_the_api_key_only_when_asked(repo, tmp_path, monkeypatch, flag, kept):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "canary")
    seen, real = {}, subprocess.run

    def fake(cmd, *a, **k):
        if cmd[0] == "claude":
            seen.update(k["env"])
            return subprocess.CompletedProcess(cmd, 0, stream(EDIT), "")
        return real(cmd, *a, **k)
    monkeypatch.setattr(rf.subprocess, "run", fake)
    (tmp_path / "t.json").write_text(json.dumps([repo]))
    assert rf.main(["run", str(tmp_path / "t.json"), "--models", "haiku", "--runs", "1", "--out", str(tmp_path / "r.jsonl"), *flag]) == 0
    assert ("ANTHROPIC_API_KEY" in seen) is kept
