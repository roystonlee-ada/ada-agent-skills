---
name: revise-playbook
description: >
  Change how an existing use case works: a new step, a new rule, a new input
  such as a photo, a different outcome, or a fix that a diagnosis routed to a
  playbook. Use it whenever someone asks to change, extend or fix an existing
  playbook or flow, and after diagnose-conversation names a playbook as the
  surface. It rethinks the flow from the use case's goal instead of patching
  one step, shows today's flow next to the proposed one, and re-runs the saved
  tests.
---

# Change a use case, not a step

The common failure is editing the one step the person pointed at, then the
next one, until the playbook is a pile of patches. Start from what the use
case is for, and change the design.

## 0. Pick the runtime

Each step below names what to do, not a command. Read one file for how:
- Ada MCP tools present (`get_ada_configuration`, `get_test_cases`) →
  `references/runtime-mcp.md`
- `adacli` on the path, or you are inside Ada Architect →
  `references/runtime-cli.md`

No `/mnt/memory` folder means you are outside Ada Architect. Then the runtime
file says what replaces the board, Approve and the memory notes.

## Unattended mode

This applies when `/mnt/memory` is mounted and a scheduled loop started you, with
no person in the chat. The loop's first message and an ask ledger script in its
tools folder are the signs. Then:

- Never wait for a board, Approve or a person. The approval is the ask's answer in
  the ledger: a row in stage `answered` with the chosen option. Change what that
  option says and nothing wider. If there is no such row, stop and record why.
- If the use case's goal would change, do not redesign it alone. Set the ask's
  stage to `cause_known` so the loop asks the person, and stop that item.
- Write today's flow next to the proposed one in the loop's work folder, stage the
  change as a draft, and re-run the saved tests. Record the build and the test run
  in the ledger as done, waived with a written reason, or not_testable_yet with a
  reason.
- Never promote, revert, delete or ramp. The loop's own rules beat this skill
  wherever they differ.

## 1. Load what is already known

Do these first, before you propose anything. Skipping them is how a revision
ends up patching a playbook nobody read.
- If the playbook runs on voice (phone), load voice-playbook-builder for the voice checklist, patterns and sim testing.
- Read the whole live playbook, and every playbook it runs or that routes
  into it. Read the live version, not a memory of it.
- Read `../author-playbook/references/playbook-graph.md` and save the current
  flow graph with node and edge tables. Review affected ASKs, retry/fallback
  paths, variable consumers and parent/child boundaries before proposing a
  fix. Keep confirmed failures separate from suspected weak nodes.
- Load the saved test cases and keep every one that touches this use case.
  These are the regression set. They come first because new cases replace
  nothing. Do not regenerate them.
- Run the regression set on live before you change anything. Record which
  pass. Those are the controls: if one fails after your change it got worse,
  and if it already fails, it is not yours to chase. A case that already fails
  because its wording contradicts the design goes back for review.
- Few saved cases, or a rewrite that replaces a playbook? Draft more controls
  from real conversations the old version handled well, before you build. Use
  `author-playbook/references/test-cases.md` section 8 for the draft tool and
  its checks. The new version must pass them.
- Read the use case's record if one exists: its goal, approved scenarios and
  test case ids.
- If the change aims to cut handoffs, save the baseline count for that
  handoff reason first (review-handoffs, step 5).

No record? Then write today's flow as a design board first (design-conversation),
from the live playbook, marked as round 1 and titled "<use case>: today".
That gives the person a picture of what customers meet now.

## 2. Decide the size of the change

Read `../author-playbook/references/implementation-strategy.md`. Record the
selected and rejected options, evidence and acceptance checks. Internal state,
branch and tool changes that preserve the approved conversation are implementation
changes. Reuse existing authorization for the exact behavior already approved.

- Wording or routing in one existing step, nothing else: change it, then run
  the saved cases for this use case. No board needed.
- Anything that changes what the customer is asked, in what order, or what
  they get: send the board again with the same `work`, with today's flow as
  the scenarios that stay and the changed scenarios marked with `changed`.
  Add a scenario for the new case. Wait for Approve.
- The goal itself changed: treat it as a new design (design-conversation)
  and say so.

## 3. Rebuild the flow, then retest

After Approve, follow author-playbook from step 2, with these differences:
- Compare the proposed graph with today's graph. Refresh it from the staged
  readback, link changed recovery paths to cases and record exercised and
  untested edges. Graph findings do not expand the approved revision scope.
- Review the name and description against the nearby playbooks using the
  routing guidance in author-playbook. Remove words that do not help the
  reasoner select the right playbook. Keep meaningful intent, qualifiers,
  and exclusions. Check for name-based references and name collisions
  before renaming. When either field changes, test opening messages that
  should select this playbook and similar ones that should route elsewhere.
- Rewrite the steps the design touches as a whole, so the playbook reads as
  if it was written this way from the start. Remove steps and rules that the
  new design no longer needs.
- Send every step's `reasoning_level` back as you read it. A rewrite that drops
  the field sets the step to Normal without a warning. When a step saves a wrong
  value, load `ada-tune-reasoning-level` before you rewrite its wording.
- When you add or edit an ASK, put the acknowledgement and rephrasing rule
  in the step's instruction if it allows a retry. Run author-playbook's
  `scripts/check_ask_instructions.py`, fix every FAIL, and verify the retry
  and fallback in a conversation (`references/ask-instructions.md` there has
  the template).
- Before staging, run author-playbook's `scripts/check_playbook_text.py --base
  <live.json> <draft.json>` and fix every FAIL in the text, not in the check.
  It covers the name, the description, general instructions and every ASK, SEND
  and SET text.
- Save test cases only for scenarios that are new or changed. Keep the old
  ids for the rest, and update the use case's record.
- Check old cases against the approved board before running.
  An out-of-date case goes back for review with `updated`, not into the run.
- Name the step setting that decides the behaviour you are changing (accepted
  values, re-asks, fallback, stay-in-playbook, branch) from a failing live
  conversation, before you edit. A change that only adds rule text to an
  instruction will not move a step whose saved value decides it.
- Pin test the plainest new case on the draft first, then run the whole set,
  old and new, on the draft and on live. Sort every failure with the table in
  author-playbook's `references/test-cases.md`. An old case that now fails is
  a finding to show, not to hide.
- When the set passes on the draft, run the refute pass in
  `../test-and-fix/references/refute-pass.md` on the raw diff and runs. A
  BROKEN verdict sends you back to the rewrite. Inside test-and-fix, skip it
  here, because that loop runs it once for the whole changeset.
- End with a table of every case, old and new: live result, draft result,
  and a link to each conversation, plus counts by kind and the refute verdict. This is the required
  last message. If you could not run the cases, say that first and say why.
