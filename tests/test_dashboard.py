import unittest
from dashboard import load, process


class DashboardTests(unittest.TestCase):
    def test_preview(self):
        state = load()
        state["order"] = ["facts", "security", "style"]
        state["mode"] = "parallel"
        state["configs"]["style"]["fillers"] = ["later"]
        state["configs"]["style"]["writing_checks"] = True
        state["draft"] = "Later."
        report = process(state, False)["report"]
        self.assertEqual(list(report), ["security", "facts", "style", "decision"])
        self.assertTrue(report["style"])
        state["draft"] = "password=example"
        self.assertIsNone(process(state, False)["report"]["facts"])

    def test_save_copy(self):
        import tempfile
        import shutil
        from unittest.mock import patch
        import dashboard
        with tempfile.TemporaryDirectory() as tmp:
            base = dashboard.Path(tmp)
            shutil.copytree(dashboard.ROOT, base/"agents")
            for name in ("settings.json","draft.txt"):
                shutil.copy(dashboard.BASE/name, base/name)
            with patch("dashboard.BASE", base), patch("dashboard.ROOT",base/"agents"), patch("review.ROOT",base/"agents"):
                state = load()
                state["agents"]["facts"]["enabled"] = False
                state["positions"] = {"style":[231,142]}
                state["links"] = [["$draft","security"],["security","style"],["style","$report"]]
                state["configs"]["style"]["max_words"] = 11
                state["mode"] = "parallel"
                process(state, True)
                self.assertEqual(load(), state)
                state["configs"]["style"]["max_words"] = -1
                with self.assertRaises(ValueError):
                    process(state, True)
                self.assertEqual(load()["configs"]["style"]["max_words"], 11)

    def test_link_order_and_hold(self):
        state = load()
        state["links"] = [["$draft","security"],["security","facts"],
                          ["facts","style"],["style","$report"]]
        report = process(state, False)["report"]
        self.assertEqual(list(report), ["security","facts","style","decision"])
        state["draft"] = "password=demo"
        report = process(state, False)["report"]
        self.assertEqual(report["decision"], "hold")
        self.assertIsNone(report["facts"])

    def test_branches(self):
        from chain import stages
        state = load()
        edges = [["$draft","security"], ["security","style"], ["security","facts"],
                 ["facts","$report"], ["style","$report"]]
        self.assertEqual(stages(state["order"],state["agents"],edges),
                         [["security"],["style","facts"]])
        for invalid in (edges[:-1], edges+[["facts","style"],["style","facts"]],
                        edges+[["$draft","facts"]], edges+[edges[0]]):
            with self.assertRaises(ValueError):
                stages(state["order"],state["agents"],invalid)
