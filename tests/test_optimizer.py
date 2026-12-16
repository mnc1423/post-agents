import unittest
from unittest.mock import patch
from dashboard import load, generate_post, prepare
from preprocessing.context_optimizer import optimize


class ContextTests(unittest.TestCase):
    def test_budget(self):
        out = optimize("picnic", "picnic Friday\n\nunused long note about music", budget=14)
        self.assertIn("picnic Friday", out["prompt"])
        self.assertNotIn("unused", out["prompt"])
        self.assertLessEqual(out["after"], 14)

    def test_duplicate(self):
        out = optimize("Q", "note\n\nnote")
        self.assertEqual(out["changes"], [{"paragraph":1, "reason":"duplicate"}])
        self.assertFalse(optimize("Q","note\n\nnote",deduplicate=False)["changes"])

    def test_pinned(self):
        out = optimize("Q", "! 비밀\n\n" + "Q "*100, budget=12)
        self.assertIn("! 비밀", out["prompt"])
        with self.assertRaises(ValueError):
            optimize("Q", "! important", system="system", budget=3)

    def test_excerpt(self):
        out = optimize("Lunch", "Lunch at noon. " + "later "*40, budget=16)
        self.assertEqual(out["changes"][0]["reason"],"excerpt")
        self.assertIn("Lunch at noon.",out["prompt"])

    @patch("llm.complete",return_value="Done")
    def test_preview_matches_generation(self, call):
        chain = load()
        chain["optimizer"]["enabled"] = True
        data = dict(chain=chain, review=False, prompt="Q", llm={}, context="note\n\nnote")
        preview, _, _ = prepare(data)
        call.assert_not_called()
        generate_post(data)
        call.assert_called_once_with({},preview["prompt"],"")
        chain["optimizer"]["budget"]=1
        data["review"]=True
        with self.assertRaises(ValueError):
            generate_post(data)
        call.assert_called_once()

    @patch("llm.complete",return_value="Done")
    def test_disabled(self, call):
        generate_post(dict(chain=load(),review=False,prompt="Q",llm={},context="ignored"))
        call.assert_called_once_with({},"Q","")

    def test_generic_overlap(self):
        out = optimize("Write about the picnic.", "Notes about a concert. "*100, budget=32)
        self.assertEqual(out["prompt"], "Write about the picnic.")
