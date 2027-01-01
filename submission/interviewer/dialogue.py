"""The interview state machine: which question next, follow-ups, moving on, stopping.

It depends only on the preparation and on the sequence of (question asked, answer recorded), so the
same inputs always give the same suggestions.
"""

import re

from .judge import judge
from .consistency import check as check_consistency
from .questions import FOLLOW_UPS, build_bank, one_line

LIMIT = 10              # hard limit: suggested and interviewer questions together

# Heuristic numbers, declared in the report (name -> (value, source))
HEURISTICS = {
    "ai_only_min_questions": (5, "below five questions the four areas cannot all have been touched"),
    "ai_only_stop_after_empty": (3, "three empty or vague answers in a row: more questions of this kind add no information"),
    "max_follow_ups": (4, "a follow-up costs a slot; four keeps room for the four areas inside ten questions"),
    "area_clear_specific_answers": (2, "two specific answers in an area are enough to move on"),
}

AREA_WORDS = (
    ("job_fit", re.compile(r"\b(job|role|position|requirement|this internship|the team|company|experience with)\b", re.I)),
    ("ownership", re.compile(r"\b(who wrote|you wrote|did you (write|build|make|implement)|your (part|commit|contribution|role)|"
                             r"commit|history|git|"
                             r"first (thing|commit)|how long|when did you|which part)\b", re.I)),
    ("design_reasoning", re.compile(r"\b(why|trade-?off|alternative|instead|would you change|scale|larger|bigger|constraint|"
                                    r"what if|suppose|improve|decision|choose|chose)\b", re.I)),
    ("understanding", re.compile(r"\b(what does|how does|how do|explain|walk|describe|what happens|step by step|works?)\b", re.I)),
)
PERSONAL = re.compile(r"\b(age|how old|married|marital|religio\w*|caste|gender|girlfriend|boyfriend|wife|husband|children|kids|"
                      r"pregnan\w*|salary history|current salary|where are you from|hometown|native place|nationality|ethnic\w*|"
                      r"race|sexual|orientation|disabilit\w*|health|illness|political\w*|party|college rank|which college|"
                      r"your (family|parents|father|mother))\b", re.I)


def _tokens(text):
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


def jaccard(a, b):
    a, b = _tokens(a), _tokens(b)
    return len(a & b) / float(len(a | b)) if a and b else 0.0


