"""Code similarity across candidates, from code fingerprints.

Two repositories that share a large part of their code (after renaming of identifiers and ignoring comments,
boilerplate and code that many candidates share) is a fact worth showing to the interviewer. It is NOT proof of
copying: a team project, a course template or a common tutorial produce the same signal. So it is reported as
an observation with the matching code, never as a verdict, and it never changes a ranking position.

Method (all local, deterministic, standard library):
* tokens of the code with comments removed (repo.code_view); identifiers, strings and numbers are replaced by a
  class token, so a copy with renamed variables still matches (the "normalised" stream);
* shingles of K consecutive tokens, hashed with crc32 (stable across processes, unlike hash());
* winnowing (window W): the smallest hash of each window is kept, which guarantees that any shared run of
  K+W-1 tokens leaves a shared fingerprint;
* a bottom-S sketch of the fingerprints (the S smallest) travels inside the report, so rank() can compare
  candidates from the reports alone, without the repositories;
* fingerprints that appear in COMMON_DF or more candidates are dropped (shared libraries, scaffolds, idioms).
"""

import os
import re
import zlib

from . import templates
from .repo import code_view

HEURISTICS = {
    "shingle_tokens": (8, "8 consecutive tokens: long enough that a match is not a common idiom, short enough to survive small edits"),
    "winnow_window": (4, "window of 4 shingles: any shared run of 11 tokens leaves a shared fingerprint"),
    "sketch_size": (512, "the 512 smallest fingerprints are kept per project: enough to estimate overlap within a few percent, small enough to travel in the report"),
    "min_fingerprints": (40, "a project with fewer than 40 fingerprints is too small to compare: tiny programs look alike"),
    "flag_overlap": (0.6, "60% of the smaller project's fingerprints found in the other project is reported"),
    "strong_overlap": (0.85, "85% or more is called strong"),
    "common_df": (3, "a fingerprint seen in 3 or more candidates is common code (library, scaffold, idiom) and is not counted; used when the cohort has at least 5 candidates"),
    "min_cohort_for_df": (5, "below 5 candidates a document frequency says nothing"),
    "subject_overlap": (0.6, "60% of the commit messages (not generic ones) are the same in two histories: reported as supporting information only"),
}

K = HEURISTICS["shingle_tokens"][0]
W = HEURISTICS["winnow_window"][0]
SKETCH = HEURISTICS["sketch_size"][0]

TOKEN = re.compile(r"[A-Za-z_]\w*|\d+(?:\.\d+)?|\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|`[^`]*`|==|!=|<=|>=|=>|->|&&|\|\||\S")
KEYWORDS = set("""
False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda
nonlocal not or pass raise return try while with yield self cls
abstract boolean byte case catch char const default do double enum extends final float function goto implements instanceof int interface
let long native new null package private protected public short static super switch synchronized this throw throws transient var void volatile
struct template typename union unsigned using namespace operator sizeof typeof delete export require
""".split())
GENERIC_SUBJECTS = re.compile(r"^(initial commit|first commit|init|update|updates|fix|fixes|wip|commit|changes|add files?|"
                              r"update readme.*|merge .*|minor.*|final .*|done|test|tests|cleanup|clean up|misc|stuff)$", re.I)


def _norm_stream(code_lines):
    """[(class token, line number)] for the code lines: identifiers, strings and numbers become classes."""
    out = []
    for ln, line in enumerate(code_lines, 1):
        for m in TOKEN.finditer(line):
            t = m.group(0)
            if t[0].isalpha() or t[0] == "_":
                out.append((t if t in KEYWORDS else "I", ln))
            elif t[0].isdigit():
                out.append(("N", ln))
            elif t[0] in "\"'`":
                out.append(("S", ln))
            else:
                out.append((t, ln))
    return out


def _h(tokens):
    return zlib.crc32(" ".join(tokens).encode("utf-8")) & 0xFFFFFFFF


