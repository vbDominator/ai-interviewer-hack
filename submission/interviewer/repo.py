"""Deterministic repository analysis: files, history, blame, symbols, tests, dependencies.

Everything here is computed from git and the committed files only. No model, no network.
"""

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from .util import Git, split_lines

MAX_FILE_BYTES = 300000  # larger files are listed but not read (keeps start fast)
MAX_BLAME_FILES = 80
CODE_EXT = {
    ".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".ts": "TypeScript", ".java": "Java",
    ".cpp": "C++", ".cc": "C++", ".hpp": "C++", ".h": "C++", ".c": "C", ".go": "Go", ".rs": "Rust",
    ".rb": "Ruby", ".kt": "Kotlin", ".cs": "C#", ".php": "PHP", ".sh": "Shell",
}
TEXT_EXT = set(CODE_EXT) | {".md", ".txt", ".json", ".html", ".css", ".csv", ".yml", ".yaml", ".toml",
                           ".cfg", ".ini", ".mk", ".xml", ".sql", ".gitignore", ""}
TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__)(/|$)|(^|/)(test_[^/]*|[^/]*_test\.[a-z]+|[^/]*\.test\.[a-z]+)$", re.I)

# One entry per way a test can be declared. Several are counted: a project uses one of them.
TEST_PATTERNS = {
    "python def test_": re.compile(r"^\s*(?:async\s+)?def\s+test\w*\s*\(",),
    "js test()/it()": re.compile(r"^\s*(?:test|it)(?:\.\w+)?\s*\(\s*['\"]",),
    "java @Test": re.compile(r"^\s*@Test\b"),
    "named test method": re.compile(r"^\s*(?:public\s+|private\s+|static\s+)*void\s+test\w*\s*\(",),
    "TEST macro": re.compile(r"^\s*(?:TEST|TEST_CASE|CHECK_TEST)\s*\(",),
    "run/check(name, ...)": re.compile(r"^\s*(?:run|check|test|runTest|section|it)\s*\(\s*\"[^\"]+\"\s*,",),
}

SYMBOL_RES = {
    "Python": re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+(\w+)"),
    "JavaScript": re.compile(r"^(\s*)(?:export\s+)?(?:async\s+)?(?:(function)\s*\*?\s*(\w+)|(class)\s+(\w+)|"
                             r"(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>)"),
    "Java": re.compile(r"^(\s*)(?:(?:public|private|protected|static|final|abstract|synchronized)\s+)*"
                       r"(?:(class|interface|enum|record)\s+(\w+)|[\w<>[\],.? ]+?\s+(\w+)\s*\([^;{}]*\)\s*(?:throws [\w, ]+)?\s*\{)"),
    "C++": re.compile(r"^(\s*)(?:(class|struct|enum)\s+(\w+)|[\w<>,*&~\s]+?[\s&](\w+(?:::\w+)?)\s*\([^;{}]*\)\s*(?:const)?\s*(?:noexcept)?\s*\{)"),
}
SYMBOL_RES["TypeScript"] = SYMBOL_RES["JavaScript"]
SYMBOL_RES["C"] = SYMBOL_RES["C++"]
KEYWORDS_NOT_SYMBOLS = {"if", "for", "while", "switch", "catch", "return", "else", "do", "try", "sizeof", "new"}


def _stdlib_names():
    return set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}


