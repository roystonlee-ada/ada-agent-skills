#!/usr/bin/env python3
"""Tests for the voice turn checks: voice-playbook-builder's check_voice_turns.py and
monitor.py call flags, and design-conversation's board.py voice rules.

Run: python3 evals/test_voice_checks.py
"""
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SKILLS = pathlib.Path(__file__).resolve().parent.parent / "skills"
VOICE_SCRIPTS = SKILLS / "voice-playbook-builder" / "scripts"
TURNS = VOICE_SCRIPTS / "check_voice_turns.py"


def load(name, path):
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


turns = load("check_voice_turns", TURNS)
monitor = load("monitor", VOICE_SCRIPTS / "monitor.py")
board = load("board", SKILLS / "design-conversation" / "scripts" / "board.py")


def send(step_id, message):
    return {"id": step_id, "type": "send", "message": message}


def ask(step_id, when="always", exact=None, reask=0, instruction="the pickup time"):
    step = {"id": step_id, "type": "ask", "when_to_ask": when, "instruction": instruction,
            "max_reask_attempts": reask, "question_phrasing": "contextual", "exact_words": None}
    if exact:
        step.update(question_phrasing="exact_words", exact_words=exact)
    return step


def handoff(step_id="to-team"):
    return {"id": step_id, "type": "run", "target_type": "handoff", "target_id": "h1"}


def playbook(*steps):
    return {"name": "Book a car", "sections": [{"steps": list(steps)}]}


def rules(pb):
    return sorted((rule, step["id"]) for step, level, rule, _ in turns.problems(pb) if level == "FAIL")


class CheckVoiceTurns(unittest.TestCase):
    def test_read_back_before_a_skippable_ask_fails(self):
        pb = playbook(send("read-back", "Got it, Friday at 9 AM."), ask("where", when="only_when_needed"))
        self.assertEqual(rules(pb), [("V1", "read-back")])

    def test_two_sends_in_a_row_fail(self):
        pb = playbook(send("first", "Thanks."), send("second", "Our team will sort the car."), ask("email"))
        self.assertEqual(rules(pb), [("V1", "first")])

    def test_send_before_an_always_ask_a_handoff_or_the_end_passes(self):
        pb = playbook(send("fee", "There is a 25 dollar fee."), ask("ok"),
                      send("transfer", "Connecting you now."), handoff())
        self.assertEqual(rules(pb), [])
        self.assertEqual(rules(playbook(ask("email"), send("bye", "You're all set. Goodbye."))), [])

    def test_a_branch_that_can_skip_to_a_send_fails(self):
        branch = {"id": "airport", "type": "if_else", "branches": [
            {"conditions": [{"left_operand": "v1", "comparison_operator": "is", "right_operand": "yes"}],
             "steps": [send("flight-note", "So the driver can track your flight.")]}]}
        pb = playbook(send("read-back", "Friday at 9."), branch, ask("bags"))
        self.assertIn(("V1", "read-back"), rules(pb))
        self.assertNotIn(("V1", "flight-note"), rules(pb))

    def test_exact_words_with_a_re_ask_fails(self):
        pb = playbook(ask("vehicle", exact="SUV or Luxury SUV?", reask=1))
        self.assertEqual(rules(pb), [("V2", "vehicle")])
        self.assertEqual(rules(playbook(ask("vehicle", exact="SUV or Luxury SUV?", reask=0))), [])

    def test_two_questions_in_one_turn_fail(self):
        pb = playbook(ask("trip", exact="Where from? And where to?"))
        self.assertEqual(rules(pb), [("V3", "trip")])

    def test_long_question_warns(self):
        long = "Ask exactly: \"" + " ".join(["word"] * 31) + "?\""
        warns = [rule for _, level, rule, _ in turns.problems(playbook(ask("long", instruction=long)))
                 if level == "WARN"]
        self.assertEqual(warns, ["V4"])

    def test_cli_exits_1_on_fail_and_0_when_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = pathlib.Path(tmp) / "bad.json"
            bad.write_text(json.dumps(playbook(send("a", "Friday."), send("b", "Thanks."), ask("c"))))
            good = pathlib.Path(tmp) / "good.json"
            good.write_text(json.dumps(playbook(send("a", "Friday."), ask("c"))))
            self.assertEqual(subprocess.run([sys.executable, str(TURNS), str(bad)], capture_output=True).returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, str(TURNS), str(good)], capture_output=True).returncode, 0)


def line(who, content, at):
    return {"entry_type": "bot_message" if who == "bot" else "user_message", "content": content,
            "created_at": f"2026-12-01T10:{at // 60:02d}:{at % 60:02d}.000Z"}


