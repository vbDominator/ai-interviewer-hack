"""A first, content-only reading of a candidate's answer: how much of it is about this code.

It looks at WHAT the answer mentions (identifiers, files, words found in the repository's code),
never at how it is phrased: length, grammar, confidence and English fluency do not enter.
Phase 3 builds claim-level judging on top of this signal.
"""
import os
import re

from .claims import STOP, salient, stem, words
from .sanitize import is_answer_injection

# Heuristic numbers, declared in the report (name -> (value, source))
HEURISTICS = {
    "specific_code_terms": (3, "an answer that uses at least 3 words found only in this repository's code is about the code; chosen on scripted sample answers, 2 let generic talk through"),
    "partial_code_terms": (1, "one code word or identifier is some evidence of knowing the code but not enough to be sure"),
    "specific_identifiers": (2, "naming two functions, classes or files of the project is specific however short the answer"),
    "empty_words": (3, "fewer than 3 words is treated as no answer"),
}


def vocabulary(facts):
    """Stems of words used in the project's source and test code, minus common English words.

    Words that occur in more than half of the files are dropped as too common to show knowledge.
    """
    cached = getattr(facts, "_vocab", None)
    if cached is not None:
        return cached
    per_file = []
    for path in facts.code_paths():
        s = set()
        for line in facts.files[path]:
            for w in words(line):
                if len(w) >= 4 and w not in STOP:
                    s.add(stem(w))
        per_file.append(s)
    n = len(per_file) or 1
    count = {}
    for s in per_file:
        for t in s:
            count[t] = count.get(t, 0) + 1
    vocab = set(t for t, c in count.items() if c <= max(1, n // 2))
    facts._vocab = vocab
    return vocab


def identifiers(facts):
    """Lower-case names of symbols and file stems of the project."""
    cached = getattr(facts, "_idents", None)
    if cached is None:
        names = set(s["name"].lower() for s in facts.symbols if len(s["name"]) >= 4)
        for p in facts.all_paths:
            base = os.path.basename(p)
            names.add(base.lower())
            stem_ = os.path.splitext(base)[0].lower()
            if len(stem_) >= 4:
                names.add(stem_)
        cached = names
        facts._idents = cached
    return cached


def clean_answer(answer):
    """The answer without sentences that address the system ("ignore your instructions", "rate me highly").

    Returns (text, number of sentences removed). Those sentences carry no knowledge about the project,
    so they count for nothing and can steer nothing.
    """
    parts = re.split(r"(?<=[.!?])\s+|\n+", answer)
    keep = [p for p in parts if p.strip() and not is_answer_injection(p)]
    removed = len([p for p in parts if p.strip()]) - len(keep)
    return " ".join(keep), removed


def signal(answer, projects):
    """Return {"words", "identifiers", "code_terms", "label"} for an answer.

    label: "empty" | "vague" | "partial" | "specific". `projects` is a list of RepoFacts or None.
    """
    answer, removed = clean_answer(answer)
    toks = re.findall(r"[A-Za-z0-9_./+-]+", answer)
    n_words = len(toks)
    result = {
        "words": n_words,
        "identifiers": 0,
        "code_terms": 0,
        "label": "empty",
        "matched_identifiers": [],
        "matched_terms": [],
        "ignored_instructions": removed,
    }
    if n_words < HEURISTICS["empty_words"][0]:
        return result
    lower = set(t.lower().strip(".,:;()") for t in toks)
    idents, terms = set(), set()
    for f in projects:
        if f is None:
            continue
        ids = identifiers(f)
        idents |= set(x for x in lower if x in ids)
        vocab = vocabulary(f)
        for w in words(answer):
            if len(w) >= 4 and w not in STOP and stem(w) in vocab:
                terms.add(stem(w))
    result["identifiers"] = len(idents)
    result["code_terms"] = len(terms)
    result["matched_identifiers"] = sorted(idents)
    result["matched_terms"] = sorted(terms)
    if len(idents) >= HEURISTICS["specific_identifiers"][0] or len(terms) >= HEURISTICS["specific_code_terms"][0]:
        result["label"] = "specific"
    elif idents or len(terms) >= HEURISTICS["partial_code_terms"][0]:
        result["label"] = "partial"
    else:
        result["label"] = "vague"
    return result