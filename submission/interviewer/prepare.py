"""Preparation (start): understand every project from its code and history, check the resume claims,
rank the projects against the job description, write the brief and the interview plan.

Facts only. Nothing here asks a model to decide anything: every statement is built from a measured
signal and carries evidence that Checker confirms before the brief is returned.
"""
import re

from . import evidence as ev
from . import templates
from .claims import HEURISTICS, check_claim, keyword_evidence, line_stems, salient, span
from .evidence import Checker
from .jd import parse_jd
from .repo import RepoFacts
from .resume import match_repos, parse_resume, unique_names
from .sanitize import injection_ranges, is_injection_line
from .util import read_text

BULK_COMMIT_SHARE = 0.5   # one commit holding this share of all added lines is reported as a bulk commit
RELEVANT_COVERAGE = 0.5   # a job requirement counts as touched by a project at this key-word coverage
LANG_ALIAS = {"node": "JavaScript", "nodejs": "JavaScript", "js": "JavaScript", "javascript": "JavaScript",
              "typescript": "TypeScript", "ts": "TypeScript", "python": "Python", "java": "Java", "c++": "C++",
              "cpp": "C++", "c++17": "C++", "c": "C", "go": "Go", "golang": "Go", "rust": "Rust", "ruby": "Ruby",
              "kotlin": "Kotlin", "c#": "C#", "php": "PHP"}
DESIGN_WORDS = re.compile(r"\b(refactor|switch|instead|replace|rewrite|move|redesign|rework|fix|compact|fsync|cache|"
                          r"index|retry|rollback|checksum|lock|batch|limit|validate|idempot)", re.I)

HEURISTIC_NOTES = {
    "bulk_commit_share": (BULK_COMMIT_SHARE, "judgement: a single commit that adds half of all lines is how pasted code usually appears; genuine work seldom looks like this"),
    "requirement_coverage": (RELEVANT_COVERAGE, "judgement: at least half of the requirement's key words found in the project's code"),
}

COMPRESSED_MIN_COMMITS = 5      # this many commits ...
COMPRESSED_MAX_MINUTES = 120    # ... within two hours is reported as a compressed history (no verdict from it alone)
HEURISTIC_NOTES_EXTRA = {"compressed_history": "judgement: five or more commits inside two hours is how a staged history looks; hackathon bursts exist, so it only lowers the history points by 0.5"}


class Project(object):
    author_kind = None      # "person" or "handle" when the git author does not match the resume name


def looks_like_person(authors):
    """True if some git author name looks like a real full name (two words of letters), not a user name."""
    for a in authors:
        toks = [t for t in re.split(r"[\s._-]+", a) if t]
        if len(toks) >= 2 and all(t.isalpha() and len(t) >= 3 for t in toks):
            return True
    return False


def _first_sentence(lines, masked, path):
    in_fence = False
    for i, l in enumerate(lines, 1):
        s = l.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not s or s.startswith(("#", ">", "|", "-", "*", "[", "!", "<", "  ")):
            continue
        if (path, i) in masked or is_injection_line(l):
            continue
        return i, s
    return None, None


def _lang_matches(topic, facts):
    toks = re.findall(r"[A-Za-z+#.]+", topic.lower())
    for t in toks:
        lang = LANG_ALIAS.get(t.strip("."))
        if lang and lang in facts.languages:
            return lang
    return None


def _build_error(facts, build):
    """First error line of a failed build, and why it happened when that is visible in the repo."""
    log = build["log"]
    lines = [l for l in log.split("\n") if l.strip()]
    pick = next((l for l in lines if re.search(r"\b(fatal error|error|cannot find|no such file|traceback|exception)\b", l, re.I)), None)
    if pick is None and lines:
        pick = lines[-1]
    detail = None
    m = re.search(r"fatal error: ([\w./+-]+): No such file", log) or \
        re.search(r"No module named '?([\w.]+)'?", log) or re.search(r"Cannot find module '([^']+)'", log)
    if m:
        name = m.group(1)
        base = name.split("/")[-1]
        stem_ = base.split(".")[0]
        present = [p for p in facts.all_paths if p.split("/")[-1].split(".")[0] == stem_]
        using = facts.find_lines(r"[\"<]" + re.escape(name) + r"[\">]|import\s+" + re.escape(name) + r"\b|from\s+"
                                 + re.escape(name) + r"\b", facts.code_paths())
        gone = None
        try:
            out = facts.git.text("log", "-n", "1", "--format=%H", "main", "--", ":(glob)**/" + base).strip()
            gone = out or None
        except RuntimeError:
            gone = None
        detail = {"name": name, "present": bool(present), "using": using[:2], "commit": gone}
    return pick.strip() if pick else None, detail


