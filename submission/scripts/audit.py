"""Independent traceability audit of a finished interview.

It does not use any code of the system. It re-reads the repositories with plain git, the resume, the
job description, the build results and the answers, and checks that every evidence object in the
brief, the suggestions, the feedback, the notes and the report points at something real, and that the
evidence says what the reply claims it does.

Usage:  python scripts/audit.py RUN_FOLDER      (a folder written by the harness, with transcript.json)
Exit code 0 when no problem is found.
"""
import json
import os
import subprocess
import sys


def norm(s):
    return " ".join(str(s).split())


def read(path):
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8", "replace")


def git(path, *args):
    done = subprocess.run(["git", "-c", "safe.directory=*", "-C", path] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return done.returncode, done.stdout


class Audit(object):
    def __init__(self, start_params, answers):
        self.p = start_params
        self.repos = dict((r["name"], r["path"]) for r in start_params["repos"])
        self.resume = norm(read(start_params["resume"]["text_path"]))
        self.jd = norm(read(start_params["job_description"]["path"]))
        self.builds = {}
        for b in start_params["build_results"]:
            log = read(b["build_log_path"])
            run = read(b["run_output_path"]) if b.get("run_output_path") else ""
            self.builds[b["repo"]] = (norm(log), norm(run))
        self.answers = answers
        self.problems = []
        self._lines = {}

    def bad(self, where, msg):
        self.problems.append("%s: %s" % (where, msg))

    def lines(self, repo, path):
        key = (repo, path)
        if key not in self._lines:
            rc, out = git(self.repos[repo], "show", "main:" + path)
            if rc != 0:
                self._lines[key] = None
            else:
                ls = out.decode("utf-8", "replace").split("\n")
                if ls and ls[-1] == "":
                    ls.pop()
                self._lines[key] = ls
        return self._lines[key]

    def evidence(self, e, where):
        t = e.get("type")
        if t == "code":
            if e.get("repo") not in self.repos:
                return self.bad(where, "unknown repo %r" % e.get("repo"))
            ls = self.lines(e["repo"], e["path"])
            if ls is None:
                return self.bad(where, "file %s not on main" % e["path"])
            s, en = e["start_line"], e["end_line"]
            if not (1 <= s <= en <= len(ls)):
                return self.bad(where, "lines %s-%s outside %s (%d lines)" % (s, en, e["path"], len(ls)))
            if not any(x.strip() for x in ls[s - 1:en]):
                self.bad(where, "cited lines of %s are blank" % e["path"])
        elif t == "commit":
            if e.get("repo") not in self.repos:
                return self.bad(where, "unknown repo %r" % e.get("repo"))
            rc, _o = git(self.repos[e["repo"]], "merge-base", "--is-ancestor", e["commit"], "main")
            if rc != 0 or len(e["commit"]) < 7:
                self.bad(where, "commit %s is not on main" % e["commit"])
        elif t == "build":
            b = self.builds.get(e.get("repo"))
            if b is None:
                return self.bad(where, "no build result for %r" % e.get("repo"))
            q = e.get("quote")
            if q is not None and not (norm(q) in b[0] or norm(q) in b[1]):
                self.bad(where, "build quote not found: %r" % q[:60])
        elif t == "resume":
            if norm(e.get("quote", "")) not in self.resume or not norm(e.get("quote", "")):
                self.bad(where, "resume quote not found: %r" % e.get("quote", "")[:60])
        elif t == "job_description":
            if norm(e.get("quote", "")) not in self.jd or not norm(e.get("quote", "")):
                self.bad(where, "job description quote not found: %r" % e.get("quote", "")[:60])
        elif t == "answer":
            a = self.answers.get(e.get("turn"))
            if a is None:
                self.bad(where, "no answer in turn %r" % e.get("turn"))
            elif not norm(e.get("quote", "")) or norm(e["quote"]) not in norm(a):
                self.bad(where, "answer quote not found in turn %r: %r" % (e.get("turn"), e.get("quote", "")[:60]))
        else:
            self.bad(where, "unknown evidence type %r" % t)

    def all(self, evs, where):
        for i, e in enumerate(evs or []):
            self.evidence(e, "%s[%d]" % (where, i))

    @staticmethod
    def kinds(evs):
        return set(e.get("type") for e in evs or [])

    # ---- the replies ---------------------------------------------------------------
    def brief(self, b):
        names = set()
        for p in b["projects"]:
            if p["name"] in names:
                self.bad("brief", "duplicate project %s" % p["name"])
            names.add(p["name"])
            for i, c in enumerate(p["claims"]):
                w = "brief.%s.claims[%d]" % (p["name"], i)
                self.all(c["evidence"], w)
                if not any(e["type"] == "resume" and norm(e["quote"]) == norm(c["claim"]) for e in c["evidence"]):
                    self.bad(w, "claim text is not quoted from the resume")
                if c["status"] in ("verified", "contradicted") and not (self.kinds(c["evidence"]) & {"code", "commit", "build"}):
                    self.bad(w, "%s claim without code, history or build evidence" % c["status"])
            for i, s in enumerate(p["statements"]):
                self.all(s["evidence"], "brief.%s.statements[%d]" % (p["name"], i))
                if not s["evidence"]:
                    self.bad("brief.%s.statements[%d]" % (p["name"], i), "statement without evidence")

    def suggestion(self, s, turn):
        self.all(s.get("evidence"), "suggest#%d" % turn)

    def feedback(self, f, turn):
        self.all(f.get("evidence"), "feedback#%d" % turn)

    def notes(self, n):
        for lst in ("verified", "contradicted", "unclear"):
            for i, x in enumerate(n[lst]):
                w = "notes.%s[%d]" % (lst, i)
                self.all(x["evidence"], w)
                if lst != "unclear" and not (self.kinds(x["evidence"]) & {"code", "commit", "build"}):
                    self.bad(w, "no code, history or build evidence")

    def report(self, r):
        self.all(r["evidence"], "report.evidence")
        if r["verdict"] != "Inconclusive" and not r["evidence"]:
            self.bad("report", "verdict %s without evidence" % r["verdict"])
        for i, p in enumerate(r["projects"]):
            w = "report.projects[%d]" % i
            self.all(p["evidence"], w)
            if p["verdict"] != "Inconclusive" and not (self.kinds(p["evidence"]) & {"code", "commit"}):
                self.bad(w, "verdict %s without code or history evidence" % p["verdict"])
        for area, s in r["skills"].items():
            w = "report.skills.%s" % area
            self.all(s["evidence"], w)
            if s["level"] is not None:
                k = self.kinds(s["evidence"])
                if "answer" not in k or not (k & {"code", "commit"}):
                    self.bad(w, "level %s needs a conversation moment and code or history" % s["level"])
        for i, j in enumerate(r["job_fit"]):
            w = "report.job_fit[%d]" % i
            self.all(j["evidence"], w)
            if j["level"] is not None and "answer" not in self.kinds(j["evidence"]):
                self.bad(w, "level %s without a conversation moment" % j["level"])
        for i, h in enumerate(r["heuristics"]):
            for k in ("name", "raw_value", "threshold", "verdict", "source"):
                if str(h.get(k, "")).strip() == "":
                    self.bad("report.heuristics[%d]" % i, "empty %s" % k)


def audit_calls(calls):
    """calls: list of {"method","params","result"} in order, as in the harness transcript.json."""
    start = calls[0]["params"]
    answers, turn = {}, 0
    for c in calls:
        if c["method"] == "asked":
            turn += 1
        elif c["method"] == "record":
            answers[turn] = c["params"]["candidate_answer"]
    a = Audit(start, answers)
    turn = 0
    for c in calls:
        m, res = c["method"], c.get("result")
        if res is None:
            continue
        if m == "start":
            a.brief(res)
        elif m == "suggest":
            a.suggestion(res, turn + 1)
        elif m == "asked":
            turn += 1
        elif m == "record":
            a.feedback(res, turn)
        elif m == "notes":
            a.notes(res)
        elif m == "report":
            a.report(res)
    return a.problems


def main(argv):
    folder = argv[1]
    with open(os.path.join(folder, "transcript.json"), encoding="utf-8") as fh:
        t = json.load(fh)
    calls = t["calls"] if isinstance(t, dict) else t
    problems = audit_calls(calls)
    for p in problems:
        print("PROBLEM", p)
    print("%d problem(s) in %d calls" % (len(problems), len(calls)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))