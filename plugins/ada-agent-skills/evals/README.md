# Evals

Checks that each skill loads for real asks, and that with the Ada MCP tools in
front of it the agent keeps the skill's rules. Runs on `claude plugin eval`
with mocked Ada tools, so nothing reaches an Ada instance.

## Run

```
./evals/run.sh                 # 3 repeats: skills on, then skills off
RUNS=1 ./evals/run.sh          # quick pass
TAG=behaviour ./evals/run.sh   # rule cases only
```

Results go to `evals/results/<timestamp>/` (git-ignored): `summary.md`, and
`with.html` / `without.html` with every reply and verdict. The 18/12/2026
full run (61 cases, 3 repeats) cost $46 ($39.98 skills on, $6.37 skills off)
and took about 22 minutes. The skills-on arm is capped at `MAX_COST` (default
$40), so the next cases added will cut that arm short unless the cap rises.

## How it works

| File | Role |
|---|---|
| `build_cases.py` | The spec. Builds every case folder. Edit cases here, not in the folders |
| `run.sh` | Builds, runs skills on, runs skills off (Skill tool removed), compares |
| `compare.py` | One row per case: skill fired, score on and off with their spread across repeats, whether the skills add more than that spread, failed checks |

- **Routing** cases (`route-*`) pass when the named skill loads.
  `route-none-*` pass when no Ada skill loads.
- **Behaviour** cases score the agent's tool calls and reply. The score leaves
  out whether the skill loaded. Skills off uses the same tools and mocks, so
  the gap between the two columns is what the skills add.
- Each case loads `plugin-under-test/`: the plugin's skills, copied fresh on
  every build, plus an `ada` MCP server that the mocks stand in for. A case's
  `plugins:` list replaces the plugin under test, which is why the copy exists.
  The harness refuses an eval directory with more than 20000 entries, so
  routing, named and negative cases get each skill's `SKILL.md` only: they
  check which skill fires, and that depends on the description alone.

## Read the comparison

A judged run varies from repeat to repeat, so `compare.py` shows each score
with its range across repeats, such as `89% (67%-100%)`. The Skills add
column reads:

| Verdict | Meaning |
|---|---|
| yes | The lowest skills-on repeat beats the highest skills-off repeat |
| within noise | The ranges overlap, so the gap could be chance |
| passes without skills | Both arms pass every repeat. The case cannot show what the skill adds. Make it harder or drop it |
| 1 run, noise unknown | `RUNS=1` cannot measure spread. Use 3 repeats before claiming a gap |

To check a skill edit, compare the new skills-on run with the one before it:

```
python3 evals/compare.py <new>/with.json <new>/without.json --baseline <old>/with.json
```

Ship an edit only when the cases it targets read `better` and no case reads
`worse`. A change that reads `within noise` has not shown it helps.

When the skills-on score is 95% or higher, the summary warns that the suite
has little headroom. On 18/12/2026 it scored 99%, so a worse skill edit could
still score the same. Add harder cases before using the suite to choose
between two versions of a skill. `test_compare.py` tests these verdicts: run
`python3 evals/test_compare.py`.

## Live tier

The mocked suite follows the runtime files, so a tool renamed on the server
still passes it. The live tier checks against a real instance, read-only.

```
python3 evals/check_tool_names.py https://<instance>.ada.support/api/mcp/oauth
./evals/run-live.sh            # default: roystonlee-csc
```

- `check_tool_names.py` lists the server's tools without calling any, and
  fails when a tool or `operation` a skill names is missing. The first run
  opens the OAuth sign-in and caches the token.
- `run-live.sh` runs the four `evals-live/` cases with `--mocks off` and
  grants only the read tools in `READ_TOOLS`. Write tools are never granted,
  so the harness refuses them even if the agent tries.
- Graders check tool calls and the skill's rules, never exact numbers, because
  the instance's data changes. A rubric must also pass when the data is empty
  (no handoffs, no drafts), so a quiet instance does not fail a correct reply.
- The harness strips the environment and gives each run a temporary HOME, so
  the build writes the token folder into each live case's server `env`. Those
  built configs are git-ignored; `run-live.sh` rebuilds them.
- `mcp-remote` is pinned to 0.1.38. 0.1.37 rejects the server's protocol
  version, and 0.15.x keeps tokens in another folder, so it needs a new sign-in.
- Use a demo or sandbox instance. Results hold real transcripts, so never
  publish them or point the live tier at a customer instance.

## adacli commands and the ask checker

The mocked suite drives the MCP route, so a command adacli removed still
passes there. `check_cli_commands.py` reads adacli's own command list and
checks every adacli command and flag the skills name.

```
adacli <instance> agent-context > /tmp/ctx.json
python3 evals/check_cli_commands.py /tmp/ctx.json
python3 evals/check_cli_commands.py /tmp/ctx.json --baseline evals/adacli-commands.json
```

- It exits 1 when a skill names a command or flag that adacli lacks. A span
  just after "removed" or "unreleased" names a command on purpose and is
  skipped.
- `--baseline` diffs two command lists after an upgrade, and tags each new
  command that writes. `evals/adacli-commands.json` is adacli 1.4.0 with every
  command gate open. An instance with gates closed hides gated commands, so
  they show as REMOVED in the diff. `--save` writes a new baseline.
- `test_check_ask_instructions.py` tests the author-playbook ask checker,
  including rule A4 (zero re-asks, no fallback, and an action with no
  `is null` check, including on an ASK that stores any reply) and A9 (the
  bare word true or false). Run `python3 evals/test_check_ask_instructions.py`.
- `test_voice_checks.py` tests the voice turn checks: voice-playbook-builder's
  `check_voice_turns.py` (a `send` with no question after it, fixed-words
  re-asks, two questions in one turn), `monitor.py`'s call flags (a statement
  the caller filled, a question twice word for word, `--never-say` claims, a
  late transfer) and design-conversation's `board.py` voice rules. Run
  `python3 evals/test_voice_checks.py`.

## Add a case

Add an entry to `ROUTING`, `NEGATIVE`, `BEHAVIOUR` or `LIVE` in
`build_cases.py`, then run `python3 evals/build_cases.py`. Test one rule per
case, and take the rule from the skill's own words. Use made-up data only in
mocked cases.

The LLM judge reads the grader's one-line `criteria` and the final reply, and
answers PASS or FAIL in one word, majority of three votes. Put the whole rule
in `criteria`, keep it to one short clause, and say "the reply" rather than
"the agent", which the judge can read as the agent it is grading. A rule with
exceptions over a long reply gets noisy verdicts; check it with a script
instead.

A new rule case should fail on the skill text before the change. Build the
cases against the old text, run them, then rebuild on the new:

```
git archive origin/main plugins/ada-agent-skills/skills | tar -x -C /tmp/old
EVAL_SKILLS_DIR=/tmp/old/plugins/ada-agent-skills/skills python3 evals/build_cases.py
```

## Not covered

- Write paths on a real instance: staging, test runs and promote run on mocks only.
- The adacli route, multi-turn flows past the first turn, and Codex or ChatGPT.
