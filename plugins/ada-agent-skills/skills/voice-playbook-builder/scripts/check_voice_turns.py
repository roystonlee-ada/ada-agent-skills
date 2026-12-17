#!/usr/bin/env python3
"""Check a V2 playbook for turns that sound wrong on a call.

Accepts a playbook export, `playbooks get --json`, a changeset file, or a folder of them.
Prints one line per problem. Exits 1 when any FAIL is found. WARN lines are advice.

Usage: python3 check_voice_turns.py <file-or-dir> [...]

Why: on voice a turn that ends without a question leaves the line silent, and the caller or
the voice layer fills it. In recorded test calls the voice layer spoke a question that was in
no log, the caller answered it, and the playbook's real question was cut off and asked again.
A `send` makes that turn whenever the next spoken step is skipped. A re-ask on an exact-words
ask repeats the same words, which callers hear as the agent not listening.

Rules:
  V1  FAIL  a `send` whose next spoken step is not an ask that always asks, a handoff or the
            end: an `only_when_needed` ask, another `send`, or a branch where one path is
            either. Put the line at the start of the next question's words instead
  V2  FAIL  an `exact_words` ask with max_reask_attempts of 1 or more: each re-ask repeats
            the same words. Set 0 and route a missed answer to a shorter second ask
  V3  FAIL  a question with more than one question mark: the caller answers the last one
  V4  WARN  a question over 30 words: callers cut in before the end
"""
import json
import re
import sys
from pathlib import Path

MAX_WORDS = 30
ASK_EXACTLY = re.compile(r"ask exactly:?\s*[\"“](.+?)[\"”]", re.I | re.S)
PILL = re.compile(r"\{\{[^}]*\}\}")


def playbooks(node):
    found, stack = [], [node]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if "sections" in item:
                found.append(item)
                continue
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return found


def walk(steps, after, out):
    for i, step in enumerate(steps):
        rest = [steps[i + 1:]] + after
        out[step.get("id")] = (step, rest)
        for branch in step.get("branches") or []:
            walk(branch.get("steps") or [], rest, out)


def silent(step):
    kind = step.get("type")
    return kind in ("set", "note") or (kind == "run" and step.get("target_type") not in ("handoff", "sms"))


def outcomes(rest, positions, seen):
    for j, steps in enumerate(rest):
        for i, step in enumerate(steps):
            if silent(step):
                continue
            kind = step.get("type")
            if kind == "if_else":
                after = [steps[i + 1:]] + rest[j + 1:]
                found = []
                for branch in step.get("branches") or []:
                    found += outcomes([branch.get("steps") or []] + after, positions, seen)
                if not any(not b.get("conditions") for b in step.get("branches") or []):
                    found += outcomes(after, positions, seen)
                return found
            if kind == "go_to":
                target = step.get("target_step_id")
                if target in seen or target not in positions:
                    return [("unknown", step)]
                target_step, target_rest = positions[target]
                return outcomes([[target_step]] + target_rest, positions, seen | {target})
            return [(kind, step)]
    return [("end", None)]


def bad_outcome(kind, step):
    if kind == "ask" and step.get("when_to_ask") == "only_when_needed":
        return f"next ask [{step.get('id')}] is only_when_needed, so the line goes out alone when it is skipped"
    if kind == "send":
        return f"another send [{step.get('id')}] follows, so the first line has no question after it"
    return None


def question_text(step):
    if step.get("question_phrasing") == "exact_words" and step.get("exact_words"):
        return step["exact_words"]
    match = ASK_EXACTLY.search(step.get("instruction") or "")
    return match.group(1) if match else ""


def ask_problems(step):
    out = []
    if step.get("question_phrasing") == "exact_words" and (step.get("max_reask_attempts") or 0) >= 1:
        out.append(("FAIL", "V2", f"exact_words with {step['max_reask_attempts']} re-ask(s) repeats the same words"))
    text = question_text(step)
    if text.count("?") > 1:
        out.append(("FAIL", "V3", f"{text.count('?')} question marks in one question"))
    words = len(PILL.sub("", text).split())
    if words > MAX_WORDS:
        out.append(("WARN", "V4", f"{words} words in one question"))
    return out


def problems(playbook):
    positions = {}
    flat = [step for section in playbook.get("sections") or [] for step in section.get("steps") or []]
    walk(flat, [], positions)
    out = []
    for step_id, (step, rest) in positions.items():
        if step.get("type") == "send":
            reasons = {bad_outcome(kind, nxt) for kind, nxt in outcomes(rest, positions, {step_id})} - {None}
            for reason in sorted(reasons):
                out.append((step, "FAIL", "V1", f"send with no question after it: {reason}"))
        elif step.get("type") == "ask":
            out += [(step, level, rule, msg) for level, rule, msg in ask_problems(step)]
    return out


def files(args):
    for arg in args:
        path = Path(arg)
        yield from sorted(path.rglob("*.json")) if path.is_dir() else [path]


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    fails = warns = 0
    for path in files(argv):
        try:
            doc = json.loads(path.read_text())
        except (ValueError, OSError):
            continue
        for playbook in playbooks(doc):
            for step, level, rule, msg in problems(playbook):
                fails += level == "FAIL"
                warns += level == "WARN"
                head = " ".join(str(step.get("message") or question_text(step)).split())[:70]
                print(f"{level} {rule} {playbook.get('name') or path.name} [{step.get('id')}] {msg} | {head!r}")
    print(f"{fails} FAIL, {warns} WARN")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
