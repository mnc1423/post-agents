import unittest

from memory_dashboard import DEMO, HARBOR, compare, parse


class MemoryDashboardTests(unittest.TestCase):
    def test_demo(self):
        turns = parse(DEMO.read_text())
        self.assertEqual(len(turns), 22)
        self.assertIn("twelve companies", turns[10]["user"])
        self.assertNotIn("End of demo", turns[-1]["assistant"])
        with self.assertRaises(ValueError):
            parse("Turn 01 — User\nHi\nTurn 02 — Agent\nHello")

    def test_harbor_corrections_and_cutoff(self):
        pairs = parse(HARBOR.read_text(encoding="utf8"))
        self.assertEqual(len(pairs), 52)
        settings = dict(dictionary_summary=dict(enabled=True))
        data = dict(history=pairs[:14], prompt="Which venue?", settings=settings)
        early = compare(data)
        self.assertIn("Pier Warehouse", early["optimized"])
        self.assertNotIn("Beacon Hall", early["original"])
        data["history"] = pairs
        final = compare(data)
        self.assertIn("Beacon Hall", final["optimized"])
        self.assertIn("North ramp", final["optimized"])
        self.assertNotIn("East courtyard", final["optimized"])
        self.assertNotIn("Pier Warehouse", final["optimized"])
        self.assertIn("Pier Warehouse", final["original"])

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

    def test_keep_all_dictionary_facts(self):
        facts = dict(enabled=True, max_tokens=1)
        data = dict(history=[
            dict(user="City: Madrid\nProject: Atlas", assistant="Color: green"),
            dict(user="City: Seoul", assistant="OK")],
            prompt="Where?", settings=dict(budget=4, dictionary_summary=facts))
        self.assertEqual(compare(data)["facts"], 0)
        facts["keep_all"] = True
        result = compare(data)
        self.assertEqual(result["facts"], 2)
        self.assertGreater(result["after"], 4)
        self.assertIn("Seoul", result["optimized"])
        self.assertIn("Atlas", result["optimized"])
        self.assertNotIn("Madrid", result["optimized"])
        self.assertNotIn("green", result["optimized"])
        data["settings"].update(budget=64, sliding_window=dict(enabled=True, max_messages=2))
        hybrid = compare(data)
        self.assertEqual((hybrid["retained"], hybrid["facts"]), (1, 1))
        self.assertEqual(hybrid["optimized"].count("Seoul"), 1)
        self.assertNotIn("Madrid", hybrid["optimized"])
        facts["keep_all"] = "false"
        with self.assertRaises(ValueError):
            compare(data)
