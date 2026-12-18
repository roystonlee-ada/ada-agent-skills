#!/usr/bin/env python3
"""Tests for compare.py's noise-aware verdicts.

Run: python3 evals/test_compare.py
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare


def run(passed: list[bool]) -> dict:
    return {"error": None, "graders": [{"name": f"g{i}", "passed": p} for i, p in enumerate(passed)]}


def suite(cases: dict[str, list[list[bool]]], cost: float = 1.0) -> dict:
    return {"costUsd": cost, "cases": [{"name": n, "arms": {"a": [run(r) for r in runs]}} for n, runs in cases.items()]}


class Gap(unittest.TestCase):
    def test_ranges_apart_is_a_real_gap(self):
        self.assertEqual(compare.gap([1.0, 1.0, 0.75], [0.5, 0.5, 0.25], compare.NO_SIGNAL), compare.BEYOND)

    def test_overlapping_ranges_are_noise(self):
        self.assertEqual(compare.gap([1.0, 1.0, 0.67], [1.0, 0.67, 0.67], compare.NO_SIGNAL), compare.NOISE)

    def test_baseline_that_passes_everything_carries_no_signal(self):
        self.assertEqual(compare.gap([1.0, 1.0, 1.0], [1.0, 1.0, 1.0], compare.NO_SIGNAL), compare.NO_SIGNAL)

    def test_lower_range_is_worse(self):
        self.assertEqual(compare.gap([0.25, 0.5], [0.75, 1.0], compare.SAME), compare.WORSE)

    def test_single_run_cannot_measure_noise(self):
        self.assertEqual(compare.gap([1.0], [0.5], compare.NO_SIGNAL), compare.ONE_RUN)

    def test_missing_side_has_no_verdict(self):
        self.assertEqual(compare.gap([1.0], [], compare.NO_SIGNAL), "-")


class Report(unittest.TestCase):
    def compare(self, *suites: dict, baseline: dict | None = None) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, s in enumerate(suites):
                p = pathlib.Path(tmp, f"s{i}.json")
                p.write_text(json.dumps(s))
                paths.append(str(p))
            extra = []
            if baseline:
                b = pathlib.Path(tmp, "before.json")
                b.write_text(json.dumps(baseline))
                extra = ["--baseline", str(b)]
            done = subprocess.run([sys.executable, str(HERE / "compare.py"), *paths, *extra],
                                  capture_output=True, text=True, check=True)
            return done.stdout

    def test_skills_on_off_counts_only_gaps_beyond_spread(self):
        on = suite({"real": [[True, True]] * 3, "noisy": [[True, True], [True, True], [True, False]],
                    "free": [[True, True]] * 3})
        off = suite({"real": [[False, False]] * 3, "noisy": [[True, False], [True, True], [True, False]],
                     "free": [[True, True]] * 3})
        out = self.compare(on, off)
        self.assertIn("| real | - | 100% | 0% | yes |", out)
        self.assertIn("| noisy | - | 83% (50%-100%) | 67% (50%-100%) | within noise |", out)
        self.assertIn("| free | - | 100% | 100% | passes without skills |", out)
        self.assertIn("Skills add more than the run-to-run spread on 1 of 3 cases (within noise 1, passes without skills 1).", out)

    def test_baseline_flags_a_drop_and_calls_a_small_wobble_noise(self):
        before = suite({"kept": [[True, True]] * 3, "dropped": [[True, True]] * 3,
                        "wobble": [[True, True], [True, False], [True, True]]})
        after = suite({"kept": [[True, True]] * 3, "dropped": [[False, False]] * 3,
                       "wobble": [[True, False], [True, True], [True, False]]})
        out = self.compare(after, baseline=before)
        self.assertIn("| dropped | - | 0% | - | - | 100% | worse |", out)
        self.assertIn("| wobble | - | 67% (50%-100%) | - | - | 83% (50%-100%) | within noise |", out)
        self.assertIn("| kept | - | 100% | - | - | 100% | same, all pass |", out)
        self.assertIn("Better than before on 0 of 3 cases (worse 1, within noise 1, same, all pass 1).", out)

    def test_saturated_suite_warns_about_headroom(self):
        self.assertIn("little headroom", self.compare(suite({"a": [[True]] * 3})))
        self.assertNotIn("little headroom", self.compare(suite({"a": [[True], [False], [True]]})))

    def test_reports_cost_per_file(self):
        out = self.compare(suite({"a": [[True]]}, cost=39.98), suite({"a": [[False]]}, cost=6.37))
        self.assertIn("Cost: s0.json $39.98, s1.json $6.37", out)


if __name__ == "__main__":
    unittest.main()
