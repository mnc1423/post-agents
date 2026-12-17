import json
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard import generate_post, load


CASES = json.loads((Path(__file__).parent / "optimizer_answer_set.json").read_text())


def fixture_model(_options, prompt, _system=""):
    """Deterministic stand-in for an LLM used by the answer-preservation set."""
    answers = {
        "Saturday at noon in Riverside Park":
            "Join us for a neighborhood picnic on Saturday at noon in Riverside Park.",
        "14 March":
            "Atlas launches on 14 March and provides faster invoice matching for small businesses.",
        "09:00–17:00 KST":
            "Support is available Monday through Friday from 09:00–17:00 KST via in-app chat.",
    }
    for marker, answer in answers.items():
        if marker in prompt:
            return answer
    raise AssertionError("The optimized prompt dropped the answer-bearing context")


class OptimizerAnswerSetTests(unittest.TestCase):
    @patch("llm.complete", side_effect=fixture_model)
    def test_reduced_context_preserves_fixture_answers(self, complete):
        for case in CASES:
            with self.subTest(case=case["name"]):
                original_chain = load()
                original_chain["optimizer"].update(enabled=True, budget=10000)
                original = generate_post(dict(chain=original_chain, review=False,
                                              prompt=case["prompt"], context=case["context"], llm={}))

                optimized_chain = load()
                optimized_chain["optimizer"].update(enabled=True, budget=case["budget"])
                result = generate_post(dict(chain=optimized_chain, review=False,
                                            prompt=case["prompt"], context=case["context"], llm={}))

                self.assertEqual(original["draft"], case["answer"])
                self.assertEqual(result["draft"], original["draft"])
                self.assertLess(result["optimization"]["after"],
                                result["optimization"]["before"])
                self.assertGreater(result["optimization"]["saved"], 0)

        self.assertEqual(complete.call_count, len(CASES) * 2)


if __name__ == "__main__":
    unittest.main()
