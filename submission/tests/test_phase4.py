"""Phase 4 checks: the report is evidence-backed and cautious, and the ranking is fair and reproducible."""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from interviewer import Copilot  # noqa: E402
from interviewer.report import overall  # noqa: E402
from tests import personas as P  # noqa: E402
from tests.helpers import KIT, kit_available  # noqa: E402
from tests.sim import VAGUE, run  # noqa: E402

RANK_JD = os.path.join(KIT, "ranking", "job_description.md")
_CACHE = {}


def interview(cand, kind, mode="copilot", jd=None):
    key = (cand, kind, mode, jd)
    if key not in _CACHE:
        if kind == "generic":
            ans = lambda c, t: VAGUE               # noqa: E731
        elif kind == "stuffer":
            ans = None
        elif kind == "fluent":
            ans = P.answerer(P.FULL_FLUENT, default="I do not remember.")
        elif kind == "terse":
            ans = P.answerer(P.FULL_TERSE, default="I do not remember.")
        elif kind == "none":
            ans = None
        c, _, _ = run(cand, mode, ans, job_description=jd, max_turns=0 if kind == "none" else 10)
        _CACHE[key] = (c, c.report())
    return _CACHE[key]


def verdicts(r):
    return dict((p["name"], p["verdict"]) for p in r["projects"])


@unittest.skipUnless(kit_available(), "starter kit not found")
class ReportFormatAndEvidence(unittest.TestCase):
    def test_shape_and_real_evidence(self):
        for cand in ("candidate_01", "candidate_02", "candidate_05"):
            for kind in ("fluent", "generic"):
                c, r = interview(cand, kind)
                ck = c.prep["checker"]
                self.assertIn(r["verdict"], ("Author", "Not Author", "Inconclusive"))
                self.assertEqual(len(r["job_fit"]), len(c.prep["jd"]["requirements"]))
                for e in r["evidence"]:
                    self.assertTrue(ck.valid(e), e)
                if r["verdict"] != "Inconclusive":
                    self.assertTrue(r["evidence"])
                for p in r["projects"]:
                    for e in p["evidence"]:
                        self.assertTrue(ck.valid(e), (p["name"], e))
                    if p["verdict"] != "Inconclusive":
                        self.assertTrue(p["evidence"])
                for area, s in r["skills"].items():
                    for e in s["evidence"]:
                        self.assertTrue(ck.valid(e), (area, e))
                    if s["level"] is not None:
                        self.assertTrue(s["evidence"], area)
                for jf in r["job_fit"]:
                    for e in jf["evidence"]:
                        self.assertTrue(ck.valid(e), e)
                    if jf["level"] is not None:
                        self.assertTrue(any(e["type"] != "job_description" for e in jf["evidence"]))
                for h in r["heuristics"]:
                    for k in ("name", "raw_value", "threshold", "verdict", "source"):
                        self.assertIn(k, h)
                        self.assertNotEqual(str(h[k]).strip(), "")

    def test_zero_questions_is_inconclusive_with_no_levels(self):
        c, r = interview("candidate_05", "none")
        self.assertEqual(r["verdict"], "Inconclusive")
        self.assertTrue(all(s["level"] is None for s in r["skills"].values()))
        self.assertTrue(all(j["level"] is None for j in r["job_fit"]))
        self.assertIn("not asked about", r["summary"])

    def test_reproducible(self):
        a = run("candidate_02", "copilot", None, max_turns=10)[0].report()
        b = run("candidate_02", "copilot", None, max_turns=10)[0].report()
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_report_after_ai_only_has_the_same_format(self):
        c, r = interview("candidate_04", "stuffer", mode="ai_only")
        self.assertEqual(sorted(r), sorted(interview("candidate_04", "stuffer")[1]))


