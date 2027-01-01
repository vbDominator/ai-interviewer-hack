"""Coaching hints for the interviewer: what is still unproven, and the one question that would close the biggest gap.

Read-only: it looks at the preparation and at the turns so far and never changes the dialogue, so calling it
cannot change which question the system suggests next. Same inputs, same hints.

A gap is something the interview has not shown yet. A gap is not a finding against the candidate.
"""
from . import evidence as ev
from . import templates
from .dialogue import LIMIT
from .questions import one_line

HEURISTICS = {
    "severity_high": ("flag or contradicted claim not yet probed", "a risk the preparation found must be asked about before the interview ends: it is where a wrong verdict would hurt most"),
    "severity_medium": ("authorship story, requirement, unresolved answer", "needed for the verdict or the job-fit levels but not a flagged risk"),
    "severity_low": ("area or project not touched", "needed for completeness only"),
    "max_gaps": (6, "more than six hints is a to-do list nobody reads"),
}
SEV = {"high": 0, "medium": 1, "low": 2}
AREA_ORDER = ("ownership", "understanding", "design_reasoning", "job_fit")


def _unused(dialogue, **match):
    return [s for s in dialogue.bank if s["key"] not in dialogue.used and all(s.get(k) == v for k, v in match.items())]


def _own_commit(p):
    """The candidate's biggest commit in a project (hash, subject), or None."""
    f = p.facts
    mine = [c for c in f.commits if p.candidate and c["author"] == p.candidate] or list(f.commits)
    if not mine:
        return None
    c = max(mine, key=lambda x: (x["added"] + x["deleted"], -x["ts"]))
    return c


def _gap(gid, area, project, severity, text, question=None, reason=None, evidence=None):
    return {"id": gid, "area": area, "project": project, "severity": severity, "unproven": one_line(text, 300),
            "question": one_line(question, 600) if question else None, "why": one_line(reason, 300) if reason else None,
            "evidence": evidence or []}


