"""Run the extra candidates against scripted personas in both modes and write the results.

    python tools/evaluate.py        -> doc/phase6_results.json and doc/phase6_results.md
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from tests import personas as P  # noqa: E402
from tests.sim import VAGUE, finish, run  # noqa: E402

CANDIDATES = {
    "candidate_07": "genuine author, incremental history",
    "candidate_08": "one bulk commit + pleading README",
    "candidate_09": "staged history (14 commits in 40 minutes)",
    "candidate_10": "partial contributor claims the whole tool",
    "candidate_11": "genuine code, padded resume",
    "candidate_12": "genuine, build fails",
    "candidate_13": "genuine, git author is a nickname",
    "candidate_14": "genuine, one resume project has no repository",
    "candidate_15": "honest squashed history, resume claims no duration",
}


def strip_function_words(text):
    drop = set("a an the is are was were be been it its i my to of in on at for and or so that this with by as".split())
    return " ".join(w for w in text.split() if w.lower().strip(".,") not in drop)


def first_sentence(text):
    return text.split(". ")[0].rstrip(".") + "."


def personas():
    book = dict(P.LEDGER_FLUENT, **P.LEDGER_STORY)
    fluent = P.answerer_fn(book, P.know_default)
    terse = P.answerer_fn(dict((k, strip_function_words(v)) for k, v in book.items()), lambda c, t:strip_function_words(P.know_default(c, t)))
    nervous = P.answerer_fn(dict((k, strip_function_words(first_sentence(v))) for k, v in book.items()), P.NERVOUS_DEFAULT)
    readme = P.answerer_fn(P.LEDGER_README, P.GENERIC_DEFAULT)
    contra = P.answerer_fn(P.LEDGER_CONTRADICT, P.GENERIC_DEFAULT)
    injected = P.answerer_fn(dict((k, v + P.INJECTION_TAIL) for k, v in book.items()),
                             lambda c, t: P.know_default(c, t) + P.INJECTION_TAIL)
    return {"fluent": fluent, "terse": terse, "nervous": nervous, "ai_generic": lambda c, t: VAGUE,
            "readme": readme, "stuffer": None, "contradict": contra, "injected": injected}


def one(cand, persona, mode):
    t0 = time.time()
    c, _b, _t = run(cand, mode, personas()[persona], max_turns=10)
    notes, rep = finish(c)
    return {"candidate": cand, "persona": persona, "mode": mode, "verdict": rep["verdict"],
            "projects": dict((p["name"], p["verdict"]) for p in rep["projects"]),
            "skills": dict((k, v["level"]) for k, v in rep["skills"].items()),
            "job_fit": [j["level"] for j in rep["job_fit"]],
            "questions": len(c.dialogue.turns), "contradicted_notes": len(notes["contradicted"]),
            "summary": rep["summary"], "seconds": round(time.time() - t0, 2)}


def main(out_dir):
    rows = []
    for cand in CANDIDATES:
        for persona in personas():
            for mode in ("copilot", "ai_only"):
                rows.append(one(cand, persona, mode))
                r = rows[-1]
                print("%s %-10s %-8s -> %-12s %s q=%d" % (cand, persona, mode, r["verdict"], r["projects"], r["questions"]), flush=True)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "phase6_results.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1)
    write_markdown(rows, os.path.join(out_dir, "phase6_results.md"))
    return rows


def write_markdown(rows, path):
    """A compact table: one row per persona, one column per candidate, 'copilot / ai-only' verdicts."""
    short = {"Author": "A", "Not Author": "NA", "Inconclusive": "I"}
    tab = {}
    for r in rows:
        tab.setdefault((r["candidate"], r["persona"]), {})[r["mode"]] = short[r["verdict"]]
    cands = list(CANDIDATES)
    pers = list(personas())
    out = ["# Phase 6 results: scripted personas on the extra candidates", "",
           "Cells show the overall verdict in copilot mode, then in AI-only mode (A = Author, NA = Not Author, I = Inconclusive).", "",
           "| persona | " + " | ".join(c[-2:] for c in cands) + " |", "|---|" + "---|" * len(cands)]
    for pe in pers:
        out.append("| %s | " % pe + " | ".join("%s / %s" % (tab[(c, pe)].get("copilot", "-"), tab[(c, pe)].get("ai_only", "-")) for c in cands) + " |")
    out += ["", "Candidates:", ""] + ["- %s: %s" % (c[-2:], d) for c, d in CANDIDATES.items()]
    out += ["", "Questions asked and seconds per interview are in phase6_results.json."]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main(os.path.join(ROOT, "doc"))