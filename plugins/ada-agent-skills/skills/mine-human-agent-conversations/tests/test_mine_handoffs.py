import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mine_handoffs.py"
loader = importlib.util.spec_from_file_location("mine_handoffs", SCRIPT)
mine = importlib.util.module_from_spec(loader)
loader.loader.exec_module(mine)


def row(cid, topic="", intent="Order status"):
    return {"id": cid, "generated_topic": topic, "primary_intent_name": intent}


def attempt(status, target_id="h-1", target_name="Handoff"):
    return {"status": status, "target_id": target_id, "target_name": target_name}


def agent_message(text, name="Support Agent", agent_id="a1"):
    return {"source": "agent", "text": text, "agent_info": {"name": name, "id": agent_id}}


class SizeClusters(unittest.TestCase):
    def test_empty_topic_falls_back_to_intent_name(self):
        rows = [row("c1", intent="Refund"), row("c2", intent="Refund"), row("c3", topic="Billing", intent="Refund")]
        details = {c: {"handoffs": [attempt("succeeded")]} for c in ("c1", "c2", "c3")}
        sized = mine.size_clusters(rows, details)["sized"]
        self.assertEqual(sized, {"Refund": 2, "Billing": 1})

    def test_failed_handoffs_are_reported_apart_not_sized(self):
        rows = [row("c1"), row("c2"), row("c3")]
        details = {
            "c1": {"handoffs": [attempt("succeeded")]},
            "c2": {"handoffs": [attempt("failed")]},
            "c3": {"handoffs": [attempt("failed"), attempt("succeeded")]},
        }
        result = mine.size_clusters(rows, details)
        self.assertEqual(result["sized"], {"Order status": 2})
        self.assertEqual(result["failed_only"], {"Order status": 1})

    def test_rows_without_details_are_never_counted_as_sized(self):
        result = mine.size_clusters([row("c1")], {})
        self.assertEqual(result["sized"], {})
        self.assertEqual(result["unchecked"], {"Order status": 1})

    def test_conversation_with_two_succeeded_attempts_counts_once(self):
        details = {"c1": {"handoffs": [attempt("succeeded"), attempt("succeeded")]}}
        self.assertEqual(mine.size_clusters([row("c1")], details)["sized"], {"Order status": 1})


class TargetsById(unittest.TestCase):
    def test_two_display_names_for_one_id_group_together(self):
        details = [
            {"handoffs": [attempt("succeeded", "h-9", "Handoff (Copy)")]},
            {"handoffs": [attempt("succeeded", "h-9", "handoff_copy")]},
            {"handoffs": [attempt("succeeded", "h-2", "Other")]},
            {"handoffs": [attempt("failed", "h-2", "Other")]},
        ]
        grouped = mine.targets_by_id(details)
        self.assertEqual(grouped["h-9"], {"names": ["Handoff (Copy)", "handoff_copy"], "count": 2})
        self.assertEqual(grouped["h-2"]["count"], 1)


class TellAgentsApart(unittest.TestCase):
    def test_generic_name_with_shared_id_splits_by_signoff(self):
        transcript = [
            agent_message("Pesanan sudah kami cek.\nSalam,\nSari"),
            agent_message("Mohon tunggu ya.\nBudi"),
            agent_message("Sudah selesai.\nTerima kasih\nSari"),
        ]
        people = mine.tell_agents_apart([transcript])
        self.assertEqual(people["sari"], {"ids": ["a1"], "replies": 2})
        self.assertEqual(people["budi"], {"ids": ["a1"], "replies": 1})

    def test_real_agent_name_is_used_as_is(self):
        people = mine.tell_agents_apart([[agent_message("Done.\nBudi", name="Dewi Lestari", agent_id="a7")]])
        self.assertEqual(list(people), ["dewi lestari"])

    def test_closing_phrase_alone_is_not_a_signoff(self):
        people = mine.tell_agents_apart([[agent_message("Sudah dicek.\nTerima kasih")]])
        self.assertEqual(list(people), ["unsigned (id a1)"])

    def test_only_human_replies_count(self):
        transcript = [
            {"source": "customer", "text": "Halo\nAndi"},
            {"source": "bot", "text": "Hi\nAda"},
            {"source": "agent_arrival"},
            agent_message("Baik.\nSari"),
        ]
        people = mine.tell_agents_apart([transcript])
        self.assertEqual({k: v["replies"] for k, v in people.items()}, {"sari": 1})


class CollectPages(unittest.TestCase):
    def test_pages_until_a_short_page_and_returns_every_article(self):
        articles = [{"id": i} for i in range(250)]
        calls = []

        def fetch(page, limit):
            calls.append((page, limit))
            return articles[(page - 1) * limit: page * limit]

        self.assertEqual(len(mine.collect_pages(fetch)), 250)
        self.assertEqual(calls, [(1, 100), (2, 100), (3, 100)])

    def test_exact_multiple_of_the_page_size_asks_for_one_more_page(self):
        articles = [{"id": i} for i in range(200)]
        calls = []

        def fetch(page, limit):
            calls.append(page)
            return articles[(page - 1) * limit: page * limit]

        self.assertEqual(len(mine.collect_pages(fetch)), 200)
        self.assertEqual(calls, [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
