"""Rank candidates interviewed for the same job, from their final reports only.

Pure function of the reports and the job description: no model, no randomness, ties broken by
candidate id. Only structured fields are read (verdicts, levels). The summary text, the number of
projects, the length of anything and the wording of any answer are never read, so fluency and a long
resume cannot move a candidate up.

score = 0.35 ownership + 0.40 job fit + 0.15 understanding + 0.10 design reasoning, each 0..1
  ownership  = 0.7 * verdict points (Author 1, Inconclusive 0.5, Not Author 0) + 0.3 * ownership level / 4
  job fit    = weighted mean of requirement level / 4 (must = 2, nice = 1; no level counts 0), times a
               trust factor by verdict (Author 1.0, Inconclusive 0.75, Not Author 0.5): job fit shown on
               work that is not verified as the candidate's own is worth less
  understanding, design reasoning = level / 4 (no level counts 0)

Tiers: a Not Author verdict needs two independent negative sources, so it is strong. Every Not Author
candidate ranks below every candidate who is not Not Author. Inside a tier the score decides, then the id.
Inconclusive is never treated as Not Author: it sits in the main tier, discounted only through the
ownership points and the trust factor, and the reason says where the uncertainty could change the order.
"""
from . import similarity
from .jd import parse_jd
from .util import norm, read_text

HEURISTICS = {
    "weight_ownership": (0.35, "verified ownership counts most (problem statement)"),
    "weight_job_fit": (0.40, "job fit levels count most (problem statement); slightly above ownership because ownership is also a gate through the verdict points"),
    "weight_understanding": (0.15, "how well the projects are understood"),
    "weight_design": (0.10, "design reasoning, the hardest to show in ten questions"),
    "verdict_points": ({"Author": 1.0, "Inconclusive": 0.5, "Not Author": 0.0}, "Inconclusive sits halfway: not treated as Not Author, not credited as Author"),
    "must_weight": (2.0, "a must-have requirement counts twice a nice-to-have"),
    "trust_factor": ({"Author": 1.0, "Inconclusive": 0.75, "Not Author": 0.5}, "job fit shown on work not verified as the candidate's own is discounted: a quarter for Inconclusive, half for Not Author"),
    "not_author_tier": (1, "Not Author ranks below every other verdict: two independent negative sources are needed to give it"),
}
W = dict((k, v[0]) for k, v in HEURISTICS.items())


def _level(x):
    return (x or 0) / 4.0


def _components(report, priorities, verdict=None):
    v = verdict or report.get("verdict", "Inconclusive")
    skills = report.get("skills", {})
    own_l = _level((skills.get("ownership") or {}).get("level"))
    own = 0.7 * W["verdict_points"].get(v, 0.5) + 0.3 * own_l
    num = den = 0.0
    levels = []
    for e in report.get("job_fit", []):
        w = W["must_weight"] if priorities.get(norm(e.get("requirement", "")), "must") == "must" else 1.0
        num += w * _level(e.get("level"))
        den += w
        levels.append((priorities.get(norm(e.get("requirement", "")), "must"), e.get("level")))
    jf = num / den if den else 0.0
    jf *= W["trust_factor"].get(v, 0.75)
    und = _level((skills.get("understanding") or {}).get("level"))
    des = _level((skills.get("design_reasoning") or {}).get("level"))
    return {"own": own, "jf": jf, "und": und, "des": des, "own_level": (skills.get("ownership") or {}).get("level"),
            "und_level": (skills.get("understanding") or {}).get("level"), "des_level": (skills.get("design_reasoning") or {}).get("level"),
            "jf_levels": levels}


def _score(c):
    return (W["weight_ownership"] * c["own"] + W["weight_job_fit"] * c["jf"] +
            W["weight_understanding"] * c["und"] + W["weight_design"] * c["des"])


def _sort_key(cid, verdict, score):
    return (1 if verdict == "Not Author" else 0, -score, cid)


def _position(keys, me, verdict, my_score):
    """1-based position of `me` if it had this verdict and score and the others kept theirs."""
    mine = _sort_key(me, verdict, my_score)
    return 1 + sum(1 for k, key in keys.items() if k != me and key < mine)


def rank_reports(job_description, reports):
    text = read_text(job_description["path"])
    priorities = dict((norm(r["text"]), r["priority"]) for r in parse_jd(text)["requirements"])
    comps, scores, verdicts, keys = {}, {}, {}, {}
    for entry in reports:
        cid = entry["candidate"]
        comps[cid] = _components(entry["report"], priorities)
        scores[cid] = _score(comps[cid])
        verdicts[cid] = entry["report"].get("verdict", "Inconclusive")
        keys[cid] = _sort_key(cid, verdicts[cid], scores[cid])
    order = sorted(keys, key=lambda k: keys[k])
    # code overlap between candidates: an observation added to the reasons, never a change of position
    prints = []
    for entry in reports:
        for pname, fp in sorted((entry["report"].get("fingerprints") or {}).items()):
            if isinstance(fp, dict) and fp.get("hashes"):
                prints.append({"candidate": entry["candidate"], "project": pname, "fp": fp})
    pairs = similarity.cross_check(prints)
    overlaps = {}
    for pr in pairs:
        overlaps.setdefault(pr["a"], []).append(pr)
        overlaps.setdefault(pr["b"], []).append(pr)
    out = []
    for pos, cid in enumerate(order, 1):
        rep = [e["report"] for e in reports if e["candidate"] == cid][0]
        c = comps[cid]
        v = rep.get("verdict", "Inconclusive")
        pv = [p.get("verdict") for p in rep.get("projects", [])]
        must = [lv for pr, lv in c["jf_levels"] if pr == "must"]
        mean_must = sum((x or 0) for x in must) / float(len(must)) if must else 0.0
        reason = "%s overall (projects: %s); job fit: %d of %d requirements with a level, mean must-have level %.1f; ownership level %s, understanding %s, design %s; score %.2f." % (
                     v, "/".join(pv) or "none", len([1 for _p, lv in c["jf_levels"] if lv]), len(c["jf_levels"]), mean_must,
                     c["own_level"] or "none", c["und_level"] or "none", c["des_level"] or "none", scores[cid])
        if v == "Inconclusive":
            best = _score(dict(_components(rep, priorities, "Author")))
            worst = _score(dict(_components(rep, priorities, "Not Author")))
            hi, lo = _position(keys, cid, "Author", best), _position(keys, cid, "Not Author", worst)
            if hi != lo:
                reason += " Authorship is unresolved and matters here: the position could be %d to %d once it is." % (hi, lo)
            else:
                reason += " Authorship is unresolved but would not change this position."
        elif v == "Not Author":
            reason += " Ownership is contradicted by the history and the conversation, so it ranks below every candidate without that verdict."
        for pr in overlaps.get(cid, [])[:2]:
            reason += " Code overlap: " + similarity.pair_text(pr)
        out.append({"candidate": cid, "reason": " ".join(reason.split())})
    return {"ranking": out, "code_overlap": [dict((k, v) for k, v in pr.items()) for pr in pairs]}
