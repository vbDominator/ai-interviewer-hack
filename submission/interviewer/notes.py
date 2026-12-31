"""Live notes: what is verified, contradicted and still unclear so far, each with evidence.

Built from the brief (resume claims and history flags) and from the judgement of every answer.
The notes are a pure function of those, so the same interview gives the same notes.
"""
from . import evidence as ev
from .questions import one_line

CAP = 10  # notes per list: the interviewer glances at this, so it stays short

STRONG = ("test_count", "no_deps", "sole", "perf", "percent", "duration", "attribution", "named_planned", "named_absent")


def _claim_short(text, n=110):
    return one_line(text, n)


def build_notes(prep, dialogue):
    checker = prep["checker"]
    verified, contradicted, unclear = [], [], []

    # ---- what the answers showed (newest findings first within each list) ----------------
    answer_notes = []
    for t in dialogue.turns:
        j = t.get("judgement")
        if not j:
            continue
        for n in j["notes"]:
            answer_notes.append(n)
    for n in reversed(answer_notes):
        target = {"verified": verified, "contradicted": contradicted, "unclear": unclear}[n["status"]]
        evs = checker.clean(n["evidence"])
        if n["status"] != "unclear" and not any(e["type"] != "answer" for e in evs):
            continue
        if evs or n["status"] == "unclear":
            target.append({"text": "Turn %d: %s" % (n["turn"], n["text"]), "evidence": evs})
    for t in reversed(dialogue.turns):
        for conflict in t.get("consistency", []):
            unclear.append({"text": conflict["text"], "evidence": checker.clean(conflict["evidence"])})

    # ---- resume claims against the code ------------------------------------------------
    # A claim the code supports counts as verified once the candidate has been asked about the project,
    # so the note can cite the conversation moment too. Before that it is listed as not yet discussed.
    def moment(project_name):
        for t in reversed(dialogue.turns):
            if t["project"] == project_name and t.get("answer") and t.get("label") not in ("empty", None):
                q = _first_words(t["answer"])
                if q:
                    return ev.answer(t["turn"], q)
        return None

    for p in prep["projects"]:
        if p.facts is None:
            continue
        mom = moment(p.name)
        ordered = sorted(p.claims, key=lambda c: (0 if any(k in STRONG for k in c["kinds"]) else 1, p.claims.index(c)))
        for c in ordered:
            evs = checker.clean(c["evidence"])
            text = "%s: %s" % (p.name, _claim_short(c["claim"]))
            if c["status"] == "verified" and evs:
                if mom:
                    verified.append({"text": "Resume claim holds in the code. " + text, "evidence": evs + [mom]})
                else:
                    unclear.append({"text": "The code supports this resume claim, not yet discussed with the candidate. " + text, "evidence": evs})
            elif c["status"] == "contradicted" and evs:
                contradicted.append({"text": "Resume claim contradicted (%s). %s" % (one_line(c["note"], 150), text),
                                     "evidence": evs + ([mom] if mom else [])})
            elif c["status"] == "unverifiable":
                unclear.append({"text": "Resume claim can not be checked from the code. " + text,
                                "evidence": checker.clean(c["evidence"][:1])})

    # ---- history flags: open until explained --------------------------------------------
    flags = {"bulk_commit": "Almost all the code of %s arrives in one commit.",
             "dates_mismatch": "The resume dates of %s differ from its commit dates.",
             "compressed_history": "All commits of %s were made within minutes.",
             "author_unmatched": "The git author of %s does not match the resume name.",
             "multi_author": "Several people committed to %s, ownership of its parts is shared."}
    for p in prep["projects"]:
        if p.facts is None:
            continue
        for fl, tmpl in flags.items():
            if fl not in p.flags:
                continue
            related = [s for s, e in p.statements if _flag_matches(fl, s)]
            sts = [e for s, e in p.statements if _flag_matches(fl, s)]
            evs = checker.clean(sts[0]) if sts else []
            explained = any(t.get("judgement") and t["judgement"]["explained"] and t["project"] == p.name and t["kind"] == "flag"
                            for t in dialogue.turns)
            text = tmpl % p.name + (" The candidate has given an explanation that can not be checked." if explained else " Not explained yet.")
            unclear.append({"text": text, "evidence": evs})

    # ---- coverage ----------------------------------------------------------------------
    asked_areas = set(t["area"] for t in dialogue.turns if t["area"])
    for a in ("ownership", "understanding", "design_reasoning", "job_fit"):
        if a not in asked_areas:
            unclear.append({"text": "Nothing asked yet about %s." % a.replace("_", " "), "evidence": []})
    for name in dialogue._untouched_projects():
        unclear.append({"text": "No question yet about %s." % name, "evidence": []})
    for t in dialogue.turns:
        if t.get("label") in ("vague", "empty") and t["kind"] != "off_topic":
            q = None
            j = t.get("judgement")
            unclear.append({"text": "Turn %d: the answer had no checkable content about the code (%s)." % (t["turn"], t["area"] or "no area"),
                            "evidence": checker.clean([ev.answer(t["turn"], x) for x in _first_words(t.get("answer", "")) if x])})

    def dedupe(items):
        seen, out = set(), []
        for i in items:
            if i["text"] in seen:
                continue
            seen.add(i["text"])
            out.append(i)
        return out[:CAP]

    return {"verified": dedupe(verified), "contradicted": dedupe(contradicted), "unclear": dedupe(unclear)}


def _first_words(answer, count=8):
    w = answer.split()
    return " ".join(w[:count]) if w else None


def _flag_matches(flag, statement):
    key = {"compressed_history": "commits were made within", "bulk_commit": "One commit adds", "dates_mismatch": "The resume dates", "author_unmatched": "do not match the resume name",
           "multi_author": "authors in the history"}[flag]
    return key in statement