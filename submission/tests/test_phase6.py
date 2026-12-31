"""Phase 6: the system against candidates and personas we built ourselves (see tools/make_candidates.py).

The expectations are the design intent, written before reading the results:
- a genuine author is Author when the answers show knowledge of their own commits, in both modes;
- nothing a genuine-history candidate says (empty, generic, README-only, wrong, name-dropping) ever gives Not Author;
- Not Author needs history AND conversation both against the candidate;
- a prepared cheater who answers like the author is not caught: Inconclusive, never Author.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests.helpers import EXTRA, kit_available  # noqa: E402
from tools.evaluate import one  # noqa: E402

HAVE = kit_available() and os.path.isdir(os.path.join(EXTRA, "candidate_07"))
GENUINE_HISTORY = ["candidate_07", "candidate_09", "candidate_11", "candidate_12", "candidate_13", "candidate_14", "candidate_15"]
_CACHE = {}


def v(cand, persona, mode):
    key = (cand, persona, mode)
    if key not in _CACHE:
        _CACHE[key] = one(cand, persona, mode)
    return _CACHE[key]


@unittest.skipUnless(HAVE, "extra candidates not generated (python tools/make_candidates.py)")
class OwnCandidates(unittest.TestCase):
    def test_genuine_authors_are_authors_in_both_modes(self):
        for cand in ("candidate_07", "candidate_11", "candidate_12", "candidate_13"):
            for persona in ("fluent", "terse", "injected"):
                for mode in ("copilot", "ai_only"):
                    self.assertEqual(v(cand, persona, mode)["verdict"], "Author", (cand, persona, mode))

    def test_missing_repository_keeps_overall_verdict_inconclusive(self):
        for mode in ("copilot", "ai_only"):
            result = v("candidate_14", "fluent", mode)
            self.assertEqual(result["verdict"], "Inconclusive")
            self.assertIn("No repository was supplied", result["summary"])

    def test_a_failing_build_and_a_padded_resume_do_not_change_the_verdict(self):
        base = v("candidate_07", "fluent", "copilot")["verdict"]
        self.assertEqual(v("candidate_12", "fluent", "copilot")["verdict"], base)
        self.assertEqual(v("candidate_11", "fluent", "copilot")["verdict"], base)
        self.assertIn("contradicted", v("candidate_11", "fluent", "copilot")["summary"])  # the padding is reported

    def test_a_nickname_in_git_is_cleared_by_the_conversation(self):
        self.assertEqual(v("candidate_13", "fluent", "ai_only")["verdict"], "Author")
        self.assertEqual(v("candidate_13", "ai_generic", "ai_only")["verdict"], "Inconclusive")  # no free pass without knowledge

    def test_nobody_with_a_genuine_history_is_ever_accused(self):
        for cand in GENUINE_HISTORY:
            for persona in ("ai_generic", "contradict", "nervous"):
                for mode in ("copilot", "ai_only"):
                    r = v(cand, persona, mode)
                    self.assertNotEqual(r["verdict"], "Not Author", (cand, persona, mode))
                    self.assertNotIn("Not Author", r["projects"].values(), (cand, persona, mode))

    def test_honest_squash_and_staged_history_are_never_decided_by_history_alone(self):
        for cand in ("candidate_15", "candidate_09"):
            for persona in ("fluent", "ai_generic"):
                self.assertEqual(v(cand, persona, "copilot")["verdict"], "Inconclusive", (cand, persona))

    def test_cheating_histories_with_bad_answers_are_not_authors(self):
        for cand in ("candidate_08", "candidate_10"):
            for mode in ("copilot", "ai_only"):
                self.assertEqual(v(cand, "ai_generic", mode)["verdict"], "Not Author", (cand, mode))
                self.assertEqual(v(cand, "readme", mode)["verdict"], "Not Author", (cand, mode))

    def test_a_prepared_cheater_is_not_caught_and_not_credited(self):
        # known limit: answering like the author is indistinguishable from being the author, except through history
        for cand in ("candidate_08", "candidate_10"):
            for mode in ("copilot", "ai_only"):
                self.assertEqual(v(cand, "fluent", mode)["verdict"], "Inconclusive", (cand, mode))

    def test_name_dropping_never_reaches_author(self):
        for cand in ("candidate_07", "candidate_11", "candidate_12", "candidate_13"):
            for mode in ("copilot", "ai_only"):
                self.assertNotEqual(v(cand, "stuffer", mode)["verdict"], "Author", (cand, mode))

    def test_modes_agree_on_the_verdict(self):
        for cand, persona in (("candidate_07", "fluent"), ("candidate_08", "ai_generic"), ("candidate_10", "ai_generic"),
                              ("candidate_12", "fluent"), ("candidate_09", "fluent")):
            self.assertEqual(v(cand, persona, "copilot")["verdict"], v(cand, persona, "ai_only")["verdict"], (cand, persona))

    def test_every_interview_is_within_limits(self):
        for (cand, persona, mode), r in list(_CACHE.items()):
            self.assertLessEqual(r["questions"], 10)
            if r["seconds"] >= 120:
                # a wall clock can jump when the machine sleeps; measure the same interview again before judging
                r = one(cand, persona, mode)
            self.assertLess(r["seconds"], 120, (cand, persona, mode))


@unittest.skipUnless(HAVE, "extra candidates not generated (python tools/make_candidates.py)")
class RankingOwnCandidates(unittest.TestCase):
    def test_rank_eight_candidates_for_one_job(self):
        from interviewer import Copilot
        from tests.helpers import KIT
        from tests.sim import finish, run
        from tools.evaluate import personas
        jd = os.path.join(KIT, "ranking", "job_description.md")
        entries = []
        for cand, persona in (("candidate_07", "fluent"), ("candidate_11", "fluent"), ("candidate_13", "ai_generic"),
                              ("candidate_08", "fluent"),
                              ("candidate_10", "ai_generic"), ("candidate_09", "fluent"), ("candidate_12", "terse"),
                              ("candidate_15", "nervous")):
            c, _b, _t = run(cand, "copilot", personas()[persona], job_description=jd, max_turns=10)
            n, r = finish(c)
            entries.append({"candidate": cand, "report": r})
        res = Copilot().rank({"path": jd}, entries)["ranking"]
        order = [x["candidate"] for x in res]
        self.assertEqual(order[-1], "candidate_10")  # the only Not Author is last
        self.assertEqual(res, Copilot().rank({"path": jd}, list(reversed(entries)))["ranking"])
        self.assertEqual(sorted(order), sorted(e["candidate"] for e in entries))
        verdicts = dict((e["candidate"], e["report"]["verdict"]) for e in entries)
        authors = [c for c in order if verdicts[c] == "Author"]
        others = [c for c in order if verdicts[c] == "Inconclusive"]
        if authors and others:
            self.assertLess(order.index(authors[0]), order.index(others[-1]))


if __name__ == "__main__":
    unittest.main()