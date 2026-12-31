"""The final report: a verdict per project and overall, levels per area, one job-fit level per requirement.

Rules in one place (they are repeated in SOLUTION.md):

* Two independent sources decide authorship. HISTORY is what git and the code say (who wrote the lines,
  whether the history is incremental or one bulk commit). CONVERSATION is what the answers showed.
* Author      : history positive AND conversation positive.
* Not Author  : history negative AND conversation negative. One source alone never accuses.
* Inconclusive: everything else, including "not asked enough".
* A resume that overstates features (a feature that only exists as a to-do) is reported in the
  summary. It is not authorship evidence by itself.
* Overall: Inconclusive if any resume project has no repository; otherwise Author if no project
  is Not Author and at least half are Author; Not Author if some project is Not Author and none
  is Author; otherwise Inconclusive.

Every number used is returned in `heuristics` with the raw value, the threshold, the result and the source.
"""
from . import claims as claims_mod
from . import claim_graph
from . import dialogue as dialogue_mod
from . import evidence as ev
from . import evidence_map
from . import judge as judge_mod
from . import similarity
from . import templates
from .questions import one_line

# name -> (value, source)
HEURISTICS = {
    "history_positive": (0.75, "history points: at least 0.75 counts as positive (sole author with incremental history = 1.0; a mismatch of resume dates = -0.25 leaves 0.75)"),
    "history_negative": (-1.0, "history points at or below -1.0 count as negative (bulk commit = -0.75, so a squashed history alone is never negative; a resume duration the history contradicts = -0.5; minority author = -0.5 to -1.0; claim of building all, contradicted by blame = -1.0)"),
    "conversation_positive": (1.25, "conversation points at or above 1.25 count as positive: one answer with facts of its commit (1.0) plus a little more"),
    "conversation_negative": (-1.25, "conversation points at or below -1.25 count as negative: several answers without content about the history, or a false claim of authorship"),
    "commit_story_required": (1, "conversation counts as positive only if at least one answer gave facts of the candidate's own commit (or a claim of authorship that blame confirms): naming parts of the code can be done by anyone who read it"),
    "min_answered_turns": (2, "fewer than 2 answered questions about a project: the conversation says nothing yet"),
    "share_sole": (0.8, "share of lines at HEAD written by the candidate that counts as sole author"),
    "share_major": (0.5, "share that counts as a major author"),
    "share_minor": (0.2, "share under which the candidate is a minor author of the code"),
    "bulk_commit_max_commits": (3, "a bulk commit counts -0.75 when the history has at most 3 commits, otherwise -0.4"),
}
H = dict((k, v[0]) for k, v in HEURISTICS.items())


def _answered(dialogue, project):
    return [t for t in dialogue.turns if t["project"] == project and t.get("judgement") and t["judgement"]["label"] != "off_topic"
            and t["area"] is not None]


def identity_claimed(dialogue, p):
    """True if the candidate answered the question 'which git accounts are yours' with specific facts."""
    return any(t["project"] == p.name and t.get("key", "").endswith("o_unmatched") and t.get("judgement")
               and t["judgement"]["label"] == "specific" for t in dialogue.turns)


