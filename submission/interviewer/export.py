"""Export a finished interview as one self-contained HTML page (print it to PDF from any browser).

Everything in the page comes from the report, the preparation and the transcript; every evidence object is
resolved against the repositories (code lines quoted, commit subject shown), so a reader can check a
statement without opening git. All text is escaped: an answer or a README cannot inject markup into the page.
No script, no external file, no network.
"""
import html

from .questions import one_line

CSS = """
:root{--bg:#fff;--fg:#1d2330;--mut:#5b6577;--line:#d9dee7;--card:#f6f8fb;--ok:#1a7f45;--bad:#b3261e;--mid:#8a6100;--acc:#2255cc}
@media (prefers-color-scheme:dark){:root{--bg:#12151c;--fg:#e6e9ef;--mut:#9aa4b5;--line:#2c3342;--card:#1a1f2a;--ok:#5fd08a;--bad:#ff8a80;--mid:#f0c060;--acc:#8fb0ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,Segoe UI,Arial,sans-serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 60px}h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 10px;border-bottom:1px solid var(--line);padding-bottom:6px}
h3{font-size:15px;margin:0 0 6px}.muted{color:var(--mut)}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
.badge{display:inline-block;padding:2px 12px;border-radius:99px;font-weight:600;border:1px solid currentColor}.Author{color:var(--ok)}.Not.Author,.NotAuthor{color:var(--bad)}.Inconclusive{color:var(--mid)}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
pre{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px 10px;overflow:auto;font-size:12.5px;margin:6px 0}
.ev{font-size:13px;margin:6px 0;padding-left:10px;border-left:3px solid var(--acc)}.bar{height:10px;background:var(--line);border-radius:5px;overflow:hidden;min-width:80px}
.bar i{display:block;height:100%;background:var(--acc)}.h0{background:var(--line)}.h1{background:#a9b8d8}.h2{background:#5f86d6}.h3{background:var(--ok)}
.heat{display:inline-block;width:14px;height:14px;border-radius:3px;vertical-align:middle}details summary{cursor:pointer;color:var(--acc)}
.q{font-weight:600}.a{margin:2px 0 8px 14px}@media print{body{background:#fff;color:#000}details{display:block}details>*{display:block}main{max-width:none}}
"""


def esc(x):
    return html.escape("" if x is None else str(x), quote=True)


def _ev(prep, e):
    t = e.get("type")
    if t == "code":
        f = prep["facts"].get(e["repo"])
        head = "%s: %s lines %d-%d" % (e["repo"], e["path"], e["start_line"], e["end_line"])
        body = ""
        if f and e["path"] in f.files:
            lines = f.files[e["path"]][e["start_line"] - 1:e["end_line"]][:12]
            body = "<pre>%s</pre>" % esc("\n".join(lines))
        return "<div class=ev><b>Code</b> %s%s</div>" % (esc(head), body)
    if t == "commit":
        f = prep["facts"].get(e["repo"])
        c = next((c for c in (f.commits if f else []) if c["hash"].startswith(e["commit"])), None)
        det = " &mdash; %s (%s, %s, +%d/-%d)" % (esc(one_line(c["subject"], 100)), esc(c["author"]), esc(c["day"]), c["added"], c["deleted"]) if c else ""
        return "<div class=ev><b>Commit</b> %s %s%s</div>" % (esc(e["repo"]), esc(e["commit"][:10]), det)
    if t == "answer":
        return "<div class=ev><b>Answer, turn %s</b> &ldquo;%s&rdquo;</div>" % (esc(e["turn"]), esc(e.get("quote")))
    if t == "resume":
        return "<div class=ev><b>Resume</b> &ldquo;%s&rdquo;</div>" % esc(e.get("quote"))
    if t == "job_description":
        return "<div class=ev><b>Job description</b> &ldquo;%s&rdquo;</div>" % esc(e.get("quote"))
    if t == "build":
        return "<div class=ev><b>Build</b> %s %s</div>" % (esc(e.get("repo")), ("&ldquo;%s&rdquo;" % esc(e["quote"])) if e.get("quote") else "")
    return ""


def _evs(prep, evs, limit=6):
    evs = list(evs or [])
    if not evs:
        return "<p class=muted>No evidence attached.</p>"
    out = "".join(_ev(prep, e) for e in evs[:limit])
    if len(evs) > limit:
        out += "<details><summary>%d more</summary>%s</details>" % (len(evs) - limit, "".join(_ev(prep, e) for e in evs[limit:]))
    return out


def _level(n):
    return "not shown" if not n else "%d of 4" % n


def _badge(v):
    return "<span class='badge %s'>%s</span>" % (esc(v.replace(" ", "")), esc(v))