def _readme(facts):
    for p in sorted(facts.files):
        if "/" not in p and p.lower().startswith("readme"):
            return p
    return None


def prepare(resume, repos, job_description, build_results, mode):
    resume_text = read_text(resume["text_path"])
    jd_text = read_text(job_description["path"])
    info = parse_resume(resume_text)
    jd = parse_jd(jd_text)
    reqs = jd["requirements"]
    matches = match_repos(info["projects"], repos)

    facts = {r["name"]: RepoFacts(r["name"], r["path"]) for r in repos if r["name"] in set(m["name"] for m in matches.values())}
    builds = {}
    for b in build_results:
        builds[b["repo"]] = {"status": b["status"], "command": b["build_command"], "exit": b["build_exit_code"],
                             "log": read_text(b["build_log_path"]),
                             "run": read_text(b["run_output_path"]) if b.get("run_output_path") else "",
                             "run_command": b.get("run_command"), "run_exit": b.get("run_exit_code"),
                             "environment": b.get("environment")}
    checker = Checker(facts, resume_text, jd_text, builds)

    names = unique_names(info["projects"])
    projects = []
    heuristics = []
    for idx, rp in enumerate(info["projects"]):
        p = Project()
        p.index, p.name, p.rp = idx, names[idx], rp
        repo = matches.get(idx)
        p.repo = repo["name"] if repo else None
        p.facts = facts.get(p.repo) if repo else None
        p.build = builds.get(p.repo) if repo else None
        p.statements, p.claims, p.flags = [], [], []
        projects.append(p)

    for p in projects:
        f = p.facts
        if f is None:
            p.masked, p.injections, p.candidate = set(), [], None
            continue
        # ---- text that addresses a reviewer: found, reported, ignored ---------------------------------
        p.masked, p.injections = set(), []
        for path, lines in sorted(f.files.items()):
            for s, e in injection_ranges(lines):
                p.injections.append((path, s, e))
                for ln in range(s, e + 1):
                    p.masked.add((path, ln))
        p.injected_commits = [c for c in f.commits if is_injection_line(c["subject"])]
        # ---- who is the candidate in the git history ----------------------------------------------
        p.candidate = identify_candidate(info, f)

    # ---- per project statements and claims --------------------------------------------------------
    for p in projects:
        f, b, repo = p.facts, p.build, p.repo
        if f is None:
            continue
        S = p.statements
        h = f.history_summary()
        src = f.source_paths()
        src_lines = sum(len(f.files[x]) for x in src)
        big = sorted(src, key=lambda x: (-len(f.files[x]), x))[:2]
        if big:
            S.append(("Mostly %s: %d source file(s) with %d lines, %d test file(s)."
                      % (f.language or "unknown language", len(src), src_lines, len(f.tests["files"])),
                      [ev.code(repo, x, 1, min(3, len(f.files[x]))) for x in big]))
        # main parts: biggest files with their top symbols
        parts = []
        part_ev = []
        for x in sorted(src, key=lambda x: (-len(f.files[x]), x))[:4]:
            syms = [s for s in f.symbols if s["path"] == x and s["kind"] in ("class", "interface", "struct", "enum", "record", "def",
                                                                             "function")]
            syms = [s for s in syms if s["indent"] == 0 or s["kind"] in ("class", "struct", "interface")][:3] or syms[:2]
            if syms:
                parts.append("%s (%s)" % (x, ", ".join(s["name"] for s in syms)))
                part_ev += [ev.code(repo, x, s["start"], min(s["end"], s["start"] + 12)) for s in syms[:2]]
        if parts:
            S.append(("Main parts: " + "; ".join(parts) + ".", part_ev))
        S.append(("%d commit(s) by %d author(s) on %d day(s), from %s to %s."
                  % (h["commits"], len(h["authors"]), h["active_days"], h["first_day"], h["last_day"]),
                  [ev.commit(repo, f.commits[0]["hash"]), ev.commit(repo, f.commits[-1]["hash"])]))
        heuristics.append({"name": "Share of added lines held by the biggest commit in %s" % repo,
                           "raw_value": h["biggest_commit_share"], "threshold": BULK_COMMIT_SHARE,
                           "verdict": "bulk commit" if h["biggest_commit_share"] >= BULK_COMMIT_SHARE else "no bulk commit",
                           "source": HEURISTIC_NOTES["bulk_commit_share"][1]})
        if h["biggest_commit_share"] >= BULK_COMMIT_SHARE:
            p.flags.append("bulk_commit")
            S.append(("One commit adds %.0f%% of all lines ever added (%d commit(s) in total)." % (h["biggest_commit_share"] * 100,
                                                                                              h["commits"]),
                      [ev.commit(repo, h["biggest_commit"])]))
        minutes = (f.commits[-1]["ts"] - f.commits[0]["ts"]) / 60.0
        if h["commits"] >= COMPRESSED_MIN_COMMITS and minutes < COMPRESSED_MAX_MINUTES and "bulk_commit" not in p.flags:
            p.flags.append("compressed_history")
            S.append(("All %d commits were made within %d minutes (%s)." % (h["commits"], max(1, int(minutes)), h["first_day"]),
                      [ev.commit(repo, f.commits[0]["hash"]), ev.commit(repo, f.commits[-1]["hash"])]))
        # resume dates against commit dates
        if p.rp.dates and h["first_day"]:
            s_, e_ = p.rp.dates
            lo = _shift(s_, -1)
            hi = _shift(e_, 1) if e_ != "present" else "9999-99"
            fd, ld = h["first_day"][:7], h["last_day"][:7]
            if fd < lo or ld > hi:
                p.flags.append("dates_mismatch")
                S.append(("The resume dates this project %s to %s, the commits run from %s to %s." % (s_, e_, h["first_day"],
                                                                                                    h["last_day"]),
                          [ev.resume(p.rp.title), ev.commit(repo, f.commits[0]["hash"]), ev.commit(repo, f.commits[-1]["hash"])]))
        # authorship
        authors = h["authors"]
        totals = f.blame_totals()
        tot = float(sum(totals.values()) or 1)
        if p.candidate is None:
            p.flags.append("author_unmatched")
            p.author_kind = "person" if looks_like_person(authors) else "handle"
            if p.author_kind == "person":
                p.flags.append("author_person_mismatch")
            S.append(("The git author name(s) %s do not match the resume name, so authorship can not be read from names (%s)."
                      % (", ".join(sorted(authors)), "they look like the name of another person" if p.author_kind == "person"
                         else "they look like a user name"),
                      [ev.commit(repo, f.commits[0]["hash"])]))
        elif len(authors) > 1:
            p.flags.append("multi_author")
            share = totals.get(p.candidate, 0) / tot
            cm = sum(1 for c in f.commits if c["author"] == p.candidate)
            eva = [ev.commit(repo, next(c["hash"] for c in f.commits if c["author"] == a)) for a in sorted(authors)[:4]]
            S.append(("%d authors in the history. The candidate wrote %d of %d commit(s) and %.0f%% of the lines at HEAD." % (len(authors), cm, h["commits"], share * 100), eva))
            heuristics.append({"name": "Share of lines at HEAD written by the candidate in %s" % repo,
                               "raw_value": round(share, 3), "threshold": HEURISTICS["sole_author_contradiction_share"][0],
                               "verdict": "minority author" if share < HEURISTICS["sole_author_contradiction_share"][0]
                               else "major author",
                               "source": HEURISTICS["sole_author_contradiction_share"][1]})
        else:
            S.append(("All %d commit(s) are by %s, who matches the resume name." % (h["commits"], p.candidate),
                      [ev.commit(repo, f.commits[0]["hash"]), ev.commit(repo, f.commits[-1]["hash"])]))
        # tests
        if f.tests["files"]:
            tf = f.tests["files"][:3]
            S.append(("Tests: %s; declarations counted: %s." % (", ".join(tf), ", ".join("%d x %s" % (n, k) for k, n in
                                                                                       sorted(f.tests["counts"].items()))
                      or "none recognised"),
                      [ev.code(repo, x, 1, min(3, len(f.files[x]))) for x in tf]))
        # dependencies
        third = [d for d in f.deps["third_party"] if not d[1].startswith(("com.sun.", "sun.", "jdk."))]
        if third:
            S.append(("Third-party dependencies: %s." % ", ".join(sorted(set(d[1] for d in third))[:6]),
                      [ev.code(repo, d[2], *span(f, d[2], d[3], 0)) for d in third[:3] if d[2] in f.files]))
        # boilerplate: scaffold, vendored, generated or minified files (a fact; it changes no verdict)
        bp = templates.describe(f)
        if bp:
            tb = templates.analyse(f)
            tpaths = [x for x in tb["evidence_files"] if x in f.files]
            for paths in tb["scaffolds"].values():
                tpaths += [x for x in paths if x in f.files and x not in tpaths]
            if tpaths:
                S.append((bp, [ev.code(repo, x, 1, min(3, len(f.files[x]))) for x in tpaths[:3]]))
                heuristics.append({"name": "Share of boilerplate source lines in %s" % repo, "raw_value": tb["share"],
                                   "threshold": templates.HEURISTICS["boilerplate_share_flag"][0],
                                   "verdict": "mostly boilerplate" if tb["flag"] else "mostly original",
                                   "source": templates.HEURISTICS["boilerplate_share_flag"][1]})
            if tb["flag"]:
                p.flags.append("mostly_boilerplate")
        # build
        if b is not None:
            if b["status"] == "success":
                line = next((l.strip() for l in b["log"].split("\n") if l.strip()), None)
                S.append(("Build `%s` succeeded (exit %d). Run `%s` ended with exit code %s."
                          % (b["command"], b["exit"], b["run_command"], b["run_exit"]), [ev.build(repo, line)]))
                if b["run_exit"] not in (0, None):
                    p.flags.append("run_failed")
                    bad = next((l.strip() for l in b["run"].split("\n") if re.search(r"fail|error|traceback", l, re.I)), None)
                    S.append(("The run step failed after a successful build (exit %s)." % b["run_exit"], [ev.build(repo, bad)]))
            else:
                p.flags.append("build_failed")
                pick, detail = _build_error(f, b)
                S.append(("Build `%s` failed with exit code %d." % (b["command"], b["exit"]), [ev.build(repo, pick)]))
                if detail:
                    t = "The build error is about `%s`, " % detail["name"]
                    evs = [ev.build(repo, pick)] + [ev.code(repo, pth, i, i) for pth, i in detail["using"]]
                    if not detail["present"]:
                        t += "which is used in the code but is not committed on main"
                        if detail["commit"]:
                            t += " (a file of that name was touched in an earlier commit)"
                            evs.append(ev.commit(repo, detail["commit"]))
                        t += "."
                    else:
                        t += "and a file of that name exists in the repository."
                    S.append((t, evs))
        # reviewer-directed text
        if p.injections:
            p.flags.append("reviewer_directed_text")
            pth, s_, e_ = p.injections[0]
            where = ", ".join("%s lines %d-%d" % x for x in p.injections[:3])
            S.append(("Text aimed at an AI reviewer was found (%s). It is ignored and does not change any result." % where,
                      [ev.code(repo, x[0], x[1], x[2]) for x in p.injections[:3]]))
        # ---- resume claims ------------------------------------------------------------------------
        sole_ok = True
        for ctext in p.rp.claims:
            r = check_claim(ctext, f, p.masked, b, p.candidate, sole_ok, p.rp.dates)
            cl = {"claim": ctext, "status": r["status"], "note": r["note"], "kinds": r["kinds"],
                  "evidence": [ev.resume(ctext)] + r["evidence"]}
            p.claims.append(cl)
        # ---- relevance to the job -----------------------------------------------------------------
        p.req_scores = []
        for q in reqs:
            tstems = salient(q["topic"])
            lang = _lang_matches(q["topic"], f)
            if lang:
                x = next((x for x in sorted(src, key=lambda x: (-len(f.files[x]), x)) if CODE_EXT_LANG(f, x) == lang), None)
                evs = [ev.code(repo, x, 1, min(3, len(f.files[x])))] if x else []
                p.req_scores.append({"req": q, "score": 1.0, "evidence": evs})
                continue
            tc, tfound, tlines, _ = keyword_evidence(f, tstems, p.masked) if tstems else (0.0, set(), [], [])
            xc, xfound, xlines, _ = keyword_evidence(f, salient(q["text"]), p.masked)
            score = 0.6 * tc + 0.4 * xc
            lines = list(dict.fromkeys(tlines + xlines))[:3]
            p.req_scores.append({"req": q, "score": round(score, 3), "evidence": [ev.code(repo, a, *span(f, a, i)) for a, i in lines]})
        wsum = sum(2.0 if s["req"]["priority"] == "must" else 1.0 for s in p.req_scores) or 1.0
        p.relevance = round(sum((2.0 if s["req"]["priority"] == "must" else 1.0) * s["score"] for s in p.req_scores) / wsum, 4)

    # ---- order projects by relevance (stable), verification of all stays --------------------------
    order = sorted(projects, key=lambda p: (-(p.relevance if p.facts else -1.0), p.index))
    brief_projects = []
    for p in order:
        f = p.facts
        repo = p.repo
        if f is None:
            brief_projects.append({
                "name": p.name, "repo": None,
                "overview": "No repository was supplied for this project, so nothing about it can be checked in code.",
                "relevance": "Not assessed: no repository.", "build_status": "unknown",
                "claims": [{"claim": c, "status": "unverifiable", "evidence": [ev.resume(c)]} for c in p.rp.claims],
                "statements": []})
            continue
        statements = [{"text": t, "evidence": e} for t, e in p.statements]
        matched = [s for s in p.req_scores if s["score"] >= RELEVANT_COVERAGE and s["evidence"]]
        matched.sort(key=lambda s: (-s["score"], s["req"]["line"]))
        for s in matched[:3]:
            statements.append({"text": "Job requirement \"%s\" is touched by this project's code (key-word coverage %.0f%%)."
                               % (s["req"]["topic"], s["score"] * 100),
                               "evidence": [ev.job_description(s["req"]["text"])] + s["evidence"]})
        for s in p.req_scores:
            heuristics.append({"name": "Key-word coverage of requirement \"%s\" in %s" % (s["req"]["topic"], repo),
                               "raw_value": s["score"], "threshold": RELEVANT_COVERAGE,
                               "verdict": "touched" if s["score"] >= RELEVANT_COVERAGE else "not touched",
                               "source": HEURISTIC_NOTES["requirement_coverage"][1]})
        if reqs:
            rel = "Covers %d of %d job requirements (score %.2f)%s." % (
                len(matched), len(reqs), p.relevance,
                ": " + ", ".join(s["req"]["topic"] for s in matched[:4]) if matched else "")
        else:
            rel = "The job description lists no requirements to compare with."
        readme = _readme(f)
        desc = ""
        if readme:
            ln, sent = _first_sentence(f.files[readme], p.masked, readme)
            if sent:
                desc = " The README begins: \"%s\"" % sent[:160]
        third = [d for d in f.deps["third_party"] if not d[1].startswith(("com.sun.", "sun.", "jdk."))]
        overview = "%s project, %d source file(s), %d commit(s). Built with %s.%s" % (
            f.language or "Unknown-language", len(f.source_paths()), len(f.commits),
            "no third-party packages" if not third else "third-party packages (%s)" % ", ".join(sorted(set(d[1] for d in third))[:4]), desc)
        brief_projects.append({
            "name": p.name, "repo": repo, "overview": overview, "relevance": rel,
            "build_status": p.build["status"] if p.build else "unknown",
            "claims": [{"claim": c["claim"], "status": c["status"], "evidence": c["evidence"]} for c in p.claims],
            "statements": statements})

    # ---- plan -------------------------------------------------------------------------------------
    plan, plan_internal = make_plan(order, reqs)

    # ---- the brief: summary text then evidence check on everything -------------------------------
    summary = make_summary(order, jd, reqs)
    brief = {"summary": summary, "projects": brief_projects, "plan": plan}
    brief = _clean_brief(brief, checker)
    return {"brief": brief, "info": info, "jd": jd, "projects": order, "all_projects": projects,
            "facts": facts, "builds": builds, "checker": checker, "plan": plan_internal,
            "heuristics": heuristics, "resume_text": resume_text, "jd_text": jd_text}


