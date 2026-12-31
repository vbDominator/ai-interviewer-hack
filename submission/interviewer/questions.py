"""The question bank: code-grounded questions, each with a one-line reason and evidence.

Questions are filled in from facts (symbol names, commit subjects, line ranges, flags). Nothing is
sampled and no model writes them, so the same preparation gives the same bank. Every question is
about a project or the job. No question asks about the person.

Questions favour what someone who only read the code, or asked an AI to summarise it, could not
answer well: the story behind a fix, why one line exists, what happens under a new constraint,
which parts git says someone else wrote.
"""
import re

from . import evidence as ev
from .claims import salient
from .sanitize import is_injection_line

DESIGN = re.compile(r"\b(switch|instead|refactor|replace|rewrite|move|redesign|rework|compact|checksum|fsync|cache|"
                    r"index|retry|rollback|limit|split|merge|batch|lock|enum|schema|validate|atomic)", re.I)
FIX = re.compile(r"\b(fix|bug|hang|crash|overflow|leak|race|wrong|broken|fail)", re.I)
GUARD_PY = re.compile(r"^(\s*)if\s+.+:\s*$")
GUARD_C = re.compile(r"^\s*if\s*\(.+\)\s*(\{|return|throw|continue)?")

CONSTRAINTS = (
    # (regex found in code, question stem, reason)
    (re.compile(r"sqlite|sql|cursor|execute\(|jdbc|database", re.I),
     "Suppose two copies of {p} run against the same database at the same time. What could go wrong in {where}, and what would you change first?",
     "Level 4: adapt the project to a new constraint (concurrent writers); the data access is at {where}."),
    (re.compile(r"http\.server|createServer|HttpServer|BaseHTTPRequestHandler|app\.listen|@app\.route", re.I),
     "Suppose {p} had to serve 500 requests a second instead of a few. What in {where} would fail first, and what would you change?",
     "Level 4: adapt the project to a new constraint (load); the request handling is at {where}."),
    (re.compile(r"open\(|fopen|ifstream|ofstream|FileWriter|fs\.(write|append|read)|json\.dump", re.I),
     "Suppose the data file that {p} uses grew to several gigabytes, or two copies wrote to it at once. What in {where} breaks first, and how would you change it?",
     "Level 4: adapt the project to a new constraint (large or shared files); file access is at {where}."),
    (re.compile(r"csv|readlines|split\(|BufferedReader|getline|for line in", re.I),
     "Suppose the input to {p} became a thousand times larger. What in {where} stops working first, and how would you change it?",
     "Level 4: adapt the project to a new constraint (input size); the input is read at {where}."),
)
GENERIC_CONSTRAINT = ("Suppose {p} had to handle a hundred times more data, or a second user at the same time. Which part of {where} would you change first, and what would break?",
                      "Level 4: adapt the project to a new constraint; chosen part is {where}.")

BULK_Q = "Almost all of the code in {p} arrives in one commit ({h} on {day}). How did you develop it before that commit, and where were the earlier versions kept?"
DATES_Q = "The resume dates {p} from {s} to {e}, but the commits run from {fd} to {ld}. What did you work on in each period?"

FOLLOW_UPS = {
    "what": "Name the file or function where that happens, and say what it returns or raises when the input is wrong.",
    "how": "Pick one step you described and say which function in the code does it, and what it receives and returns.",
    "history": "What was the first symptom you noticed, and what did you try before you found the cause?",
    "flag": "Be specific: which functions or files did you write yourself, and what was the hardest part of writing one of them?",
    "design": "Which alternative did you reject, and what would have gone wrong with it in this code?",
    "extend": "Which exact functions or lines would you change first, and which test would you add to be sure it works?",
    "job": "Give one concrete place in the code where you applied that, and say what it does.",
    "guard": "Which input or situation does that line protect against, and where in the tests is it covered?",
}


