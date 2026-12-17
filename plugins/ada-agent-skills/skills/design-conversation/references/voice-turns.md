# Designing turns for voice

A caller can't see the conversation, can't scroll back and can talk over the agent. A turn that reads well in chat can
fail on a call: a statement with no question leaves a silence the caller fills, and a long question gets cut off and then
repeated. Apply these rules to every scenario on a board that includes a voice channel, alongside the chat rules.

## Turn shape
- **Every agent turn ends in one question, until the transfer or closing line.** Put a read-back, a fact or an
  acknowledgment at the start of the next question, as its reason: "So the driver can track your flight, which airline
  are you on?" Never a turn that only states something and waits. The one exception is a short hold line right
  before a slow action ("One moment while I send that."), and it never says the work is done.
- **Keep spoken turns under about 25 words, question last.** The longer the turn, the more likely a cut-in, and the caller
  only remembers the last thing said.
- **Up to three choices, said in the question.** Voice shows no buttons. "SUV or Luxury SUV?" not a list.
- **Read back in short phrases, then one question.** "Here's what I have. Friday at 9. From the hotel to the airport. Two
  passengers. Is that right?" Not one long sentence.

## When the first try fails
- **The second ask is shorter and in different words.** After a cut-in or an answer that doesn't fit, never repeat the
  first question word for word. "Sorry, which one: SUV or Luxury SUV?" Then use a default or the team, not a third try.

## Questions the caller asks
- **Status questions get a straight answer.** "Am I booked?" before anything is done gets "Not yet. Two more details and I
  can send it through. What's your email?" The agent never says booked, confirmed or done before the system says so, and
  that includes hold lines like "one moment".
- **Side questions get a short answer, then the flow resumes** at the question it left.
- **A request for a person transfers now.** One line that says so, then the transfer. Nothing after it.

## Scenarios every voice board shows
- The caller cuts in on the longest question, and the agent asks again shorter.
- The caller gives no usable answer to a choice, and the agent asks once more in fewer words, then moves on.
- The caller asks whether it's done before it is.
- The caller asks for a person mid-flow.

Each of these scenarios' `expect` names what the test checks on the call: shorter re-ask, "not yet", the transfer
within 10 seconds.
