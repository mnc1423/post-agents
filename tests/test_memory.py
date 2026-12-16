import unittest
from unittest.mock import patch
from dashboard import generate_post, prepare, load
from preprocessing.context_optimizer import optimize, settings


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.history = [
            dict(user="City: Madrid\nProject: Atlas", assistant="Secret: invented"),
            dict(user="City: Seoul", assistant="Updated"),
            dict(user="When?", assistant="Tomorrow")]
        self.chain = load()
        cfg = self.chain["optimizer"]
        cfg["enabled"] = True
        cfg["dictionary_summary"]["enabled"] = True
        cfg["sliding_window"].update(enabled=True,max_messages=2)
        self.data = dict(chain=self.chain,review=False,history=self.history,prompt="Where?",llm={})

    @patch("llm.complete",return_value="OK")
    def test_hybrid(self,call):
        p = prepare(self.data)[0]
        self.assertEqual((p["retained_turns"],p["dictionary_entries"]),(1,2))
        for value in ("Seoul","Atlas","When?","Tomorrow"):
            self.assertIn(value,p["prompt"])
        for value in ("Madrid","invented"):
            self.assertNotIn(value,p["prompt"])
        generate_post(self.data)
        call.assert_called_once_with({},p["prompt"],"")

    def test_recent_overrides_old(self):
        self.chain["optimizer"]["sliding_window"]["max_messages"]=4
        text=prepare(self.data)[0]["prompt"]
        self.assertNotIn("Madrid",text)
        self.assertEqual(text.count("Seoul"),1)

    def test_separate(self):
        cfg=self.chain["optimizer"]
        cfg["sliding_window"]["enabled"]=False
        self.assertNotIn("Tomorrow",prepare(self.data)[0]["prompt"])
        cfg["dictionary_summary"]["enabled"]=False
        self.assertEqual(prepare(self.data)[0]["prompt"],"Where?")
        cfg["sliding_window"]["enabled"]=True
        self.assertNotIn("Atlas",prepare(self.data)[0]["prompt"])

    def test_budget(self):
        self.data["context"]="! 필수\n\noptional"
        for limit in range(16,100):
            self.chain["optimizer"]["budget"]=limit
            p=prepare(self.data)[0]
            self.assertLessEqual(p["after"],limit)
            self.assertIn("! 필수",p["prompt"])
            self.assertEqual("When?" in p["prompt"],"Tomorrow" in p["prompt"])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            settings({"sliding_window":{"max_tokens":0}})
        self.data["history"]=[{"user":"missing response"}]
        with self.assertRaises(ValueError):
            prepare(self.data)