def _winnow(stream):
    """[(hash, line)] winnowed fingerprints of one token stream."""
    if len(stream) < K:
        return []
    hs = [(_h([t for t, _l in stream[i:i + K]]), stream[i][1]) for i in range(len(stream) - K + 1)]
    out, last = [], None
    for i in range(max(1, len(hs) - W + 1)):
        win = hs[i:i + W]
        pick = min(range(len(win)), key=lambda j: (win[j][0], j))  # rightmost minimum
        sel = (i + pick)
        if sel != last:
            out.append(hs[sel])
            last = sel
    return out


def file_fingerprints(facts):
    """{path: [(hash, line)]} of the original source files (tests and boilerplate left out). Cached on the facts object."""
    cached = getattr(facts, "_fingerprints", None)
    if cached is not None:
        return cached
    res = {}
    for path in facts.source_paths():
        if templates.is_boilerplate(facts, path):
            continue
        code, _com = code_view(facts, path)
        fp = _winnow(_norm_stream(code))
        if fp:
            res[path] = fp
    facts._fingerprints = res
    return res


def _subjects(facts):
    seen = []
    for c in facts.commits:
        s = " ".join(c["subject"].lower().split())
        if len(s.split()) <= 2 or GENERIC_SUBJECTS.match(s):
            continue
        seen.append(zlib.crc32(s.encode("utf-8")) & 0xFFFFFFFF)
    return sorted(set(seen))[:64]


def fingerprint(facts, repo_name):
    """The compact, report-sized fingerprint of one project."""
    fps = file_fingerprints(facts)
    allh = sorted(set(h for lst in fps.values() for h, _l in lst))
    return {"repo": repo_name, "k": K, "w": W, "n": len(allh), "hashes": allh[:SKETCH], "subjects": _subjects(facts)}


# ---- comparing sketches (rank() works with these only) ----------------
def _trim(a, b):
    """Both sketches cut at the same hash value, so that they describe the same part of the hash range."""
    ha, hb = a["hashes"], b["hashes"]
    cut = None
    if a["n"] > len(ha) and ha:
        cut = ha[-1]
    if b["n"] > len(hb) and hb:
        cut = hb[-1] if cut is None else min(cut, hb[-1])
    if cut is None:
        return set(ha), set(hb)
    return set(h for h in ha if h <= cut), set(h for h in hb if h <= cut)


def compare(a, b, common=frozenset()):
    """Overlap of two project fingerprints, or None when one is too small to compare.

    {"overlap": share of the smaller project's fingerprints found in the other, "jaccard", "shared": count,
     "subject_overlap": share of commit messages in common}
    """
    if a["n"] < HEURISTICS["min_fingerprints"][0] or b["n"] < HEURISTICS["min_fingerprints"][0]:
        return None
    sa, sb = _trim(a, b)
    sa, sb = sa - common, sb - common
    if not sa or not sb:
        return None
    inter = len(sa & sb)
    small = min(len(sa), len(sb))
    subj_a, subj_b = set(a.get("subjects", [])), set(b.get("subjects", []))
    so = len(subj_a & subj_b) / float(min(len(subj_a), len(subj_b))) if min(len(subj_a), len(subj_b)) >= 3 else 0.0
    return {"overlap": round(inter / float(small), 3), "jaccard": round(inter / float(len(sa | sb)), 3), "shared": inter,
            "subject_overlap": round(so, 3)}


def common_hashes(prints):
    """Hashes present in COMMON_DF or more of the given project fingerprints (only for a cohort large enough)."""
    if len(prints) < HEURISTICS["min_cohort_for_df"][0]:
        return frozenset()
    df = {}
    for fp in prints:
        for h in set(fp["hashes"]):
            df[h] = df.get(h, 0) + 1
    return frozenset(h for h, n in df.items() if n >= HEURISTICS["common_df"][0])