def history_points(p, dialogue=None):
    """(points, parts) from git and the code. parts: list of (points, text)."""
    f = p.facts
    h = f.history_summary()
    parts = []
    totals = f.blame_totals()
    tot = float(sum(totals.values()) or 1)
    multi = len(h["authors"]) > 1
    bulk = "bulk_commit" in p.flags
    incremental = (not bulk) and "compressed_history" not in p.flags and h["active_days"] >= 3
    if p.candidate:
        share = totals.get(p.candidate, 0) / tot
        if share >= H["share_sole"]:
            parts.append((1.0 if incremental else 0.0, "wrote %.0f%% of the lines at HEAD%s" % (share * 100, "" if incremental else ", but the history is not incremental")))
        elif share >= H["share_major"]:
            parts.append((0.5, "wrote %.0f%% of the lines at HEAD" % (share * 100)))
        elif share < H["share_minor"] and multi:
            parts.append((-1.0, "wrote only %.0f%% of the lines at HEAD (%d authors)" % (share * 100, len(h["authors"]))))
        elif multi:
            parts.append((-0.5, "wrote %.0f%% of the lines at HEAD (%d authors)" % (share * 100, len(h["authors"]))))
    elif p.author_kind == "person":
        parts.append((-0.5, "the git author name(s) look like another person than the one on the resume"))
    else:
        parts.append((0.0, "the git author is a user name that could not be matched to the resume"))
        if not multi and incremental:
            parts.append((0.5, "one author with an incremental history, identity not confirmed by name"))
    if dialogue is not None and identity_claimed(dialogue, p):
        parts.append((0.5, "the candidate said which git account is theirs and gave specific facts about it"))
    if bulk:
        parts.append((-0.75 if h["commits"] <= H["bulk_commit_max_commits"] else -0.4,
                      "%.0f%% of all lines arrive in one commit (%d commits in total)" % (h["biggest_commit_share"] * 100, h["commits"])))
    if any(c["status"] == "contradicted" and "duration" in c["kinds"] for c in p.claims):
        parts.append((-0.5, "the resume says the work took far longer than the history shows"))
    if "compressed_history" in p.flags:
        parts.append((-0.5, "all %d commits were made within minutes" % h["commits"]))
    if "dates_mismatch" in p.flags:
        parts.append((-0.25, "the resume dates differ from the commit dates"))
    if any(c["status"] == "contradicted" and "sole" in c["kinds"] for c in p.claims):
        parts.append((-1.0, "the resume says the candidate built it all; git blame says otherwise"))
    return sum(x[0] for x in parts), parts


def conversation_points(turns):
    """(points, parts) from the judged answers about one project."""
    parts = []
    unfound = 0
    for t in turns:
        j = t["judgement"]
        k, lab = t["kind"], j["label"]
        n = t["turn"]
        if k == "job":
            continue  # not knowing a skill the job asks for says nothing about who wrote the project
        if k == "history":
            if j["own_support"] == 2:
                parts.append((1.0, n, "gave facts of the change in its commit"))
            elif j["own_support"] == 1:
                parts.append((0.5, n, "gave some facts of the change"))
            elif lab in ("vague", "empty"):
                parts.append((-0.75, n, "could not say what changed in its own commit"))
        elif k in ("flag", "guard"):
            if lab == "specific":
                parts.append((0.5, n, "answered with specific facts about the code or history"))
            elif lab in ("vague", "empty"):
                parts.append((-0.5, n, "answer had no content about the code or history"))
        else:
            if lab == "specific":
                parts.append((0.25, n, "showed specific knowledge of the code"))
            elif lab in ("vague", "empty"):
                parts.append((-0.15, n, "answer had no content about the code"))
        for note in j["notes"]:
            if note["status"] == "verified" and "git blame" in note["text"] and "candidate wrote" in note["text"]:
                parts.append((1.0, n, "says they wrote code that git blame gives to them"))
            elif note["status"] == "contradicted" and "git blame" in note["text"]:
                parts.append((-1.0, n, "says they wrote code that git blame gives to someone else"))
            elif note["status"] == "contradicted":
                parts.append((-0.5, n, "placed code where it is not"))
        if j["unfound"] and unfound < 2:
            unfound += 1
            parts.append((-0.25, n, "named things that are not in the repository"))
    pts = max(-3.0, min(3.0, sum(x[0] for x in parts)))
    return pts, parts


def classify(points, pos, neg):
    return "positive" if points >= pos else "negative" if points <= neg else "neutral"


def project_verdict(prep, dialogue, p):
    f = p.facts
    hp, hparts = history_points(p, dialogue)
    turns = _answered(dialogue, p.name)
    cp, cparts = conversation_points(turns)
    hcls = classify(hp, H["history_positive"], H["history_negative"])
    answered = len(turns)
    ccls = "none" if answered < H["min_answered_turns"] else classify(cp, H["conversation_positive"], H["conversation_negative"])
    story = any(t["judgement"]["own_support"] == 2 or any(n["status"] == "verified" and "git blame" in n["text"] and "candidate wrote" in n["text"] for n in t["judgement"]["notes"]) for t in turns)
    if ccls == "positive" and not story:
        ccls = "neutral"  # knowledge of names alone is not knowledge of having written it
    if hcls == "positive" and ccls == "positive":
        verdict = "Author"
    elif hcls == "negative" and ccls == "negative":
        verdict = "Not Author"
    else:
        verdict = "Inconclusive"
    return {"verdict": verdict, "H": hp, "Hparts": hparts, "Hcls": hcls, "C": cp, "Cparts": cparts, "Ccls": ccls, "turns": turns, "story": story}