class RepoFacts(object):
    def __init__(self, name, path):
        self.name = name
        self.path = path
        self.git = Git(path)
        self.head = None            # set from the history below: one git call fewer
        self.files = {}             # path -> list of lines (text files only)
        self.all_paths = []         # every regular file on main
        self.languages = {}
        self.language = None
        self._load_files()
        self._load_commits()
        self.head = self.commits[-1]["hash"]
        self._load_blame()
        self.symbols = self._symbols()
        from .code_index import CodeIndex
        self.code_index = CodeIndex(self)
        self.tests = self._tests()
        self.deps = self._deps()
        self.entry_points = self._entry_points()

    # ---- files -----------------------------------------------------------------
    def _load_files(self):
        listing = self.git.run("ls-tree", "-r", "-z", "-l", "main").split(b"\0")
        wanted = []
        for entry in listing:
            if not entry:
                continue
            meta, _t, name = entry.partition(b"\t")
            mode, _type, _sha, size = meta.split()
            if mode not in (b"100644", b"100755"):
                continue
            try:
                path = name.decode("utf-8")
            except UnicodeDecodeError:
                continue
            self.all_paths.append(path)
            ext = os.path.splitext(path)[1].lower()
            base = os.path.basename(path)
            if int(size) <= MAX_FILE_BYTES and (ext in TEXT_EXT or base in ("Makefile", "Dockerfile", "LICENSE")):
                wanted.append(path)
        self.all_paths.sort()
        wanted.sort()
        if wanted:
            # One git process for all blobs: "<sha> blob <size>\n<bytes>\n" per requested path.
            data = self.git.run("cat-file", "--batch",
                                input="".join("main:%s\n" % p for p in wanted).encode("utf-8"))
            pos = 0
            for path in wanted:
                eol = data.index(b"\n", pos)
                size = int(data[pos:eol].split()[2])
                blob = data[eol + 1:eol + 1 + size]
                pos = eol + 1 + size + 1
                if b"\0" in blob[:4096]:
                    continue
                self.files[path] = split_lines(blob.decode("utf-8", "replace"))
        counts = {}
        for path, lines in self.files.items():
            lang = CODE_EXT.get(os.path.splitext(path)[1].lower())
            if lang and lang != "Shell" and not self.is_test(path):
                counts[lang] = counts.get(lang, 0) + len(lines)
        self.languages = counts
        if counts:
            self.language = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    @staticmethod
    def is_test(path):
        return bool(TEST_PATH.search(path))

    def code_paths(self):
        return [p for p in self.files if os.path.splitext(p)[1].lower() in CODE_EXT]

    def source_paths(self):
        return [p for p in self.code_paths() if not self.is_test(p)]

    # ---- history ---------------------------------------------------------------
    def _load_commits(self):
        out = self.git.text("log", "--reverse", "--numstat", "--no-renames",
                            "--format=%x01%H%x02%an%x02%ae%x02%aI%x02%s", "main")
        commits = []
        for chunk in out.split("\x01"):
            if not chunk.strip():
                continue
            head, _, stats = chunk.partition("\n")
            h, an, ae, date, subject = head.split("\x02", 4)
            files = []
            for line in stats.splitlines():
                parts = line.split("\t")
                if len(parts) == 3:
                    a, d, p = parts
                    files.append((p, int(a) if a.isdigit() else 0, int(d) if d.isdigit() else 0))
            ts = datetime.fromisoformat(date)
            commits.append({"hash": h, "author": an, "email": ae, "date": date, "ts": ts.timestamp(),
                            "day": ts.strftime("%Y-%m-%d"), "subject": subject, "files": files,
                            "added": sum(f[1] for f in files), "deleted": sum(f[2] for f in files)})
        self.commits = commits

    def history_summary(self):
        c = self.commits
        days = sorted(set(x["day"] for x in c))
        span = 0.0
        if len(c) > 1:
            span = (c[-1]["ts"] - c[0]["ts"]) / 86400.0
        total_added = sum(x["added"] for x in c) or 1
        biggest = max(c, key=lambda x: x["added"]) if c else None
        authors = {}
        for x in c:
            authors[x["author"]] = authors.get(x["author"], 0) + 1
        return {"commits": len(c), "active_days": len(days), "span_days": round(span, 1),
                "first_day": days[0] if days else None, "last_day": days[-1] if days else None,
                "biggest_commit_share": round(biggest["added"] / float(total_added), 3) if biggest else 0.0,
                "biggest_commit": biggest["hash"] if biggest else None,
                "authors": authors}

    # ---- blame -----------------------------------------------------------------
    def _load_blame(self):
        """Lines at HEAD per author, per file (git blame). Whitespace-only changes are ignored."""
        self.blame = {}             # path -> {author: lines}
        self.blame_lines = {}       # path -> [(author, commit sha or None)] one per line
        paths = [p for p in self.code_paths()][:MAX_BLAME_FILES]
        authors = sorted(set(c["author"] for c in self.commits))
        if len(authors) == 1:
            # One author in the whole history: every line is theirs. No need to run git blame.
            for path in paths:
                n = len(self.files[path])
                self.blame[path] = {authors[0]: n}
                self.blame_lines[path] = [(authors[0], None)] * n
            return

        sha_re = re.compile(r"^([0-9a-f]{40}) \d+ \d+")

        def one(path):
            try:
                out = self.git.text("blame", "-w", "--line-porcelain", "main", "--", path)
            except RuntimeError:
                return path, None
            rows, sha = [], None
            for line in out.splitlines():
                m = sha_re.match(line)
                if m:
                    sha = m.group(1)
                elif line.startswith("author "):
                    rows.append((line[7:], sha))
            return path, rows

        # A file that only one author ever touched belongs entirely to that author: no git blame needed.
        # (renames are off in the history, so a path is one file for its whole life)
        touched = {}
        for c in self.commits:
            for pth, _a, _d in c["files"]:
                touched.setdefault(pth, []).append(c)
        shared = []
        for path in paths:
            who = set(c["author"] for c in touched.get(path, []))
            if len(who) == 1:
                author = next(iter(who))
                n = len(self.files[path])
                self.blame[path] = {author: n}
                self.blame_lines[path] = [(author, touched[path][-1]["hash"])] * n
            else:
                shared.append(path)

        with ThreadPoolExecutor(max_workers=8) as pool:
            for path, rows in pool.map(one, shared):
                if rows is not None:
                    per = {}
                    for a, _s in rows:
                        per[a] = per.get(a, 0) + 1
                    self.blame[path] = per
                    self.blame_lines[path] = rows

    def blame_totals(self):
        tot = {}
        for per in self.blame.values():
            for a, n in per.items():
                tot[a] = tot.get(a, 0) + n
        return tot

    # ---- symbols ---------------------------------------------------------------
    def _symbols(self):
        out = []  # dicts: path, name, kind, start, end
        for path in self.code_paths():
            lang = CODE_EXT[os.path.splitext(path)[1].lower()]
            rx = SYMBOL_RES.get(lang)
            if not rx:
                continue
            lines = self.files[path]
            found = []
            for i, line in enumerate(lines, 1):
                m = rx.match(line)
                if not m:
                    continue
                groups = [g for g in m.groups()[1:] if g]
                if lang == "Python":
                    kind, name = groups[0], groups[1]
                else:
                    name = groups[-1]
                    kind = groups[0] if groups[0] in ("class", "interface", "enum", "struct", "record", "function") else "function"
                if name in KEYWORDS_NOT_SYMBOLS:
                    continue
                found.append({"path": path, "name": name, "kind": kind, "start": i, "indent": len(m.group(1))})
            for k, s in enumerate(found):
                end = len(lines)
                for nxt in found[k + 1:]:
                    if nxt["indent"] <= s["indent"]:
                        end = nxt["start"] - 1
                        break
                while end > s["start"] and not lines[end - 1].strip():
                    end -= 1
                s["end"] = max(end, s["start"])
                out.append(s)
        return out

    # ---- tests -----------------------------------------------------------------
    def _tests(self):
        """Count test declarations in test files for each declaration style."""
        per_style = {}
        sites = {}
        for path in self.files:
            if not self.is_test(path) or os.path.splitext(path)[1].lower() not in CODE_EXT:
                continue
            for i, line in enumerate(self.files[path], 1):
                for style, rx in TEST_PATTERNS.items():
                    if rx.match(line):
                        per_style[style] = per_style.get(style, 0) + 1
                        sites.setdefault(style, []).append((path, i))
        files = sorted(p for p in self.files if self.is_test(p) and os.path.splitext(p)[1].lower() in CODE_EXT)
        return {"counts": per_style, "sites": sites, "files": files}

    # ---- dependencies ----------------------------------------------------------
    def _deps(self):
        third_party = []  # (kind, name, path, line)
        std = _stdlib_names()
        local_mods = set()
        for p in self.all_paths:
            local_mods.add(os.path.splitext(os.path.basename(p))[0])
            top = p.split("/")[0]
            local_mods.add(os.path.splitext(top)[0])
        manifests = []
        for path, lines in self.files.items():
            base = os.path.basename(path)
            if base == "package.json":
                manifests.append(path)
                try:
                    data = json.loads("\n".join(lines))
                except ValueError:
                    data = {}
                for key in ("dependencies", "devDependencies"):
                    for dep in sorted((data.get(key) or {})):
                        ln = next((i for i, l in enumerate(lines, 1) if '"%s"' % dep in l), 1)
                        third_party.append((key, dep, path, ln))
            elif base in ("requirements.txt", "pyproject.toml", "pom.xml", "build.gradle", "Cargo.toml", "go.mod"):
                manifests.append(path)
                if base == "requirements.txt":
                    for i, l in enumerate(lines, 1):
                        s = l.strip()
                        if s and not s.startswith("#"):
                            third_party.append(("requirements", re.split(r"[=<>~! ]", s)[0], path, i))
        for path in self.code_paths():
            lang = CODE_EXT[os.path.splitext(path)[1].lower()]
            for i, line in enumerate(self.files[path], 1):
                if lang == "Python":
                    m = re.match(r"^\s*(?:import|from)\s+([A-Za-z_]\w*)", line)
                    if m and m.group(1) not in std and m.group(1) not in local_mods:
                        third_party.append(("import", m.group(1), path, i))
                elif lang in ("JavaScript", "TypeScript"):
                    m = re.search(r"(?:require\s*\(|from\s+)[\"']([^\"'./][^\"']*)[\"']", line)
                    if m and not m.group(1).startswith("node:"):
                        name = m.group(1).split("/")[0]
                        if name not in ("fs", "path", "http", "https", "url", "os", "util", "crypto", "assert",
                                        "events", "stream", "child_process", "readline", "zlib", "net", "buffer",
                                        "querystring", "string_decoder", "timers", "vm", "worker_threads"):
                            third_party.append(("require", name, path, i))
                elif lang == "Java":
                    m = re.match(r"^\s*import\s+(?:static\s+)?([\w.]+)", line)
                    if m and not m.group(1).startswith(("java.", "javax.")):
                        root = m.group(1).split(".")[0]
                        if not any(("/" + root + "/") in "/" + p or p.startswith(root + "/") for p in self.all_paths):
                            third_party.append(("import", m.group(1), path, i))
        return {"third_party": third_party, "manifests": manifests}

    # ---- entry points ----------------------------------------------------------
    def _entry_points(self):
        eps = []
        for path in self.all_paths:
            base = os.path.basename(path)
            if base in ("main.py", "__main__.py", "server.js", "index.js", "app.js", "main.cpp", "Main.java",
                        "main.go", "main.rs", "demo.py", "cli.py"):
                eps.append(path)
        return eps

    # ---- convenience -----------------------------------------------------------
    def find_lines(self, pattern, paths=None, flags=re.I):
        rx = re.compile(pattern, flags)
        hits = []
        for path in (paths if paths is not None else sorted(self.files)):
            for i, line in enumerate(self.files.get(path, []), 1):
                if rx.search(line):
                    hits.append((path, i))
        return hits


