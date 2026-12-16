import unittest
from review import review


class ReviewTests(unittest.TestCase):
    def test_hold(self):
        for value in ["password=sample123", "a@example.com", "Bearer sample123"]:
            report = review("Hello\n" + value)
            self.assertEqual(report["decision"], "hold")
            self.assertEqual(report["security"][0]["line"], 2)
            self.assertNotIn(value, str(report))
            self.assertIsNone(report["facts"])

    def test_claim(self):
        evidence = {"We grew 5%.": "Report"}
        self.assertEqual(review("We grew 5%.", evidence)["decision"], "no flags")
        self.assertEqual(review("We grew 6%.", evidence)["decision"], "review")

    def test_style(self):
        self.assertEqual(len(review("HELLO hello!!", overrides={"style":{"writing_checks":True}})["style"]), 3)

    def test_empty(self):
        with self.assertRaises(ValueError):
            review(" ")

    def test_independent(self):
        for name in ("security", "style", "facts"):
            result = review("Hello!!", only=[name])
            self.assertEqual(set(result), {name, "decision"})

    def test_dictionary(self):
        result = review("Maybe later.", overrides={"style": {"writing_checks": True, "fillers": ["maybe"]}})
        self.assertTrue(result["style"])
        self.assertFalse(review("Maybe later.")["style"])

    def test_unknown(self):
        with self.assertRaises(ValueError):
            review("Hello", only=["unknown"])

    def test_parallel_hold(self):
        result = review("Great question! Contact a@example.org!!", mode="parallel")
        self.assertEqual(result["decision"], "hold")
        self.assertIsNone(result["facts"])
        self.assertTrue(result["style"])

    def test_parallel_overlap(self):
        from threading import Barrier
        from unittest.mock import patch
        barrier = Barrier(2, timeout=3)

        def run(*args):
            barrier.wait()
            return []

        with patch("agents.style.agent.run", run), patch("agents.facts.agent.run", run):
            self.assertEqual(review("Hello", mode="parallel")["decision"], "no flags")

    def test_modes_agree(self):
        for post in ["Hello", "There are 5!!", "password=test"]:
            self.assertEqual(review(post, mode="parallel"), review(post, mode="sequential"))

    def test_custom_order(self):
        from unittest.mock import patch
        from pathlib import Path
        read = Path.read_text

        def custom(path):
            if path.name == "settings.json":
                return '{"order":["facts","style","security"]}'
            return read(path)

        with patch.object(Path, "read_text", custom):
            self.assertEqual(list(review("Hello")), ["security", "facts", "style", "decision"])

class GenerationTests(unittest.TestCase):
    def test_default_bypasses_review(self):
        from generation import generate
        from unittest.mock import Mock, patch
        generator = Mock(return_value="Hello")
        with patch("review.review") as check:
            self.assertEqual(generate(generator), ("Hello", None))
            generator.assert_called_once_with()
            check.assert_not_called()

    def test_opt_in(self):
        from generation import generate
        for mode in ("sequential", "parallel"):
            post, report = generate(lambda: "Great question!", mode=mode)
            self.assertEqual(post, "Great question!")
            self.assertEqual(report["decision"], "review")

class BehaviorTests(unittest.TestCase):
    def test_rules(self):
        text = "Great question! I guarantee success.\nWhy? How?"
        self.assertEqual([r["line"] for r in review(text)["style"]], [1, 1, 2])
        self.assertFalse(review("HELLO hello!!")["style"])

    def test_profile(self):
        from agents.style.agent import system_prompt
        settings = {"persona":"Be concise.", "max_questions":0, "rules":[]}
        self.assertIn("Be concise.", system_prompt(settings))
        self.assertTrue(review("Why?", overrides={"style": settings})["style"])