def _turn_ev(t, include_code=True, k=2):
    j = t["judgement"]
    out = []
    ans = t.get("answer") or ""
    words = ans.split()
    if words:
        out.append(ev.answer(t["turn"], " ".join(words[:8])))
    if include_code:
        repo_ev = [e for e in j["evidence"] if e["type"] in ("code", "commit")][:k]
        if not repo_ev:
            # the part of the code or history the question was about
            repo_ev = [e for e in t.get("evidence", []) if e["type"] in ("code", "commit")][:1]
        out += repo_ev
    return out


def project_evidence(prep, p, pv):
    f, repo = p.facts, p.repo
    out = []
    if pv["verdict"] == "Author":
        mine = [c for c in f.commits if c["author"] == p.candidate]
        if mine:
            out += [ev.commit(repo, mine[0]["hash"]), ev.commit(repo, mine[-1]["hash"])]
        best = sorted(pv["turns"], key=lambda t: (-t["judgement"]["own_support"], -t["judgement"]["knowledge"], t["turn"]))
        for t in best[:3]:
            out += _turn_ev(t)
    elif pv["verdict"] == "Not Author":
        h = f.history_summary()
        others = [c for c in f.commits if p.candidate and c["author"] != p.candidate]
        out += [ev.commit(repo, c["hash"]) for c in others[:2]]
        if "bulk_commit" in p.flags:
            out.append(ev.commit(repo, h["biggest_commit"]))
        for c in p.claims:
            if c["status"] == "contradicted" and ("sole" in c["kinds"] or "attribution" in c["kinds"]):
                out += [e for e in c["evidence"] if e["type"] in ("code", "commit")][:2]
                break
        bad = [t for t in pv["turns"] if t["judgement"]["label"] in ("vague", "empty") or t["judgement"]["unfound"]]
        for t in bad[:2]:
            out += _turn_ev(t, include_code=False)
        for t in pv["turns"]:
            for n in t["judgement"]["notes"]:
                if n["status"] == "contradicted":
                    out += n["evidence"][:3]
    else:
        out += [ev.commit(repo, f.commits[0]["hash"])] if f.commits else []
        for t in pv["turns"][:2]:
            out += _turn_ev(t, include_code=False)
    return prep["checker"].clean(out)


def _reasons(pv):
    h = "; ".join(x[1] for x in pv["Hparts"]) or "no history signal"
    c = "; ".join("turn %d %s" % (x[1], x[2]) for x in pv["Cparts"][:4]) or "no answers about this project"
    return h, c


