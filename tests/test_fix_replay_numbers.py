"""The README numbers of experiment 4 are recomputed from the raw records."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments" / "fix-replay"
spec = importlib.util.spec_from_file_location("fix_replay_analyze", EXP / "analyze.py")
an = importlib.util.module_from_spec(spec)
spec.loader.exec_module(an)
NAMES = {"haiku": "Haiku 5.5", "sonnet": "Sonnet 5.6", "opus": "Opus 5.6"}


def test_readme_table_and_totals_match_the_records():
    readme = (ROOT / "README.md").read_text()
    one, two = an.load("run-2026-12-23.jsonl"), an.load("run-2026-12-23-one-line.jsonl")
    s1, s2 = an.rf.summarize(one), an.rf.summarize(two)
    for m, name in NAMES.items():
        a, b = s1[m], s2[m]
        assert (f"| {name} | {a['solved']} of {a['runs']} | ${a['cost_per_solved']:.3f} | "
                f"{b['solved']} of {b['runs']} | ${b['cost_per_solved']:.3f} |") in readme
    assert f"{len(one) + len(two)} runs, ${sum(r['cost_usd'] for r in one + two):.2f} at API list price" in readme
    failed = [r for r in two if not r["solved"]]
    assert all(r["claimed_done"] for r in two) and (len(two), len(failed)) == (60, 40)


def test_review_table_covers_every_failed_run():
    rows = [x.split("|") for x in (EXP / "REVIEW.md").read_text().splitlines() if x.startswith("| ")][1:]
    kinds = {}
    for r in rows:
        kinds[r[4].strip()] = kinds.get(r[4].strip(), 0) + int(r[2].split()[0])
    assert kinds == {"not in the line": 32, "different behavior": 8}


def test_results_file_is_current(tmp_path):
    before = (EXP / "RESULTS.md").read_text()
    an.main()
    assert (EXP / "RESULTS.md").read_text() == before