def cross_check(entries):
    """Compare projects of different candidates.

    entries: [{"candidate": id, "project": name, "fp": fingerprint dict}]
    Returns the pairs (sorted: strongest first, ties by ids) that reach the reporting threshold.
    """
    common = common_hashes([e["fp"] for e in entries])
    pairs = []
    for i, x in enumerate(entries):
        for y in entries[i + 1:]:
            if x["candidate"] == y["candidate"]:
                continue
            c = compare(x["fp"], y["fp"], common)
            if c is None:
                continue
            if c["overlap"] >= HEURISTICS["flag_overlap"][0] or c["subject_overlap"] >= HEURISTICS["subject_overlap"][0]:
                pairs.append({"a": x["candidate"], "a_project": x["project"], "b": y["candidate"], "b_project": y["project"],
                              "level": "strong" if c["overlap"] >= HEURISTICS["strong_overlap"][0] else
                                       "notable" if c["overlap"] >= HEURISTICS["flag_overlap"][0] else "history only",
                              **c})
    pairs.sort(key=lambda p: (-p["overlap"], -p["subject_overlap"], p["a"], p["b"], p["a_project"], p["b_project"]))
    return pairs


def pair_text(p):
    if p["overlap"] >= HEURISTICS["flag_overlap"][0]:
        t = "%.0f%% of the code fingerprints of %s / %s also appear in %s / %s (%s overlap, %d shared)" % (
            p["overlap"] * 100, p["a"], p["a_project"], p["b"], p["b_project"], p["level"], p["shared"])
        if p["subject_overlap"] >= HEURISTICS["subject_overlap"][0]:
            t += "; %.0f%% of the commit messages are the same too" % (p["subject_overlap"] * 100)
    else:
        t = "%.0f%% of the commit messages of %s / %s are the same as in %s / %s" % (
            p["subject_overlap"] * 100, p["a"], p["a_project"], p["b"], p["b_project"])
    return t + ". This is an observation, not proof of copying: a shared team project or course template gives the same signal."


# ---- matching blocks (needs both repositories: for the interviewer to look at) ----------------
def matching_blocks(fa, fb, limit=5, gap=3):
    """Code ranges of repository A whose fingerprints also occur in B: [(path_a, start, end, path_b, hits)]."""
    pa, pb = file_fingerprints(fa), file_fingerprints(fb)
    where = {}
    for path, lst in pb.items():
        for h, ln in lst:
            where.setdefault(h, []).append((path, ln))
    blocks = []
    for path, lst in sorted(pa.items()):
        hit_lines, partner = [], {}
        for h, ln in lst:
            if h in where:
                hit_lines.append(ln)
                for q, _l in where[h][:3]:
                    partner[q] = partner.get(q, 0) + 1
        if not hit_lines:
            continue
        other = sorted(partner.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        hit_lines = sorted(set(hit_lines))
        start = prev = hit_lines[0]
        count = 1
        for ln in hit_lines[1:] + [None]:
            if ln is not None and ln - prev <= gap:
                prev, count = ln, count + 1
                continue
            blocks.append((path, start, min(prev + K, len(fa.files[path])), other, count))
            if ln is not None:
                start = prev = ln
                count = 1
    blocks.sort(key=lambda b: (-b[4], b[0], b[1]))
    return blocks[:limit]


def project_pairs(entries):
    """Like cross_check, but from RepoFacts: entries [{"candidate", "project", "facts", "repo"}] -> pairs with evidence blocks."""
    fps = [{"candidate": e["candidate"], "project": e["project"], "fp": fingerprint(e["facts"], e["repo"])} for e in entries]
    by_key = dict(((e["candidate"], e["project"]), e) for e in entries)
    pairs = cross_check(fps)
    for p in pairs:
        ea, eb = by_key[(p["a"], p["a_project"])], by_key[(p["b"], p["b_project"])]
        p["blocks"] = [{"path": b[0], "start_line": b[1], "end_line": b[2], "other_path": b[3], "hits": b[4]}
                       for b in matching_blocks(ea["facts"], eb["facts"])]
    return pairs