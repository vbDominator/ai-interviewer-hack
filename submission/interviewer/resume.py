"""Resume parsing: projects, links, claim bullets, date ranges. Rule based, layout tolerant."""
import re

from .util import norm

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
DATE_RANGE = re.compile(r"\b" + _MON + r"\s+(\d{4})(?:\s*(?:-|-|–|to)\s*(?:" + _MON + r"\s+(\d{4})|(Present|present|now)))?")
URL = re.compile(r"(?:https?://)?[A-Za-z0-9.-]+\.[a-z]{2,}/[^\s>,;]+")
BULLET = re.compile(r"^\s*[-*•]\s+(\S.*)$")
HEADING = re.compile(r"^[A-Z][A-Z &/]{3,}$")
TITLE_END = re.compile(r"\s+[-|--]+(?:\s+|$)")


def parse_dates(text):
    """(start 'YYYY-MM', end 'YYYY-MM') of the first date range in text, or None."""
    m = DATE_RANGE.search(text)
    if not m:
        return None
    s = "%s-%02d" % (m.group(2), MONTHS[m.group(1).lower()[:3]])
    if m.group(4):
        e = "%s-%02d" % (m.group(4), MONTHS[m.group(3).lower()[:3]])
    elif m.group(5):
        e = "present"
    else:
        e = s
    return s, e


def _canon(url):
    return re.sub(r"^https?://", "", url.strip().rstrip("/.,;)")).lower()


class ResumeProject(object):
    def __init__(self, title, name, url, dates, claims, line):
        self.title = title          # the header line as written
        self.name = name
        self.url = url              # as written, or None
        self.dates = dates          # (start, end) or None
        self.claims = claims        # list of claim texts (bullets, joined)
        self.line = line            # 0-based line of the title


def parse_resume(text):
    """Return dict: name, handle_tokens, projects (list of ResumeProject)."""
    lines = text.split("\n")
    first = next((l.strip() for l in lines if l.strip()), "")
    name_tokens = re.findall(r"[A-Za-z]{3,}", first.split("|")[0])
    # candidate handle tokens: from the profile link in the header and from project links
    projects = []
    start = None
    for i, l in enumerate(lines):
        if re.match(r"^\s*PROJECTS?\s*$", l.strip(), re.I):
            start = i + 1
            break
    if start is None:
        start = 0
    end = len(lines)
    for j in range(start, len(lines)):
        if HEADING.match(lines[j].strip()) and not re.match(r"^PROJECTS?$", lines[j].strip(), re.I):
            end = j
            break
    i = start
    while i < end:
        line = lines[i]
        s = line.strip()
        if not s or BULLET.match(line) or (line[:1] in (" ", "\t") and projects):
            i += 1
            continue
        url_here = URL.search(s)
        title_line = s
        title_idx = i
        url = None
        if url_here and s.startswith(("http", "gitforge")) or (url_here and len(s) == len(url_here.group(0))):
            i += 1
            continue                        # stray link line, handled below with its title
        if url_here:
            url = url_here.group(0)
            title_line = s[:url_here.start()].strip()
        k = i + 1
        if url is None and k < end:
            nxt = lines[k].strip()
            m = URL.fullmatch(nxt) if nxt else None
            if m or (nxt and URL.match(nxt) and not BULLET.match(lines[k])):
                url = URL.search(nxt).group(0)
                k += 1
        claims = []
        while k < end:
            m = BULLET.match(lines[k])
            if m:
                text_b = m.group(1).strip()
                k += 1
                while k < end and lines[k][:1] in (" ", "\t") and lines[k].strip() and not BULLET.match(lines[k]):
                    text_b += " " + lines[k].strip()
                    k += 1
                claims.append(text_b)
            else:
                break
        dates = parse_dates(title_line)
        nm = DATE_RANGE.split(title_line)[0] if dates else title_line
        nm = re.sub(r"\s+[\|-—]+$", "", nm)
        nm = TITLE_END.split(nm)[0].strip(" \t:(")
        if claims or url:
            projects.append(ResumeProject(title_line, nm or title_line, url, dates, claims, title_idx))
        i = max(k, i + 1)
    handle = []
    for p in projects:
        if p.url:
            seg = _canon(p.url).split("/")
            if len(seg) > 1:
                handle += re.findall(r"[a-z]{3,}", seg[1])
    return {"name": first, "name_tokens": [t.lower() for t in name_tokens],
            "handle_tokens": sorted(set(handle)), "projects": projects}


def match_repos(projects, repos):
    """Match each resume project to at most one repo: by link first, then by name similarity.

    Returns {project index: repo dict}. Each repo is used at most once.
    """
    used = set()
    result = {}
    canon_repos = [(r, _canon(r["url"])) for r in repos]
    for idx, p in enumerate(projects):
        if not p.url:
            continue
        cu = _canon(p.url)
        for r, cr in canon_repos:
            if r["name"] in used:
                continue
            if cu == cr or cu.startswith(cr + "/") or cr.startswith(cu + "/"):
                result[idx] = r
                used.add(r["name"])
                break

    def key(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())

    for idx, p in enumerate(projects):
        if idx in result:
            continue
        pk = key(p.name)
        for r, _ in canon_repos:
            if r["name"] in used:
                continue
            rk = key(r["name"])
            if pk and (pk == rk or (len(rk) >= 5 and (rk in pk or pk in rk))):
                result[idx] = r
                used.add(r["name"])
                break
    return result


def unique_names(projects):
    seen = {}
    names = []
    for p in projects:
        n = norm(p.name) or "project"
        if n in seen:
            seen[n] += 1
            n = "%s (%d)" % (n, seen[n])
        else:
            seen[n] = 1
        names.append(n)
    return names