def one_line(text, n=100):
    t = " ".join(str(text).split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "..."


def safe(text, n=100):
    """Text from the repository or the resume made safe to put in a question; None if it looks like an instruction."""
    if text is None or is_injection_line(text):
        return None
    t = one_line(text, n).replace("`", "'")
    return t if t.strip() else None


def _sym_name(s):
    return s["name"].split("::")[-1]


def main_symbol(f):
    """The symbol to walk through for 'how does it work': an entry point's main function, else the largest."""
    for ep in f.entry_points:
        syms = [s for s in f.symbols if s["path"] == ep and s["kind"] in ("def", "function")]
        pref = [s for s in syms if _sym_name(s) in ("main", "run", "demo", "start", "serve", "handle")]
        pick = (pref or syms)[:1]
        if pick:
            return pick[0]
    syms = [s for s in f.symbols if not f.is_test(s["path"]) and s["kind"] in ("def", "function", "class", "struct")]
    syms = [s for s in syms if s["end"] - s["start"] >= 6] or syms
    return sorted(syms, key=lambda s: (-(s["end"] - s["start"]), s["path"], s["start"]))[0] if syms else None


def guard_line(f, masked):
    """A guard line (an if that rejects or returns early) in the largest source file that has one."""
    for path in sorted(f.source_paths(), key=lambda x: (-len(f.files[x]), x)):
        lines = f.files[path]
        for i, l in enumerate(lines, 1):
            if (path, i) in masked or len(l.strip()) < 14:
                continue
            nxt = lines[i].strip() if i < len(lines) else ""
            if path.endswith(".py"):
                if GUARD_PY.match(l) and re.match(r"(raise|return|continue)\b", nxt):
                    return path, i
            elif GUARD_C.match(l) and (re.search(r"(return|throw|continue)\b", l) or re.match(r"(return|throw|continue)\b", nxt)):
                return path, i
    return None


def constraint(f, masked):
    src = f.source_paths()
    for rx, q, r in CONSTRAINTS:
        for path in sorted(src, key=lambda x: (-len(f.files[x]), x)):
            if f.is_test(path):
                continue
            for i, l in enumerate(f.files[path], 1):
                if (path, i) not in masked and rx.search(l):
                    return q, r, path, i
    return None


def _code_ev(f, repo, path, a, b=None):
    n = len(f.files[path])
    a = max(1, min(a, n))
    b = max(a, min(n, b if b is not None else a + 2))
    return ev.code(repo, path, a, b)


def _where(path, a, b):
    return "%s:%d-%d" % (path, a, b)


def project_slots(p, rank, prep, used_commits):
    """All candidate questions for one project, as dicts with a priority (lower is asked earlier)."""
    f, repo, name = p.facts, p.repo, p.name
    masked = p.masked
    slots = []
    first = rank == 0
    base = 0 if first else 1  # the second project's questions come after the first project's core ones

    def add(key, area, prio, text, reason, evs, kind, level=None, droppable=False, extra=None, must=False):
        d = {"key": "%s:%s" % (name, key), "area": area, "project": name, "prio": prio, "text": one_line(text, 400),
             "reason": one_line(reason, 300), "evidence": evs, "kind": kind, "level": level, "droppable": droppable,
             "must": must}
        if extra:
            d.update(extra)
        slots.append(d)

    # ---- understanding ----------------------------------------------------
    readme = next((x for x in sorted(f.files) if "/" not in x and x.lower().startswith("readme")), None)
    ev1 = [_code_ev(f, repo, readme, 1, 3)] if readme else []
    ep = f.entry_points[0] if f.entry_points else None
    if ep:
        ev1.append(_code_ev(f, repo, ep, 1, 3))
    add("u1", "understanding", 10 if first else 50,
        "In a few sentences, what does %s do, and what problem is it meant to solve?" % name,
        "Level 1: describing the project; compared with the code and README of %s." % repo, ev1, "what", level=1)
    ms = main_symbol(f)
    if ms:
        add("u2", "understanding", 30 if first else 120,
            "Step by step, what happens inside `%s` in %s when it runs, and what does it call next?" % (_sym_name(ms), ms["path"]),
            "Level 2: how it works; `%s` is at %s." % (_sym_name(ms), _where(ms["path"], ms["start"], ms["end"])),[_code_ev(f, repo, ms["path"], ms["start"], min(ms["end"], ms["start"] + 20))], "how", level=2, extra={"symbol": _sym_name(ms)})

    # ---- ownership --------------------------------------------------------
    h = f.history_summary()
    own = []
    if "bulk_commit" in p.flags:
        c = next(c for c in f.commits if c["hash"] == h["biggest_commit"])
        own.append(("bulk", BULK_Q.format(p=name, h=c["hash"][:7], day=c["day"]),
                    "One commit holds %.0f%% of all lines; only the author can say how the code was written before it." % (h["biggest_commit_share"] * 100),
                    [ev.commit(repo, c["hash"])], "flag"))
    if "compressed_history" in p.flags:
        c0, c1 = f.commits[0], f.commits[-1]
        mins = max(1, int((c1["ts"] - c0["ts"]) / 60))
        own.append(("staged", "All %d commits of %s were made within %d minutes on %s. How did you develop it before that, and where were the earlier versions kept?"
                    % (h["commits"], name, mins, c0["day"]),
                    "A history that is all inside one short session is how a staged history looks; only the author can say how the work really went.",
                    [ev.commit(repo, c0["hash"]), ev.commit(repo, c1["hash"])], "flag"))
    if "dates_mismatch" in p.flags and p.rp.dates:
        own.append(("dates", DATES_Q.format(p=name, s=p.rp.dates[0], e=p.rp.dates[1], fd=h["first_day"], ld=h["last_day"]),
                    "The resume dates and the commit dates differ.",
                    [ev.commit(repo, f.commits[0]["hash"]), ev.commit(repo, f.commits[-1]["hash"])], "flag"))
    if "multi_author" in p.flags and p.candidate:
        pick = None
        for path in sorted(f.blame, key=lambda x: (-len(f.files[x]), x)):
            per = f.blame[path]
            mine = per.get(p.candidate, 0)
            if mine < sum(per.values()) * 0.5:
                syms = [s for s in f.symbols if s["path"] == path and s["kind"] in ("def", "function", "class")
                        and f.blame_lines.get(path) and f.blame_lines[path][s["start"] - 1][0] != p.candidate]
                if syms:
                    pick = (path, syms[0])
                    break
        if pick:
            path, s = pick
            own.append(("multi", "Git shows that %d people committed to %s and that most of %s was written by someone else. Explain how `%s` there works and how it fits with the part you wrote."
                        % (len(h["authors"]), name, path, _sym_name(s)),
                        "Several authors; `%s` at %s was not written by the candidate according to git blame." % (_sym_name(s),  _where(path, s["start"], s["end"])),
                        [_code_ev(f, repo, path, s["start"], min(s["end"], s["start"] + 15))], "flag"))
    if "author_unmatched" in p.flags:
        auth = ", ".join(sorted(h["authors"])[:3])
        own.append(("unmatched", "The git history of %s shows commits by %s. Which parts did you write yourself, and which parts did other people write?" % (name, safe(auth, 80) or "other accounts"),
                    "The git author name does not match the resume, so ownership has to come from the conversation.",
                    [ev.commit(repo, f.commits[0]["hash"])], "flag"))
    for c in p.claims:
        if c["status"] == "contradicted":
            claim = safe(c["claim"], 110)
            if claim:
                own.append(("claim%d" % p.claims.index(c), "The resume says: \"%s\" Where in the code does that happen, and how does it work?" % claim,
                        "The code or history contradicts this claim (%s)." % one_line(c["note"], 120),
                        [e for e in c["evidence"] if e["type"] != "resume"][:3] or [ev.commit(repo, f.commits[-1]["hash"])], "flag",
                        {"claim": c["claim"], "claim_terms": list(salient(c["claim"]))}))
                break
    for i, tup in enumerate(own[:3]):
        k, text, reason, evs, kind = tup[:5]
        add("o_" + k, "ownership", (20 if first else 40) + i * 25, text, reason, evs, kind, droppable=False, must=True,
            extra=tup[5] if len(tup) > 5 else None)
    # story behind a fix: hard to get from the code alone
    fixes = [c for c in f.commits if FIX.search(c["subject"]) and not is_injection_line(c["subject"])
             and any(x[0] in f.files and x[0] in set(f.source_paths()) for x in c["files"]) and c["hash"] not in used_commits
             and (p.candidate is None or c["author"] == p.candidate)]
    if fixes:
        c = fixes[len(fixes) // 2] if len(fixes) > 2 else fixes[0]
        used_commits.add(c["hash"])
        srcset = set(f.source_paths())
        src_files = [x[0] for x in c["files"] if x[0] in srcset]
        sub = safe(c["subject"], 80)
        if sub:
            add("o_fix", "ownership", 22 if first else 42,
                "Your commit %s (\"%s\") changed %s. What was going wrong before that commit, and how did you find the cause?" % (c["hash"][:7], sub, src_files[0] if src_files else "the code"),
                "The story behind a fix is hard to get from the code; compare with commit %s." % c["hash"][:7],
                [ev.commit(repo, c["hash"])], "history", droppable=bool(own))
    if not own and not fixes:
        c = f.commits[0]
        sub = safe(c["subject"], 80)
        add("o_first", "ownership", 22 if first else 42,
            "Your first commit is \"%s\" (%s). What did you build next, and why in that order?" % (sub or "the first commit", c["day"]),
            "The order of work in a real project can be compared with the history.", [ev.commit(repo, c["hash"])], "history")
    g = guard_line(f, masked)
    if g:
        path, i = g
        add("o_guard", "ownership", 85 if first else 95,
            "What would break if the check at %s line %d (`%s`) were removed, and which test would notice?" % (path, i,one_line(f.files[path][i - 1].strip(), 70).replace("`", "'")),
            "A line-level question is hard to answer from a summary of the code; line is at %s:%d." % (path, i),
            [_code_ev(f, repo, path, i, i + 2)], "guard", droppable=True)
    # Choose a behavioral branch, excluding the conventional entry-point
    # guard, which would make a weak challenge.
    skipped = set(masked)
    challenge_at = g
    while challenge_at and "__main__" in f.files[challenge_at[0]][challenge_at[1] - 1]:
        skipped.add(challenge_at)
        challenge_at = guard_line(f, skipped)
    if challenge_at:
        path, i = challenge_at
        guard = safe(f.files[path][i - 1].strip(), 90) if challenge_at else None
        if guard:
            owner = next((s for s in f.symbols if s["path"] == path and s["start"] <= i <= s["end"]), None)
            context = _sym_name(owner) if owner else path
            add("u_path", "understanding", 150 if first else 160,
                "Code-path challenge in `%s`: suppose the condition at %s line %d (`%s`) is false. Which branch runs next, what result or error follows, and how would you test that case?" %
                (context, path, i, guard),
                "Predict a branch from the committed code at %s:%d, then identify a test." % (path, i),
                [_code_ev(f, repo, path, max(1, i - 2), min(len(f.files[path]), i + 5))],
                "guard", level=2, droppable=True,
                extra={"challenge": {"path": path, "line": i, "condition": guard}})

    # ---- design reasoning -------------------------------------------------
    srcset = set(f.source_paths())
    dec = [c for c in f.commits if DESIGN.search(c["subject"]) and not is_injection_line(c["subject"]) and c["hash"] not in used_commits
           and any(x[0] in srcset for x in c["files"])]
    if len(f.commits) > 1:
        dec = [c for c in dec if c is not f.commits[0]]
    if dec:
        c = dec[0]
        used_commits.add(c["hash"])
        src_files = [x[0] for x in c["files"] if x[0] in srcset]
        sub = safe(c["subject"], 80)
        add("d1", "design_reasoning", 60 if first else 110,
            "Commit %s (\"%s\") changed the approach in %s. Which alternatives did you consider, and why did you choose this one?" % (c["hash"][:7], sub or "a change", src_files[0] if src_files else "the code"),
            "Level 3: why a trade-off was made; the decision is visible in commit %s." % c["hash"][:7],
            [ev.commit(repo, c["hash"])], "design", level=3)
    else:
        files = [x for x in sorted(f.source_paths(), key=lambda x: (-len(f.files[x]), x))[:3]]
        if len(files) >= 2:
            add("d1", "design_reasoning", 60 if first else 110,
                "Why is %s split into %s? What trade-off does that split make, and what would a different split cost?" % (name, ", ".join(files)),
                "Level 3: why a trade-off was made; the structure is visible in these files.",
                [_code_ev(f, repo, x, 1, 3) for x in files], "design", level=3)
    cs = constraint(f, masked)
    if cs:
        q, r, path, i = cs
        where = _where(path, max(1, i - 2), min(len(f.files[path]), i + 8))
    else:
        q, r = GENERIC_CONSTRAINT
        m_ = main_symbol(f)
        path, i = (m_["path"], m_["start"]) if m_ else (None, None)
        where = _where(path, i, m_["end"]) if m_ else repo
    if path:
        add("d2", "design_reasoning", 90 if first else 130, q.format(p=name, where=where), r.format(where=where),
            [_code_ev(f, repo, path, max(1, i - 2), i + 8)], "extend", level=4)

    # ---- job fit ----------------------------------------------------------
    return slots


def job_slots(prep, used):
    """Job-fit questions: the best-covered requirements first, then requirements the code does not show."""
    out = []
    real = [p for p in prep["projects"] if p.facts is not None]
    reqs = prep["jd"]["requirements"]
    if not real or not reqs:
        return out
    scored = []
    for q in reqs:
        best, bp, bs = -1.0, None, None
        for p in real:
            s = next((x for x in p.req_scores if x["req"] is q), None)
            if s and s["score"] > best:
                best, bp, bs = s["score"], p, s
        scored.append((q, best, bp, bs if bp else None))
    must = [x for x in scored if x[0]["priority"] == "must"]
    matched = sorted([x for x in must if x[1] >= 0.5 and x[3] and x[3]["evidence"]], key=lambda x: (-x[1], x[0]["line"]))
    unmet = sorted([x for x in scored if x[1] < 0.5], key=lambda x: (x[0]["priority"] != "must", x[0]["line"]))
    if matched:
        q, sc, p, s = matched[0]
        e0 = s["evidence"][0]
        where = _where(e0["path"], e0["start_line"], e0["end_line"])
        topic = safe(q["topic"], 60)
        out.append({"key": "job:%s" % q["topic"], "area": "job_fit", "project": p.name, "prio": 70, "kind": "job", "level": None,
                    "text": "The job asks for %s. Where in %s do you use it (for example around %s), and what would you do differently in a real setting?" % (topic, p.name, where),
                    "reason": "Job fit for \"%s\": the code touches it at %s." % (topic, where),
                    "evidence": [ev.job_description(q["text"])] + s["evidence"][:2], "droppable": False, "requirement": q["text"]})
    if unmet:
        q, sc, p, s = unmet[0]
        topic = safe(q["topic"], 60)
        txt = safe(q["text"], 140)
        if topic and txt:
            out.append({"key": "job:%s" % q["topic"], "area": "job_fit", "project": real[0].name, "prio": 100, "kind": "job", "level":None,
                        "text": "The job asks for %s (\"%s\"). Your projects show little of it in code. Describe the closest thing you have done and how it works." % (topic, txt),
                        "reason": "The code of the projects barely touches \"%s\" (best key-word coverage %.0f%%)." % (topic, max(sc, 0) * 100),
                        "evidence": [ev.job_description(q["text"])], "droppable": False, "requirement": q["text"]})
    extra = [x for x in matched[1:2]]
    for q, sc, p, s in extra:
        e0 = s["evidence"][0]
        where = _where(e0["path"], e0["start_line"], e0["end_line"])
        out.append({"key": "job:%s" % q["topic"], "area": "job_fit", "project": p.name, "prio": 140, "kind": "job", "level": None,
                    "text": "The job also asks for %s. Show where %s does this (for example around %s) and what would go wrong without it." % (safe(q["topic"], 60), p.name, where),
                    "reason": "Job fit for \"%s\": the code touches it at %s." % (q["topic"], where),
                    "evidence": [ev.job_description(q["text"])] + s["evidence"][:2], "droppable": True, "requirement": q["text"]})
    return out


def fallback_slots(prep):
    """Questions when no repository could be matched: only the resume and the job description exist."""
    out = []
    for i, p in enumerate(prep["all_projects"][:2]):
        out.append({"key": "fb:%s" % p.name, "area": "understanding", "project": p.name, "prio": 10 + i * 40, "kind": "what", "level": 1,
                    "text": "In a few sentences, what does %s do, and which part of it did you build?" % (safe(p.name, 60) or "your project"),
                    "reason": "No repository was supplied, so the only source is the resume.",
                    "evidence": [ev.resume(p.rp.title)], "droppable": False})
    return out


def build_bank(prep):
    bank, used = [], set()
    real = [p for p in prep["projects"] if p.facts is not None]
    for rank, p in enumerate(real):
        bank.extend(project_slots(p, rank, prep, used))
    bank.extend(job_slots(prep, used))
    if not real:
        bank.extend(fallback_slots(prep))
    for s in bank:
        s["evidence"] = prep["checker"].clean(s["evidence"])
    return sorted(bank, key=lambda s: (s["prio"], s["key"]))