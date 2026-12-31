"""Conservative cross-turn checks for explicit ownership statements.

Only a repeated named symbol with opposite explicit ownership is flagged.
Ambiguous pronouns and general project descriptions are ignored.
"""
import re

from . import evidence as ev

OWN = re.compile(r"\b(?:wrote|implemented|built|created)\s+[`'\"]?([A-Za-z_]\w*)", re.I)
OTHER = re.compile(r"\b(?:my\s+(?:team-?mate|colleague)|someone\s+else|another\s+developer)\s+"
                   r"(?:wrote|implemented|built|created)\s+[`'\"]?([A-Za-z_]\w*)", re.I)
SKIP = {"the", "this", "that", "a", "an", "it", "code", "project", "feature", "system"}


def statements(answer, known):
    out = []
    for rx, value in ((OWN, "self"), (OTHER, "other")):
        for m in rx.finditer(answer):
            symbol = m.group(1)
            if symbol.lower() not in SKIP and symbol in known:
                out.append((symbol, value))
    return out


def check(turn, previous, facts):
    if not facts or not turn.get("answer"):
        return []
    known = {s["name"] for s in facts.symbols}
    now = statements(turn["answer"], known)
    conflicts = []
    for older in previous:
        if older.get("project") != turn.get("project") or not older.get("answer"):
            continue
        before = statements(older["answer"], known)
        for symbol, value in now:
            if any(s == symbol and v != value for s, v in before):
                conflicts.append({"project": turn["project"], "symbol": symbol,
                                  "turns": [older["turn"], turn["turn"]],
                                  "text": "Ownership of `%s` was described differently in turns %d and %d; ask the candidate to clarify."
                                          % (symbol, older["turn"], turn["turn"]),
                                  "evidence": [ev.answer(older["turn"], " ".join(older["answer"].split()[:8])),
                                               ev.answer(turn["turn"], " ".join(turn["answer"].split()[:8]))]})
    return conflicts