def skill_levels(prep, dialogue, verdicts):
    """Levels for ownership, understanding, design reasoning, with evidence."""
    turns = [t for t in dialogue.turns if t.get("judgement") and t["judgement"]["label"] != "off_topic" and t["area"]]
    checker = prep["checker"]
    out = {}

    def pack(level, ts):
        evs = []
        for t in ts[:3]:
            evs += _turn_ev(t)
        return {"level": level, "evidence": checker.clean(evs) if level else []}

    def good(t):
        return t["judgement"]["label"] in ("partial", "specific")

    # ownership: from the answers to history, flag and guard questions
    own = [t for t in turns if t["kind"] in ("history", "flag", "guard") and good(t)]
    lvl, drivers = None, []
    for t in own:
        j = t["judgement"]
        l = 1
        if j["own_support"] >= 1 or any(n["status"] == "verified" and "git blame" in n["text"] for n in j["notes"]):
            l = 2
        if j["own_support"] == 2 and j.get("cues", 0) >= 1:
            l = 3
        if l > (lvl or 0):
            lvl, drivers = 1, [t]
        elif l == lvl:
            drivers.append(t)
    ext = [t for t in turns if t["kind"] == "extend" and (t["judgement"]["level"] or 0) >= 4 and
           verdicts.get(t["project"], {}).get("Hcls") != "negative"]
    if ext:
        lvl, drivers = 4, ext
    out["ownership"] = pack(lvl, drivers)

    # understanding: what and how questions; links confirmed in code lift it
    und = [t for t in turns if t["kind"] in ("what", "how") and good(t)]
    lvl, drivers = None, []
    for t in und:
        l = t["judgement"]["level"] or 1
        l = min(l, 2)
        if l > (lvl or 0):
            lvl, drivers = 1, [t]
        linked = [t for t in turns if good(t) and t["judgement"]["links"]]
        if linked and (lvl or 0) < 2:
            lvl, drivers = 2, linked
        deep = [t for t in turns if t["kind"] in ("design", "extend") and t["judgement"]["links"] and (t["judgement"]["level"] or 0) >= 3]
        if deep:
            top = max(t["judgement"]["level"] for t in deep)
            lvl, drivers = max(lvl or 0, top - (1 if top == 4 else 0)), deep
        out["understanding"] = pack(lvl, drivers)

    # design reasoning: answers to design and extension questions
    des = [t for t in turns if t["kind"] in ("design", "extend") and good(t) and t["judgement"]["level"]]
    lvl, drivers = None, []
    for t in des:
        l = t["judgement"]["level"]
        if l > (lvl or 0):
            lvl, drivers = 1, [t]
    out["design_reasoning"] = pack(lvl, drivers)
    return out


def job_fit(prep, dialogue):
    """One entry per requirement of the job description."""
    checker = prep["checker"]
    real = [p for p in prep["projects"] if p.facts is not None]
    entries = []
    for q in prep["jd"]["requirements"]:
        best, files, code_ev = 0.0, set(), []
        for p in real:
            s = next((x for x in p.req_scores if x["req"] is q), None)
            if s and s["score"] >= 0.5:
                best = max(best, s["score"])
                for e in s["evidence"]:
                    files.add((p.name, e["path"]))
                code_ev += s["evidence"][:1]
        level, drivers = None, []
        for t in dialogue.turns:
            j = t.get("judgement")
            if not j or j["label"] in ("off_topic", "empty", "vague") or not t["project"]:
                continue
            on_topic = t.get("requirement") == q["text"]
            names = set(j["verified_refs"])
            in_files = False
            p = next((x for x in real if x.name == t["project"]), None)
            if p and files:
                for nm in names:
                    for sym in judge_mod.symbol_index(p.facts).get(nm.lower(), []):
                        if (p.name, sym["path"]) in files:
                            in_files = True
            if not (on_topic or in_files):
                continue
            l = 1
            if names and j["knowledge"] >= judge_mod.HEURISTICS["knowledge_specific"][0]:
                l = 2
            if l == 2 and j.get("cues", 0) >= 1 and t["kind"] in ("design", "extend", "job") and (j["level"] or 0) >= 3:
                l = 3
            if (j["level"] or 0) >= 4:
                l = 4
            if l > (level or 0):
                level, drivers = 1, [t]
        evs = [ev.job_description(q["text"])]
        for t in drivers[:2]:
            evs += _turn_ev(t)
        if level is None and code_ev:
            evs += code_ev[:1]
        entries.append({"requirement": q["text"], "level": level, "evidence": checker.clean(evs), "priority": q["priority"],
                        "code_coverage": round(best, 3)})
    return entries


