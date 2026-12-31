"""Judge one answer against the question that was asked, the code, the history and earlier answers.

What is read: which parts of THIS repository the answer names, whether those parts exist, whether
the links the answer draws between them are in the code, whether the answer contains the facts of
the commit the question was about, and who git says wrote what the candidate says they wrote.

What is not read: length, grammar, spelling, confidence, tone, fluency. Words the question itself
contained earn nothing (no credit for echoing). Sentences addressed to the system are removed first.

No model is involved, so the same question and answer always give the same judgement.
"""
import re

from . import evidence as ev
from .answers import clean_answer, identifiers, vocabulary
from .claims import STOP, salient, stem, term_index, words
from .questions import one_line

# Heuristic numbers, declared in the report (name -> (value, source))
HEURISTICS = {
    "weight_identifier": (2.0, "naming a part of the code in code form (name(), snake_case, camelCase, file name, backticks) that exists is the strongest cheap sign of having read or written it"),
    "weight_link": (2.0, "a link between two named parts that the code confirms (one uses the other) shows how it works, not just what it is called"),
    "weight_diff_fact": (1.0, "a fact of the commit's change that the question did not already say"),
    "weight_code_word": (0.5, "a word that only occurs in a few files of the repository; common words earn nothing and the question's own words earn nothing"),
    "cap_identifiers": (4, "at most 4 identifiers count so a list of names cannot dominate"),
    "cap_code_words": (6, "at most 6 code words count"),
    "cap_diff_facts": (4, "at most 4 commit facts count"),
    "knowledge_specific": (4.0, "points needed to call an answer specific; chosen on the persona answers of sample candidate_01, 3 let a README paraphrase through"),
    "knowledge_partial": (1.5, "1.5 points: a few code words alone are not knowledge; a generic answer scored 1.0 in the persona tests"),
    "level2_knowledge": (6.0, "describing how it works without a confirmed link needs 6 points; one confirmed link between named parts is worth 2"),
    "level3_knowledge": (4.0, "a trade-off answer needs 4 points and a reason or an alternative"),
    "level4_knowledge": (4.0, "an extension answer needs 4 points, a named place in the code and a change or a check"),
    "diff_hits_support": (2, "two facts of the commit's change in the answer show knowledge of that change"),
    "min_identifier_len": (4, "shorter names are too often ordinary words"),
}

# Words that every answer about any program contains. They never count as knowledge of this project.
GENERIC = set("""because follows following first second third before after between other another those which would could should there
here their about also still again every always never often thing things something everything anything file files line lines name names value
values number numbers result results return returns returned code function functions method methods class classes variable variables data
user users simple easy small make made makes work works worked working need needs needed want wanted used using uses use build built
write wrote written read reads reading call calls called new old time times part parts step steps list lists check checks checked error
errors bug bugs fix fixed problem problems issue issues change changed changes add added adds remove removed test tests testing project
program application app tool system good best better well robust scalable best practices clean quality maintainable readable
overall basically really actually generally usually typically properly correctly efficient efficiently logic handling handle handles
process processes processing think thought know knew sure maybe probably first last next then when while where what why how""".split())

