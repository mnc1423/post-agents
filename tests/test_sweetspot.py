import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sweetspot as s


class TestSearch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "results.json"
        self.argv = ["--running", "--output", str(self.path), "--sample", "2"]
        for target, value in [("llm.models", ["served"]), ("local_models.LocalServer", None),
                              ("sys.stdin.isatty", False), ("builtins.input", "n"),
                              ("evaluation.evaluate", None)]:
            mock = patch(target, return_value=value)
            setattr(self, target.split(".")[-1], mock.start())
            self.addCleanup(mock.stop)
        self.log = io.StringIO()
        output = patch("sys.stdout", self.log)
        output.start()
        self.addCleanup(output.stop)
        self.evaluate.side_effect = self.reply

    def reply(self, data, options):
        if data["action"] == "answer":
            return dict(answer="same", inputTokens=len(data["prompt"]))
        return dict(correct=True)

    def test_split(self):
        questions = {str(i): dict(conversation_id=str(i % 3)) for i in range(60)}
        train, held = s.split(questions)
        self.assertEqual((train, held), s.split(dict(reversed(list(questions.items())))))
        self.assertFalse(set(train) & set(held))
        for group in (train[:9], held):
            self.assertEqual(len(group)//3, sum(int(k)%3 == 0 for k in group))

    def test_statistics(self):
        row = s.paired(1, 3, 10)
        self.assertEqual(row["difference"], -20)
        self.assertAlmostEqual(row["interval"][0], 100*(-2-1.96*(5-4/12)**.5)/12)

    def test_choices(self):
        rows = {r: dict(s.paired(0, loss, 100), saved=saved)
                for r, loss, saved in [(100, 0, 0), (80, 1, 20), (60, 2, 25), (40, 12, 60), (20, 0, 5)]}
        result = s.choices(rows, 3, 5)
        self.assertEqual((result["safe"], result["best"]), (60, 80))
        self.assertEqual(s.bounds(rows, 60), (40, 80))
        self.assertEqual(s.bounds(rows, 100), (40, 100))
        rows[20]["saved"] = 0
        self.assertEqual(s.choices(rows, 3, 50)["best"], 100)

    def test_resume(self):
        self.assertEqual(s.main(self.argv), 0)
        self.input.assert_not_called()
        self.assertEqual(self.evaluate.call_count, 12)
        self.evaluate.reset_mock()
        self.isatty.return_value = True
        self.assertEqual(s.main(self.argv + ["--margin", "4"]), 0)
        self.input.assert_called_once()
        self.evaluate.assert_not_called()
        before = self.path.read_bytes()
        self.assertEqual(s.main(self.argv + ["--context", "4096"]), 1)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(s.main(self.argv + ["--continue"]), 0)
        self.assertIn("summary", json.loads(self.path.read_text()))
        self.input.assert_called_once()
        self.LocalServer.assert_not_called()

    def test_errors(self):
        errors = iter(["truncated its response", "network"])
        def reply(data, options):
            error = next(errors, None)
            if error:
                raise ValueError(error)
            return self.reply(data, options)
        self.evaluate.side_effect = reply
        self.assertEqual(s.main(self.argv), 0)
        self.assertIn("Excluded 1", self.log.getvalue())
        self.evaluate.reset_mock()
        self.assertEqual(s.main(self.argv), 0)
        self.assertEqual(self.evaluate.call_count, 1)

    def test_truncated_run(self):
        def reply(data, options):
            if data["action"] == "answer":
                raise ValueError("The model truncated its response.")
            return self.reply(data, options)
        self.evaluate.side_effect = reply
        self.assertEqual(s.main(self.argv), 0)
        self.assertEqual(self.evaluate.call_count, 10)

    @patch("local_models.downloads", return_value={"Alpha": None, "Beta": None})
    def test_server(self, files):
        self.LocalServer.return_value = unittest.mock.Mock()
        self.assertEqual(s.match("ALP"), "Alpha")
        with self.assertRaisesRegex(ValueError, "Alpha, Beta"):
            s.match("a")
        self.evaluate.side_effect = ValueError("failed")
        self.assertEqual(s.main(self.argv[1:] + ["--model", "alp"]), 1)
        self.assertEqual(self.evaluate.call_count, 3)
        self.LocalServer.return_value.close.assert_called_once()
