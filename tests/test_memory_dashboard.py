import unittest

from memory_dashboard import DEMO, compare, parse


class MemoryDashboardTests(unittest.TestCase):
    def test_demo(self):
        turns = parse(DEMO.read_text())
        self.assertEqual(len(turns), 22)
        self.assertIn("twelve companies", turns[10]["user"])
        self.assertNotIn("End of demo", turns[-1]["assistant"])
        with self.assertRaises(ValueError):
            parse("Turn 01 — User\nHi\nTurn 02 — Agent\nHello")

    def test_same_question_separate_histories(self):
        turns = parse("Turn 1 - User\r\nCity: Seoul\r\nTurn 1 - Assistant\r\nOK\r\n"
                      "Turn 2 - User\nHi\nTurn 2 - Agent\nHello")
        data = dict(history=turns, prompt="Which city?", settings={})
        result = compare(data)
        self.assertEqual(result["optimized"], data["prompt"])
        self.assertIn("City: Seoul", result["original"])
        data["settings"] = dict(sliding_window=dict(enabled=True, max_messages=2))
        window = compare(data)
        self.assertEqual(window["original"], result["original"])
        self.assertNotIn("Seoul", window["optimized"])
        self.assertIn("Hello", window["optimized"])
        data["settings"]["dictionary_summary"] = dict(enabled=True)
        both = compare(data)
        self.assertEqual(both["facts"], 1)
        self.assertIn("Seoul", both["optimized"])
        self.assertTrue(both["optimized"].endswith(data["prompt"]))
