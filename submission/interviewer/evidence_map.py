"""Evidence map: which parts of each repository the interview actually touched.

For every source file: its size, the candidate's share of its lines (git blame), how many commits changed it,
and how far the interview reached into it ("heat"):

    0 not mentioned by any question, claim or answer
    1 a resume claim or the brief points at it
    2 a question was asked about it
    3 the candidate's answer named things that live in it (confirmed in the code)

coverage = share of the ORIGINAL source lines (boilerplate left out) in files with heat 2 or more.
answered = the same for heat 3. The map is a fact about the interview, derived from turns and evidence, and
changes no verdict.
"""
from . import judge as judge_mod
from . import templates

HEURISTICS = {
    "heat_levels": ("0 none, 1 claim or brief, 2 asked, 3 answered with names found there", "an ordinal scale: only the order matters"),
    "map_max_files": (40, "a map of more than 40 files cannot be read at a glance; the largest files come first"),
}


def _paths(evs):
    return [e["path"] for e in evs or [] if e.get("type") == "code" and e.get("path")]


def build(prep, dialogue):
    out = {}
    for p in prep["projects"]:
        f = p.facts
        if f is None:
            continue
        idx = judge_mod.symbol_index(f)
        boiler = templates.analyse(f)["files"]
        heat, asked, named, claimed = {}, {}, {}, set()
        for c in p.claims:
            claimed.update(_paths(c["evidence"]))
        for _text, evs in p.statements:
            claimed.update(_paths(evs))
        for t in dialogue.turns:
            if t.get("project") != p.name:
                continue
            for path in set(_paths(t.get("evidence"))):
                asked[path] = asked.get(path, 0) + 1
            j = t.get("judgement")
            if j:
                for nm in j.get("verified_refs", []):
                    for s in idx.get(nm.lower(), []):
                        named[s["path"]] = named.get(s["path"], 0) + 1
                for path in set(_paths(j.get("evidence"))):
                    if j["label"] in ("specific", "partial"):
                        named[path] = named.get(path, 0) + 1
        files = []
        for path in sorted(f.source_paths()):
            lines = len(f.files[path])
            b = f.blame.get(path, {})
            share = (b.get(p.candidate, 0) / float(sum(b.values()))) if p.candidate and b and sum(b.values()) else None
            h = 3 if named.get(path) else 2 if asked.get(path) else 1 if path in claimed else 0
            files.append({"path": path, "lines": lines, "candidate_share": round(share, 3) if share is not None else None,
                          "commits": sum(1 for c in f.commits if any(x[0] == path for x in c["files"])),
                          "heat": h, "asked": asked.get(path, 0), "named": named.get(path, 0),
                          "boilerplate": boiler.get(path)})
        original = [x for x in files if not x["boilerplate"]]
        olines = sum(x["lines"] for x in original) or 0
        files.sort(key=lambda x: (-x["lines"], x["path"]))
        out[p.name] = {
            "repo": p.repo, "source_lines": sum(x["lines"] for x in files), "original_lines": olines,
            "coverage": round(sum(x["lines"] for x in original if x["heat"] >= 2) / float(olines), 3) if olines else 0.0,
            "answered": round(sum(x["lines"] for x in original if x["heat"] >= 3) / float(olines), 3) if olines else 0.0,
            "files": files[:HEURISTICS["map_max_files"][0]],
        }
    return out