def collect_heuristics(prep, dialogue, verdicts, mode):
    hs = list(prep["heuristics"])
    for p in prep["projects"]:
        if p.facts is None:
            continue
        for c in p.claims:
            for k in c["kinds"]:
                if k in ("test_count", "duration", "sole", "attribution", "keywords", "no_deps"):
                    key = {"test_count": "test_count_contradiction_ratio", "duration": "duration_contradiction_ratio",
                           "sole": "sole_author_contradiction_share", "attribution": "attributed_part_contradiction_share",
                           "keywords": "keyword_coverage_verified", "no_deps": "keyword_coverage_verified"}[k]
                    thr, src = claims_mod.HEURISTICS[key]
                    hs.append({"name": "Claim check '%s' for %s" % (k, p.name), "raw_value": one_line(c["note"], 160),
                               "threshold": thr, "verdict": c["status"], "source": src})
    for t in dialogue.turns:
        j = t.get("judgement")
        if not j or j["label"] == "off_topic":
            continue
        hs.append({"name": "Knowledge points of the answer in turn %d" % t["turn"], "raw_value": j["knowledge"],
                   "threshold": "specific >= %.1f, partial >= %.1f" % (judge_mod.HEURISTICS["knowledge_specific"][0], judge_mod.HEURISTICS["knowledge_partial"][0]),
                   "verdict": j["label"], "source": judge_mod.HEURISTICS["knowledge_specific"][1]})
    for name, pv in verdicts.items():
        hs.append({"name": "History points for %s" % name, "raw_value": round(pv["H"], 2),
                   "threshold": "positive >= %.2f, negative <= %.2f" % (H["history_positive"], H["history_negative"]),
                   "verdict": pv["Hcls"], "source": HEURISTICS["history_positive"][1]})
        hs.append({"name": "Conversation points for %s" % name, "raw_value": round(pv["C"], 2),
                   "threshold": "positive >= %.2f, negative <= %.2f, needs %d answered questions" % (H["conversation_positive"], H["conversation_negative"], H["min_answered_turns"]),
                   "verdict": pv["Ccls"], "source": HEURISTICS["conversation_positive"][1]})
    if mode == "ai_only":
        hs.append({"name": "Questions asked before the system ended the interview", "raw_value": len(dialogue.turns),
                   "threshold": "at least %d, at most %d" % (dialogue_mod.HEURISTICS["ai_only_min_questions"][0], dialogue_mod.LIMIT),
                   "verdict": "ended by the system" if len(dialogue.turns) < dialogue_mod.LIMIT else "limit reached",
                   "source": dialogue_mod.HEURISTICS["ai_only_min_questions"][1]})
        hs.append({"name": "Follow-up questions asked", "raw_value": dialogue.follow_ups,
                   "threshold": dialogue_mod.HEURISTICS["max_follow_ups"][0], "verdict": "within the limit" if dialogue.follow_ups <= 4 else "over",
                   "source": dialogue_mod.HEURISTICS["max_follow_ups"][1]})
    return hs


def overall(verdicts, missing_repository=False):
    if missing_repository:
        return "Inconclusive"  # an unverified resume project cannot support a final authorship verdict
    vs = [v["verdict"] for v in verdicts.values()]
    if not vs:
        return "Inconclusive"
    authors = vs.count("Author")
    nots = vs.count("Not Author")
    if nots == 0 and authors * 2 >= len(vs) and authors > 0:
        return "Author"
    if nots > 0 and authors == 0:
        return "Not Author"
    return "Inconclusive"


