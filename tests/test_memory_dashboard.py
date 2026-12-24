import unittest

from memory_dashboard import DEMO, DEMO_FILES, HARBOR, compare, parse
from preprocessing.sliding_window.agent import excerpt, shorten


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

    def test_oversized_newest_turn_is_shortened(self):
        for name in ("/harbor-extended", "/production-migration"):
            history = parse(DEMO_FILES[name].read_text(encoding="utf8"))
            window = dict(enabled=True, max_tokens=1024, max_messages=8)
            settings = dict(budget=1024, sliding_window=window)
            data = dict(history=history, prompt="What is the plan?", settings=settings)
            with self.subTest(name):
                self.assertEqual(compare(data)["retained"], 0)
                window["shorten_newest"] = True
                settings["dictionary_summary"] = dict(enabled=True, max_tokens=256, cite_turns=True)
                result = compare(data)
                self.assertEqual((result["retained"], result["shortened"]), (1, True))
                self.assertLessEqual(result["after"], 1024)
                self.assertIn("[…]", result["optimized"])
                self.assertIn("\nAssistant: ", result["optimized"])
                self.assertEqual("[turn 1]" in result["optimized"], name == "/harbor-extended")

    def test_newest_excerpt_takes_priority_over_facts(self):
        history = [dict(user="City: Seoul", assistant="OK"),
                   dict(user="Actually, we moved to Paris. " + "word " * 300, assistant="OK")]
        for budget, facts in ((80, 0), (100, 1)):
            settings = dict(budget=budget, sliding_window=dict(enabled=True, shorten_newest=True),
                            dictionary_summary=dict(enabled=True, cite_turns=True))
            result = compare(dict(history=history, prompt="Where?", settings=settings))
            self.assertTrue(result["shortened"])
            self.assertIn("moved to Paris", result["optimized"])
            self.assertEqual(result["facts"], facts)
            self.assertLessEqual(result["after"], budget)

    def test_facts_from_a_shortened_turn_stay_in_the_dictionary(self):
        history = [dict(user="word " * 400 + "\nCity: Seoul\n" + "word " * 400, assistant="OK")]
        data = dict(history=history, prompt="Where?", settings=dict(
            budget=256, sliding_window=dict(enabled=True, shorten_newest=True),
            dictionary_summary=dict(enabled=True)))
        result = compare(data)
        self.assertTrue(result["shortened"])
        self.assertIn('"city": "Seoul"', result["optimized"])
        self.assertLessEqual(result["after"], 256)

    def test_excerpt_limits(self):
        self.assertEqual(excerpt("short", 5), "short")
        self.assertEqual(shorten(dict(user="a " * 500, assistant="b"), 50), "")
        numbers = " ".join(str(n) for n in range(10000, 10400))
        for text in (numbers, "서울 회의 " * 200, "漢字" * 400 + "\n" + "漢字" * 400):
            for limit in range(20, 300, 7):
                result = excerpt(text, limit)
                self.assertLessEqual(len(result.encode()), limit)
                if text is numbers:
                    self.assertLessEqual(set(result.split()) - {"[…]"}, set(numbers.split()))
        # Text without spaces must not be dropped back to its last line break.
        self.assertGreater(len(excerpt("漢字\n" + "漢字" * 400, 600)), 180)

    def test_prose_corrections_are_visible_beside_cited_facts(self):
        history = parse(DEMO_FILES["/corrections"].read_text(encoding="utf8"))
        settings = dict(dictionary_summary=dict(enabled=True, cite_turns=True))
        facts = compare(dict(history=history, prompt="Where?", settings=settings))["optimized"]
        self.assertIn("2 pm", history[9]["user"])
        self.assertNotIn(":", history[9]["user"])
        self.assertNotIn("[turn 10]", facts)
        # The rule-based dictionary misses prose, so its facts must show their age.
        self.assertIn("Pier 9 [turn 1]", facts)
        self.assertIn("36 [turn 12]", facts)
        self.assertNotIn("Hall 4", facts)
        settings["sliding_window"] = dict(enabled=True, max_messages=18)
        both = compare(dict(history=history, prompt="Where?", settings=settings))["optimized"]
        self.assertIn("Recent conversation (turns 4–12):", both)
        self.assertIn("moving to Hall 4", both)
