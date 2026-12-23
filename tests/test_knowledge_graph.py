import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from knowledge_graph import MAX_PROSE_CHARS, build_graph
from memory_dashboard import graph


def fact(subject="Invoice Matching", relation="owned_by", object_name="Billing"):
    return dict(subject=subject, relation=relation, object=object_name)


class KnowledgeGraphTests(unittest.TestCase):
    def test_structured_import_merges_names_and_reports_conflicting_owners(self):
        facts = [fact(), fact(" invoice\tMATCHING ", object_name=" billing "),
                 fact(object_name="Payments"), fact("Atlas", "depends_on", "INVOICE Matching")]
        with patch("knowledge_graph.extract") as extract:
            result = build_graph([("facts.json", json.dumps(facts), True)])
        extract.assert_not_called()
        self.assertEqual(result, dict(
            nodes=[dict(id=i, type=kind, name=name) for i, (kind, name) in enumerate([
                ("service", "Invoice Matching"), ("team", "Billing"), ("team", "Payments"),
                ("product", "Atlas"),
            ], 1)],
            relationships=[
                dict(subject=1, relation="owned_by", object=2,
                     evidence=[dict(source="facts.json", record=i) for i in (1, 2)]),
                dict(subject=1, relation="owned_by", object=3,
                     evidence=[dict(source="facts.json", record=3)]),
                dict(subject=4, relation="depends_on", object=1,
                     evidence=[dict(source="facts.json", record=4)]),
            ],
            conflicts=[dict(subject=1, relation="owned_by", objects=[2, 3])], skipped=[],
        ))

    def test_structured_import_rejects_bad_records(self):
        for invalid, reason in (({}, "requires nonempty"),
                                (fact(relation="owns"), "uses an unsupported relation")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                ValueError, r"facts\.json: Relationship 2 " + reason
            ):
                build_graph([("facts.json", json.dumps([fact(), invalid]), True)])

    @patch("evaluation.llm.complete")
    def test_prose_preserves_evidence_dedupes_and_skips_bad_records(self, complete):
        source = "Invoice Matching is owned\n\tby Billing."
        item = dict(fact(), quote="Invoice Matching is owned by Billing.")
        complete.return_value = json.dumps([
            dict(item, quote="Invoice Matching is owned by Finance."), item, {},
            dict(item, relation="owns"), dict(item, quote=source),
        ])
        result = build_graph([("notes.md", source, False)], options={})
        self.assertEqual(len(result["nodes"]), 2)
        self.assertEqual(result["relationships"], [
            dict(subject=1, relation="owned_by", object=2, evidence=[dict(source="notes.md", quote=source)])
        ])
        self.assertEqual(result["skipped"], [
            dict(source="notes.md", record=i, reason=reason)
            for i, reason in ((1, "unsupported quote"), (3, "missing relationship field"),
                              (4, "unsupported relation"))
        ])
        self.assertEqual(json.loads(complete.call_args.args[1])["source"], source)

    @patch("evaluation.llm.complete")
    def test_prose_empty_array_and_invalid_responses(self, complete):
        sources = [("notes.txt", "Some prose.", False)]
        complete.return_value = "[]"
        self.assertEqual(build_graph(sources, options={}),
                         dict(nodes=[], relationships=[], conflicts=[], skipped=[]))
        for reply, reason in (("{}", "Expected an array"), ("[{}]", "No valid relationships")):
            with self.subTest(reply=reply), self.assertRaisesRegex(ValueError, "notes.txt: " + reason):
                complete.return_value = reply
                build_graph(sources, options={})

    @patch("evaluation.llm.complete")
    def test_prose_requires_model_and_length_limit(self, complete):
        with self.assertRaisesRegex(ValueError, "Select a model"):
            build_graph([("notes.md", "Some prose.", False)])
        for source in ("  ", "x" * (MAX_PROSE_CHARS + 1)):
            with self.assertRaisesRegex(ValueError, "12,000 characters"):
                build_graph([("notes.md", source, False)], options={})
        complete.assert_not_called()

    def test_cli_json_and_error_exit(self):
        cli = Path(__file__).resolve().parents[1] / "knowledge_graph.py"
        with TemporaryDirectory() as directory:
            path = Path(directory) / "facts.json"
            path.write_text(json.dumps([fact()]), encoding="utf-8")
            command = [sys.executable, str(cli), str(path)]
            result = subprocess.run(command, capture_output=True, text=True, check=True)
            self.assertEqual(result.stderr, "")
            self.assertEqual(json.loads(result.stdout), build_graph([
                (str(path), path.read_text(encoding="utf-8"), True)
            ]))
            path.write_text(json.dumps([fact(relation="owns")]), encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertIn("unsupported relation", result.stderr)


class DashboardGraphTests(unittest.TestCase):
    def test_validates_files(self):
        valid = dict(name="facts.JSON", text="[]")
        self.assertEqual(graph(dict(files=[valid]))["nodes"], [])
        for files, reason in (([], "at least one"), ([valid, valid], "distinct"),
                              ([dict(valid, name="facts.csv")], "JSON, Markdown or text"),
                              ([dict(valid, text=[])], "JSON, Markdown or text")):
            with self.subTest(files=files), self.assertRaisesRegex(ValueError, reason):
                graph(dict(files=files))