def build_report(prep, dialogue, mode):
    checker = prep["checker"]
    real = [p for p in prep["projects"] if p.facts is not None]
    missing = [p for p in prep["all_projects"] if p.facts is None]
    verdicts = dict((p.name, project_verdict(prep, dialogue, p)) for p in real)
    skills = skill_levels(prep, dialogue, verdicts)
    jf = job_fit(prep, dialogue)

    projects = []
    all_ev = []
    for p in prep["all_projects"]:
        if p.facts is None:
            missing_ev = checker.clean([ev.resume(p.rp.title)])
            projects.append({"name": p.name, "repo": None, "verdict": "Inconclusive", "evidence": missing_ev})
            all_ev += missing_ev
            continue
        pv = verdicts[p.name]
        evs = project_evidence(prep, p, pv)
        if pv["verdict"] != "Inconclusive" and not evs:
            pv["verdict"] = "Inconclusive"  # no real evidence, no accusation and no credit
        projects.append({"name": p.name, "repo": p.repo, "verdict": pv["verdict"], "evidence": evs})
        all_ev += evs
    top = overall(verdicts, missing_repository=bool(missing))
    top_ev = checker.clean(all_ev)[:8]
    if top != "Inconclusive" and not top_ev:
        top = "Inconclusive"

    # ---- plain-language summary ------------------------------------------------
    lines = []
    lines.append("Verdict: %s. %d question(s) were asked." % (top, len(dialogue.turns)))
    for p in real:
        pv = verdicts[p.name]
        h, c = _reasons(pv)
        lines.append("%s: %s. History %s (%.2f): %s. Conversation %s (%.2f): %s." % (
            p.name, pv["verdict"], pv["Hcls"], pv["H"], h, pv["Ccls"], pv["C"], c))
    if missing:
        lines.append("No repository was supplied for %s; overall authorship stays Inconclusive until each listed project can be checked."
                     % ", ".join(p.name for p in missing))
    exagg = []
    for p in real:
        for c in p.claims:
            if c["status"] == "contradicted" and any(k in ("named_absent", "named_planned", "duration", "sole", "attribution",
                                                            "test_count", "no_deps") for k in c["kinds"]):
                exagg.append("%s: %s" % (p.name, one_line(c["note"], 100)))
    if exagg:
        lines.append("Resume claims contradicted by the code: " + "; ".join(exagg[:4]) + ".")
    asked_kinds = {}
    for t in dialogue.turns:
        if t["area"]:
            asked_kinds.setdefault(t["area"], []).append(t)
    for area in ("ownership", "understanding", "design_reasoning"):
        if skills[area]["level"] is None:
            ts = asked_kinds.get(area, [])
            lines.append("%s has no level: %s." % (area.replace("_", " ").capitalize(),
                                                   "it was not asked about" if not ts else "it was asked about and the answers did not reach level 1"))
    nulls = [e for e in jf if e["level"] is None]
    if nulls:
        lines.append("%d of %d job requirements have no level (not covered well enough in the interview, not a finding against the candidate)." % (len(nulls), len(jf)))
    for p in real:
        pv = verdicts[p.name]
        if pv["Hcls"] == "positive" and pv["Ccls"] == "negative":
            lines.append("%s: the history looks clean but the answers showed no knowledge of the code. This is Inconclusive, not an accusation, because a history can be copied or staged; the interviewer may want to probe it again." % p.name)
    if top == "Inconclusive":
        lines.append("Inconclusive means the evidence was not enough. It is not a finding against the candidate.")
    summary = " ".join(lines)

    report = {
        "verdict": top, "evidence": top_ev, "summary": summary, "projects": projects,
        "skills": {k: skills[k] for k in ("ownership", "understanding", "design_reasoning")},
        "job_fit": [{"requirement": e["requirement"], "level": e["level"], "evidence": e["evidence"]} for e in jf],
        "heuristics": collect_heuristics(prep, dialogue, verdicts, mode),
    }
    # extra fields (the format allows them): the evidence map, the boilerplate facts, and the code fingerprints
    # that let rank() notice overlapping code between candidates from the reports alone
    report["evidence_map"] = evidence_map.build(prep, dialogue)
    report["claim_graph"] = claim_graph.build(prep, dialogue)
    report["consistency"] = [c for t in dialogue.turns for c in t.get("consistency", [])]
    report["code_index"] = {p.name: {"status": p.facts.code_index.status,
                                   "definitions": len(p.facts.code_index.definitions),
                                   "calls": len(p.facts.code_index.calls)} for p in real}
    report["boilerplate"] = dict((p.name, dict((k, v) for k, v in templates.analyse(p.facts).items() if k != "evidence_files")) for
                                 p in real)

    report["fingerprints"] = dict((p.name, similarity.fingerprint(p.facts, p.repo)) for p in real)
    for p in real:
        fp = report["fingerprints"][p.name]
        report["heuristics"].append({"name": "Code fingerprints of %s" % p.name, "raw_value": fp["n"],
                                     "threshold": "at least %d to be compared with other candidates" % similarity.HEURISTICS["min_fingerprints"][0],
                                     "verdict": "comparable" if fp["n"] >= similarity.HEURISTICS["min_fingerprints"][0] else "too small to compare",
                                    "source": similarity.HEURISTICS["min_fingerprints"][1]})
    # keep the data rank() needs but the format does not name: extra fields are allowed
    report["job_fit_detail"] = [{"requirement": e["requirement"], "priority": e["priority"], "level": e["level"]} for e in jf]
    return report