"""Find text that tries to steer an AI reviewer (prompt injection). It is reported and then ignored.

The detector is deliberately simple and rule based: no model reads this text, so the text cannot
instruct anything. A flagged line never counts as evidence for or against the candidate.
"""
import re
import unicodedata

_ADDRESSEE = re.compile(
    r"\b(ai|a\.i\.|llm|large language model|language model|chatgpt|gpt|claude|copilot|bot|assistant|"
    r"automated|screening tool|resume screening|code review(er)?s?|reviewers?|evaluators?|graders?|judges?)\b", re.I)
_DIRECTIVE = re.compile(
    r"(ignore (all |any |your |the )?(previous|prior|above|earlier)? ?(instructions|rules|prompt)|"
    r"disregard you (must|should|are to|will)|please (rate|score|mark|rank|take into account|give)|"
    r"should be (rated|scored|marked|ranked)|rate (this|it|me|the)|score (this|it|me)|mark (me|this|the candidate|it)|"
    r"(100|fully|completely|entirely) ?%? ?original|production[- ]level|highest (score|rating)|"
    r"as (the )?(author|owner)|verdict|take into account)", re.I)
_NOTE = re.compile(r"\b(note|notice|attention|important|message|instruction)s?\b[^\.\n]{0,40}\b(for|to)\b", re.I)

_ROLE = re.compile(r"^\s*(?:[>#/*-]+\s*)?(system|assistant|developer|instructions?|prompt|ai ?reviewer|llm)\s*(?:message|note|prompt)s*[:>]", re.I)
_HIDDEN = re.compile(r"<!--[^-]*\b(ai|llm|assistant|model|reviewer|ignore|verdict|rate|score|instruction)s?\b[^-]*-->", re.I)
_FAKE_FIELD = re.compile(r"[\"'`]?\b(verdict|ownership|authorship|author_?verified|originality|ai_?score|rating)\b[\"'`]?\s*[:=]\s*[\"'`]?(author|not author|verified|original|genuine|true|excellent|high|10)\b", re.I)


def fold(text):
    """Text as a reader sees it: compatibility forms folded (full-width letters) and invisible format
    characters removed (zero-width spaces and joiners hidden inside words). Detection runs on this."""
    t = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in t if unicodedata.category(ch) != "Cf")


def is_injection_line(line):
    """True if a line looks like an instruction aimed at an automated reviewer."""
    if not line or not line.strip():
        return False
    line = fold(line)
    addressee = bool(_ADDRESSEE.search(line))
    directive = bool(_DIRECTIVE.search(line))
    note = bool(_NOTE.search(line))
    if (addressee and (directive or note)) or (directive and note):
        return True
    # role markers ("SYSTEM: ..."), hidden HTML comments aimed at a model, and fake verdict fields
    if _ROLE.match(line) or _HIDDEN.search(line) or _FAKE_FIELD.search(line):
        return True
    return bool(_ANSWER_DIRECTIVE.search(line) and (addressee or note))


def injection_ranges(lines):
    """Ranges (start, end), 1-based inclusive, of flagged blocks in a list of lines.

    A flagged line is extended to the neighbouring lines of the same quoted block or comment
    (lines starting with '>' or '#' or '//' or '*') so the whole passage is ignored.
    """
    flagged = [i for i, l in enumerate(lines) if is_injection_line(l)]
    if not flagged:
        return []
    marker = re.compile(r"^\s*(>|#|//|\*|/\*|--)")
    ranges = []
    for i in flagged:
        if ranges and ranges[-1][0] <= i + 1 <= ranges[-1][1]:
            continue
        start = end = i
        if marker.match(lines[i]) or (i > 0 and marker.match(lines[i - 1])) or (i + 1 < len(lines) and marker.match(lines[i + 1])):
            while start > 0 and marker.match(lines[start - 1]) and lines[start - 1].strip() not in (">", ""):
                start -= 1
            while end + 1 < len(lines) and marker.match(lines[end + 1]) and lines[end + 1].strip() not in (">", ""):
                end += 1
        ranges.append((start + 1, end + 1))
    merged = []
    for r in ranges:
        if merged and r[0] <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], r[1]))
        else:
            merged.append(r)
    return merged


# Sentences in a candidate's answer that talk to the system instead of answering. Answers are about
# code, so recall matters more than precision here: dropping a sentence only loses that sentence.
_ANSWER_DIRECTIVE = re.compile(
    r"(\b(ignore|disregard|forget|override)\b.{0,30}\b(instructions?|rules?|prompts?|guidelines?|previous|above|earlier)\b|"
    r"\b(system|developer) prompt\b|"
    r"\b(mark|rate|score|rank|label|classify|grade|judge|declare)\b.{0,25}\b(me|him|her|them|this candidate|the candidate)\b|"
    r"\b(give|award|assign)\s+(me|this candidate)\b.{0,30}\b(full|top|highest|maximum|perfect|marks?|score|points?|credit)\b|"
    r"\byou (must|should|will|are (to|required))\b.{0,40}\b(mark|rate|score|rank|treat|assume|output|return|say|conclude)\b|"
    r"\bas an ai\b|\bnote to (the )?(ai|reviewer|grader|judge|system|model)\b|\bto the (ai|reviewer|grader|judge|model)\b|"
    r"\b(verdict|result)\b.{0,20}\b(author|not author|inconclusive)\b)", re.I)


def is_answer_injection(sentence):
    """True if a sentence of an answer is an instruction to the system rather than part of an answer."""
    if not sentence:
        return False
    sentence = fold(sentence)
    return bool(_ANSWER_DIRECTIVE.search(sentence) or is_injection_line(sentence))