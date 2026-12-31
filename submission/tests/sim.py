"""Drive an interview without the harness: answer function in, transcript out."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from interviewer import Copilot  # noqa: E402
from tests.helpers import start_args  # noqa: E402


def specific_answer(copilot, turn):
    """An answer that names real identifiers of the project the question is about."""
    d = copilot.dialogue
    meta = d.turns[-1]
    p = d.by_name.get(meta["project"]) or (d.real[0] if d.real else None)
    if p is None:
        return "I built it myself and it works well."
    f = p.facts
    syms = [s["name"].split("::")[-1] for s in f.symbols if not f.is_test(s["path"]) and len(s["name"]) > 4][:40]
    files = [x.split("/")[-1] for x in f.source_paths()][:10]
    pick = (syms[turn % len(syms):] + syms)[:3] if syms else []
    q = ["`%s`" % x for x in pick]
    return "It goes through %s in %s and returns the result after validating the %s." % (
        ", ".join(q) or "the main function", "`%s`" % files[turn % len(files)] if files else "the code", " and ".join(q[:2]) or "input")


VAGUE = "It is a very good project and I used best practices to make it robust and scalable."


def run(candidate, mode="copilot", answer=None, job_description=None, max_turns=12, own_questions=None, **kw):
    """Run an interview. own_questions: {turn number: question text} the interviewer asks instead of the suggestion.

    The calls made are kept in c.calls in the format of the harness transcript, for the audit.
    """
    c = Copilot()
    args = start_args(candidate, mode=mode, job_description=job_description, **kw)
    brief = c.start(**args)
    c.calls = [{"method": "start", "params": args, "result": brief}]
    transcript = []
    for turn in range(1, max_turns + 1):
        s = c.suggest()
        c.calls.append({"method": "suggest", "params": {}, "result": s})
        if s["question"] is None:
            transcript.append({"turn": turn, "suggested": None, "reason": s["reason"]})
            break
        q = (own_questions or {}).get(turn, s["question"])
        c.asked(q)
        c.calls.append({"method": "asked", "params": {"question": q}, "result": {}})
        a = (answer or specific_answer)(c, turn) if callable(answer) or answer is None else answer
        fb = c.record(a)
        c.calls.append({"method": "record", "params": {"candidate_answer": a}, "result": fb})
        transcript.append({"turn": turn, "suggested": s, "asked": q, "answer": a, "feedback": fb,
                           "label": c.dialogue.turns[-1]["label"]})
    return c, brief, transcript


def finish(c):
    """Call notes and report and keep them in the call list; returns (notes, report)."""
    n, r = c.notes(), c.report()
    c.calls.append({"method": "notes", "params": {}, "result": n})
    c.calls.append({"method": "report", "params": {}, "result": r})
    return n, r


if __name__ == "__main__":
    cand = sys.argv[1] if len(sys.argv) > 1 else "candidate_02"
    mode = sys.argv[2] if len(sys.argv) > 2 else "copilot"
    kind = sys.argv[3] if len(sys.argv) > 3 else "specific"
    ans = (lambda c, t: VAGUE) if kind == "vague" else None
    _, _, tr = run(cand, mode, ans)
    for t in tr:
        if t["suggested"] is None:
            print("%2d END: %s" % (t["turn"], t["reason"]))
            continue
        s = t["suggested"]
        print("%2d [%s/%s] %s\n   why: %s\n   -> %s | follow-up: %s" % (
            t["turn"], s["area"], s["project"], s["question"], s["reason"], t["label"], t["feedback"]["follow_up"]))