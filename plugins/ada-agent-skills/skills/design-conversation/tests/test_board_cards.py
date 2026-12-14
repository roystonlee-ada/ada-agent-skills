import base64
import importlib.util
from pathlib import Path
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1] / "scripts" / "board.py"
loader = importlib.util.spec_from_file_location("design_board", MODULE)
board = importlib.util.module_from_spec(loader)
loader.loader.exec_module(board)

CELLS = [["Route", "SYD to MEL"], ["Flight", "XY 123"], ["Departs", "08:15"]]


def design(card=None, text="Here is your booking.", who="bot"):
    turn = {"who": who, "text": text}
    if card is not None:
        turn["card"] = card
    scenarios = [
        {"id": f"s{i}", "title": f"Scenario {i}", "expect": "ok",
         "turns": [{"who": "customer", "text": "Hi"}, turn if i == 1 else {"who": "bot", "text": "Hello"}]}
        for i in range(1, 4)
    ]
    return {"work": "demo", "title": "Demo", "channels": ["Web chat"], "scenarios": scenarios}


def data_card(**changes):
    card = {"title": "Booking", "subtitle": "Updated itinerary", "status": "Ticketed", "cells": CELLS, "alt": "Booking card"}
    card.update(changes)
    return card


class CardProblems(unittest.TestCase):
    def test_valid_data_card_has_no_problems(self):
        self.assertEqual(board.card_problems(data_card(), "scenario s1"), [])

    def test_alt_is_required(self):
        found = board.card_problems(data_card(alt=""), "scenario s1")
        self.assertTrue(any("needs `alt`" in p for p in found))

    def test_limits_are_enforced(self):
        card = data_card(title="T" * 27, status="S" * 13, cells=[["L", "V"]] * 7)
        found = " ".join(board.card_problems(card, "scenario s1"))
        self.assertIn("card title over 26", found)
        self.assertIn("card status over 12", found)
        self.assertIn("7 card cells", found)

    def test_long_cell_value_is_flagged(self):
        found = board.card_problems(data_card(cells=[["Route", "x" * 19]]), "scenario s1")
        self.assertTrue(any("card cell 'Route'" in p for p in found))

    def test_picture_card_skips_data_limits(self):
        self.assertEqual(board.card_problems({"src": "seatmap.png", "alt": "Seat map"}, "scenario s1"), [])


class BoardProblems(unittest.TestCase):
    def test_card_on_agent_turn_with_text_passes(self):
        self.assertEqual(board.problems(design(data_card())), [])

    def test_card_on_customer_turn_is_flagged(self):
        found = board.problems(design(data_card(), who="customer"))
        self.assertTrue(any("only agent turns show a card" in p for p in found))

    def test_card_without_text_line_is_flagged(self):
        found = board.problems(design(data_card(), text=""))
        self.assertTrue(any("keeps a short text line" in p for p in found))


class CardRendering(unittest.TestCase):
    def test_status_colours(self):
        self.assertEqual(board.card_status_colour("Cancelled"), "#E5484D")
        self.assertEqual(board.card_status_colour("On hold"), "#F5A524")
        self.assertEqual(board.card_status_colour("Ticketed"), "#34B262")
        self.assertEqual(board.card_status_colour("Mystery"), "#8A9099")

    def test_svg_carries_alt_and_cells(self):
        svg = board.card_svg(data_card(alt="Booking card"))
        self.assertIn('aria-label="Booking card"', svg)
        self.assertIn("SYD to MEL", svg)

    def test_svg_escapes_markup(self):
        svg = board.card_svg(data_card(title="<script>x</script>", cells=[["A", "<b>"]]))
        self.assertNotIn("<script>", svg)
        self.assertNotIn("<b>", svg)

    def test_rendered_board_shows_card_caption(self):
        page = board.render(design(data_card()), [])
        self.assertIn("Image card: Booking card", page)

    def test_picture_src_is_embedded_as_data_uri(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "map.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\nfake")
            d = design({"src": "map.png", "alt": "Seat map"})
            board.embed_cards(d, Path(tmp))
            card = d["scenarios"][0]["turns"][1]["card"]
            self.assertEqual(card["data"], "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode())

    def test_remote_src_is_left_alone(self):
        d = design({"src": "https://example.com/map.png", "alt": "Seat map"})
        board.embed_cards(d, Path("."))
        self.assertNotIn("data", d["scenarios"][0]["turns"][1]["card"])


if __name__ == "__main__":
    unittest.main()