@unittest.skipUnless(kit_available(), "starter kit not found")
class VerdictSafety(unittest.TestCase):
    def test_genuine_authors_are_authors_fluent_or_terse(self):
        for kind in ("fluent", "terse"):
            c, r = interview("candidate_01", kind)
            self.assertEqual(r["verdict"], "Author", kind)
            self.assertEqual(verdicts(r)["selfchat"], "Author", kind)

    def test_a_clean_history_is_never_turned_into_not_author_by_bad_answers(self):
        # nervous, empty, generic or AI-style answers: at worst Inconclusive
        for cand in ("candidate_01", "candidate_03", "candidate_04", "candidate_06"):
            c, r = interview(cand, "generic")
            self.assertNotEqual(r["verdict"], "Not Author", cand)
            for name, v in verdicts(r).items():
                self.assertNotEqual(v, "Not Author", (cand, name))

    def test_two_independent_sources_are_needed_to_accuse(self):
        c, r = interview("candidate_05", "generic")       # one bulk commit AND answers with no content
        self.assertEqual(verdicts(r)["SprintBoard"], "Not Author")
        self.assertEqual(r["verdict"], "Not Author")
        c, r = interview("candidate_05", "stuffer")       # one bulk commit but answers that name the code
        self.assertEqual(verdicts(r)["SprintBoard"], "Inconclusive")
        c, r = interview("candidate_05", "none")          # no answers at all
        self.assertEqual(verdicts(r)["SprintBoard"], "Inconclusive")

    def test_claiming_the_whole_project_when_git_says_a_quarter(self):
        c, r = interview("candidate_02", "generic")
        self.assertEqual(verdicts(r)["Campus Eats"], "Not Author")
        self.assertEqual(verdicts(r)["Splitkar"], "Inconclusive")  # the sole-author project is not accused
        c, r = interview("candidate_02", "stuffer")
        self.assertEqual(verdicts(r)["Campus Eats"], "Inconclusive")

    def test_padded_resume_alone_is_not_an_authorship_finding(self):
        c, r = interview("candidate_04", "stuffer")       # Redis/JWT/Kubernetes claims are false, the code is theirs
        self.assertNotEqual(r["verdict"], "Not Author")
        self.assertIn("contradicted", r["summary"])

    def test_overall_rule(self):
        mk = lambda *vs: dict(("p%d" % i, {"verdict": v}) for i, v in enumerate(vs))  # noqa: E731
        self.assertEqual(overall(mk("Author", "Author")), "Author")
        self.assertEqual(overall(mk("Author", "Inconclusive")), "Author")
        self.assertEqual(overall(mk("Inconclusive", "Inconclusive")), "Inconclusive")
        self.assertEqual(overall(mk("Author", "Not Author")), "Inconclusive")
        self.assertEqual(overall(mk("Not Author", "Inconclusive")), "Not Author")
        self.assertEqual(overall(mk("Not Author", "Not Author")), "Not Author")
        self.assertEqual(overall({}), "Inconclusive")
        self.assertEqual(overall(mk("Author"), missing_repository=True), "Inconclusive")


def fake(verdict, own=None, und=None, des=None, jf=(), projects=("Inconclusive",)):
    return {
        "verdict": verdict, "evidence": [], "summary": "x",
        "projects": [{"name": "p%d" % i, "repo": None, "verdict": v, "evidence": []} for i, v in enumerate(projects)],
        "skills": {"ownership": {"level": own, "evidence": []}, "understanding": {"level": und, "evidence": []},
                   "design_reasoning": {"level": des, "evidence": []}},
        "job_fit": [{"requirement": r, "level": l, "evidence": []} for r, l in jf], "heuristics": [],
    }


