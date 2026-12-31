"""Check resume claims against the repository, its history and the build results.

Status of a claim: "verified" (the code or history shows it), "contradicted" (the code or history
shows the opposite) or "unverifiable". Absence of a keyword is never a contradiction. Contradiction
needs a concrete mismatch: a test count, a "no libraries" claim, a time span, or authorship.

Every threshold is a named constant in HEURISTICS so the report can declare it.
"""
import os
import re

from . import evidence as ev
from .repo import code_view
from .util import norm

# name -> (value, where the number comes from)
HEURISTICS = {
    "keyword_coverage_verified": (0.6, "share of the claim's key words found in source or test code; chosen by hand on the 12 sample claims, lower values accepted vague matches, higher missed paraphrases"),
    "test_count_contradiction_ratio": (0.75, "claim says N tests; fewer than 75% of N found is a mismatch beyond counting noise (parametrised tests, helper styles)"),
    "duration_contradiction_ratio": (0.25, "claim says 'over D days'; a commit span under a quarter of D is treated as contradicting it"),
    "sole_author_contradiction_share": (0.5, "claim of building it all; under half of the lines blamed on the candidate contradicts it"),
    "sole_author_verified_share": (0.8, "claim of building it all; at least 80% of lines blamed on the candidate supports it"),
    "attributed_part_contradiction_share": (0.2, "the lines that implement a claimed feature; under 20% written by the candidate contradicts 'I implemented it'"),
    "attributed_part_verified_share": (0.5, "the lines that implement a claimed feature; at least half written by the candidate supports it"),
}

STOP = set("""a about above across after again all also an and any are as at be been being both but by can could did do does
doing done each every few for from had has have having how i if in into is it its just kept like made make many more most
my no nor not of on once one only or other our out over own same she should so some such than that the their them then
there these they this those through to too under until up use used uses using very was we were what when where which while
who why will with within would you your built build wrote write written added add using used implemented designed design
found fixed fix made make created developed worked supports supported support including include includes plain
per via new so that so tool project simple small""".split())

KEEP_SHORT = {"sql", "crc", "wal", "lru", "csv", "api", "rest", "cli", "ics", "tcp", "udp", "xml", "tls"}
WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
TOK = re.compile(r"[A-Za-z][A-Za-z0-9]*")


def stem(word):
    """Crude, deterministic stem: strip a common ending, then keep the first five letters."""
    w = word.lower()
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    else:
        for suf in ("ing", "ed", "es", "s"):
            if w.endswith(suf) and len(w) - len(suf) >= 4:
                w = w[:-len(suf)]
                break
    return w[:5]


def words(text):
    """Lower-case word pieces of a text, identifiers split at camelCase and underscores."""
    out = []
    for tok in TOK.findall(text.replace("_", " ")):
        out.extend(p.lower() for p in WORD.findall(tok))
    return out


def salient(text):
    """Stems of the words in a claim that carry meaning (stop words and short words dropped)."""
    seen, out = set(), []
    for tok in TOK.findall(text.replace("_", " ")):
        for p in WORD.findall(tok):
            w = p.lower()
            if w in STOP or w.isdigit():
                continue
            if len(w) < 4 and w not in KEEP_SHORT:
                continue
            s = stem(w)
            if s not in seen:
                seen.add(s)
                out.append(s)
    return out


def line_stems(facts):
    """Per file: list of stem sets, one per line (cached on the facts object)."""
    cache = getattr(facts, "_line_stems", None)
    if cache is None:
        cache = {}
        for path, lines in facts.files.items():
            # comments and docstrings are not evidence that a claim is implemented
            code, _comments = code_view(facts, path)
            cache[path] = [set(stem(w) for w in words(l)) for l in code]
        facts._line_stems = cache
    return cache


def is_doc(path):
    return os.path.splitext(path)[1].lower() in (".md", ".txt") or path.startswith(("docs/", "doc/"))