def call_flags(entries, never=()):
    return monitor.read(entries, "c1", [], never)["flags"]


class MonitorCallFlags(unittest.TestCase):
    def test_statement_the_caller_fills_is_flagged(self):
        flags = call_flags([line("bot", "When should we pick you up?", 0), line("user", "Friday at nine", 3),
                            line("bot", "Got it, Friday at 9 AM.", 5), line("user", "Yes, Friday at nine.", 8)])
        self.assertTrue(any(f.startswith("no question, then the caller spoke") for f in flags), flags)

    def test_question_said_twice_word_for_word_is_flagged(self):
        flags = call_flags([line("bot", "SUV or Luxury SUV?", 0), line("user", "My name is Sam", 3),
                            line("bot", "SUV or Luxury SUV?", 5)])
        self.assertTrue(any(f.startswith("same question twice") for f in flags), flags)

    def test_hold_line_claim_is_flagged(self):
        flags = call_flags([line("user", "Are we all booked?", 0), line("bot", "Okay. All booked. One second.", 2)],
                           never=("booked",))
        self.assertTrue(any(f.startswith('never-say "booked"') for f in flags), flags)

    def test_late_transfer_is_flagged_and_prompt_transfer_is_not(self):
        late = [line("user", "Can I talk to a person?", 0), line("bot", "Sure, what's your email?", 3),
                {"entry_type": "handoff_triggered", "created_at": "2026-12-01T10:02:20.000Z"}]
        self.assertTrue(any(f.startswith("transfer 140 s") for f in call_flags(late)))
        quick = [line("user", "Can I talk to a person?", 0),
                 {"entry_type": "handoff_triggered", "created_at": "2026-12-01T10:00:04.000Z"}]
        self.assertFalse(any("transfer" in f for f in call_flags(quick)))

    def test_clean_call_has_no_turn_flags(self):
        flags = call_flags([line("bot", "When should we pick you up?", 0), line("user", "Friday at nine", 3),
                            line("bot", "Friday at 9. Where from?", 5), line("user", "The hotel", 8)],
                           never=("booked",))
        self.assertEqual(flags, [])

    def test_file_mode_reads_a_saved_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = pathlib.Path(tmp) / "c1.json"
            saved.write_text(json.dumps({"transcript": [line("bot", "SUV or Luxury SUV?", 0),
                                                        line("user", "Sam", 2), line("bot", "SUV or Luxury SUV?", 4)]}))
            out = subprocess.run([sys.executable, "-W", "ignore", str(VOICE_SCRIPTS / "monitor.py"),
                                  "--file", str(saved)], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("same question twice", out.stdout)


def design(channels, turns_):
    return {"work": "w", "title": "t", "channels": channels,
            "scenarios": [{"id": "s1", "title": "Book", "kind": "happy", "expect": "booked", "turns": turns_}]}


def voice_warnings(channels, turns_):
    return [p for p in board.problems(design(channels, turns_)) if "voice" in p or "word for word" in p
            or "spoken turn" in p]


class BoardVoiceRules(unittest.TestCase):
    STATEMENT = [{"who": "customer", "text": "Car on Friday at 9"},
                 {"who": "bot", "text": "Got it, Friday at 9 AM."},
                 {"who": "bot", "text": "Where should we pick you up?"},
                 {"who": "customer", "text": "The hotel"},
                 {"who": "bot", "text": "A specialist will confirm by email."}]

    def test_statement_turn_on_a_voice_board_is_flagged(self):
        warnings = voice_warnings(["Voice"], self.STATEMENT)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("no question", warnings[0])

    def test_mixed_chat_and_voice_board_is_checked(self):
        self.assertTrue(voice_warnings(["Web chat", "Voice"], self.STATEMENT))

    def test_chat_board_is_not_held_to_voice_rules(self):
        self.assertEqual(voice_warnings(["Web chat"], self.STATEMENT), [])

    def test_repeated_question_and_buttons_are_flagged_on_voice(self):
        warnings = voice_warnings(["Voice"], [
            {"who": "bot", "text": "SUV or Luxury SUV?", "options": ["SUV", "Luxury SUV"]},
            {"who": "customer", "text": "My name is Sam"},
            {"who": "bot", "text": "SUV or Luxury SUV?"},
            {"who": "bot", "text": "Connecting you now."}])
        self.assertTrue(any("word for word" in w for w in warnings), warnings)
        self.assertTrue(any("no buttons" in w for w in warnings), warnings)


if __name__ == "__main__":
    unittest.main()
