"""Local web demo for the interviewer: a page on http://127.0.0.1:8765 that talks to the same Copilot class.

    python web/server.py [--port 8765] [--kit PATH]

Standard library only, bound to 127.0.0.1 (this machine only), no network use. One interview at a time.
The page never builds HTML from candidate text (it uses textContent); the exported report escapes everything.
"""

import argparse
import base64
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import Copilot  # noqa: E402
from interviewer.loader import candidate_ids, start_args  # noqa: E402
from interviewer.evaluation import dashboard  # noqa: E402

KIT = os.environ.get("KIT") or os.path.join(os.path.dirname(ROOT), "AI-interviewer-starter-kit", "starter-kit")
LOCK = threading.Lock()
BACKGROUND_PATH = os.path.join(ROOT, "web", "assets", "mountains.png")
with open(BACKGROUND_PATH, "rb") as background_file:
    BACKGROUND_DATA = base64.b64encode(background_file.read()).decode("ascii")
REPORT_BACKGROUND_STYLE = (
    ":root{--card:rgba(255,255,255,.4)}"
    "@media(prefers-color-scheme:dark){:root{--card:rgba(12,18,30,.4);--fg:#f5f7fb;--mut:#d2d9e5}}"
    "body{min-height:100vh;isolation:isolate}"
    "body::before{content:'';position:fixed;inset:-20px;background:url('data:image/png;base64,%s') center/cover no-repeat;"
    "filter:blur(12px);opacity:.7;pointer-events:none;z-index:0}"
    "body>main{position:relative;z-index:1}"
    "pre{background:rgba(255,255,255,.35)}"
    "@media(prefers-color-scheme:dark){pre{background:rgba(7,13,25,.45)}}"
    "@media print{body::before{display:none}}" % BACKGROUND_DATA
)
DOWNLOAD_STYLE = (
    "a.download-report{display:inline-block;margin:0 0 16px;padding:8px 14px;border-radius:8px;"
    "background:var(--acc);color:#fff;text-decoration:none;font-weight:600}"
    "@media print{a.download-report{display:none}}"
)
DOWNLOAD_LINK = '<a class="download-report" href="/report.html?download=1">Download report (HTML)</a>'


class Session(object):
    def __init__(self):
        self.copilot = None
        self.candidate = None
        self.mode = None
        self.jd_path = None
        self.finished = {}  # candidate id -> report (for the ranking view)
        self.ended = False


S = Session()


def candidates():
    return candidate_ids(KIT, os.path.join(ROOT, "candidates_extra"))


def _state():
    d = S.copilot.dialogue
    return {"candidate": S.candidate, "mode": S.mode, "asked": len(d.turns), "limit": 10, "ended": S.ended}