# ---- comments are not code -------------------------------------------------
def split_comments(lang, lines):
    """Split source lines into (code, comments): same length as `lines`, comment text moved out of the code.

    A comment can say anything, so a claim is checked against the code with comments and docstrings
    blanked. Strings stay in the code. The scan is approximate (no regex literals, no here-documents)
    and errs towards calling too little a comment.
    """
    code, com = [], []
    if lang == "Python":
        in_triple = None
        for l in lines:
            if in_triple:
                end = l.find(in_triple)
                if end >= 0:
                    com.append(l[:end + 3]); code.append(l[end + 3:]); in_triple = None
                else:
                    com.append(l); code.append("")
                continue
            s = l.lstrip()
            if s.startswith(("'''", '"""')):
                d = s[:3]
                end = s.find(d, 3)
                if end >= 0:
                    com.append(l); code.append("")
                else:
                    in_triple = d; com.append(l); code.append("")
                continue
            q, i, cut = None, 0, None
            while i < len(l):
                ch = l[i]
                if q:
                    if ch == "\\":
                        i += 1
                    elif ch == q:
                        q = None
                elif ch in "\"'":
                    q = ch
                elif ch == "#":
                    cut = i
                    break
                i += 1
            code.append(l if cut is None else l[:cut]); com.append("" if cut is None else l[cut:])
        return code, com
    if lang == "Shell":
        for l in lines:
            i = l.find("#")
            if i == 0 or (i > 0 and l[i - 1] in " \t"):
                code.append(l[:i]); com.append(l[i:])
            else:
                code.append(l); com.append("")
        return code, com
    in_block = False
    for l in lines:
        c, m, i, q = [], [], 0, None
        while i < len(l):
            two = l[i:i + 2]
            if in_block:
                if two == "*/":
                    in_block = False; m.append("*/"); i += 2
                else:
                    m.append(l[i]); i += 1
                continue
            ch = l[i]
            if q:
                c.append(ch)
                if ch == "\\" and i + 1 < len(l):
                    c.append(l[i + 1]); i += 2
                elif ch == q:
                    q = None
                    i += 1
                else:
                    i += 1
            elif ch in "\"'`":
                q = ch; c.append(ch); i += 1
            elif two == "//":
                m.append(l[i:]); i = len(l)
            elif two == "/*":
                in_block = True; m.append("/*"); i += 2
            else:
                c.append(ch); i += 1
        code.append("".join(c)); com.append("".join(m))
    return code, com


def code_view(facts, path):
    """(code lines, comment lines) of a source file, cached. Non-source files come back unchanged."""
    cache = getattr(facts, "_code_view", None)
    if cache is None:
        cache = facts._code_view = {}
    if path not in cache:
        lines = facts.files[path]
        lang = CODE_EXT.get(os.path.splitext(path)[1].lower())
        if lang in ("Python", "Shell", "JavaScript", "TypeScript", "Java", "C++", "C", "Go", "Rust", "Kotlin", "C#", "PHP", "Ruby"):
            cache[path] = split_comments(lang if lang != "Ruby" else "Shell", lines)
        else:
            cache[path] = (lines, [""] * len(lines))
    return cache[path]