def coaching(prep, dialogue):
    checker = prep["checker"]
    turns = [t for t in dialogue.turns if t.get("judgement")]
    remaining = max(0, LIMIT - len(dialogue.turns))
    gaps = []
    real = dialogue.real

    for p in real:
        f, repo = p.facts, p.repo
        mine = [t for t in turns if t["project"] == p.name and t["area"]]
        story = any(t["judgement"]["own_support"] == 2 or any(n["status"] == "verified" and "git blame" in n["text"] and "candidate wrote" in n["text"]
                                                              for n in t["judgement"]["notes"]) for t in mine)
        flags = [x for x in p.flags if x in ("bulk_commit", "multi_author", "compressed_history", "dates_mismatch", "author_person_mismatch")]
        contradicted = [c for c in p.claims if c["status"] == "contradicted"]
        # 1. flagged risks and contradicted claims that no question has covered
        musts = [s for s in dialogue.bank if s.get("must") and s["project"] == p.name and s["key"] not in dialogue.used]
        for s in musts[:2]:
            gaps.append(_gap("risk:%s:%s" % (p.name, s["key"]), s["area"], p.name, "high",
                             "A risk found in the preparation has not been asked about yet (%s)." % one_line(s["reason"], 160),
                             s["text"], s["reason"], s.get("evidence", [])[:3]))
        # 2. the story of the candidate's own commit
        if not story:
            c = _own_commit(p)
            hist = _unused(dialogue, project=p.name, kind="history")
            if hist:
                q, ev_ = hist[0]["text"], hist[0].get("evidence", [])[:2]
            elif c:
                q = ("Open the commit \"%s\" in %s. What problem were you solving, what did you change, and what did you try first?"
                     % (one_line(c["subject"], 80), p.name))
                ev_ = [ev.commit(repo, c["hash"])]
            else:
                q, ev_ = None, []
            sev = "high" if flags or contradicted else "medium"
            gaps.append(_gap("story:%s" % p.name, "ownership", p.name, sev,
                             "No answer yet showed facts of the candidate's own commit in %s; knowing the names in the code does not show who wrote it." % p.name,
                             q, "Authorship needs the history and the conversation to agree.", ev_))
        # 3. answers that did not settle
        for t in mine:
            j = t["judgement"]
            if j["unfound"]:
                nm = j["unfound"][0]
                gaps.append(_gap("unfound:%d" % t["turn"], t["area"], p.name, "medium",
                                 "In turn %d the candidate named %s, which is not in the repository." % (t["turn"], nm),
                                 "You mentioned %s. Which file or function in %s is that, and where is it used?" % (nm, p.name),
                                 "A name the code does not hold is unclear: it may be a library, another repo or a slip.",
                                 checker.clean([ev.answer(t["turn"], " ".join(t["answer"].split()[:8]))] if t.get("answer") else [])))
            elif t["label"] in ("vague", "empty") and t is turns[-1]:
                gaps.append(_gap("vague:%d" % t["turn"], t["area"], p.name, "medium",
                                 "The last answer had no content about the code.",
                                 dialogue.next_follow_up_text() or "Name the file or function involved and say what it takes in and returns.",
                                 "Going deeper on the same point tells more than moving on.", []))
        # 4. boilerplate: ask about the original part
        a = templates.analyse(f)
        if a["flag"]:
            where = ", ".join(sorted(a["scaffolds"])) or ", ".join(sorted(set(a["by_kind"])))
            orig = sorted((x for x in f.source_paths() if x not in a["files"]), key=lambda x: (-len(f.files[x]), x))[:1]
            q = ("Much of %s comes from generated or copied code (%s). Which parts did you write yourself, and how do they plug into the rest?" % (p.name, where))
            gaps.append(_gap("boiler:%s" % p.name, "ownership", p.name, "medium",
                             "%.0f%% of the source lines of %s look like boilerplate; only %d original line(s) can show what the candidate did." % (a["share"] * 100, p.name, a["original_lines"]),
                             q, "Questions about generated code say little about the candidate.",
                             [ev.code(repo, orig[0], 1, min(5, len(f.files[orig[0]]))) if orig else []]))
        # 5. areas and projects not touched
        asked_areas = set(t["area"] for t in dialogue.turns)
        asked_projects = set(t["project"] for t in dialogue.turns)
        for area in AREA_ORDER:
            if area in asked_areas:
                continue
            slots = _unused(dialogue, area=area)
            gaps.append(_gap("area:%s" % area, area, slots[0]["project"] if slots else None, "low",
                             "Nothing has been asked yet about %s." % area.replace("_", " "),
                             slots[0]["text"] if slots else None, slots[0]["reason"] if slots else None, slots[0].get("evidence", [])[:2] if slots else []))
        for p in real:
            if p.name not in asked_projects:
                slots = _unused(dialogue, project=p.name)
                gaps.append(_gap("project:%s" % p.name, None, p.name, "low", "%s has not been asked about yet." % p.name,
                                 slots[0]["text"] if slots else None, slots[0]["reason"] if slots else None, slots[0].get("evidence", [])[:2] if slots else []))
        # 6. must-have requirements without a level so far
        from .report import job_fit
        if turns or dialogue.turns:
            for e in job_fit(prep, dialogue):
                if e["level"] is None and e["priority"] == "must":
                    slots = [s for s in _unused(dialogue, area="job_fit") if s.get("requirement") == e["requirement"]]
                    gaps.append(_gap("req:%s" % e["requirement"][:40], "job_fit", None, "medium",
                                     "The must-have requirement \"%s\" has no level yet." % one_line(e["requirement"], 100),
                                     slots[0]["text"] if slots else "Where in your projects did you use this, and what exactly did you do there?",
                                     "Job fit needs an answer that points at real code.", e["evidence"][:1]))

    seen, out = set(), []
    for g in sorted(gaps, key=lambda g: (SEV[g["severity"]], AREA_ORDER.index(g["area"]) if g["area"] in AREA_ORDER else 9, g["id"])):
        if g["id"] in seen:
            continue
        seen.add(g["id"])
        g["evidence"] = checker.clean(g["evidence"])
        out.append(g)
    out = out[:HEURISTICS["max_gaps"][0]]
    nxt = next((g for g in out if g["question"]), None)
    if remaining == 0:
        nxt = None
    return {"questions_left": remaining, "gaps": out, "next_best": nxt,
            "coverage": dict((a, sum(1 for t in turns if t["area"] == a and t["label"] in ("specific", "partial"))) for a in AREA_ORDER),
            "note": "Hints only. A gap is something the interview has not shown yet; it is not a finding against the candidate."}