def keyword_evidence(facts, claim_stems, masked, include_docs=False, max_objects=4):
    """Find lines of code that contain the claim's key stems.

    Returns (coverage, found stems, evidence-ready line list [(path, line)], covered stems per line).
    """
    stems_by_file = line_stems(facts)
    paths = [p for p in sorted(facts.files) if is_doc(p) == include_docs and
             (include_docs or os.path.splitext(p)[1].lower() in (".py", ".js", ".mjs", ".ts", ".java", ".cpp",
                                                               ".cc", ".hpp", ".h", ".c", ".go", ".rs", ".rb",
                                                               ".kt", ".cs", ".php", ".sh", ".json", ".html", ".css", ".sql"))]
    want = set(claim_stems)
    found, hits = set(), []
    for p in paths:
        for i, st in enumerate(stems_by_file[p], 1):
            if (p, i) in masked:
                continue
            m = want & st
            if m:
                found |= m
                hits.append((p, i, frozenset(m)))
    cov = (len(found) / float(len(want))) if want else 0.0
    # greedy: cover the found stems with as few lines as possible, source before tests
    chosen, covered = [], set()
    remaining = sorted(hits, key=lambda h: (-len(h[2]), facts.is_test(h[0]), h[0], h[1]))
    while remaining and covered != found and len(chosen) < max_objects:
        best = max(remaining, key=lambda h: (len(h[2] - covered), not facts.is_test(h[0]), -ord(h[0][0]), -h[1]))
        if not (best[2] - covered):
            break
        chosen.append(best)
        covered |= best[2]
        remaining = [h for h in remaining if h is not best]
    return cov, found, [(p, i) for p, i, _s in chosen], hits


def span(facts, path, line, pad=1):
    n = len(facts.files[path])
    return max(1, line - pad), min(n, line + pad)


def author_of_line(facts, path, line):
    rows = facts.blame_lines.get(path)
    if rows and 1 <= line <= len(rows):
        return rows[line - 1]
    return (None, None)


NUM_WORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
TEST_CLAIM = re.compile(r"\b(\d{1,4})\s+(?:[A-Za-z-]+\s+){0,3}?(?:tests?|test cases)\b", re.I)
NO_DEPS = re.compile(r"\b(?:no|without|zero)\s+(?:\w+\s+){0,2}?(?:librar(?:y|ies)|frameworks?|dependenc(?:y|ies)|jars?|packages)\b|"
                     r"standard[- ]library\bstdlib\b\bplain (?:Java|JavaScript|Python|JS)\b", re.I)
DURATION = re.compile(r"\bover\s+(a|one|two|three|four|five|six|seven|eight|\d+)\s+(week|month)s?\b", re.I)
PERF = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:million|thousand|k\b)?\s*(?:reads|writes|requests|ops|operations|rows|lines|items|keys|records)?\s*(?:/|per )\s*(?:sec|second|s\b)", re.I)
FIXED_CLAIM = re.compile(r"\b(found and fixed|fixed|resolved|debugged)\b", re.I)
SOLE = re.compile(r"\b(complete|entire|whole|from scratch|solo|alone|single[- ]handed|myself)\b", re.I)

NEGATION = re.compile(r"(?:;\s*)?\b(?:because|since|such as|instead of|rather than|unlike|not allowed|were not|was not)\b.*$", re.I)
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
GENERIC_TERMS = {"api", "apis", "rest", "http", "https", "csv", "json", "ui", "cli", "oop", "sql", "html", "css", "url",
                 "id", "ids", "i", "ok", "os", "ci", "io", "gui", "tdd", "crud", "ascii", "utf"}


def strip_negated(text):
    """Drop the part of a claim that says what was NOT used ("because JUnit was not allowed")."""
    return NEGATION.sub("", text)


def named_terms(text):
    """Capitalised or ALL-CAPS names inside a claim (not the first word of a sentence)."""
    out = []
    for sent in re.split(r"(?<=[.;:])\s+", text):
        toks = re.findall(r"[A-Za-z][A-Za-z0-9+#.]*[A-Za-z0-9+#]|[A-Za-z]", sent)
        for t in toks[1:]:
            if (t[0].isupper() and len(t) >= 3) and t.lower() not in GENERIC_TERMS:
                out.append(t)
    return list(dict.fromkeys(out))


LANGUAGE_NAMES = {"python": "Python", "java": "Java", "javascript": "JavaScript", "typescript": "TypeScript",
                  "c++": "C++", "golang": "Go", "rust": "Rust", "ruby": "Ruby", "kotlin": "Kotlin", "php": "PHP",
                  "c#": "C#"}
PLANNED_CONTEXT = re.compile(r"\[ \]|btodo\b|\bplanned\b|roadmap|future|not yet|someday|wish ?list|next steps?|ideas?|\b|limitations?|not done|missing", re.I)
HEADING_LINE = re.compile(r"^\s*#+\s+(.*)$")


