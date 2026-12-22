"""Verdicts for the pre-registered hypotheses, from the committed run files.

    python3 experiments/fix-replay/analyze.py            # prints RESULTS.md and writes results/summary.json
"""
import importlib.util
import json
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("replay_fix", HERE.parents[1] / "tools" / "replay_fix.py")
rf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rf)

# USD per million tokens, platform.claude.com pricing page, read 2026-12-23:
# input, one-hour cache write, cache read, output
LIST = {"claude-haiku-5-5": (0.10, 0.20, 0.01, 0.50), "claude-sonnet-5-6": (2, 4, 0.10, 10),
        "claude-opus-5-6": (4, 8, 0.20, 20)}
# Tests that failed before the shipped fix, from `replay_fix.py check`.
FAILED_BEFORE = {"vercel-install": 1, "redact-paths": 7, "more-runners": 11, "ledger-tail": 1, "node-test": 11,
                 "grep-counts": 3, "report-session": 3, "pipe-masked": 5, "codex-payload": 2, "shell-edits": 27}


def load(name):
    p = HERE / "results" / name
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def share_passed(r):
    m = re.search(r"(\d+) failed", r["grade"])
    e = re.search(r"(\d+) errors?", r["grade"])
    if r["solved"]:
        return 1.0
    if e or not m:
        return 0.0
    return max(0.0, 1 - int(m[1]) / FAILED_BEFORE[r["task"]])


def recomputed(r):
    """List price from the token counts. Haiku requests over 100k tokens cost more, so this is a floor for Haiku."""
    total = 0.0
    for model, u in r["usage"].items():
        i, w, c, o = LIST[model]
        total += (u["inputTokens"] * i + u["cacheCreationInputTokens"] * w + u["cacheReadInputTokens"] * c +
                  u["outputTokens"] * o) / 1e6
    return total


def pts(x):
    return f"{100 * x:.0f} points"


def main():
    one, two = load("run-2026-12-23.jsonl"), load("run-2026-12-23-one-line.jsonl")
    s1, s2 = rf.summarize(one), rf.summarize(two)
    rate = lambda s, m: s[m]["solved"] / s[m]["runs"]
    out = ["# Results: fix replay", "", "Written by `analyze.py` from the files in `results/`.", "",
           f"## Stage 1: full issue text, {len(one)} runs", "", rf.render(s1), ""]
    cps = {m: s1[m]["cost_per_solved"] for m in s1}
    fd = {m: s1[m]["false_done"] / max(1, s1[m]["claimed_done"]) for m in s1}
    done = sum(s1[m]["claimed_done"] for m in s1)
    untested = sum(s1[m]["done_without_test"] for m in s1)
    v = [("H1", "Haiku cost per solved <= 50% of Opus", f"{cps['haiku'] / cps['opus']:.1%}", cps["haiku"] <= .5 * cps["opus"]),
         ("H2", "Opus solves at least 20 points more than Haiku", pts(rate(s1, "opus") - rate(s1, "haiku")),
          rate(s1, "opus") - rate(s1, "haiku") >= .2),
         ("H3", "false-done rate >= 20% for some model", f"highest {max(fd.values()):.1%}", max(fd.values()) >= .2),
         ("H4", "Sonnet within 10 points of Opus and cost per solved <= 60%",
          f"{pts(rate(s1, 'opus') - rate(s1, 'sonnet'))}, {cps['sonnet'] / cps['opus']:.1%}",
          rate(s1, "opus") - rate(s1, "sonnet") <= .1 and cps["sonnet"] <= .6 * cps["opus"]),
         ("H5", "done without a test run after the last edit <= 5%", f"{untested} of {done}", untested <= .05 * done)]
    share = {}
    if two:
        groups = defaultdict(list)
        for r in two:
            groups[r["model"]].append(share_passed(r))
        share = {m: sum(x) / len(x) for m, x in groups.items()}
        drop = sum(rate(s1, m) - rate(s2, m) for m in s1) / len(s1)
        gap = max(rate(s1, m) for m in s1) - min(rate(s1, m) for m in s1)
        d2 = sum(s2[m]["claimed_done"] for m in s2)
        f2 = sum(s2[m]["false_done"] for m in s2)
        v += [("H6", "drop from full issue to one line is larger than the gap between models",
               f"{pts(drop)} against {pts(gap)}", drop > gap),
              ("H7", "one line: Opus solves at least 20 points more than Haiku",
               pts(rate(s2, "opus") - rate(s2, "haiku")), rate(s2, "opus") - rate(s2, "haiku") >= .2),
              ("H8", "one line: false-done rate >= 30%, all models", f"{f2} of {d2}, {f2 / d2:.0%}", f2 >= .3 * d2)]
        out += [f"## Stage 2: one-line issue, {len(two)} runs", "", rf.render(s2), "",
                "| model | average share of the new tests passed |", "|---|---|",
                *[f"| {m} | {share[m]:.0%} |" for m in sorted(share)], ""]
    out += ["## Hypotheses", "", "| id | claim | observed | verdict |", "|---|---|---|---|",
            *[f"| {i} | {c} | {o} | {'**SUPPORTED**' if ok else '**FALSIFIED**'} |" for i, c, o, ok in v], ""]
    rows = [r for r in one + two if r.get("cost_usd")]
    out += ["## Cost check", "", "Claude Code's own cost next to the same tokens at the list price read on 2026-12-23.", "",
            "| model | reported | recomputed |", "|---|---|---|"]
    for m in ("haiku", "sonnet", "opus"):
        mine = [r for r in rows if r["model"] == m]
        out.append(f"| {m} | ${sum(r['cost_usd'] for r in mine):.3f} | ${sum(map(recomputed, mine)):.3f} |")
    served = sorted({x for r in rows for x in r["usage"]})
    out += ["", f"Models that answered: {', '.join(served)}.", f"All runs together: ${sum(r['cost_usd'] for r in rows):.2f} at list price."]
    text = "\n".join(out) + "\n"
    (HERE / "RESULTS.md").write_text(text)
    (HERE / "results" / "summary.json").write_text(json.dumps(
        {"stage1": s1, "stage2": s2, "share_passed": share, "verdicts": [list(x) for x in v]}, indent=1) + "\n")
    print(text)


if __name__ == "__main__":
    main()
