"""Evidence objects (builders) and a checker that confirms each one points at something real.

Every reply the system returns passes through Checker.clean(): evidence that cannot be confirmed
against the repositories, the resume, the job description, the build results or the answers is
dropped before it leaves the system.
"""
import json

from .util import norm


def code(repo, path, start, end):
    return {"type": "code", "repo": repo, "path": path, "start_line": int(start), "end_line": int(end)}


def commit(repo, sha):
    return {"type": "commit", "repo": repo, "commit": sha}


def build(repo, quote=None):
    ev = {"type": "build", "repo": repo}
    if quote:
        ev["quote"] = quote
    return ev


def answer(turn, quote):
    return {"type": "answer", "turn": int(turn), "quote": quote}


def resume(quote):
    return {"type": "resume", "quote": quote}


def job_description(quote):
    return {"type": "job_description", "quote": quote}


def key(ev):
    return json.dumps(ev, sort_keys=True)


class Checker(object):
    def __init__(self, repos, resume_text, jd_text, builds, answers=None):
        """repos: {name: RepoFacts}; builds: {name: {"log": text, "run": text or ""}}; answers: {turn: text}."""
        self.repos = repos
        self.resume = norm(resume_text)
        self.jd = norm(jd_text)
        self.builds = {k: (norm(v.get("log", "")), norm(v.get("run") or "")) for k, v in builds.items()}
        self.commits = {n: set(c["hash"] for c in r.commits) for n, r in repos.items()}
        self.answers = answers if answers is not None else {}

    def valid(self, ev):
        t = ev.get("type")
        if t == "code":
            r = self.repos.get(ev.get("repo"))
            if r is None or ev.get("path") not in r.files:
                return False
            n = len(r.files[ev["path"]])
            s, e = ev.get("start_line"), ev.get("end_line")
            return isinstance(s, int) and isinstance(e, int) and 1 <= s <= e <= n
        if t == "commit":
            c = ev.get("commit") or ""
            hs = self.commits.get(ev.get("repo"))
            return bool(hs) and len(c) >= 7 and any(h.startswith(c) for h in hs)
        if t == "build":
            b = self.builds.get(ev.get("repo"))
            if b is None:
                return False
            q = ev.get("quote")
            return q is None or (bool(norm(q)) and (norm(q) in b[0] or norm(q) in b[1]))
        if t == "resume":
            return bool(norm(ev.get("quote", ""))) and norm(ev["quote"]) in self.resume
        if t == "job_description":
            return bool(norm(ev.get("quote", ""))) and norm(ev["quote"]) in self.jd
        if t == "answer":
            a = self.answers.get(ev.get("turn"))
            return a is not None and bool(norm(ev.get("quote", ""))) and norm(ev["quote"]) in norm(a)
        return False

    def clean(self, evs):
        seen, out = set(), []
        for ev in evs or []:
            k = key(ev)
            if k in seen:
                continue
            seen.add(k)
            if self.valid(ev):
                out.append(ev)
        return out