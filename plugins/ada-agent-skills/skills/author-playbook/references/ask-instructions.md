# ASK instructions that do not loop

An ASK that saves a short list of values (yes/no, a menu, a category) reads any reply it cannot map as "no answer". It then re-asks until the re-ask cap (3 by default, so 4 prompts), and the rephrase step copies the question word for word if the instruction invites it.

Real case: a yes/no ASK "Were you able to add the extra baggage?" got the reply "extra baggage cannot be purchased for disrupted flights". That reply means no. The ASK read it as no answer and asked the same question again.

## What the instruction must hold

1. **A line per value.** Say what each saved value means, in the customer's words.
2. **Problem replies map to the negative value.** On a yes/no "did it work" ASK, an error, an error message, a restriction, "I need help" and "it did not work" all mean `no`. Say so in the `no` line, with one real example.
3. **A re-ask line for any ASK that collects a detail.** This covers free-text fields such as a date, name or reference, where asking again is the right move. A decision ASK (a short list of outcomes that picks the next branch) follows the next section instead.
4. **No "repeat the question".** Never tell the model to repeat, or to ask the same question again.
5. **"Store any reply" is a valid choice.** Use it when the variable should hold whatever the customer says. It always fills the variable, and it removes the off-topic and Q&A handling for the step (extraction prompt, STEP-INSTRUCTION PRECEDENCE).

## Decision ASKs: an off-list reply is new information, not a missing answer

When a decision ASK gets a reply that fits none of its values ("I missed my flight" at "were you able to rebook, or do you need more help?"), the customer has told you what they need. Re-asking, even politely and in new words, forces them back into your options. Route the reply instead.

- Keep `accepted_values` to the real outcomes. Do not add a "something else" value or button.
- Set `fallback_value` to a routing value that is not one of the accepted values (for example `something_else`). Validation does not require the fallback to be an accepted value, so no button appears.
- Set `max_reask_attempts` to 0. The reply is read as `did_not_answer`, the step finalizes at once and writes the fallback (flag `pb-v2-ask-cap-after-reply`, on for every client since 24/09/2026).
- Do not describe the fallback value in the instruction, and do not add retry wording. The extractor only chooses among the accepted values.
- Branch on the fallback value to a step that works out what the customer now needs: re-classify the situation from the whole conversation, then `go_to` the matching handling. A reply outside this playbook's scope answers from `{{ search:knowledge }}` and then runs exit. Handoff comes last, only where the playbook already reserves one.
- The branch must answer before `run exit`. The main agent does not reply in the same turn after an exit, so an acknowledge-only send leaves the customer waiting.
- Guard the loop: if re-classifying lands on the same situation, answer from knowledge rather than show the same guidance again.
- Expect two timings. A same-subject statement ("I missed my flight") hits the fallback on that turn. An answerable question ("can I upgrade?") is answered from knowledge while the ASK stays open, and the fallback fires on the customer's next off-list reply. The re-classify step reads the whole conversation, so both land on the right handling. Test both shapes.
- Keep the re-classify instruction free of any button or option the customer cannot see.
- Did-you-mean variant: set `max_reask_attempts` to 1 and add a line telling the model, when the reply fits no answer, not to ask the same question again but to say back what the customer said in one sentence and ask if they meant the closest answer, with one real example. A second off-list reply writes the fallback and takes the routing above. On a rebooking check-in playbook (21/11/2026), word-for-word repeats fell from 9 of 12 off-script runs on live to 2 of 12, regression 31 vs 30 of 54. A criterion that forbids any re-ask fails this variant by design, so rewrite it before testing.

Why the other fixes fail: the platform writes every re-ask from the step instruction, and it only tells the model to acknowledge the customer on human requests and off-topic questions, never on `did_not_answer`. A per-step "acknowledge and reword" line showed no measurable effect on that playbook (0 repeats on live and change for side questions, 20/11/2026). Re-classifying alone sent out-of-scope replies such as a name correction to an agent. Exiting alone sent in-scope replies such as a missed flight to an agent. Re-classify plus exit-with-answer, with the fallback outside the accepted values and no extra button, stopped every repeat across 18 runs: the missed-flight reply was solved 3 of 3 against 0 of 3 on live, and no "Something else" button showed (21/11/2026).

## Retry wording

Put this in the ASK step's instruction.

> If the reply doesn't supply the detail and a retry is allowed, briefly acknowledge what the customer actually said, then ask only for the missing detail in different words. If there's no reply to acknowledge, just rephrase the question. If they say they can't provide it, use the approved fallback when the flow treats that as a final answer.

Reuse answers already supplied, including indirect answers that map to a valid value. If the clarification limit applies to the whole conversation, test a follow-up that re-enters the playbook. The ASK's retry cap applies to that execution of the step.

## Template (yes/no)

```
Ask whether <the thing happened>.

Save the reply as:
- "yes": they confirm it worked or is done.
- "no": they say it didn't work, share an error or an error message, describe a problem or a restriction (for example "<a real restriction>"), or say they need help. A reply that only reports an error or what went wrong is "no".

If a retry is allowed and the reply cannot be mapped, briefly acknowledge what the customer actually said, then ask in different words. If there is no reply to acknowledge, just rephrase.
```

## Settings that go with it

- `fallback_value`: the value that reaches the approved next step when the detail is unavailable. The design may call for self-service guidance or a handoff.
- `max_reask_attempts`: set it on purpose. Null means 3 re-asks, 4 prompts.
- `ask_mode`: reasoning. Never exact.

If a contextual ASK surfaces internal accepted values such as `unknown` as
customer choices, disabling quick replies or forbidding those labels in the
instruction may not fix it. Where the flow already reclassifies the reply in
a following SET, use a free-text reasoning ASK with no accepted-value enum,
then classify in that SET. Keep the explicit fallback and re-ask limit. Test
side questions, an unknown reply and the natural customer wording. On 13/11/2026
one live agent reproduced the enum leak despite wording changes; removing the
ASK enum while retaining the following classifier passed all four scoped
transcript reviews. This is an alternative for that structure, not a reason
to remove validation from every ASK.

If an ASK with `question_phrasing: exact_words` repeats the same prompt in a
simulation despite retry instructions, use a separate clarification ASK with
its own prompt. Route a bare confirmation or the first ASK's fallback to it.
Set both ASK steps to zero re-asks and give the clarification ASK a fallback
that sends the next step to the customer. Verify both prompts in the transcript.

When the question needs to acknowledge a preference already supplied, use
`question_phrasing: contextual` with `exact_words: null` and an explicit retry
instruction. A sandbox seat-selection test verified that this
acknowledges a window preference, explains observed available window seats,
and asks for an exact seat instead of repeating the generic preference question.
Keep exact wording for offers whose signed confirmation contract requires it.

## Check before you stage

```bash
python3 .claude/skills/author-playbook/scripts/check_ask_instructions.py <draft.json>
```

FAIL lines (A1 value not mapped, A2 problem reply not mapped to no, A3 repeat-the-question wording) must be fixed. WARN lines (A4 zero re-asks and an unguarded action, A5 no re-ask line, A6 no max re-ask, A7 no fallback) need a reason if you keep them. Run it with `--active-only --summary` on a whole export to scan a customer.

Test a reply that indirectly answers the question, an unclear reply that should get a rephrased question, and a reply that should go to fallback. Read the next customer-visible turn in each transcript.
