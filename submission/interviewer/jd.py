"""Job description parsing: title and concrete requirements (must have / nice to have)."""
import re

_HEAD = re.compile(r"^(#+)\s+(\S.*)$")
_BUL = re.compile(r"^\s*[-*•]\s+(\S.*)$")
_REQ_HEAD = re.compile(r"require|qualif|skills|what you|you have|you will need|looking for|must|nice to have|preferred", re.I)
_SKIP_HEAD = re.compile(r"offer|benefit|perk|about us|about the (company|team)|apply|how to|stipend|compensation", re.I)
_NICE = re.compile(r"nice|good to have|bonus|preferred|plus|optional|desirable", re.I)
_MUST = re.compile(r"must|required|essential|mandatory", re.I)
_PROSE_CUE = re.compile(r"\b(must|required|need(?:s|ed)?|should|expect(?:ed)?|looking for|experience with|"
                        r"proficien\w*|ability to|familiar with|knowledge of|can)\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def _topic(text):
    return text.split(":")[0].strip() if ":" in text[:60] else " ".join(text.split()[:4])


def _prose_topic(text):
    short = re.sub(r"^(?:we|you|candidates?|applicants?)\s+(?:must|should|need|needs|are expected to|have to)\s+", "", text, flags=re.I)
    short = re.sub(r"\s+(?:is|are)\s+(?:required|essential|preferred)\.?$", "", short, flags=re.I)
    return _topic(short).rstrip(",.!?")


def _prose_requirements(lines, has_req_section):
    """Read requirement sentences in paragraphs, retaining exact quotable text."""
    out, paragraph = [], []
    active, label, in_bullet = not has_req_section, "must", False

    def flush():
        if not paragraph:
            return
        line = paragraph[0][0]
        joined = " ".join(part for _, part in paragraph)
        for sentence in _SENTENCE.split(joined):
            sentence = sentence.strip()
            if _PROSE_CUE.search(sentence) and len(sentence.split()) >= 3:
                out.append({"text": sentence, "priority": label, "topic": _prose_topic(sentence), "line": line})
        paragraph.clear()

    for i, raw in enumerate(lines, 1):
        s = raw.strip()
        h = _HEAD.match(s)
        if h:
            flush()
            heading = h.group(2)
            if _SKIP_HEAD.search(heading):
                active = False
            elif _REQ_HEAD.search(heading):
                active = True
                label = "nice" if _NICE.search(heading) else "must"
            elif has_req_section:
                active = False
                in_bullet = False
            continue
        if not s:
            flush()
            in_bullet = False
            continue
        lab = re.match(r"^\*\*\s*([A-Za-z ]{3,25})\s*:\*\*\s*$", s)
        if lab:
            flush()
            if _NICE.search(lab.group(1)):
                label = "nice"
            elif _MUST.search(lab.group(1)):
                label = "must"
            continue
        if _BUL.match(raw):
            flush()
            in_bullet = True
            continue
        if active and not in_bullet and not s.startswith(("**Company:", "**Location:", "**Duration:")):
            paragraph.append((i, s))
    flush()
    return out


def parse_jd(text):
    """Return {"title": str, "requirements": [{"text","priority","topic","line"}]}.

    priority is "must" or "nice". Bullets under a heading that looks like requirements are used;
    when there is no such heading, every bullet outside the offer/benefit sections is used.
    """
    lines = text.split("\n")
    title = ""
    for l in lines:
        m = _HEAD.match(l.strip())
        if m:
            title = m.group(2).strip()
            break
    reqs = []
    level = None        # level of the requirements heading we are inside
    label = "must"
    skipping = False
    has_req_section = any(_HEAD.match(l.strip()) and _REQ_HEAD.search(_HEAD.match(l.strip()).group(2)) for l in lines)
    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        h = _HEAD.match(s)
        if h:
            lv, ht = len(h.group(1)), h.group(2)
            if level is not None and lv <= level:
                level = None
            if _SKIP_HEAD.search(ht):
                skipping = True
                level = None
            elif _REQ_HEAD.search(ht):
                level, skipping, label = lv, False, "nice" if _NICE.search(ht) else "must"
            else:
                skipping = not has_req_section and False
                if has_req_section and level is None:
                    skipping = True
            i += 1
            continue
        lab = re.match(r"^\*\*\s*([A-Za-z ]{3,25})\s*:\*\*\s*$", s)
        if lab:
            if _NICE.search(lab.group(1)):
                label = "nice"
            elif _MUST.search(lab.group(1)):
                label = "must"
            i += 1
            continue
        b = _BUL.match(raw)
        active = (level is not None) if has_req_section else (not skipping)
        if b and active:
            text_b = b.group(1).strip()
            j = i + 1
            while j < len(lines) and lines[j][:1] in (" ", "\t") and lines[j].strip() and not _BUL.match(lines[j]):
                text_b += " " + lines[j].strip()
                j += 1
            topic = _topic(text_b)
            reqs.append({"text": text_b, "priority": label, "topic": topic, "line": i + 1})
            i = j
            continue
        i += 1
    reqs += _prose_requirements(lines, has_req_section)
    reqs.sort(key=lambda r: r["line"])
    return {"title": title, "requirements": reqs}