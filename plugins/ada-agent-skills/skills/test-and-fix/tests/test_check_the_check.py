import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import check_the_check as c

CONVERSATION = "https://example.ada.support/insights/conversations/x"


def labels(agree, total):
    rows = []
    for i in range(total):
        human = "pass" if i % 2 == 0 else "fail"
        judge = human if i < agree else ("fail" if human == "pass" else "pass")
        rows.append({"id": f"t{i}", "human": human, "judge": judge, "criteria": {"asks_first": human}})
    return rows


def run(case, state, cause=None, url=None):
    return {"case": case, "state": state, "cause": cause, "url": url}


class Calibrate(unittest.TestCase):
    def test_a_judge_that_agrees_on_14_of_20_hand_labels_fails_calibration(self):
        self.assertTrue(any("14/20" in p for p in c.calibrate(labels(14, 20))))

    def test_a_judge_that_agrees_on_every_label_passes(self):
        self.assertEqual(c.calibrate(labels(10, 10)), [])

    def test_a_criterion_that_never_fails_on_a_known_bad_transcript_is_flagged(self):
        rows = labels(10, 10)
        for r in rows:
            r["criteria"]["polite"] = "pass"
        self.assertTrue(any("'polite'" in p for p in c.calibrate(rows)))

    def test_fewer_than_three_known_bad_transcripts_is_refused(self):
        rows = [{"id": f"g{i}", "human": "pass", "judge": "pass"} for i in range(6)]
        self.assertTrue(any("3 known bad" in p for p in c.calibrate(rows)))


class Round(unittest.TestCase):
    def test_a_round_where_most_failures_are_harness_faults_is_a_broken_check(self):
        runs = [run(f"real{i}", "fail") for i in range(7)]
        runs += [run(f"noise{i}", "invalid", "test lane dropped", CONVERSATION) for i in range(21)]
        runs += [run(f"ok{i}", "pass") for i in range(40)]
        self.assertTrue(any(p.startswith("check broken") for p in c.round_check(runs)))

    def test_a_round_of_real_agent_failures_passes_the_check(self):
        runs = [run(f"real{i}", "fail") for i in range(7)] + [run(f"ok{i}", "pass") for i in range(55)]
        self.assertEqual(c.round_check(runs), [])

    def test_an_invalid_run_without_a_cause_and_link_is_refused(self):
        self.assertTrue(any("named cause" in p for p in c.round_check([run("a", "invalid")])))


class Preflight(unittest.TestCase):
    def test_a_missing_fixture_and_a_down_lane_are_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(pathlib.Path(tmp) / "accounts.json")
            plan = {"cases": [{"id": "n1", "fixtures": [missing]}], "lanes": [{"name": "lane-a", "status": "down"}]}
            self.assertEqual(c.preflight(plan), [f"n1: fixture missing: {missing}", "lane lane-a is down"])

    def test_a_restore_that_does_not_read_back_fails(self):
        self.assertEqual(c.preflight({"restore": {"read_back": "differs"}}), ["restore did not read back: differs"])


if __name__ == "__main__":
    unittest.main()
