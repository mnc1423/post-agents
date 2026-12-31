import copy
import json
import tempfile
import unittest
from pathlib import Path

from strategy_chooser import choose, load_models

STRONG = "Qwen4-35B-A3B"
SMALL = "Qwen3.5-9B"


class ChooserTests(unittest.TestCase):
    def test_rules(self):
        for priority in ("accuracy", "saving"):
            for model in (None, SMALL, STRONG):
                for size in (0, 4000):
                    result = choose(size, model, priority)
                    self.assertEqual((result["method"], result["budget"], result["rule"]),
                                     ("full", size, "short"))
            for size, model, rule, method in [
                (4001, None, "unmeasured", "search"),
                (4001, SMALL, "small", "search"),
                (4001, STRONG, "strong_full", "full"),
                (8000, STRONG, "strong_full", "full"),
                (8001, STRONG, priority, "full" if priority == "accuracy" else "read_then_search"),
                (22000, STRONG, priority, "full" if priority == "accuracy" else "read_then_search"),
                (22001, STRONG, "long", "read_then_search"),
            ]:
                with self.subTest(size=size, model=model, priority=priority):
                    result = choose(size, model, priority)
                    self.assertEqual(result["rule"], rule)
                    self.assertEqual(result["method"], method)
                    self.assertEqual(result["budget"], size if method == "full" else 4000)
                    self.assertIn(str(size), result["reason"])
                    self.assertEqual(len(result["reason"].splitlines()), 1)

    def test_names(self):
        models = load_models()
        self.assertEqual(len(models), 3)
        for name, entry in models.items():
            for label in [name, *entry["aliases"]]:
                result = choose(5000, label.swapcase())
                self.assertEqual(result["rule"], "small" if name == SMALL else "strong_full")
        for label in ("Qwen4", STRONG + "-other", "folder/" + STRONG):
            self.assertEqual(choose(5000, label)["rule"], "unmeasured")

    def test_settings_and_override(self):
        models = load_models()
        models[STRONG]["context_window"] = 10000
        before = copy.deepcopy(models)
        self.assertEqual(choose(5000, STRONG, models=models)["rule"], "window")
        self.assertEqual(choose(5000, STRONG, models=models, context_window=11000)["method"], "full")
        self.assertEqual(models, before)
        models[STRONG]["measured"] = False
        result = choose(5000, STRONG, models=models, context_window=6500)
        self.assertEqual((result["rule"], result["method"], result["budget"]),
                         ("unmeasured", "search", 500))

    def test_window(self):
        for model, reserve, method in [(STRONG, 6000, "read_then_search"), (SMALL, 2000, "search"),
                                       (None, 2000, "search"), ("Muse-Glimmer-1.5-30B", 7000, "read_then_search")]:
            self.assertEqual(choose(4000, model, context_window=reserve + 4000)["method"], "full")
            result = choose(4000, model, context_window=reserve + 3999)
            self.assertEqual((result["method"], result["budget"], result["rule"]), (method, 3999, "window"))
            self.assertIn("window", result["reason"])
            for window in (reserve, reserve - 1):
                with self.assertRaises(ValueError):
                    choose(5000, model, context_window=window)

    def test_invalid_input(self):
        for size in (-1, False, 1.0, "1", None):
            with self.assertRaises(ValueError):
                choose(size)
        for window in (0, -1, True, 1.5, "1"):
            with self.assertRaises(ValueError):
                choose(0, context_window=window)
        with self.assertRaises(ValueError):
            choose(0, priority="fast")

    def test_invalid_settings(self):
        entry = load_models()[SMALL]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "models.json"
            for data in ("{", "[]", '{"a": null}', '{"a": {}}'):
                path.write_text(data)
                with self.assertRaises(ValueError):
                    load_models(path)
            for field, value in [("aliases", "a"), ("aliases", [2]), ("context_window", False),
                                 ("context_window", 0), ("reserve", -1), ("reserve", True),
                                 ("strength", "large"), ("measured", 1), ("measured_with", None)]:
                path.write_text(json.dumps({"a": dict(entry, **{field: value})}))
                with self.assertRaisesRegex(ValueError, field):
                    load_models(path)
            path.write_text(json.dumps({"a": entry, "A": entry}))
            with self.assertRaises(ValueError):
                load_models(path)
