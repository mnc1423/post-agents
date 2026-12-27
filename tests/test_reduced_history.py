import hashlib
import json
import random
import unittest
from pathlib import Path
from time import perf_counter

from memory_dashboard import DEMO_FILES, parse
from preprocessing.reduced_history.agent import date_line, reduce, units
from preprocessing.sliding_window.agent import render


class ReducedTests(unittest.TestCase):
    def test_document_cap_counts_paragraph_breaks(self):
        history = [dict(user=f"Item {i} costs {i * 7}.", assistant="") for i in range(60)]
        size = len("".join(turn["user"] for turn in history).encode())
        for keep in range(5, 100, 5):
            text = reduce(history, keep, document=True)["text"]
            self.assertLessEqual(len(text.encode()), size * keep // 100)

    def test_date_lines(self):
        for line in ("[Session date: 2023/05/20 (Sat)]", "Date: May 3, 2026",
                     "2026-05-03 14:20", "--- Monday, 4 March ---", "2026년 5월 3일 (일)",
                     "일시: 오후 2시 30분", "Time: 9:30 PM", "2026-05-03T14:20:00Z"):
            self.assertTrue(date_line(line), line)
        for line in ("Doors open on May 3", "May 3. Doors open.", "Time: 12:30 lunch", "1"*100000):
            self.assertFalse(date_line(line))

    def test_date_cost(self):
        date = "2026년 5월 3일 (일)"
        fact = "Correction 8291 changed gate 73"
        filler = "Thanks! "*60
        for history, options in (
            ([dict(user=date, assistant=fact+"\n"+filler)], {}),
            ([dict(user=filler, assistant=date), dict(user=fact, assistant="OK")], dict(passages=True)),
            ([dict(user=date+"\n"+fact+"\n"+filler, assistant="")], dict(document=True)),
        ):
            for limit in range(1, 32):
                result = reduce(history, "auto", limit, **options)
                text = result["text"]
                self.assertLessEqual(len(text.encode()), 4*limit)
                if fact in text:
                    self.assertLess(text.index(date), text.index(fact))
                    self.assertEqual(text.count(date), 1)
            self.assertIn(fact, text)

    def test_sections(self):
        history = [dict(user="May 3\nThanks!\nMay 4\nCorrection 8765 changed to gate 51\n"+"OK! "*80,
                        assistant="Thanks")]
        for keep in range(1, 100):
            text = reduce(history, keep)["text"]
            if "8765" in text:
                self.assertIn("May 4", text)

    def test_demos(self):
        for path in DEMO_FILES.values():
            history = parse(path.read_text(encoding="utf8"))
            full = "\n\n".join(map(render, history))
            self.assertEqual(reduce(history, 100)["text"], full)
            for rate in range(1, 100, 7):
                result = reduce(history, rate)
                size = len(result["text"].encode())
                self.assertLessEqual(size, len(full.encode())*rate//100)
                self.assertEqual(result["after"], (size+3)//4)
                self.assertEqual(result, reduce(history, rate))
                pos = 0
                for line in result["text"].splitlines():
                    part = line.removeprefix("User: ").removeprefix("Assistant: ")
                    pos = full.index(part, pos)+len(part)

    def test_fixed_outputs(self):
        hashes = {
            "/demo": "d6f9d9306075d192 ac555920b7be727f e9b96e23ab53767a",
            "/harbor": "b67b65378565d580 418f2655fe4ab4c1 0aadc7f92ac12fa1",
            "/corrections": "576f5844a792485c 67d10ac5fcb97a95 73385293f7e51069",
            "/harbor-extended": "77247bbd49e52d33 d3b3b13dce7b6ee4 909b1480a90950f8",
            "/production-migration": "875b67c97f9bf7cd 1cd3a8efe0d2d679 591974a58b57a477",
        }
        for name, expected in hashes.items():
            history = parse(DEMO_FILES[name].read_text())
            for rate, digest in zip((80, 60, 40), expected.split()):
                result = reduce(history, rate)
                self.assertNotIn("reason", result)
                self.assertEqual(hashlib.sha256(result["text"].encode()).hexdigest()[:16], digest)
            result = reduce(history, "auto")
            if result["before"] >= 1000:
                self.assertTrue(70 <= result["kept_percent"] <= 90)
                self.assertEqual(result["reason"], "information")

    def test_auto(self):
        short = [dict(user="안녕하세요", assistant="OK")]
        dense = [dict(user="unique "*800, assistant="different "*800)]
        facts = [f"Gate {i} opens." for i in range(4)]
        repeated = [dict(user=fact, assistant="Thanks!") for fact in facts]
        repeated += [dict(user="Same sentence.", assistant="Thanks!")]*150
        result = reduce(repeated, "auto")
        self.assertLess(result["kept_percent"], 50)
        for fact in facts:
            self.assertIn(fact, result["text"])
        for history, reason in ((short, "short"), (dense, "dense"), (repeated, "information")):
            result = reduce(history, "auto")
            self.assertEqual(result["reason"], reason)
            self.assertEqual(result, reduce(history, "auto", result["before"]))
            if reason != "information":
                self.assertEqual(result["text"], render(history[0]))
            for limit in (1, 5, result["before"]-1):
                self.assertLessEqual(reduce(history, "auto", limit)["after"], limit)
            self.assertEqual(reduce(history, "auto", 1)["reason"], "limit")
        for limit in (True, False, -1, 0, 2.5, "4"):
            with self.assertRaises(ValueError):
                reduce(short, "auto", limit)
        with self.assertRaises(ValueError):
            reduce(short, 80, 4)

    def test_units(self):
        parts = ["Dr. A. Jones paid $2,000.50 at 5:30 p.m. today.", "맞아요?", "아니요!", "끝。", "확인？",
                 "네！", "key: value. More.", "- item. More.", "```py\nx = 1.2\n```"]
        self.assertEqual(list(units(" ".join(parts[:6])+"\n"+"\n".join(parts[6:]))), parts)

    def test_selection(self):
        facts = [f"Gate {n} opens for {name}." for n, name in ((732, "Mina"), (418, "Otto"), (905, "Lena"))]
        history = [dict(user=fact, assistant="Thanks!") for fact in facts] + [
            dict(user="Repeated sentence.", assistant="Thanks!") for _ in range(8)]
        self.assertEqual(reduce(history, 1)["text"], "")
        for rate in range(1, 100):
            text = reduce(history, rate)["text"]
            if text.count("Repeated sentence.") > 1:
                self.assertTrue(all(fact in text for fact in facts), rate)
        self.assertTrue(all(fact in reduce(history, 35)["text"] for fact in facts))
        for rate in (True, False, 0, 101, 1.0, "20", None):
            with self.assertRaises(ValueError):
                reduce(history, rate)

    def test_new_combination_of_known_words(self):
        history = [dict(user=text, assistant="Noted.") for text in (
            "The venue opens in June.", "The guide lists 30 films.", "The budget covers 2027.",
            "The guide is due 30 June 2027.", *["The venue lists films."]*4)]
        self.assertIn("The guide is due 30 June 2027.", reduce(history, 50)["text"])

    def test_evidence_beats_random_removal(self):
        questions = json.loads((Path(__file__).parent/"extended_demo_questions.json").read_text(encoding="utf8"))
        clean = lambda text: " ".join(text.split())
        for name, items in questions.items():
            history = parse(DEMO_FILES["/"+name].read_text(encoding="utf8"))
            evidence = [[clean(e["quote"]) for e in item["evidence"]] for item in items]
            supported = lambda text: sum(all(q in clean(text) for q in quotes) for quotes in evidence)
            rows = [text for turn in history for role in ("user", "assistant") for text in units(turn[role])]
            for rate in (80, 60):
                target = len("\n\n".join(map(render, history)).encode())*rate//100
                scores = []
                for seed in range(20):
                    order = list(range(len(rows)))
                    random.Random(seed).shuffle(order)
                    kept, size = [], 0
                    for i in order:
                        cost = len(rows[i].encode())+1
                        if size+cost <= target:
                            kept.append(i)
                            size += cost
                    scores.append(supported("\n".join(rows[i] for i in sorted(kept))))
                with self.subTest(name=name, rate=rate):
                    self.assertGreater(supported(reduce(history, rate)["text"]), sum(scores)/20)

    def test_speed(self):
        history = [dict(user=(f"Record {i} has several fields. "*32), assistant="Repeated response. "*50)
                   for i in range(500)]
        for keep in (80, "auto"):
            start = perf_counter()
            self.assertTrue(reduce(history, keep)["text"])
            self.assertLess(perf_counter()-start, 6)