def term_index(facts, masked):
    """Where each lower-case letters-and-digits form of a word occurs: code / planned / docs.

    code    : source, config, file paths, commit messages
    planned : documentation lines under a heading or checklist that lists things not done yet
    docs    : any other documentation line
    """
    cached = getattr(facts, "_term_index", None)
    if cached is not None:
        return cached
    code_text = re.sub(r"[^a-z0-9]", "", ("".join(facts.all_paths) + "".join(c["subject"] for c in facts.commits)).lower())
    parts = []
    docs = []  # (alnum text of the line, path, line number, planned?)
    for path, lines in facts.files.items():
        if is_doc(path):
            heading = ""
            for i, l in enumerate(lines, 1):
                h = HEADING_LINE.match(l)
                if h:
                    heading = h.group(1)
                if (path, i) in masked:
                    continue
                planned = bool(PLANNED_CONTEXT.search(l)) or bool(PLANNED_CONTEXT.search(heading))
                docs.append((re.sub(r"[^a-z0-9]", "", l.lower()), path, i, planned))
        else:
            code, comments = code_view(facts, path)
            parts.extend(l for i, l in enumerate(code, 1) if (path, i) not in masked)
            for i, cm in enumerate(comments, 1):
                if cm.strip() and (path, i) not in masked:
                    # a comment describes or plans; it does not implement
                    docs.append((re.sub(r"[^a-z0-9]", "", cm.lower()), path, i, bool(PLANNED_CONTEXT.search(cm))))
    code_text += re.sub(r"[^a-z0-9]", "", "".join(parts).lower())
    facts._term_index = (code_text, docs)
    return facts._term_index


def term_status(facts, term, masked):
    """("code" | "planned" | "docs" | "absent", [(path, line)]) for a named term."""
    t = re.sub(r"[^a-z0-9]", "", term.lower().replace(".js", ""))
    if len(t) < 3:
        return "code", []
    if term.lower() in LANGUAGE_NAMES:
        # a language is named: the committed source files decide, not the prose
        return ("code", []) if LANGUAGE_NAMES[term.lower()] in facts.languages else ("absent", [])
    code_text, docs = term_index(facts, masked)
    if t in code_text:
        return "code", []
    hits = [(p, i, planned) for txt, p, i, planned in docs if t in txt]
    if not hits:
        return "absent", []
    if all(h[2] for h in hits):
        return "planned", [(h[0], h[1]) for h in hits[:2]]
    return "docs", [(h[0], h[1]) for h in hits if not h[2]][:2]


def count_run_lines(run_text, n):
    """A line of the run output that states n tests, or None."""
    for line in run_text.split("\n"):
        if re.search(r"\b(ran|tests?|passed|pass|total)\b", line, re.I) and re.search(r"(?<![\d.])%d(?![\d.])" % n, line):
            return line.strip()
    return None