def api(method, path, body):
    """(status, json-able) for one API call. Errors come back as {"error": text}."""
    if path == "/api/candidates":
        return 200, {"candidates": sorted(candidates()), "finished": sorted(S.finished)}
    if path == "/api/evaluation" and method == "GET":
        return 200, {"evaluation": dashboard(os.path.join(ROOT, "doc", "phase6_results.json"))}
    if path == "/api/start" and method == "POST":
        cid, mode = body.get("candidate"), body.get("mode", "copilot")
        found = candidates()
        if cid not in found or mode not in ("copilot", "ai_only"):
            return 400, {"error": "unknown candidate or mode"}
        args = start_args(found[cid], mode)
        S.copilot, S.candidate, S.mode, S.ended = Copilot(), cid, mode, False
        S.jd_path = args["job_description"]["path"]
        brief = S.copilot.start(**args)
        return 200, {"brief": brief, "state": _state()}
    if S.copilot is None:
        return 409, {"error": "start an interview first"}
    c = S.copilot
    if path == "/api/challenge" and method == "GET":
        remaining = 10 - len(c.dialogue.turns)
        choices = [slot for slot in c.dialogue.bank if slot.get("challenge") and slot["key"] not in c.dialogue.used]
        if not remaining or not choices:
            return 200, {"challenge": None, "reason": "No challenge is available within the question limit."}
        slot = choices[0]
        c.dialogue.pending = slot
        return 200, {
            "challenge": {
                "question": slot["text"],
                "reason": slot["reason"],
                "project": slot["project"],
                "evidence": slot["evidence"],
            }
        }
    if path == "/api/code-search" and method == "POST":
        project = c.dialogue.by_name.get(body.get("project"))
        query = str(body.get("query", ""))[:100]
        if not project or not query.strip():
            return 400, {"error": "choose a project and enter a query"}
        index = project.facts.code_index
        hits = index.search(query)
        return 200, {
            "status": index.status,
            "hits": hits,
            "traces": {d["name"]: index.trace(d["name"]) for d in hits[:3]},
        }
    if path == "/api/suggest":
        exclude_key = None
        if body.get("again") and c.dialogue.pending:
            exclude_key = c.dialogue.pending["key"]
        s = c.suggest(exclude_key=exclude_key)
        if s["question"] is None:
            S.ended = True
        return 200, {"suggestion": s, "state": _state()}
    if path == "/api/ask" and method == "POST":
        q = (body.get("question") or "").strip()
        if not q:
            return 400, {"error": "empty question"}
        c.asked(q)
        return 200, {"state": _state()}
    if path == "/api/answer" and method == "POST":
        fb = c.record(body.get("answer") or "")
        return 200, {"feedback": fb, "coaching": c.coaching(), "state": _state()}
    if path == "/api/coaching":
        return 200, {"coaching": c.coaching()}
    if path == "/api/notes":
        return 200, {"notes": c.notes()}
    if path == "/api/report":
        r = c.report()
        S.ended = True
        S.finished[S.candidate] = r
        return 200, {"report": r, "state": _state()}
    if path == "/api/ranking":
        if not S.finished:
            return 200, {"ranking": {"ranking": [], "code_overlap": []}}
        entries = [{"candidate": k, "report": v} for k, v in sorted(S.finished.items())]
        return 200, {"ranking": Copilot().rank({"path": S.jd_path}, entries)}
    return 404, {"error": "not found"}


class Handler(BaseHTTPRequestHandler):
    server_version = "Interviewer/1"

    def log_message(self, *a):
        pass

    def _send(self, code, data, ctype, attachment=None):
        raw = data if isinstance(data, bytes) else data.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'",
        )
        if attachment:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % attachment)
        self.end_headers()
        self.wfile.write(raw)

    def _handle(self, method):
        url = urlparse(self.path)
        path = url.path
        if method == "GET" and path in ("/", "/index.html"):
            with open(os.path.join(ROOT, "web", "index.html"), "rb") as fh:
                return self._send(200, fh.read(), "text/html; charset=utf-8")
        if method == "GET" and path == "/assets/mountains.png":
            with open(BACKGROUND_PATH, "rb") as fh:
                return self._send(200, fh.read(), "image/png")
        if method == "GET" and path == "/report.html":
            with LOCK:
                if S.copilot is None:
                    return self._send(409, "start an interview first", "text/plain; charset=utf-8")
                page = S.copilot.export_html(title="Interview report: %s" % S.candidate)
                candidate = S.candidate
            page = page.replace("</style>", REPORT_BACKGROUND_STYLE + "</style>", 1)
            if parse_qs(url.query).get("download") == ["1"]:
                safe_name = re.sub(r"[^A-Za-z0-9_-]", "-", candidate).strip("-") or "candidate"
                return self._send(200, page, "text/html; charset=utf-8", "interview-report-%s.html" % safe_name)
            page = page.replace("</style>", DOWNLOAD_STYLE + "</style>", 1)
            page = page.replace("<main>", "<main>" + DOWNLOAD_LINK, 1)
            return self._send(200, page, "text/html; charset=utf-8")
        if not path.startswith("/api/"):
            return self._send(404, "not found", "text/plain; charset=utf-8")
        body = {}
        if method == "POST":
            n = int(self.headers.get("Content-Length") or 0)
            if n > 200000:
                return self._send(413, json.dumps({"error": "too large"}), "application/json")
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except ValueError:
                return self._send(400, json.dumps({"error": "bad json"}), "application/json")
        try:
            with LOCK:
                code, data = api(method, path, body)
        except Exception as exc:  # shown to the user of the demo, the server keeps running
            code, data = 500, {"error": "%s: %s" % (type(exc).__name__, exc)}
        self._send(code, json.dumps(data), "application/json")

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


def main():
    global KIT
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--kit", default=KIT)
    a = ap.parse_args()
    KIT = a.kit
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print("Interviewer demo on http://127.0.0.1:%d (Ctrl+C to stop)" % a.port, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()