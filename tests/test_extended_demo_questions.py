import json
import unittest
from collections import Counter
from pathlib import Path

from memory_dashboard import DEMO_FILES, parse


class ExtendedQuestions(unittest.TestCase):
    def test_questions(self):
        path = Path(__file__).with_name("extended_demo_questions.json")
        sets = json.loads(path.read_text(encoding="utf8"))
        self.assertEqual(set(sets), {"harbor-extended", "production-migration"})
        for demo, items in sets.items():
            turns = parse(DEMO_FILES["/" + demo].read_text(encoding="utf8"))
            self.assertEqual(Counter(q["type"] for q in items),
                             {"early": 3, "correction": 3, "multi-turn": 3, "unanswerable": 3})
            self.assertEqual(len({q["question"] for q in items}), 12)
            for q in items:
                with self.subTest(demo=demo, name=q["name"]):
                    for field in ("name", "question", "expected"):
                        self.assertIsInstance(q[field], str)
                        self.assertTrue(q[field].strip())
                    self.assertIs(type(q["turn"]), int)
                    self.assertTrue(1 <= q["turn"] <= len(turns))
                    evidence = q["evidence"]
                    self.assertIsInstance(evidence, list)
                    if q["type"] == "unanswerable":
                        self.assertEqual(evidence, [])
                        self.assertEqual(q["turn"], len(turns))
                        self.assertEqual(q["expected"], "The conversation does not say.")
                        continue
                    if q["type"] == "early":
                        self.assertLessEqual(q["turn"], len(turns) // 3)
                    else:
                        self.assertGreaterEqual(len({e["turn"] for e in evidence}), 2)
                    self.assertTrue(evidence)
                    self.assertEqual(max(e["turn"] for e in evidence), q["turn"])
                    for e in evidence:
                        n = e["turn"]
                        self.assertIs(type(n), int)
                        self.assertTrue(1 <= n <= q["turn"])
                        self.assertTrue(e["quote"].strip())
                        self.assertTrue(any(e["quote"] in text for text in turns[n-1].values()))