class Dialogue(object):
    def __init__(self, prep, mode):
        self.prep = prep
        self.mode = mode
        self.bank = build_bank(prep)
        self.used = set()           # keys of bank slots asked or replaced
        self.turns = []             # one dict per asked question
        self.pending = None         # the slot last suggested
        self.follow_ups = 0
        self.real = [p for p in prep["projects"] if p.facts is not None]
        self.facts = [p.facts for p in self.real]
        self.by_name = dict((p.name, p) for p in self.real)
        # a history that already looks wrong: content-free answers must not end the interview early,
        # because the second source (the conversation) is what could confirm or clear it
        risky = ("bulk_commit", "multi_author", "dates_mismatch", "compressed_history", "author_person_mismatch")
        self.risky = any(set(p.flags) & set(risky) or any(c["status"] == "contradicted" and "sole" in c["kinds"] for c in p.claims)
                         for p in self.real)

    # ---- helpers -------------------------------------------------------------------------
    def _answered(self, area=None, project=None, labels=("specific", "partial")):
        return [t for t in self.turns if t.get("label") in labels and (area is None or t["area"] == area)
                and (project is None or t["project"] == project)]

    def area_clear(self, area):
        return len(self._answered(area, labels=("specific",))) >= HEURISTICS["area_clear_specific_answers"][0]

    def _uncovered_areas(self):
        """Areas not asked about yet (an area counts once a question about it was asked)."""
        asked = set(t["area"] for t in self.turns)
        return [a for a in ("ownership", "understanding", "design_reasoning", "job_fit") if a not in asked]

    def _untouched_projects(self):
        """Projects with a repository that no question has been about yet."""
        asked = set(t["project"] for t in self.turns)
        return [p.name for p in self.real if p.name not in asked]

    def classify(self, text):
        """(area, project name or None, kind) of a question the interviewer asked."""
        if PERSONAL.search(text):
            return None, None, "off_topic"
        area = "understanding"
        for a, rx in AREA_WORDS:
            if rx.search(text):
                area = a
                break
        low = text.lower()
        project = None
        for p in self.real:
            if p.name.lower() in low or (p.repo and p.repo.lower() in low):
                project = p.name
                break
        if project is None and self.turns:
            project = self.turns[-1]["project"]
        if project is None and self.real:
            project = self.real[0].name
        kind = {"ownership": "flag", "understanding": "how", "design_reasoning": "design", "job_fit": "job"}[area]
        if area == "design_reasoning" and re.search(r"\b(suppose|what if|new constraint|had to handle|would you change)\b", text, re.I):
            kind = "extend"
        return area, project, kind

    def _named_project(self, question):
        low = question.lower()
        return next((p.name for p in self.real if p.name.lower() in low or (p.repo and p.repo.lower() in low)), None)

    def _requirement(self, question):
        """Find a named job requirement in an interviewer-written question."""
        words = _tokens(question)
        ignore = {"the", "and", "you", "your", "with", "have", "need", "must", "should", "required",
                  "experience", "knowledge", "ability", "using", "used", "show", "where", "does", "job"}
        choices = []
        for req in self.prep["jd"]["requirements"]:
            terms = _tokens(req["topic"]) - ignore
            if terms and len(terms & words) >= max(1, (len(terms) + 1) // 2):
                choices.append((len(terms & words), -req["line"], req["text"]))
        return max(choices)[2] if choices else None

    # ---- stopping ------------------------------------------------------------------------
    def enough_evidence(self):
        """AI-only: True when the interview should end now."""
        n = len(self.turns)
        if n >= LIMIT:
            return True, "The limit of %d questions is reached." % LIMIT
        recent = self.turns[-HEURISTICS["ai_only_stop_after_empty"][0]:]
        if self.risky and n < HEURISTICS["ai_only_min_questions"][0]:
            recent = []
        if len(recent) == HEURISTICS["ai_only_stop_after_empty"][0] and all(t.get("label") in ("empty", "vague") for t in recent):
            return True, "The last %d answers had no content about the code, more questions of this kind add no information." % len(recent)
        if n < HEURISTICS["ai_only_min_questions"][0]:
            return False, ""
        if any(s.get("must") and s["key"] not in self.used for s in self.bank):
            return False, ""
        own_needed = min(2, max(1, len(self.real)))
        own_projects = set(t["project"] for t in self._answered("ownership"))
        ok = (len(self._answered("ownership")) >= own_needed and
              (len(self.real) < 2 or len(own_projects) >= 2 or len(self._answered("ownership")) >= 3) and
              bool(self._answered("understanding")) and
              any(t["area"] == "design_reasoning" and t.get("label") != "empty" for t in self.turns) and
              any(t["area"] == "job_fit" and t.get("label") != "empty" for t in self.turns))
        if ok:
            return True, "Every area has an answer with content about the code, and each project has been covered."
        return False, ""

    # ---- suggest -------------------------------------------------------------------------
    def _follow_up(self):
        """A deeper question about the last answer, or None.

        Comes from the judgement: an unfound name, a surface-level answer with a neighbour in the code
        to ask about, or (for vague and empty answers) the generic deeper question for that kind.
        """
        if not self.turns or self.follow_ups >= HEURISTICS["max_follow_ups"][0]:
            return None
        last = self.turns[-1]
        j = last.get("judgement")
        if last.get("is_follow_up") or last["kind"] == "off_topic" or last["area"] is None or j is None:
            return None
        spare = LIMIT - len(self.turns) - 1
        if spare < len(self._uncovered_areas()) + len(self._untouched_projects()):
            return None
        kind = last["kind"] if last["kind"] in FOLLOW_UPS else "what"
        text, why = j.get("follow_up"), j.get("follow_reason")
        if text is None and last.get("label") in ("vague", "empty"):
            text = FOLLOW_UPS[kind]
            if last.get("label") == "empty":
                text = "Could you answer that again in a few sentences? " + text
                why = "The answer to the last question had no content about the code; going deeper before moving on."
        if text is None:
            return None
        return {"key": last["key"] + "#f", "area": last["area"], "project": last["project"], "kind": kind,
                "text": text, "reason": why, "evidence": last.get("evidence", []), "droppable": False,
                "is_follow_up": True, "level": last.get("level")}

    def _next_bank_slot(self, exclude_key=None):
        n = len(self.turns)
        uncovered = self._uncovered_areas()
        candidates = [s for s in self.bank if s["key"] not in self.used and s["key"] != exclude_key]
        candidates = [s for s in candidates if not (s["droppable"] and self.area_clear(s["area"]))]
        if not candidates:
            return None
        remaining = LIMIT - n
        need = len(uncovered) + len(self._untouched_projects())
        if need and remaining <= need:
            # running out of questions: every area and every project must still be touched once
            un_p = set(self._untouched_projects())
            urgent = [s for s in candidates if s["area"] in uncovered or s["project"] in un_p]
            if urgent:
                urgent.sort(key=lambda s: (not (s["area"] in uncovered and s["project"] in un_p), s["prio"], s["key"]))
                return urgent[0]
        if n >= 5:
            # questions about a flagged risk (contradicted claim, bulk commit, other authors) are never skipped
            musts = [s for s in candidates if s.get("must")]
            if musts:
                return musts[0]
        if n >= 5 and uncovered:
            pref = [s for s in candidates if s["area"] in uncovered]
            if pref:
                return pref[0]
        return candidates[0]

    def suggest(self, exclude_key=None):
        n = len(self.turns)
        if n >= LIMIT:
            return None, "The limit of %d questions is reached." % LIMIT
        if self.mode == "ai_only":
            stop, why = self.enough_evidence()
            if stop:
                return None, why
        slot = (None if exclude_key else self._follow_up()) or self._next_bank_slot(exclude_key)
        if slot is None:
            return None, "No further question is needed: every planned question has been asked."
        self.pending = slot
        return slot, ""

    # ---- asked / record ------------------------------------------------------------------
    def asked(self, question):
        q = " ".join(question.split())
        slot = self.pending
        meta = None
        if slot and q == " ".join(slot["text"].split()):
            meta = dict(slot, suggested=True, modified=False)
            self.used.add(slot["key"])
            if slot.get("is_follow_up"):
                self.follow_ups += 1
        elif slot and jaccard(q, slot["text"]) >= 0.5:
            meta = dict(slot, suggested=True, modified=True)
            old_area, _, old_kind = self.classify(slot["text"])
            new_area, _, new_kind = self.classify(q)
            added = _tokens(q) - _tokens(slot["text"])
            if "why" in added or "trade" in added or "alternative" in added:
                new_area, new_kind = "design_reasoning", "design"
            if "suppose" in added or ("what if" in q.lower() and "what if" not in slot["text"].lower()):
                new_area, new_kind = "design_reasoning", "extend"
            if slot["kind"] == "what" and "how" in added and new_area == "understanding":
                new_kind = "how"
            named_project = self._named_project(q)
            new_requirement = self._requirement(q) if new_area == "job_fit" else None
            changed = (new_area != old_area or (new_kind != old_kind and new_kind == "extend") or
                       (slot["kind"] == "what" and new_kind == "how") or
                       (named_project is not None and named_project != slot["project"]) or
                       (new_requirement is not None and slot.get("requirement") not in (None, new_requirement)))
            if changed:
                meta.update({"key": "own:%d" % (len(self.turns) + 1), "area": new_area,
                             "project": named_project or slot["project"], "kind": new_kind,
                             "evidence": [], "level": None, "is_follow_up": False})
                for stale in ("requirement", "claim", "claim_terms", "symbol"):
                    meta.pop(stale, None)
                if new_requirement:
                    meta["requirement"] = new_requirement
            else:
                self.used.add(slot["key"])
                if slot.get("is_follow_up"):
                    self.follow_ups += 1
        else:
            area, project, kind = self.classify(q)
            meta = {"key": "own:%d" % (len(self.turns) + 1), "area": area, "project": project, "kind": kind,
                    "evidence": [], "level": None, "suggested": False, "modified": False, "is_follow_up": False}
            requirement = self._requirement(q) if area == "job_fit" else None
            if requirement:
                meta["requirement"] = requirement
            if area is not None:
                # the interviewer covered this ground; retire the next planned question of the same area and project
                for s in self.bank:
                    if s["key"] not in self.used and s["area"] == area and (s["project"] == project or area == "job_fit"):
                        self.used.add(s["key"])
                        break
        meta["question"] = q
        meta["turn"] = len(self.turns) + 1
        meta["label"] = None
        self.turns.append(meta)
        self.pending = None
        return meta

    def record(self, answer):
        t = self.turns[-1]
        j = judge(self.prep, t, answer)
        t["answer"] = answer
        t["judgement"] = j
        t["label"] = j["label"] if t["kind"] != "off_topic" else "empty"
        project = self.by_name.get(t["project"])
        t["consistency"] = check_consistency(t, self.turns[:-1], project.facts if project else None)
        return t

    def next_follow_up_text(self):
        """The follow-up that would come next, for the feedback returned by record."""
        slot = self._follow_up()
        return slot["text"] if slot else None