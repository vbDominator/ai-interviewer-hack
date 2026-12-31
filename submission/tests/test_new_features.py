import io
import importlib.util
import unittest
from unittest.mock import patch

from interviewer.consistency import check
from interviewer.code_index import CodeIndex
from interviewer.evaluation import dashboard
from tests.sim import run


class Features(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("tree_sitter_language_pack"), "Tree-sitter package not installed")
    def test_tree_sitter_parses_candidate_and_traces_calls(self):
        copilot, _brief, _turns = run("candidate_03", max_turns=0)
        index = copilot.dialogue.by_name["Roomsplit"].facts.code_index
        self.assertEqual(index.status, "ready")
        self.assertEqual(index.search("balances")[0]["path"], "roomsplit/settle.py")
        self.assertIn("split", {call["name"] for call in index.trace("balances")})

    def test_consistency_requires_explicit_opposite_claims_about_real_symbol(self):
        facts = type("Facts", (), {"symbols": [{"name": "parse"}]})()
        old = {"turn": 1, "project": "Demo", "answer": "I wrote parse to handle input."}
        new = {"turn": 2, "project": "Demo", "answer": "My teammate wrote parse to handle input."}
        result = check(new, [old], facts)
        self.assertEqual(result[0]["turns"], [1, 2])
        self.assertEqual(check(dict(new, answer="My teammate wrote render."), [old], facts), [])
        self.assertEqual(check(dict(new, project="Other"), [old], facts), [])

    def test_dashboard_aggregates_saved_runs(self):
        path = "results.json"
        with patch("interviewer.evaluation.os.path.isfile", return_value=False):
            self.assertFalse(dashboard(path)["available"])
        data = '[{"candidate":"c","persona":"p","mode":"copilot","verdict":"Author","questions":7,"seconds":1.5}]'
        with patch("interviewer.evaluation.os.path.isfile", return_value=True), patch("builtins.open", return_value=io.StringIO(data)):
            result = dashboard(path)
        self.assertEqual(result["scenarios"], 1)
        self.assertEqual(result["question_limit_pass"], 1)
        self.assertEqual(result["verdicts"]["Author"], 1)
        self.assertEqual(result["personas"]["p"]["verdicts"]["Author"], 1)

    def test_code_search_and_direct_trace(self):
        index = CodeIndex.__new__(CodeIndex)
        index.definitions = [{"name": "parse_input", "path": "src/parser.py", "line": 2}]
        index.calls = [{"source": "parse_input", "name": "validate", "path": "src/parser.py", "line": 4}]
        self.assertEqual(index.search("parse input")[0]["name"], "parse_input")
        self.assertEqual(index.trace("parse_input")[0]["name"], "validate")

    def test_challenge_can_be_asked_and_graph_sources_are_valid(self):
        copilot, _brief, _turns = run("candidate_07", max_turns=0)
        slot = next(s for s in copilot.dialogue.bank if s.get("challenge"))
        copilot.dialogue.pending = slot
        copilot.asked(slot["text"])
        copilot.record("The check rejects an empty value in the parser. I would add a test for it.")
        self.assertNotIn("__main__", slot["challenge"]["condition"])
        self.assertEqual(copilot.dialogue.turns[0]["key"], slot["key"])
        report = copilot.report()
        ids = {n["id"] for n in report["claim_graph"]["nodes"]}
        self.assertTrue(all(e["from"] in ids and e["to"] in ids for e in report["claim_graph"]["edges"]))
        self.assertTrue(all(copilot.prep["checker"].valid(n["evidence"])
                            for n in report["claim_graph"]["nodes"] if "evidence" in n))

    def test_conflict_reaches_notes_and_report(self):
        copilot, _brief, _turns = run("candidate_07", max_turns=0)
        symbol = copilot.dialogue.by_name["ledgerlite"].facts.symbols[0]["name"]
        feedback = None
        for answer in ("I wrote %s to handle input." % symbol,
                       "My teammate wrote %s to handle input." % symbol):
            copilot.asked("Which function did you write in ledgerlite?")
            feedback = copilot.record(answer)
        self.assertEqual(len(copilot.report()["consistency"]), 1)
        self.assertTrue(any("described differently" in n["text"] for n in copilot.notes()["unclear"]))
        self.assertIn("Clarify across turns", feedback["assessment"])


if __name__ == "__main__":
    unittest.main()