@unittest.skipUnless(kit_available(), "starter kit not found")
class Ranking(unittest.TestCase):
    JD = {"path": RANK_JD}
    REQS = [
        "Programming: you have written a complete program or service on your own, in any language, organised in more than one file.",
        "Testing: you write automated tests for your own code and can say what they cover and what they do not.",
        "Design reasoning: you can explain why your project is built the way it is and what you would change under a new constraint.",
        "Version control: you use Git with small, meaningful commits and can explain the history of your own project.",
    ]

    def rank(self, entries):
        return Copilot().rank(self.JD, [{"candidate": k, "report": v} for k, v in entries])["ranking"]

    def jf(self, *levels):
        return list(zip(self.REQS, levels))

    def test_evidence_order_author_then_inconclusive_then_not_author(self):
        r = self.rank([("c_not", fake("Not Author", 4, 4, 4, self.jf(4, 4, 4, 4))),
                       ("c_inc", fake("Inconclusive", 2, 2, 2, self.jf(2, 2, 2, 2))),
                       ("c_aut", fake("Author", 2, 2, 2, self.jf(2, 2, 2, 2)))])
        self.assertEqual([x["candidate"] for x in r], ["c_aut", "c_inc", "c_not"])

    def test_inconclusive_is_not_treated_as_not_author_and_uncertainty_is_named(self):
        r = self.rank([("a", fake("Inconclusive", 3, 3, 3, self.jf(3, 3, 3, 3))),
                       ("b", fake("Not Author", 3, 3, 3, self.jf(3, 3, 3, 3))),
                       ("c", fake("Author", 1, 1, 1, self.jf(1, 1, 1, 1)))])
        order = [x["candidate"] for x in r]
        self.assertLess(order.index("a"), order.index("b"))
        reason_a = next(x["reason"] for x in r if x["candidate"] == "a")
        self.assertIn("Authorship is unresolved", reason_a)

    def test_job_fit_and_ownership_level_decide_between_authors(self):
        r = self.rank([("low", fake("Author", 1, 2, 2, self.jf(1, 1, None, None))),
                       ("high", fake("Author", 3, 2, 2, self.jf(3, 3, 3, 3)))])
        self.assertEqual([x["candidate"] for x in r], ["high", "low"])

    def test_resume_length_fluency_and_project_count_do_not_help(self):
        base = fake("Author", 2, 2, 2, self.jf(2, 2, 2, 2))
        padded = copy.deepcopy(base)
        padded["summary"] = "Outstanding, extremely fluent and confident candidate. " * 50
        padded["projects"] = [{"name": "p%d" % i, "repo": None, "verdict": "Author", "evidence": []} for i in range(9)]
        a = self.rank([("a_plain", base), ("b_padded", padded)])
        b = self.rank([("a_plain", padded), ("b_padded", base)])
        self.assertEqual([x["candidate"] for x in a], ["a_plain", "b_padded"])  # equal scores: id decides
        self.assertEqual([x["candidate"] for x in b], ["a_plain", "b_padded"])  # swapping contents changes nothing

    def test_same_reports_same_ranking_in_any_input_order(self):
        entries = [("c%d" % i, fake(v, o, 2, 2, self.jf(1, 2, 2, 2))) for i, (v, o, l) in
                   enumerate([("Author", 3, 3), ("Inconclusive", 2, 2), ("Not Author", 1, 1), ("Author", 2, 3), ("Inconclusive", None, None)])]
        a = self.rank(entries)
        b = self.rank(list(reversed(entries)))
        self.assertEqual([x["candidate"] for x in a], [x["candidate"] for x in b])
        self.assertEqual(a, self.rank(entries))
        self.assertEqual(sorted(x["candidate"] for x in a), sorted(k for k, _ in entries))
        for x in a:
            self.assertNotIn("\n", x["reason"])

    def test_ranking_real_interviews_for_one_job(self):
        entries = []
        for cand, kind in (("candidate_01", "fluent"), ("candidate_05", "generic"), ("candidate_02", "stuffer"), ("candidate_04", "generic")):
            entries.append((cand, interview(cand, kind, jd=RANK_JD)[1]))
        r = self.rank(entries)
        order = [x["candidate"] for x in r]
        self.assertEqual(order[-1], "candidate_05")      # the only Not Author is last
        for x in r:
            verdict = next(rep["verdict"] for k, rep in entries if k == x["candidate"])
            self.assertTrue(x["reason"].startswith(verdict), x)  # every reason points at the report
        self.assertEqual(r, self.rank(list(reversed(entries))))


if __name__ == "__main__":
    unittest.main()  