def render(prep, dialogue, report, notes=None, title="Interview report"):
    """The whole page as one string."""
    o = []
    o.append("<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
             "<title>%s</title><style>%s</style></head><body><main>" % (esc(title), CSS))
    o.append("<h1>%s</h1><p class=muted>%d question(s) asked. Generated locally from git history, code and the conversation; no model was used.</p>"
             % (esc(title), len(dialogue.turns)))
    o.append("<div class=card><p>Overall verdict: %s</p><p>%s</p>%s</div>" % (_badge(report["verdict"]), esc(report["summary"]), _evs(prep, report["evidence"], 4)))

    o.append("<h2>Projects</h2>")
    for p in report["projects"]:
        o.append("<div class=card><h3>%s %s</h3><p class=muted>%s</p>%s</div>" % (
            esc(p["name"]), _badge(p["verdict"]), esc(p["repo"] or "no repository"), _evs(prep, p["evidence"])))

    o.append("<h2>Skill levels</h2><table><tr><th>Area</th><th>Level</th><th>Evidence</th></tr>")
    for k, v in report["skills"].items():
        o.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(k.replace("_", " ")), esc(_level(v["level"])), _evs(prep, v["evidence"], 2)))
    o.append("</table>")

    o.append("<h2>Fit with the job</h2><table><tr><th>Requirement</th><th>Level</th><th>Evidence</th></tr>")
    for e in report["job_fit"]:
        o.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(e["requirement"]), esc(_level(e["level"])), _evs(prep, e["evidence"], 2)))
    o.append("</table>")

    emap = report.get("evidence_map") or {}
    if emap:
        o.append("<h2>What the interview touched</h2><p class=muted>Heat: <span class='heat h0'></span> not mentioned "
                 "<span class='heat h1'></span> claim or brief <span class='heat h2'></span> asked <span class='heat h3'></span> answered with names found in the file.</p>")
        for name, m in emap.items():
            o.append("<div class=card><h3>%s</h3><p>Questions reached %.0f%% of the original code (%d of %d lines); answers named things in %.0f%% of it.</p>"
                     "<div class=bar><i style='width:%.0f%%'></i></div><table><tr><th>File</th><th>Lines</th><th>Candidate's share</th><th>Commits<th>Heat</th></tr>" % (
                         esc(name), m["coverage"] * 100, round(m["coverage"] * m["original_lines"]), m["original_lines"], m["answered"] * 100, m["coverage"] * 100))
            for f in m["files"]:
                share = "" if f["candidate_share"] is None else "%.0f%%" % (f["candidate_share"] * 100)
                o.append("<tr><td>%s</td><td>%d</td><td>%s</td><td>%d</td><td><span class='heat h%d'></span> %d</td><td>%s</td></tr>" % (
                    esc(f["path"]), f["lines"], share, f["commits"], f["heat"], f["heat"], esc(f["boilerplate"] or "")))
            o.append("</table></div>")

    bp = report.get("boilerplate") or {}
    if any(b["boilerplate_lines"] or b["scaffolds"] for b in bp.values()):
        o.append("<h2>Boilerplate</h2><table><tr><th>Project</th><th>Share</th><th>Scaffolds</th><th>Original lines</th></tr>")
        for name, b in bp.items():
            o.append("<tr><td>%s</td><td>%.0f%%</td><td>%s</td><td>%d</td></tr>" % (esc(name), b["share"] * 100, esc(", ".join(b["scaffolds"]) or "none"), b["original_lines"]))
        o.append("</table>")

    o.append("<h2>Conversation</h2>")
    for t in dialogue.turns:
        j = t.get("judgement") or {}
        o.append("<div class=card><div class=q>%d. %s</div><div class=a>%s</div><p class=muted>%s &middot; %s &middot;level %s</p></div>" % (
            t["turn"], esc(t["question"]), esc(t.get("answer") or "(no answer)"), esc(t.get("area") or "off topic"), esc(j.get("label", "")), esc(j.get("level") or "none")))

    if notes:
        o.append("<h2>Notes</h2><table><tr><th>Status</th><th>Note</th></tr>")
        for key in ("verified", "contradicted", "unclear"):
            for n in notes.get(key, []):
                o.append("<tr><td>%s</td><td>%s</td></tr>" % (esc(key), esc(n.get("text") if isinstance(n, dict) else n)))
        o.append("</table>")

    o.append("<h2>Heuristics used</h2><details><summary>%d numbers, each with its raw value and source</summary><table><tr><th>Name</th><th>Value</th><th>Threshold</th><th>Result</th></tr>" % len(report["heuristics"]))
    for h in report["heuristics"]:
        o.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(h["name"]), esc(h["raw_value"]), esc(h["threshold"]), esc(h["verdict"])))
    o.append("</table></details><p class=muted>The same repositories and answers always give this same page.</p></main></body></html>")
    return "".join(o)