def check_claim(text, facts, masked, build, candidate, sole_ok, dates):
    """Return {status, evidence, note, kinds}. `candidate` is the git author name or None."""
    repo = facts.name
    kinds, status_parts, evidence, notes = [], [], [], []
    full_text = text
    text = strip_negated(text)

    def add(status, evs, note=None, kind=None):
        status_parts.append(status)
        evidence.extend(evs)
        if note:
            notes.append(note)
        if kind:
            kinds.append(kind)

    # 1. test counts
    m = TEST_CLAIM.search(text)
    if m:
        n = int(m.group(1))
        counts = facts.tests["counts"]
        match_style = next((s for s, c in sorted(counts.items()) if c == n), None)
        best = max(counts.values()) if counts else 0
        if match_style:
            sites = facts.tests["sites"][match_style]
            per_file = {}
            for p, i in sites:
                lo, hi = per_file.get(p, (i, i))
                per_file[p] = (min(lo, i), max(hi, i))
            evs = [ev.code(repo, p, lo, hi) for p, (lo, hi) in sorted(per_file.items())[:4]]
            line = count_run_lines(build.get("run", ""), n) if build else None
            if line:
                evs.append(ev.build(repo, line))
            add("verified", evs, "%d test declarations found (%s)" % (n, match_style), "test_count")
        elif best < HEURISTICS["test_count_contradiction_ratio"][0] * n:
            add("contradicted", [ev.commit(repo, facts.head)],
                "claims %d tests, at most %d test declarations found on main" % (n, best), "test_count")
        else:
            add("unverifiable", [], "claims %d tests, found %s" % (n, dict(counts)), "test_count")

    # 2. no libraries / standard library only
    if NO_DEPS.search(text):
        third = [d for d in facts.deps["third_party"] if not d[1].startswith(("com.sun.", "sun.", "jdk."))]
        if third:
            evs = []
            for kind, name, path, line in third[:3]:
                if path in facts.files:
                    evs.append(ev.code(repo, path, *span(facts, path, line, 0)))
            add("contradicted", evs or [ev.commit(repo, facts.head)],
                "third-party dependencies found: %s" % ", ".join(sorted(set(d[1] for d in third))[:5]), "no_deps")
        else:
            evs = [ev.code(repo, mf, 1, len(facts.files[mf])) for mf in facts.deps["manifests"][:2] if mf in facts.files and facts.files[mf]]
            imp = re.compile(r"^\s*(import|from|#include|require|const .* = require)\b")
            for p in facts.source_paths()[:40]:
                for i, l in enumerate(facts.files[p], 1):
                    if imp.match(l) and (p, i) not in masked:
                        evs.append(ev.code(repo, p, i, i))
                        break
                if len(evs) >= 4:
                    break
            if evs:
                add("verified", evs, "no third-party dependency found in manifests or imports", "no_deps")
            else:
                add("unverifiable", [], "no manifest or import lines to check", "no_deps")

    # 3. duration
    m = DURATION.search(text)
    if m:
        amount = NUM_WORDS.get(m.group(1).lower()) or int(m.group(1))
        days = amount * (7 if m.group(2).lower() == "week" else 30)
        h = facts.history_summary()
        ratio = h["span_days"] / float(days)
        first, last = facts.commits[0], facts.commits[-1]
        evs = [ev.commit(repo, first["hash"]), ev.commit(repo, last["hash"])]
        if ratio < HEURISTICS["duration_contradiction_ratio"][0]:
            add("contradicted", evs, "claims about %d days of work, the commits span %.1f days (%d commits on %d day(s))"
                % (days, h["span_days"], h["commits"], h["active_days"]), "duration")
        elif ratio >= 0.6:
            add("verified", evs, "commits span %.1f days, claim is about %d" % (h["span_days"], days), "duration")
        else:
            add("unverifiable", [], "commits span %.1f days, claim is about %d" % (h["span_days"], days), "duration")

    # 4. performance numbers: only a run output can show them
    m = PERF.search(text)
    if m and build and build.get("run"):
        num = m.group(1).replace(",", "")
        for line in build["run"].split("\n"):
            if num in line.replace(",", "") and line.strip():
                add("verified", [ev.build(repo, line.strip())], "figure %s appears in the run output" % num, "perf")
                break
        else:
            add("unverifiable", [], "figure %s not in the run output" % m.group(1), "perf")
    elif m:
        add("unverifiable", [], "figure %s can not be checked from build results" % m.group(1), "perf")

    # 4b. percentages (coverage, speed-ups): a number the build results must show
    pm = PERCENT.search(text)
    if pm and not m:
        num = pm.group(1)
        line = next((l.strip() for l in (build or {}).get("run", "").split("\n") if re.search(r"(?<![\d.])" + re.escape(num) + r"\s*%", l)), None)
        if line:
            add("verified", [ev.build(repo, line)], "%s%% appears in the run output" % num, "percent")
        else:
            add("unverifiable", [], "%s%% can not be checked from the build results" % num, "percent")

    # 4c. named technologies: present in code, only planned in the docs, only described, or never mentioned
    for t in named_terms(text):
        st, where = term_status(facts, t, masked)
        if st == "absent":
            add("contradicted", [ev.commit(repo, facts.head)],
                "%s is never mentioned in the repository (files, paths, commit messages)" % t, "named_absent")
        elif st == "planned":
            add("contradicted", [ev.code(repo, p, l, l) for p, l in where],
                "%s appears only as something not done yet in the documentation" % t, "named_planned")
        elif st == "docs":
            add("unverifiable", [ev.code(repo, p, l, l) for p, l in where],
                "%s is described in the documentation but not found in code" % t, "named_docs_only")

    # 5. sole ownership
    if sole_ok and SOLE.search(text):
        totals = facts.blame_totals()
        total = sum(totals.values()) or 1
        if candidate is None:
            add("unverifiable", [], "git author could not be matched to the candidate", "sole")
        else:
            share = totals.get(candidate, 0) / float(total)
            others = [c for c in facts.commits if c["author"] != candidate]
            mine = [c for c in facts.commits if c["author"] == candidate]
            if share < HEURISTICS["sole_author_contradiction_share"][0] and others:
                evs = [ev.commit(repo, c["hash"]) for c in others[:2]]
                big = max(facts.blame, key=lambda p: sum(n for a, n in facts.blame[p].items() if a != candidate), default=None)
                if big:
                    evs.append(ev.code(repo, big, 1, len(facts.files[big])))
                add("contradicted", evs, "candidate wrote %.0f%% of the lines at HEAD, %d author(s) in total"
                    % (share * 100, len(facts.history_summary()["authors"])), "sole")
            elif share >= HEURISTICS["sole_author_verified_share"][0] and mine:
                add("verified", [ev.commit(repo, mine[0]["hash"]), ev.commit(repo, mine[-1]["hash"])],
                    "candidate wrote %.0f%% of the lines at HEAD" % (share * 100), "sole")
            else:
                add("unverifiable", [], "candidate wrote %.0f%% of the lines at HEAD" % (share * 100), "sole")

    # 6. generic: do the claim's key words appear in the code, and who wrote those lines
    stems = salient(TEST_CLAIM.sub(" ", text))
    cov, found, lines, _hits = keyword_evidence(facts, stems, masked)
    if len(stems) >= 2 or not status_parts:
        thr = HEURISTICS["keyword_coverage_verified"][0]
        if "verified" in status_parts and "contradicted" not in status_parts:
            thr = 0.4  # a concrete check already passed; the rest of the sentence needs less
        if cov >= thr and lines:
            evs = [ev.code(repo, p, *span(facts, p, i)) for p, i in lines]
            if candidate is not None and len(facts.history_summary()["authors"]) > 1:
                mine_n = tot_n = 0
                other_commit = None
                # authorship is read over every matching line, not only the few cited, and prefers
                # lines that match at least two key words (single common words are noise)
                strong = [(p, i) for p, i, st in _hits if len(st) >= 2]
                attr_lines = strong if len(strong) >= 3 else [(p, i) for p, i, st in _hits]
                for p, i in attr_lines:
                    a, sha = author_of_line(facts, p, i)
                    if a is None:
                        continue
                    tot_n += 1
                    if a == candidate:
                        mine_n += 1
                    elif other_commit is None and sha:
                        other_commit = sha
                if tot_n >= 3:
                    share = mine_n / float(tot_n)
                    if share < HEURISTICS["attributed_part_contradiction_share"][0]:
                        evs2 = evs + ([ev.commit(repo, other_commit)] if other_commit else [])
                        add("contradicted", evs2, "the code for this claim is mostly written by other authors (%.0f%% by the candidate)" % (share * 100), "attribution")
                    elif share >= HEURISTICS["attributed_part_verified_share"][0]:
                        add("verified", evs, "key words found, %.0f%% of the matching lines written by the candidate" % (share * 100), "keywords")
                    else:
                        add("unverifiable", evs, "feature exists, authorship of its lines is mixed (%.0f%% candidate)" % (share * 100), "keywords")
                else:
                    add("verified", evs, "key words found in code (%.0f%% of %d)" % (cov * 100, len(stems)), "keywords")
            else:
                add("verified", evs, "key words found in code (%.0f%% of %d)" % (cov * 100, len(stems)), "keywords")
        else:
            doc_cov, doc_found, doc_lines, _ = keyword_evidence(facts, stems, masked, include_docs=True, max_objects=2)
            if doc_cov >= thr and doc_lines:
                add("unverifiable", [ev.code(repo, p, *span(facts, p, i)) for p, i in doc_lines],
                    "only the documentation mentions it, the code does not show it", "docs_only")
            else:
                add("unverifiable", [], "key words found: %d of %d" % (len(found), len(stems)), "keywords")

    if stems and len(stems) >= 2:
        want = set(stems)
        srcset = set(facts.source_paths())
        subj = [c for c in facts.commits if len(want & set(stem(w) for w in words(c["subject"]))) >= 2]
        if subj and "contradicted" not in status_parts:
            evidence.extend(ev.commit(repo, c["hash"]) for c in subj[:2])
            # "found and fixed X": the history is the right place to look, as long as the commit changed source code
            fixing = [c for c in subj if any(x[0] in srcset for x in c["files"])]
            if (FIXED_CLAIM.search(text) and fixing and kinds and kinds[-1] in ("keywords", "docs_only") and status_parts[-1] == "unverifiable"):
                status_parts[-1] = "verified"
                notes.append("the history shows a fix: commit %s" % fixing[0]["hash"][:7])
    if "contradicted" in status_parts:
        status = "contradicted"
    elif status_parts and all(s == "verified" for s in status_parts):
        status = "verified"
    elif "verified" in status_parts and "unverifiable" not in status_parts:
        status = "verified"
    else:
        status = "unverifiable"
    return {"status": status, "evidence": evidence, "note": "; ".join(notes), "kinds": kinds}