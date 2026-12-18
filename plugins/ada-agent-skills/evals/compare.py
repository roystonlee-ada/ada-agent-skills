#!/usr/bin/env python3
"""Compare a skills-on run against a skills-off run of the same cases.

    python3 evals/compare.py <with.json> [<without.json>] [--baseline <earlier-with.json>] [--md out.md]

Score per run = share of graders passed, leaving out `skill-fired`, so a case
scores what the agent did, not whether it loaded the skill. A gap counts only
when the two cases' score ranges across runs do not overlap. `--baseline`
compares the skills-on run with an earlier skills-on run by the same rule.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

BEYOND = "yes"
WORSE = "worse"
NOISE = "within noise"
NO_SIGNAL = "passes without skills"
SAME = "same, all pass"
ONE_RUN = "1 run, noise unknown"
SATURATED = 0.95


def load(path: str) -> dict:
    out = {}
    for case in json.load(open(path))["cases"]:
        runs = [r for arm in case["arms"].values() for r in arm]
        fired, scores, fails, errors = [], [], defaultdict(int), []
        for r in runs:
            if r.get("error") and not r.get("graders"):
                errors.append(r["error"][:80])
                continue
            gs = r.get("graders", [])
            sf = [g for g in gs if g["name"] == "skill-fired"]
            if sf:
                fired.append(bool(sf[0]["passed"]))
            rest = [g for g in gs if g["name"] != "skill-fired"] or gs
            scores.append(sum(bool(g["passed"]) for g in rest) / len(rest))
            for g in rest:
                if not g["passed"]:
                    fails[g["name"]] += 1
        out[case["name"]] = {"tags": case.get("tags") or [], "runs": len(scores), "fired": fired,
                             "scores": scores, "score": sum(scores) / len(scores) if scores else None,
                             "fails": dict(fails), "errors": errors}
    return out


def gap(new: list[float], old: list[float], both_pass: str) -> str:
    if not new or not old:
        return "-"
    if min(new) == 1.0 and min(old) == 1.0:
        return both_pass
    if len(new) < 2 or len(old) < 2:
        return ONE_RUN
    if min(new) > max(old):
        return BEYOND
    if max(new) < min(old):
        return WORSE
    return NOISE


def pct(x) -> str:
    return "-" if x is None else f"{round(100 * x)}%"


def cell(c: dict | None) -> str:
    if not c or not c["scores"]:
        return "-"
    lo, hi = min(c["scores"]), max(c["scores"])
    return pct(c["score"]) + ("" if lo == hi else f" ({pct(lo)}-{pct(hi)})")


def option(name: str) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


def scores_of(runs: dict, name: str) -> list[float]:
    return runs.get(name, {}).get("scores", [])


def table(on: dict, off: dict, base: dict) -> list[str]:
    head = ["Case", "Skill fired", "Skills on", "Skills off", "Skills add"]
    if base:
        head += ["Before", "Change vs before"]
    head.append("Failed checks (skills on)")
    rows = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for n in sorted(on, key=lambda n: (on[n]["score"] if on[n]["score"] is not None else -1, n)):
        c = on[n]
        fired = f"{sum(c['fired'])}/{len(c['fired'])}" if c["fired"] else "-"
        fails = ", ".join(f"{k} x{v}" for k, v in c["fails"].items()) or ("error: " + c["errors"][0] if c["errors"] else "-")
        row = [n, fired, cell(c), cell(off.get(n)), gap(c["scores"], scores_of(off, n), NO_SIGNAL)]
        if base:
            change = gap(c["scores"], scores_of(base, n), SAME)
            row += [cell(base.get(n)), "better" if change == BEYOND else change]
        rows.append("| " + " | ".join(row + [fails]) + " |")
    return rows


def tally(verdicts: list[str], order: tuple[str, ...], lead: str) -> str:
    counts = {v: verdicts.count(v) for v in order if verdicts.count(v)}
    rest = ", ".join(f"{k} {v}" for k, v in counts.items() if k not in (BEYOND, "better"))
    return f"{lead} {counts.get(order[0], 0)} of {len(verdicts)} cases" + (f" ({rest})." if rest else ".")


def summary(on: dict, off: dict, base: dict) -> list[str]:
    lines = []
    paired = [n for n in on if n in off]
    if paired:
        verdicts = [gap(on[n]["scores"], off[n]["scores"], NO_SIGNAL) for n in paired]
        lines.append(tally(verdicts, (BEYOND, NOISE, NO_SIGNAL, WORSE, ONE_RUN, "-"),
                           "Skills add more than the run-to-run spread on"))
    if base:
        verdicts = [gap(on[n]["scores"], scores_of(base, n), SAME) for n in on]
        verdicts = ["better" if v == BEYOND else v for v in verdicts]
        lines.append(tally(verdicts, ("better", WORSE, NOISE, SAME, ONE_RUN, "-"), "Better than before on"))
    scored = [s for c in on.values() for s in c["scores"]]
    if scored and sum(scored) / len(scored) >= SATURATED:
        lines.append(f"Skills-on score is {pct(sum(scored) / len(scored))}, at or above {pct(SATURATED)}: "
                     "the suite has little headroom, so a skill edit that makes things worse may still score the same. "
                     "Add harder cases before using this suite to choose between skill versions.")
    return lines


def main() -> None:
    md, baseline = option("--md"), option("--baseline")
    args = [a for a in sys.argv[1:] if not a.startswith("--") and a not in (md, baseline)]
    on = load(args[0])
    off = load(args[1]) if len(args) > 1 else {}
    base = load(baseline) if baseline else {}
    costs = ", ".join(f"{p.rsplit('/', 1)[-1]} ${json.load(open(p)).get('costUsd') or 0:.2f}" for p in args)
    text = "\n".join(table(on, off, base) + [""] + summary(on, off, base) + ["", "Cost: " + costs])
    print(text)
    if md:
        open(md, "w").write(text + "\n")


if __name__ == "__main__":
    main()
