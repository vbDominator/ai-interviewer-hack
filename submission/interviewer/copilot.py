"""The interviewer system: the seven methods the harness calls.

start    prepare: read the resume, the repositories, the job description and the build results
suggest  the next question, with a one-line reason and evidence
asked    which question was really asked (the suggestion, a changed one, or the interviewer's own)
record   the candidate's answer: judged against that question, the code and the history
notes    live notes: verified, contradicted, still unclear
report   the final report
rank     rank candidates from their reports (called on a new object, no start before it)
"""
from . import evidence as ev
from . import export as export_mod
from .coach import coaching
from .dialogue import Dialogue
from .notes import build_notes
from .prepare import prepare
from .questions import one_line
from .rank import rank_reports
from .report import build_report

LEVEL_MEANING = {1: "what the project does", 2: "how it works", 3: "why the trade-off was made", 4: "extending it to a new constraint"}
NEEDS = {"what": "a description that names real parts of the project", "how": "the steps, with the parts that do them",
         "design": "a reason or an alternative, tied to this code", "extend": "a concrete place to change and a way to check it",
         "flag": "specific facts about the code or its history", "history": "facts of the change that was made",
         "guard": "what the line protects against", "job": "a concrete place where the requirement is used"}


def _quote(answer, count=8):
    words = [w for w in answer.split() if w]
    return " ".join(words[:count]) if words else None


class Copilot(object):
    def __init__(self):
        self.mode = "copilot"
        self.prep = None
        self.dialogue = None

    def start(self, resume, repos, job_description, build_results, mode):
        self.mode = mode
        self.prep = prepare(resume, repos, job_description, build_results, mode)
        self.dialogue = Dialogue(self.prep, mode)
        return self.prep["brief"]

    def suggest(self, exclude_key=None):
        slot, why = self.dialogue.suggest(exclude_key=exclude_key)
        if slot is None:
            return {"question": None, "reason": one_line(why, 300)}
        out = {"question": one_line(slot["text"], 600), "reason": one_line(slot["reason"], 300),
               "area": slot["area"], "project": slot["project"]}
        evs = self.prep["checker"].clean(slot.get("evidence", []))
        if evs:
            out["evidence"] = evs
        return out

    def asked(self, question):
        self.dialogue.asked(question)
        return {}

    def record(self, candidate_answer):
        t = self.dialogue.record(candidate_answer)
        j = t["judgement"]
        self.prep["checker"].answers[t["turn"]] = candidate_answer
        quote = _quote(candidate_answer)
        out = {"assessment": self._assessment(t, j), "follow_up": self.dialogue.next_follow_up_text()}
        if t.get("consistency"):
            out["consistency"] = t["consistency"]
        evs = list(j["evidence"])
        if not evs and quote:
            evs = [ev.answer(t["turn"], quote)]
        evs = self.prep["checker"].clean(evs)
        if evs:
            out["evidence"] = evs
        return out

    def _assessment(self, t, j):
        extra = (" %d sentence(s) addressed to the reviewer were ignored." % j["ignored"]) if j["ignored"] else ""
        if j["label"] == "off_topic":
            return "Not judged: the question is not about the project or the job." + extra
        if j["label"] == "empty":
            return "The answer was empty or too short to judge." + extra
        parts = []
        label = j["label"].capitalize()
        lvl = j["level"]
        parts.append("%s answer to a %s question: it needed %s." % (label, t["kind"], NEEDS.get(t["kind"], "specific facts")))
        if lvl:
            parts.append("Level shown: %d (%s)." % (lvl, LEVEL_MEANING[lvl]))
        else:
            parts.append("No level shown: nothing in the answer is about this code beyond what the question said.")
        if j["verified_refs"]:
            parts.append("Names that exist in the code: %s." % ", ".join(j["verified_refs"][:5]))
        if j["links"]:
            parts.append("Links confirmed in the code: %s." % "; ".join(l[2] for l in j["links"][:2]))
        if j["diff_hits"]:
            parts.append("Facts of the commit mentioned: %s." % ", ".join(j["diff_hits"][:4]))
        if j["unfound"]:
            parts.append("Not found in the repository: %s." % ", ".join(j["unfound"][:3]))
        if j["admits"]:
            parts.append("The candidate says the part is not done, which matches the code.")
        for n in j["notes"]:
            if n["status"] == "contradicted":
                parts.append("Contradicted: " + n["text"])
        for conflict in t.get("consistency", []):
            parts.append("Clarify across turns: " + conflict["text"])
        parts.append("Judged on content only, not on wording.")
        return one_line(" ".join(parts) + extra, 900)

    def notes(self):
        return build_notes(self.prep, self.dialogue)

    def report(self):
        return build_report(self.prep, self.dialogue, self.mode)

    # ---- extras (not harness methods): used by the web demo, the demo script and the tools ----------
    def coaching(self):
        """What is still unproven and the question that would close the biggest gap. Read-only."""
        return coaching(self.prep, self.dialogue)

    def export_html(self, title="Interview report", report=None):
        """The finished interview as one self-contained HTML page."""
        return export_mod.render(self.prep, self.dialogue, report or self.report(), notes=self.notes(), title=title)

    def rank(self, job_description, reports):
        # called on a new object, after the interviews: nothing but the reports is available
        return rank_reports(job_description, reports)