import unittest
from unittest.mock import patch

from graph_context import select
from strategy_builder import search, tokens


def fact(turn, subject, value, relation="is", quote=None):
    return dict(turn=turn, speaker="user", subject=subject, relation=relation,
                object=value, quote=quote or f"{subject}: {value}")


class GraphContextTests(unittest.TestCase):
    def setUp(self):
        self.history = [dict(user=f"Message {i}", assistant="OK") for i in range(1, 13)]
        self.facts = [fact(1, "City", "London"), fact(2, "City", "Seoul"),
                      fact(3, "Seoul", "Korea", "located_in"), fact(4, "Lunch", "Soup"),
                      fact(11, "Time", "Friday", "scheduled_for")]

    def pick(self, level, question="Which city?", **options):
        return select(self.history, self.facts, question, level, **options)

    def test_low(self):
        result = self.pick("low", "")
        self.assertEqual(result["recent_turns"], 4)
        self.assertEqual(result["kept_facts"], 3)
        self.assertIn('"Lunch: Soup" [t4]', result["context"])
        self.assertNotIn("London", result["context"])
        self.assertNotIn("Friday", result["context"])
        self.assertIn("Message 9", result["context"])
        self.assertNotIn("Message 8", result["context"])

    def test_one_hop(self):
        self.facts.append(fact(5, "Korea", "Asia", "located_in"))
        for level in ("medium", "auto"):
            result = self.pick(level)
            self.assertEqual(result["recent_turns"], 2)
            self.assertIn("Seoul: Korea", result["context"])
            self.assertNotIn("Asia", result["context"])
            self.assertNotIn("Soup", result["context"])

    def test_high_and_order(self):
        self.facts = [fact(i, f"Event {i}", "Friday", "scheduled_for") for i in range(1, 13)]
        result = self.pick("high", "Friday")
        self.assertEqual(result["kept_facts"], 8)
        self.assertEqual(result["recent_turns"], 1)
        text = result["context"]
        self.assertNotIn('"', text)
        self.assertNotIn("[t3]", text)
        self.assertLess(text.index("Event 4 scheduled for Friday [t4]"), text.index("[t11]"))

    def test_old_value_and_replacement(self):
        self.assertNotIn("London", self.pick("high")["context"])
        text = self.pick("medium", "Original city London?")["context"]
        self.assertIn("London", text)
        self.assertIn("(later replaced)", text)
        self.assertLess(text.index("London"), text.index("Seoul"))
        self.assertNotIn("London", self.pick("low", "Original city?")["context"])
        cap = tokens("Facts:\nCity is Seoul [t2]")
        text = self.pick("custom", "Original city London?", limit=cap, quotes=False)["context"]
        self.assertEqual(text, "Facts:\nCity is Seoul [t2]")

    def test_recent_replacement_and_no_duplicate(self):
        self.history[-1]["user"] = "City: Paris"
        self.facts.append(fact(12, "City", "Paris"))
        result = self.pick("medium")
        self.assertEqual(result["kept_facts"], 0)
        self.assertEqual(result["context"].count("Paris"), 1)
        self.assertNotIn("Seoul", result["context"])

    def test_custom(self):
        result = self.pick("custom", "Time", limit=100, recent=0, quotes=False)
        self.assertEqual(result["context"], "Facts:\nTime scheduled for Friday [t11]")
        self.assertEqual(result["tokens"], tokens(result["context"]))
        self.assertEqual(self.pick("custom", limit=1)["context"], "")
        with self.assertRaisesRegex(ValueError, "Recent turns"):
            self.pick("custom", limit=1, recent=1)

    def test_repeated_quote(self):
        self.facts = [fact(1, "Flight", value, "includes", "Flight includes tea and coffee")
                      for value in ("tea", "coffee")]
        self.assertEqual(self.pick("low")["context"].count("Flight includes tea and coffee"), 1)

    def test_weak_and_missing(self):
        self.history[5]["user"] = "Harbor ferry timetable"
        for q in ("Harbor ferry timetable", "City harbor ferry timetable"):
            with patch("graph_context.search", wraps=search) as lookup:
                result = self.pick("auto", q)
                lookup.assert_called_once()
            self.assertEqual(result["archive_turns"], [6])
            self.assertIn("[t6] User: Harbor ferry timetable", result["context"])
            capped = self.pick("auto", q, limit=tokens(result["context"])-1)
            self.assertFalse(capped["archive_turns"])
            self.assertEqual(capped["kept_facts"], result["kept_facts"])

    def test_auto_cutoff(self):
        self.facts.extend(fact(i, f"Item {i}", "Short") for i in range(6, 11))
        self.facts.append(fact(6, "City guide", "books " * 100, "includes"))
        self.assertIn("books", self.pick("medium")["context"])
        self.assertNotIn("books", self.pick("auto")["context"])

    def test_korean(self):
        self.facts = [fact(1, "회의", "서울", "located_at")]
        self.assertIn("서울", self.pick("high", "회의는 어디에서 열리나요?")["context"])

    def test_invalid(self):
        for level in ("medium", "high", "auto", "custom"):
            with self.assertRaisesRegex(ValueError, "question"):
                self.pick(level, "  ")
        for options in (dict(limit=True), dict(limit=0), dict(recent=False), dict(recent=51),
                        dict(quotes=1), dict(limit=1.5)):
            with self.assertRaises(ValueError):
                self.pick("medium", **options)
        for args in (([], [], "", "low"), (self.history, [None], "", "low"),
                     (self.history, [fact(13, "a", "b")], "", "low"),
                     (self.history, [], None, "low"), (self.history, [], "x", []),
                     (self.history, [], "x", "custom")):
            with self.assertRaises(ValueError):
                select(*args)
