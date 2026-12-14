import json
import pathlib
import sys

AGREEMENT_BAR = 0.9
INVALID_SHARE_BAR = 0.2
VERDICTS = {"pass", "fail"}
RUN_STATES = {"pass", "fail", "invalid"}


def calibrate(labels: list[dict]) -> list[str]:
    problems = []
    if len(labels) < 6:
        problems.append(f"calibration needs at least 6 labelled transcripts, got {len(labels)}")
    good = [x for x in labels if x["human"] == "pass"]
    bad = [x for x in labels if x["human"] == "fail"]
    if len(good) < 3 or len(bad) < 3:
        problems.append(f"need 3 known good and 3 known bad, got {len(good)} good and {len(bad)} bad")
    for x in labels:
        if x["human"] not in VERDICTS or x["judge"] not in VERDICTS:
            problems.append(f"{x['id']}: verdicts must be pass or fail")
    agree = sum(x["human"] == x["judge"] for x in labels)
    if labels and agree / len(labels) < AGREEMENT_BAR:
        wrong = [x["id"] for x in labels if x["human"] != x["judge"]]
        problems.append(f"judge agrees on {agree}/{len(labels)}, bar {AGREEMENT_BAR:.0%}; disagreements: {', '.join(wrong)}")
    criteria = {c for x in labels for c in x.get("criteria", {})}
    for c in sorted(criteria):
        if not any(x.get("criteria", {}).get(c) == "fail" for x in bad):
            problems.append(f"criterion {c!r} never fails on a known-bad transcript, so it cannot catch a regression")
    return problems


def round_check(runs: list[dict]) -> list[str]:
    problems = []
    for r in runs:
        if r["state"] not in RUN_STATES:
            problems.append(f"{r['case']}: state must be pass, fail or invalid")
        if r["state"] == "invalid" and not (r.get("cause") and (r.get("url") or r.get("log"))):
            problems.append(f"{r['case']}: invalid run needs a named cause and a conversation URL or run log")
    not_passing = [r for r in runs if r["state"] != "pass"]
    invalid = [r for r in not_passing if r["state"] == "invalid"]
    if not_passing and len(invalid) / len(not_passing) > INVALID_SHARE_BAR:
        problems.append(
            f"check broken: {len(invalid)} of {len(not_passing)} non-passing runs are invalid "
            f"(bar {INVALID_SHARE_BAR:.0%}); fix the harness or judge before any agent fix"
        )
    return problems


def preflight(plan: dict) -> list[str]:
    problems = []
    for case in plan.get("cases", []):
        for f in case.get("fixtures", []):
            if not pathlib.Path(f).expanduser().exists():
                problems.append(f"{case['id']}: fixture missing: {f}")
    for lane in plan.get("lanes", []):
        if lane.get("status") != "up":
            problems.append(f"lane {lane['name']} is {lane.get('status', 'unknown')}")
    restore = plan.get("restore")
    if restore is not None and restore.get("read_back") != "match":
        problems.append(f"restore did not read back: {restore.get('read_back', 'unknown')}")
    return problems


COMMANDS = {"calibrate": calibrate, "round": round_check, "preflight": preflight}


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in COMMANDS:
        print("usage: check_the_check.py calibrate|round|preflight <file.json>", file=sys.stderr)
        return 2
    data = json.loads(pathlib.Path(argv[2]).read_text())
    problems = COMMANDS[argv[1]](data)
    for p in problems:
        print(f"fail: {p}")
    if not problems:
        print("ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
