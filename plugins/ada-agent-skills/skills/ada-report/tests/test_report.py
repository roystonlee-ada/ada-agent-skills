import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "scripts" / "report.py"
loader = importlib.util.spec_from_file_location("ada_report", SCRIPT)
report = importlib.util.module_from_spec(loader)
loader.loader.exec_module(report)

AT = chr(64)
EMAIL = f"jo{AT}example.com"
EXAMPLE = json.loads((SKILL / "references" / "example-spec.json").read_text())


def spec_with_transcript(**overrides):
    spec = copy.deepcopy(EXAMPLE)
    transcript = {
        "title": "Where is my order",
        "outcome": "Resolved by Ada",
        "why_shown": "Shows an order lookup",
        "url": "https://acme.ada.support/insights/conversations/abc",
        "turns": [{"who": "customer", "text": "Hi"}, {"who": "bot", "text": "Hello"}],
    }
    transcript.update(overrides)
    spec["sections"][0]["transcripts"] = [transcript]
    return spec


def render(spec):
    counter = [0]
    page = report.render(spec, report.problems(spec), counter)
    return page, counter[0]


class ExampleSpec(unittest.TestCase):
    def test_example_has_no_problems(self):
        self.assertEqual(report.problems(EXAMPLE), [])

    def test_example_renders_one_page_without_script_tags(self):
        page, _ = render(EXAMPLE)
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertNotIn("<script", page.lower())

    def test_example_is_light_mode(self):
        page, _ = render(EXAMPLE)
        self.assertNotIn("prefers-color-scheme: dark", page)


class SafeUrl(unittest.TestCase):
    def test_ada_https_links_are_kept(self):
        self.assertEqual(report.safe_url("https://acme.ada.support/insights/conversations/abc"),
                         "https://acme.ada.support/insights/conversations/abc")

    def test_refused_shapes(self):
        for url in (
            "http://acme.ada.support/x",
            "javascript:alert(1)",
            "https://evil.example.com/x",
            "https://acme.ada.support.evil.com/x",
            f"https://user:pw{AT}acme.ada.support/x",
            "https://acme.ada.support:8443/x",
            f"https://acme.ada.support\\{AT}evil.com/x",
            "https://acme.ada.support/a b",
            "https://notada.support/x",
        ):
            with self.subTest(url=url):
                self.assertEqual(report.safe_url(url), "")


class TranscriptSafety(unittest.TestCase):
    def test_emails_and_numbers_are_masked_and_counted(self):
        spec = spec_with_transcript(turns=[
            {"who": "customer", "text": f"mail me at {EMAIL} or call +1 415 555 0100"},
            {"who": "bot", "text": "Order 123456789012 is on its way"},
        ])
        page, masked = render(spec)
        self.assertNotIn(EMAIL, page)
        self.assertNotIn("415 555 0100", page)
        self.assertNotIn("123456789012", page)
        self.assertEqual(masked, 3)

    def test_html_in_transcript_is_escaped(self):
        spec = spec_with_transcript(turns=[{"who": "customer", "text": "<img src=x onerror=alert(1)>"}])
        page, _ = render(spec)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;img src=x", page)

    def test_off_host_link_is_dropped_and_warned(self):
        spec = spec_with_transcript(url="https://evil.example.com/x")
        page, _ = render(spec)
        self.assertNotIn("evil.example.com", page)
        self.assertTrue(any("must be https on an Ada host" in w for w in report.problems(spec)))

    def test_on_host_link_is_rendered_with_noopener(self):
        page, _ = render(spec_with_transcript())
        self.assertIn("rel='noopener noreferrer'", page)


class Warnings(unittest.TestCase):
    def test_missing_headline_is_flagged(self):
        spec = copy.deepcopy(EXAMPLE)
        del spec["headline"]
        self.assertIn("needs `headline`", report.problems(spec))

    def test_metric_count_bounds(self):
        spec = copy.deepcopy(EXAMPLE)
        spec["metrics"] = spec["metrics"][:2]
        self.assertIn("metrics: use 3 to 6", report.problems(spec))

    def test_internal_jargon_is_flagged(self):
        spec = copy.deepcopy(EXAMPLE)
        spec["lead"] = "The LLM prompt handled it"
        flagged = " ".join(report.problems(spec))
        self.assertIn("`llm`", flagged)
        self.assertIn("`prompt`", flagged)

    def test_blame_words_are_flagged(self):
        spec = copy.deepcopy(EXAMPLE)
        spec["lead"] = "Refunds failed often"
        self.assertTrue(any("reads as blame" in w for w in report.problems(spec)))

    def test_transcript_needs_outcome_and_reason(self):
        spec = spec_with_transcript(outcome="", why_shown="")
        self.assertTrue(any("needs `outcome` and `why_shown`" in w for w in report.problems(spec)))

    def test_more_than_four_transcripts_is_flagged(self):
        spec = spec_with_transcript()
        spec["sections"][0]["transcripts"] *= 5
        self.assertTrue(any("transcripts; more than 4" in w for w in report.problems(spec)))

    def test_unknown_tip_is_flagged(self):
        spec = copy.deepcopy(EXAMPLE)
        spec["sections"][0]["tip"] = "not-a-real-tip"
        self.assertTrue(any("unknown tip `not-a-real-tip`" in w for w in report.problems(spec)))

    def test_more_than_four_tips_is_flagged(self):
        spec = copy.deepcopy(EXAMPLE)
        known = list(report.TIPS)[:5]
        spec["sections"] = [{"title": f"S{i}", "intro": "x", "tip": tip} for i, tip in enumerate(known)]
        self.assertTrue(any("Ada feature notes; keep to 4" in w for w in report.problems(spec)))


class CommandLine(unittest.TestCase):
    def run_cli(self, spec_text, name="spec.json"):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / name
            spec.write_text(spec_text)
            out = Path(tmp) / "out" / "report.html"
            proc = subprocess.run([sys.executable, "-I", str(SCRIPT), str(spec), "-o", str(out)],
                                  capture_output=True, text=True)
            return proc, out.exists(), Path(proc.stdout.strip()).name if proc.stdout.strip() else ""

    def test_example_builds_and_prints_path(self):
        proc, written, name = self.run_cli(json.dumps(EXAMPLE))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(written)
        self.assertEqual(name, "report.html")
        self.assertTrue(proc.stderr.strip().endswith("done"))

    def test_unreadable_spec_exits_with_error_line(self):
        proc, written, _ = self.run_cli("{not json")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("error: cannot read spec", proc.stderr)
        self.assertFalse(written)


if __name__ == "__main__":
    unittest.main()