REASON_CUES = set("because so otherwise instead rather trade tradeoff alternative cost costs versus vs but however would since therefore if avoid prevent without unless which why reason no not only than over free".split())
CHANGE_CUES = set("change add replace use switch split move lock index batch limit cache queue test check validate retry rewrite keep store write read page shard thread async".split())
ADMIT = re.compile(r"\b(not (?:implemented|finished|built|added|there|in the code)|never (?:implemented|built|added|finished)|didn'?t (?:implement|build|add|finish|get)|did not (?:implement|build|add|finish|get)|haven'?t (?:implemented|built|added|finished)|only planned|just planned|still planned|planned|future work|todo|to do|not yet|in the readme|only|only in the readme|no redis|no jwt|exaggerat\w*|overstat\w*|wrong on my resume)\b", re.I)
OWN_SAID = re.compile(r"\bI\s+(?:\w+\s+){0,2}?(wrote|built|made|implemented|designed|created|coded|developed)\b", re.I)
OTHER_SAID = re.compile(r"\b(my (?:teammate|team ?mate|partner|friend|group|team)|someone else|another (?:member|person)|they|he|she|we)\s+(?:\w+\s+){0,2}?(wrote|built|made|implemented|designed|created|coded|developed)\b", re.I)
PASCAL = re.compile(r"\b([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)\b")
STRONG_TOKENS = (
    re.compile(r"`([^`\n]{2,60})`"),
    re.compile(r"\b([A-Za-z_]\w*)\(\)"),
    re.compile(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b"),
    re.compile(r"\b([a-z]+[A-Z][A-Za-z0-9]*)\b"),
    PASCAL,
    re.compile(r"(?<!\w)(_[A-Za-z]\w*)"),
    re.compile(r"\b([\w./-]+\.(?:py|js|mjs|java|cpp|hpp|cc|h|c|json|md|ts|go|rs|sh|html|css))\b"),
)
LOCATED = re.compile(r"`?([A-Za-z_]\w*)(?::\(\))?`?\s+(?:function\s+|method\s+|class\s+)?(?:is\s+|lives\s+|sits\s+|defined\s+)?(?:in|inside|from)\s+`?([\w./-]+\.\w+)`?", re.I)
LOCATED_FIRST = re.compile(r"\b(?:in|inside)\s+`?([\w./-]+\.\w+)`?,?\s+(?:the\s+)?(?:function\s+|method\s+|class\s+)?`?([A-Za-z_]\w*)`?", re.I)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _alnum(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def symbol_index(f):
    cached = getattr(f, "_sym_index", None)
    if cached is None:
        cached = {}
        for s in f.symbols:
            n = s["name"].split("::")[-1]
            if len(n) >= HEURISTICS["min_identifier_len"][0]:
                cached.setdefault(n.lower(), []).append(s)
        f._sym_index = cached
    return cached


def body_tokens(f, sym):
    cache = getattr(f, "_body_tokens", None)
    if cache is None:
        cache = f._body_tokens = {}
    k = (sym["path"], sym["start"])
    if k not in cache:
        lines = f.files[sym["path"]][sym["start"] - 1:sym["end"]]
        cache[k] = set(t.lower() for t in re.findall(r"[A-Za-z_]\w*", "\n".join(lines)))
    return cache[k]


def linked(f, a, b):
    """Symbols (a_sym, b_sym, kind) showing that the code links names a and b, or None."""
    idx = symbol_index(f)
    for sa in idx.get(a, []):
        if b in body_tokens(f, sa):
            return sa, (idx.get(b) or [None])[0], "%s uses %s" % (sa["name"].split("::")[-1], b)
    for sb in idx.get(b, []):
        if a in body_tokens(f, sb):
            return sb, (idx.get(a) or [None])[0], "%s uses %s" % (sb["name"].split("::")[-1], a)
    return None


def neighbours(f, name, exclude):
    """Other project symbols that the symbol `name` uses (not in `exclude`), for a deeper follow-up."""
    idx = symbol_index(f)
    res, seen = [], set()
    for s in idx.get(name, [])[:1]:
        toks = body_tokens(f, s)
        for other in sorted(idx):
            if other == name or other in exclude or other in seen or other not in toks:
                continue
            target = idx[other][0]
            if not f.is_test(target["path"]):
                seen.add(other)
                res.append((other, target))
    return res


def body_tokens_of(f, name):
    """Stems of all words in the bodies of the symbols called `name`."""
    out = set()
    for sym in symbol_index(f).get(name, []):
        out |= set(stem(t) for t in body_tokens(f, sym))
    return out


def strong_tokens(answer, pascal=True):
    """Tokens that look like names of code (backticked, snake_case, camelCase, name(), file names).

    PascalCase names are product and library names as often as class names (JavaScript, PostgreSQL), so
    they are only used to recognise names that exist, never to claim that a name is missing.
    """
    out = []
    for rx in STRONG_TOKENS:
        if not pascal and rx is PASCAL:
            continue
        for m in rx.finditer(answer):
            t = m.group(1).strip()
            if t and t not in out:
                out.append(t)
    return out


def in_repo(f, token, masked):
    """Does the token (or its last path/dot part) occur in the repository's code, paths or commit messages?"""
    parts = [p for p in re.split(r"[./\\\s()]+", token) if p]
    code_text, docs = term_index(f, masked)
    paths = _alnum("".join(f.all_paths))
    docs_text = getattr(f, "_docs_alnum", None)
    if docs_text is None:
        docs_text = f._docs_alnum = "".join(d[0] for d in docs)
    for p in parts[-2:]:
        a = _alnum(p)
        if len(a) >= 3 and (a in code_text or a in paths or a in docs_text):
            return True
    return len(_alnum(token)) < 3


def quote_of(answer, needle=None, limit=150):
    """An exact quote from the answer: the sentence holding `needle`, else the first sentence."""
    ss = sentences(answer)
    pick = None
    if needle:
        n = needle.lower()
        pick = next((s for s in ss if n in s.lower()), None)
    pick = pick or (ss[0] if ss else None)
    if not pick:
        return None
    return pick if len(pick) <= limit else " ".join(pick.split()[:24])[:limit].rstrip()


def diff_vocabulary(f, sha):
    """Stems of the words in a commit's message and changed lines (cached)."""
    cache = getattr(f, "_diff_vocab", None)
    if cache is None:
        cache = f._diff_vocab = {}
    if sha not in cache:
        try:
            text = f.git.text("show", "--format=%s", "-U0", "--no-color", sha)
        except RuntimeError:
            text = ""
        added, removed, subject = set(), set(), set()
        for n, line in enumerate(text.splitlines()):
            if n == 0:
                subject = set(stem(w) for w in words(line) if len(w) >= 4 and w not in STOP and w not in GENERIC)
                continue
            if line.startswith(("+++", "---", "@@", "diff ", "index ")):
                continue
            side = added if line.startswith("+") else removed if line.startswith("-") else None
            if side is None:
                continue
            for w in words(line):
                if len(w) >= 4 and w not in STOP and w not in GENERIC:
                    side.add(stem(w))
        # what the change is about: words on one side only. Words on both sides are moved code.
        changed = (added ^ removed) | subject
        common = _common_stems(f)
        cache[sha] = set(s for s in changed if s not in common)
    return cache[sha]


def _common_stems(f):
    cached = getattr(f, "_common_stems", None)
    if cached is None:
        vocab = vocabulary(f)
        allstems = set()
        for path in f.code_paths():
            for line in f.files[path]:
                for w in words(line):
                    if len(w) >= 4 and w not in STOP:
                        allstems.add(stem(w))
        cached = f._common_stems = allstems - vocab
    return cached


def first_person_claims(sent_list):
    return [s for s in sent_list if OWN_SAID.search(s)]


def judge(prep, turn, answer):
    """Return the judgement of one answer. `turn` is the Dialogue turn (question and meta)."""
    projects = {p.name: p for p in prep["projects"] if p.facts is not None}
    proj = projects.get(turn.get("project"))
    f = proj.facts if proj else None
    masked = proj.masked if proj else set()
    kind = turn["kind"]
    j = {"turn": turn["turn"], "kind": kind, "area": turn["area"], "label": "empty", "level": None, "knowledge": 0,
         "verified_refs": [], "unfound": [], "links": [], "contradictions": [], "supports": [], "admits": False,
         "ignored": 0, "diff_hits": [], "notes": [], "evidence": [], "own_support": 0, "explained": False,
         "follow_up": None, "follow_reason": None}
    text, ignored = clean_answer(answer)
    j["ignored"] = ignored
    if kind == "off_topic":
        j["label"] = "off_topic"
        return j
    toks = re.findall(r"[A-Za-z0-9_./+#-]+", text)
    if len(toks) < 3:
        return j
    ss = sentences(text)
    q_low = turn["question"].lower()
    q_stems = set(salient(turn["question"])) | set(stem(w) for w in words(turn["question"]))
    q_ident = set(t.lower().strip(".,:;()") for t in re.findall(r"[A-Za-z0-9_./+#-]+", turn["question"]))
    facts_list = [f] if f else [p.facts for p in prep["projects"] if p.facts is not None]
    idx = {}
    for ff in facts_list:
        for k, v in symbol_index(ff).items():
            idx.setdefault(k, []).extend(v)
    # ---- identifiers named in the answer (code form only) -----------------
    named = []
    shaped = []
    for t in strong_tokens(text):
        for piece in [t] + [x for x in re.split(r"[./]+", t) if x]:
            low = piece.lower().strip("`() ")
            if low in idx and low not in shaped:
                shaped.append(low)
            for ff in facts_list:
                for pth in ff.all_paths:
                    if pth.split("/")[-1].lower() == low and low not in shaped and len(low) >= 4:
                        shaped.append(low)
    lower_tokens = [t.lower().strip(".,:;()`") for t in toks]
    named = shaped
    new_named = [n for n in named if n not in q_ident and n not in q_low]
    j["verified_refs"] = [(idx[n][0]["name"].split("::")[-1] if n in idx else n) for n in new_named[:12]]
    # ---- unfound names (strong-form tokens that are nowhere in the repository) -----------
    unfound = []
    for t in strong_tokens(text, pascal=False):
        if t.lower() in q_ident or t.lower().strip("`") in q_ident:
            continue
        if not any(in_repo(ff, t, masked) for ff in facts_list):
            unfound.append(t)
    j["unfound"] = unfound[:6]

    # ---- code words not echoed from the question -------------------------
    terms = []
    for ff in facts_list:
        vocab = vocabulary(ff)
        for w in words(text):
            if len(w) >= 4 and w not in STOP and w not in GENERIC and stem(w) in vocab and stem(w) not in q_stems and stem(w) not in terms:
                terms.append(stem(w))
    # identifiers count once, not again as words
    id_stems = set(stem(n) for n in new_named)
    term_only = [t for t in terms if t not in id_stems]
    j["terms"] = term_only[:12]

    # ---- links between named parts: are they in the code? ----------------
    links = []
    if f:
        for i, a in enumerate(named):
            for b in named[i + 1:]:
                l = linked(f, a, b)
                if l and (a not in q_ident or b not in q_ident):
                    links.append((a, b, l))
        j["links"] = [(a, b, l[2], l[0]["path"], l[0]["start"], l[0]["end"]) for a, b, l in links[:4]]

    # ---- a place named in the answer ("X in file.py") ------------------
    wrong_place = []
    right_place = []
    if f:
        pairs = [(m.group(1).lower(), m.group(2).lower()) for m in LOCATED.finditer(text)]
        pairs += [(m.group(2).lower(), m.group(1).lower()) for m in LOCATED_FIRST.finditer(text)]
        for name, fname in pairs:
            files = [p for p in f.all_paths if p.lower().endswith(fname) and p in f.files]
            if not files or len(name) < 4 or name not in idx:
                continue
            where = [s for s in idx[name] if s["path"] in files]
            if where:
                right_place.append((name, where[0]))
            elif not any(name in " ".join(f.files[p]).lower() for p in files):
                wrong_place.append((name, fname))

    # ---- authorship claims against git blame ----------------------------
    own_checks = []
    if f and proj and proj.candidate:
        for s in ss:
            if OWN_SAID.search(s) or OTHER_SAID.search(s):
                for t in [x.lower().strip(".,:;()`") for x in re.findall(r"[A-Za-z0-9_./+#-]+", s)]:
                    for sym in idx.get(t, [])[:1]:
                        rows = f.blame_lines.get(sym["path"])
                        if not rows:
                            continue
                        authors = [r[0] for r in rows[sym["start"] - 1:sym["end"]]]
                        if not authors:
                            continue
                        share = authors.count(proj.candidate) / float(len(authors))
                        own_checks.append({"sentence": s, "name": t, "sym": sym, "share": share,
                                           "claims_own": bool(OWN_SAID.search(s)) and not OTHER_SAID.search(s),
                                           "other_commit": next((r[1] for r in rows[sym["start"] - 1:sym["end"]] if r[0] != proj.candidate and r[1]), None)})

    # ---- the commit the question was about -----------------------------
    diff_hits = []
    if f and kind in ("history", "design"):
        sha = next((e["commit"] for e in turn.get("evidence", []) if e["type"] == "commit"), None)
        if sha:
            dv = diff_vocabulary(f, sha)
            ans_stems = set(stem(w) for w in words(text) if len(w) >= 4 and w not in STOP and w not in GENERIC)
            diff_hits = sorted((dv & ans_stems) - q_stems - set(stem(g) for g in GENERIC))
            j["diff_hits"] = diff_hits[:8]
            j["commit"] = sha

    # ---- knowledge score and level -------------------------------------
    H = HEURISTICS
    knowledge = (H["weight_identifier"][0] * min(len(new_named), H["cap_identifiers"][0]) +
                 H["weight_code_word"][0] * min(len(term_only), H["cap_code_words"][0]) +
                 H["weight_link"][0] * len(links) +
                 H["weight_diff_fact"][0] * min(len(diff_hits), H["cap_diff_facts"][0]) +
                 H["weight_link"][0] * len(right_place))
    j["knowledge"] = round(knowledge, 2)
    if knowledge >= H["knowledge_specific"][0]:
        label = "specific"
    elif knowledge >= H["knowledge_partial"][0]:
        label = "partial"
    else:
        label = "vague"
    j["label"] = label
    low_words = set(lower_tokens)
    cues = len(low_words & REASON_CUES)
    changes = len(low_words & CHANGE_CUES)
    level = None
    if knowledge >= H["knowledge_partial"][0]:
        level = 1
    if kind in ("how", "what") and (links or knowledge >= H["level2_knowledge"][0]):
        level = 2
    if kind == "design":
        if knowledge >= H["level3_knowledge"][0] and cues >= 1:
            level = 3
    if kind == "extend":
        if knowledge >= H["level4_knowledge"][0] and changes >= 1 and (new_named or right_place):
            level = 4
        elif knowledge >= H["level3_knowledge"][0] and cues >= 1:
            level = 3
    if kind in ("job",):
        level = 2 if (new_named and knowledge >= H["knowledge_specific"][0]) else level
    j["level"] = level if label != "vague" else None
    j["cues"] = cues

    # ---- findings (each carries evidence) -------------------------------
    repo = proj.repo if proj else None
    notes = []

    def add(kind_, text_, evs, needle=None):
        q = quote_of(text, needle)
        evlist = ([ev.answer(turn["turn"], q)] if q else []) + evs
        notes.append({"status": kind_, "text": text_, "evidence": evlist, "turn": turn["turn"]})

    for name, sym in right_place[:2]:
        add("verified", "The answer places `%s` in %s, and it is there." % (sym["name"].split("::")[-1], sym["path"]),
            [ev.code(repo, sym["path"], sym["start"], min(sym["end"], sym["start"] + 10))], name)
    for a, b, l in links[:2]:
        add("verified", "The answer links `%s` and `%s`, and the code does: %s." % (a, b, l[2]),
            [ev.code(repo, l[0]["path"], l[0]["start"], min(l[0]["end"], l[0]["start"] + 15))], a)
    for name, fname in wrong_place[:2]:
        add("contradicted", "The answer puts `%s` in %s, but it is not in that file." % (name, fname),
            [ev.code(repo, idx[name][0]["path"], idx[name][0]["start"], min(idx[name][0]["end"], idx[name][0]["start"] + 10))], name)
    for c in own_checks[:3]:
        sym = c["sym"]
        rng = ev.code(repo, sym["path"], sym["start"], min(sym["end"], sym["start"] + 12))
        if c["claims_own"] and c["share"] < 0.2:
            evs = [rng] + ([ev.commit(repo, c["other_commit"])] if c["other_commit"] else [])
            add("contradicted", "The answer says the candidate wrote `%s`, but git blame gives %.0f%% of its lines to them. " % (c["name"], c["share"] * 100), evs, c["name"])
        elif c["claims_own"] and c["share"] >= 0.6:
            add("verified", "The answer says the candidate wrote `%s`, and git blame gives them %.0f%% of its lines." % (c["name"], c["share"] * 100), [rng], c["name"])
        elif not c["claims_own"] and c["share"] < 0.3:
            add("verified", "The answer says someone else wrote `%s`, which git blame confirms (%.0f%% by the candidate)." % (c["name"], c["share"] * 100), [rng], c["name"])
    if unfound:
        add("unclear", "The answer names %s, which could not be found anywhere in the repository." % ", ".join("`%s`" % u for u in unfound[:3]),
            [ev.commit(repo, f.head)] if f else [], unfound[0])
    if diff_hits and len(diff_hits) >= H["diff_hits_support"][0] and j.get("commit"):
        add("verified", "The answer contains facts of the change in commit %s (%s)." % (j["commit"][:7], ", ".join(diff_hits[:4])),
            [ev.commit(repo, j["commit"])], diff_hits[0])
        j["own_support"] = 2
    elif diff_hits:
        j["own_support"] = 1
    if kind in ("flag", "history", "guard") and knowledge >= H["knowledge_specific"][0] and not j["own_support"]:
        j["own_support"] = 1
    # admissions and resume claims
    m = ADMIT.search(text)
    if turn.get("claim"):
        claim = one_line(turn["claim"], 110)
        code_ev = [e for e in turn.get("evidence", []) if e["type"] in ("code", "commit")][:2]
        if m:
            j["admits"] = True
            add("verified", "The candidate acknowledges that the resume claim \"%s\" is not implemented (\"%s\"), which matches the code." % (claim, m.group(0)),
                code_ev, m.group(0))
        elif knowledge >= 1:
            shown = [n for n in new_named if any(t in body_tokens_of(f, n) for t in turn.get("claim_terms", [])[:3])] if f else []
            if shown:
                add("verified", "The answer points to `%s`, whose code contains the key words of the claim." % shown[0], code_ev, shown[0])
            else:
                add("unclear", "The answer to the contradicted claim \"%s\" does not point to code that implements it." % claim, code_ev, None)
    # an explanation that can not be checked
    if kind == "flag" and label != "vague" and not j["admits"]:
        j["explained"] = True
        add("unclear", "The candidate gave an explanation that the code and history can not confirm or refute.",
            [ev.commit(repo, f.head)] if f else [], None)
    # first-person claims with nothing behind them
    j["notes"] = notes

    # ---- what a good follow-up would be --------------------------------
    fu, why = None, None
    if unfound and f:
        fu = "You mentioned `%s`. I cannot find that in the repository. Which file or function is it, and what does it do?" % unfound[0].replace("`", "")
        why = "The answer names something that is not in the code."
    elif label in ("vague", "empty"):
        fu, why = None, None  # the dialogue picks its generic deeper question
    elif f and new_named and kind in ("how", "what", "design", "extend") and (level or 0) < {"what": 1, "how": 2, "design": 3, "extend": 4}[kind]:
        nb = neighbours(f, new_named[0], set(named) | q_ident)
        if nb:
            o, s = nb[0]
            fu = "You mentioned `%s`. It also uses `%s` in %s. What does that step do, and what would go wrong without it?" % (new_named[0], s["name"].split("::")[-1], s["path"])
            why = "The answer stays at the surface of `%s`; its neighbour in the code has not been covered." % new_named[0]
    j["follow_up"], j["follow_reason"] = fu, why
    ev0 = [e for n in notes for e in n["evidence"] if e["type"] != "answer"][:2]
    q0 = quote_of(text, new_named[0] if new_named else None)
    j["evidence"] = ([ev.answer(turn["turn"], q0)] if q0 else []) + ev0
    return j