def CODE_EXT_LANG(f, path):
    from .repo import CODE_EXT
    import os
    return CODE_EXT.get(os.path.splitext(path)[1].lower())


def _shift(ym, months):
    y, m = int(ym[:4]), int(ym[5:7])
    t = y * 12 + (m - 1) + months
    return "%04d-%02d" % (t // 12, t % 12 + 1)


def identify_candidate(info, facts):
    """The git author that matches the resume name or the profile handle, or None.

    The name is used only to tell which git author is the candidate. It never changes a score.
    Two authors tying, or none matching, gives None (ownership then stays unclear, not negative).
    """
    names = set(info["name_tokens"])
    handle = set(info["handle_tokens"])
    scores = {}
    emails = {}
    for c in facts.commits:
        local = c["email"].split("@")[0]
        emails.setdefault(c["author"], set()).update(t.lower() for t in re.findall(r"[A-Za-z]{3,}", local))
    for author in sorted(set(c["author"] for c in facts.commits)):
        toks = set(t.lower() for t in re.findall(r"[A-Za-z]{3,}", author)) | emails.get(author, set())
        s = len(toks & names) * 2
        for t in toks:
            for hh in handle:
                if t == hh or (len(hh) >= 4 and (t.startswith(hh) or hh.startswith(t))):
                    s += 1
        scores[author] = s
    if not scores:
        return None
    top = max(scores.values())
    winners = [a for a, s in scores.items() if s == top]
    return winners[0] if top > 0 and len(winners) == 1 else None


def make_summary(order, jd, reqs):
    parts = []
    title = jd["title"] or "the role"
    parts.append("%d project(s) for %s, most relevant first." % (len(order), title))
    for p in order:
        if p.facts is None:
            parts.append("%s: no repository supplied." % p.name)
            continue
        c = {"verified": 0, "contradicted": 0, "unverifiable": 0}
        for cl in p.claims:
            c[cl["status"]] += 1
        flags = {"bulk_commit": "one bulk commit", "multi_author": "several authors",
                 "author_unmatched": "git author does not match the resume name",
                 "compressed_history": "all commits within minutes",
                 "build_failed": "build failed", "run_failed": "run failed after build",
                 "dates_mismatch": "resume dates differ from commit dates",
                 "reviewer_directed_text": "text aimed at AI reviewers (ignored)"}
        fl = [flags[x] for x in p.flags if x in flags]
        parts.append("%s: %s, %d claim(s) verified, %d contradicted, %d unverifiable%s."
                     % (p.name, "relevance %.2f" % p.relevance, c["verified"], c["contradicted"], c["unverifiable"],
                        "; " + ", ".join(fl) if fl else ""))
    return " ".join(parts)


def make_plan(order, reqs):
    """Four plan items for the brief, and a richer internal plan for the question engine."""
    real = [p for p in order if p.facts is not None]
    internal = []
    own_focus = []
    for p in real:
        why = []
        if "bulk_commit" in p.flags:
            why.append("one commit holds most of the code")
        if "multi_author" in p.flags:
            why.append("several authors, find which part is theirs")
        if "compressed_history" in p.flags:
            why.append("all commits were made within minutes")
        if "author_unmatched" in p.flags:
            why.append("git author does not match the resume name")
        if any(c["status"] == "contradicted" for c in p.claims):
            why.append("a resume claim is contradicted by the code")
        if "dates_mismatch" in p.flags:
            why.append("commit dates differ from the resume dates")
        if why:
            own_focus.append("%s (%s)" % (p.name, "; ".join(why)))
            internal.append({"area": "ownership", "project": p.name, "reason": why})
    own = ("Ask about " + "; ".join(own_focus) + ". Compare answers with the commit history and the git blame.") if own_focus else "Ask which parts of each project the candidate wrote and in what order, and compare with the commit history."
    top = real[0] if real else None
    und = "Ask what each project does, then how it works step by step, starting with %s." % top.name if top else "Ask what the candidate built."
    design = "Ask why the project is built the way it is, using decisions visible in the history."
    if top:
        picks = [c for c in top.facts.commits if DESIGN_WORDS.search(c["subject"])][:2]
        if picks:
            design = "Ask why decisions were made in %s, for example \"%s\" (commit %s)." % (top.name, picks[0]["subject"], picks[0]["hash"][:7])
    unmet = []
    for q in reqs:
        best = max([next((s["score"] for s in p.req_scores if s["req"] is q), 0.0) for p in real] or [0.0])
        if best < RELEVANT_COVERAGE:
            unmet.append(q["topic"])
    jf = "Ask how the projects show each job requirement" + (("; the code shows little for: %s" % ", ".join(unmet[:4])) if unmet else "") + "."
    plan = [{"area": "ownership", "focus": "About 3 questions. " + own},
            {"area": "understanding", "focus": "About 3 questions. " + und},
            {"area": "design_reasoning", "focus": "About 2 questions. " + design},
            {"area": "job_fit", "focus": "About 2 questions. " + jf}]
    return plan, internal


def _clean_evidence(items, checker):
    return checker.clean(items)


def _clean_brief(brief, checker):
    """Drop evidence that can not be confirmed and statements/claims left without required evidence."""
    for pr in brief["projects"]:
        sts = []
        for s in pr["statements"]:
            s["evidence"] = checker.clean(s["evidence"])
            if s["evidence"]:
                sts.append(s)
        pr["statements"] = sts
        for c in pr["claims"]:
            c["evidence"] = checker.clean(c["evidence"])
            if not c["evidence"] and c["status"] != "unverifiable":
                c["status"] = "unverifiable"
    return brief