"""Phase 9: the added features: coaching hints, evidence map, HTML export, code similarity, boilerplate, web demo."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from interviewer import Copilot, similarity, templates  # noqa: E402
from interviewer.rank import rank_reports  # noqa: E402
from interviewer.repo import RepoFacts  # noqa: E402
from tests.helpers import KIT, kit_available  # noqa: E402
from tests.sim import VAGUE, finish, run  # noqa: E402

TMP = tempfile.mkdtemp(prefix="phase9_")


def _rm(path):
    def onerror(func, p, _e):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, onerror=onerror)


def tearDownModule():
    _rm(TMP)


def make_repo(name, files, author="Ann Lee", messages=None):
    """A git repository on branch main; one commit per entry of `files` (list of dicts path -> text)."""
    path = os.path.join(TMP, name)
    os.makedirs(path)
    env = dict(os.environ, GIT_AUTHOR_NAME=author, GIT_AUTHOR_EMAIL="a@x.io", GIT_COMMITTER_NAME=author, GIT_COMMITTER_EMAIL="a@x.io")

    def git(*a):
        subprocess.run(["git", "-C", path] + list(a), env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    git("init", "-q", "-b", "main")
    for i, batch in enumerate(files):
        for p, text in batch.items():
            full = os.path.join(path, p)
            os.makedirs(os.path.dirname(full) or path, exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        git("add", "-A")
        git("commit", "-q", "-m", (messages or ["commit number %d for the feature" % i] * len(files))[i])
    return path


APP = """
import csv


def load_rows(path):
    rows = []
    with open(path) as handle:
        for record in csv.reader(handle):
            if len(record) < 3:
                continue
            rows.append({"name": record[0], "amount": float(record[1]), "kind": record[2]})
    return rows


def total_by_kind(rows):
    totals = {}
    for row in rows:
        totals[row["kind"]] = totals.get(row["kind"], 0.0) + row["amount"]
    return totals


def format_report(totals):
    lines = []
    for kind in sorted(totals):
        lines.append("%s: %.2f" % (kind, totals[kind]))
    return "\\n".join(lines)


def main(path):
    rows = load_rows(path)
    for line in format_report(total_by_kind(rows)).split("\\n"):
        print(line)
"""


def rename(text):
    for a, b in (("load_rows", "read_table"), ("total_by_kind", "sum_groups"), ("format_report", "render_text"),
                 ("rows", "items"), ("record", "cells"), ("totals", "acc"), ("handle", "fh"), ("lines", "out"), ("kind", "group")):
        text = text.replace(a, b)
    return text


OTHER = """
class Node:
    def __init__(self, key):
        self.key = key
        self.left = None
        self.right = None


class Tree:
    def __init__(self):
        self.root = None
        self.size = 0

    def insert(self, key):
        if self.root is None:
            self.root = Node(key)
            self.size += 1
            return
        cur = self.root
        while True:
            if key < cur.key:
                if cur.left is None:
                    cur.left = Node(key)
                    self.size += 1
                    return
                cur = cur.left
            elif key > cur.key:
                if cur.right is None:
                    cur.right = Node(key)
                    self.size += 1
                    return
                cur = cur.right
            else:
                return

    def walk(self, node=None, out=None):
        out = [] if out is None else out
        node = node or self.root
        if node.left:
            self.walk(node.left, out)
        out.append(node.key)
        if node.right:
            self.walk(node.right, out)
        return out
"""


class Similarity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = RepoFacts("a", make_repo("sim_a", [{"app.py": APP}]))
        cls.b = RepoFacts("b", make_repo("sim_b", [{"main.py": rename(APP)}], author="Bob Roy"))
        cls.c = RepoFacts("c", make_repo("sim_c", [{"tree.py": OTHER}], author="Cy Dee"))
        cls.d = RepoFacts("d", make_repo("sim_d", [{"app.py": "# a long comment about the program\n" + APP + "\n# trailing note\n"}], author="Di Eve"))

    def fp(self, f):
        return similarity.fingerprint(f, "r")

    def test_renamed_copy_matches(self):
        r = similarity.compare(self.fp(self.a), self.fp(self.b))
        self.assertGreaterEqual(r["overlap"], 0.85, r)

    def test_unrelated_code_does_not_match(self):
        r = similarity.compare(self.fp(self.a), self.fp(self.c))
        self.assertLess(r["overlap"], 0.2, r)

    def test_comments_do_not_matter(self):
        r = similarity.compare(self.fp(self.a), self.fp(self.d))
        self.assertGreaterEqual(r["overlap"], 0.95, r)

    def test_small_projects_are_not_compared(self):
        tiny = RepoFacts("t", make_repo("sim_t", [{"x.py": "def f():\n    return 1\n"}]))
        self.assertIsNone(similarity.compare(self.fp(tiny), self.fp(self.a)))

    def test_cross_check_never_pairs_a_candidate_with_itself(self):
        e = [{"candidate": "x", "project": "p1", "fp": self.fp(self.a)}, {"candidate": "x", "project": "p2", "fp": self.fp(self.b)}]
        self.assertEqual(similarity.cross_check(e), [])
        e[1]["candidate"] = "y"
        pairs = similarity.cross_check(e)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["level"], "strong")

    def test_common_code_in_many_candidates_is_dropped(self):
        prints = [{"candidate": "c%d" % i, "project": "p", "fp": self.fp(self.a)} for i in range(5)]
        self.assertEqual(similarity.cross_check(prints), [])  # shared by five: library or template, not a pair
        three = prints[:2] + [{"candidate": "c", "project": "p", "fp": self.fp(self.c)}]
        self.assertTrue(similarity.cross_check(three))  # only two share it: reported

    def test_matching_blocks_point_at_real_lines(self):
        blocks = similarity.matching_blocks(self.a, self.b)
        self.assertTrue(blocks)
        path, s, e, other, hits = blocks[0]
        self.assertIn(path, self.a.files)
        self.assertTrue(1 <= s <= e <= len(self.a.files[path]))
        self.assertIn(other, self.b.files)

    def test_deterministic_across_processes(self):
        code = ("import sys,json;sys.path.insert(0,%r);from interviewer import similarity;from interviewer.repo import RepoFacts;"
                "f=RepoFacts('a',%r);print(json.dumps(similarity.fingerprint(f,'a')['hashes'][:20]))" % (ROOT, self.a.path))
        outs = set(subprocess.run([sys.executable, "-c", code], env=dict(os.environ, PYTHONHASHSEED=str(s)), stdout=subprocess.PIPE).stdout for s in (1, 99))
        self.assertEqual(len(outs), 1)

    def test_rank_adds_overlap_note_but_keeps_order(self):
        if not kit_available():
            self.skipTest("starter kit not found")
        jd = os.path.join(KIT, "candidates", "candidate_01", "job_description.md")

        def rep(cid, f):
            return {"candidate": cid, "report": {"verdict": "Inconclusive", "skills": {}, "job_fit": [], "projects": [],
                                                 "fingerprints": {"p": self.fp(f)}}}
        with_overlap = rank_reports(jd, [rep("cand_a", self.a), rep("cand_b", self.b)])
        without = rank_reports(jd, [rep("cand_a", self.a), rep("cand_b", self.c)])
        self.assertEqual([r["candidate"] for r in with_overlap["ranking"]], [r["candidate"] for r in without["ranking"]])
        self.assertTrue(with_overlap["code_overlap"])
        self.assertIn("Code overlap", with_overlap["ranking"][0]["reason"])
        self.assertEqual(without["code_overlap"], [])


class Boilerplate(unittest.TestCase):
    def test_react_scaffold_and_vendored_code_are_found(self):
        cra = {
            "src/App.js": "import logo from './logo.svg';\nfunction App() {\n  return <p>Edit <code>src/App.js</code> and\n save to reload.</p>\n}\nexport default App;\n",
            "src/reportWebVitals.js": "const reportWebVitals = onPerfEntry => {};\nexport default reportWebVitals;\n",
            "src/index.js": "import reportWebVitals from './reportWebVitals';\nreportWebVitals();\n",
            "src/mine.js": "\n".join("export function f%d(a) { return a + %d; }" % (i, i) for i in range(40)) + "\n",
            "vendor/lib.js": "\n".join("var x%d = %d;" % (i, i) for i in range(200)) + "\n",
        }
        f = RepoFacts("cra", make_repo("boiler_cra", [cra]))
        a = templates.analyse(f)
        self.assertIn("create-react-app", a["scaffolds"])
        self.assertEqual(a["files"]["vendor/lib.js"], "vendored")
        self.assertEqual(a["files"]["src/reportWebVitals.js"], "scaffold:create-react-app")
        self.assertNotIn("src/mine.js", a["files"])
        self.assertTrue(a["flag"])
        self.assertIn("boilerplate", templates.describe(f))

    def test_plain_project_has_no_boilerplate(self):
        f = RepoFacts("plain", make_repo("boiler_plain", [{"app.py": APP}]))
        a = templates.analyse(f)
        self.assertEqual((a["boilerplate_lines"], a["scaffolds"], a["flag"]), (0, {}, False))
        self.assertIsNone(templates.describe(f))

    def test_generated_and_minified_files(self):
        files = {"gen.py": "# This file was generated by a tool. DO NOT EDIT.\n" + "x = 1\n" * 30,
                 "app.js": "var a=1;" + "b=2;" * 300 + "\n", "real.py": APP}
        a = templates.analyse(RepoFacts("g", make_repo("boiler_gen", [files])))
        self.assertEqual(a["files"]["gen.py"], "generated")
        self.assertEqual(a["files"]["app.js"], "minified")

    def test_fingerprints_skip_boilerplate(self):
        cra = {"src/reportWebVitals.js": "const reportWebVitals = () => {};\nexport default reportWebVitals;\n",
               "src/index.js": "import reportWebVitals from './reportWebVitals';\n", "src/App.js": "Learn React\nEdit \n<code>src/App.js</code> and save to reload\n",
               "vendor/big.py": APP}
        f = RepoFacts("v", make_repo("boiler_fp", [cra]))
        self.assertNotIn("vendor/big.py", similarity.file_fingerprints(f))


@unittest.skipUnless(kit_available(), "starter kit not found")
class Features(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, _brief, cls.tr = run("candidate_05", max_turns=4)
        cls.notes, cls.report = finish(cls.c)

    def test_coaching_is_read_only(self):
        a, _b, _t = run("candidate_05", max_turns=0)
        before = a.suggest()
        for _ in range(3):
            a.coaching()
        self.assertEqual(a.suggest(), before)
        c2 = Copilot()
        c2.start(**self.c.calls[0]["params"])
        s1 = c2.suggest()
        c3 = Copilot()
        c3.start(**self.c.calls[0]["params"])
        c3.coaching()
        self.assertEqual(c3.suggest(), s1)

    def test_coaching_names_the_flagged_risk_first(self):
        a, _b, _t = run("candidate_05", max_turns=0)
        co = a.coaching()
        self.assertEqual(co["questions_left"], 10)
        self.assertEqual(co["gaps"][0]["severity"], "high")
        self.assertTrue(co["next_best"]["question"])
        self.assertLessEqual(len(co["gaps"]), 6)

    def test_coaching_evidence_is_valid(self):
        co = self.c.coaching()
        for g in co["gaps"]:
            self.assertEqual(g["evidence"], self.c.prep["checker"].clean(g["evidence"]))

    def test_coaching_stops_at_the_limit(self):
        c, _b, _t = run("candidate_05", max_turns=10)
        self.assertEqual(c.coaching()["questions_left"], 0)
        self.assertIsNone(c.coaching()["next_best"])

    def test_gap_closes_when_asked(self):
        a, _b, _t = run("candidate_05", max_turns=0)
        first = a.coaching()["gaps"][0]
        a.suggest()
        a.asked(first["question"])
        a.record("I wrote it all locally and committed once, see public/js/app.js.")
        ids = [g["id"] for g in a.coaching()["gaps"]]
        self.assertNotIn(first["id"], ids)

    def test_report_has_extra_fields(self):
        for k in ("evidence_map", "boilerplate", "fingerprints"):
            self.assertIn(k, self.report)
        for name, m in self.report["evidence_map"].items():
            self.assertTrue(0.0 <= m["coverage"] <= 1.0 and 0.0 <= m["answered"] <= m["coverage"] + 1e-9)
            for f in m["files"]:
                self.assertIn(f["heat"], (0, 1, 2, 3))

    def test_coverage_grows_with_the_interview(self):
        short, _b, _t = run("candidate_01", max_turns=2)
        long_, _b2, _t2 = run("candidate_01", max_turns=8)
        cov = lambda c: sum(m["coverage"] for m in c.report()["evidence_map"].values())  # noqa: E731
        self.assertGreater(cov(long_), cov(short))

    def test_export_escapes_everything(self):
        c, _b, _t = run("candidate_05", max_turns=1, answer=lambda c, t: "<script>alert(1)</script> <img src=x onerror=alert(2) & more>")
        html = c.export_html()
        self.assertNotIn("<script>alert(1)", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("http://", html.replace("http://www.w3.org", ""))  # no external file
        self.assertNotIn("<script", html)  # the page has no script at all

    def test_export_contains_verdict_and_evidence(self):
        html = self.c.export_html()
        self.assertIn("Overall verdict", html)
        self.assertIn(self.report["verdict"], html)
        self.assertIn("What the interview touched", html)
        self.assertIn("Heuristics used", html)

    def test_export_is_reproducible(self):
        self.assertEqual(self.c.export_html(report=self.report), self.c.export_html(report=self.report))

    def test_same_candidate_twice_gives_no_overlap_with_itself(self):
        entries = [{"candidate": "x", "report": self.report}]
        self.assertEqual(rank_reports({"path": os.path.join(KIT, "candidates", "candidate_05", "job_description.md")}, entries)["code_overlap"], [])


@unittest.skipUnless(kit_available(), "starter kit not found")
class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(ROOT, "web"))
        import server
        cls.server = server
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def call(self, path, body=None):
        url = "http://127.0.0.1:%d%s" % (self.port, path)
        req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            try:
                return e.code, e.read(), e.headers
            finally:
                e.close()

    def test_flow(self):
        code, raw, h = self.call("/")
        self.assertEqual(code, 200)
        self.assertIn(b"AI Interviewer", raw)
        self.assertIn(b"/assets/mountains.png", raw)
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        code, image, image_headers = self.call("/assets/mountains.png")
        self.assertEqual(code, 200)
        self.assertEqual(image_headers["Content-Type"], "image/png")
        self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))
        code, raw, _ = self.call("/api/start", {"candidate": "candidate_01", "mode": "copilot"})
        self.assertEqual(code, 200)
        self.assertIn("summary", json.loads(raw)["brief"])
        sug = json.loads(self.call("/api/suggest", {})[1])["suggestion"]
        self.assertTrue(sug["question"])
        self.assertEqual(self.call("/api/ask", {"question": sug["question"]})[0], 200)
        fb = json.loads(self.call("/api/answer", {"answer": VAGUE})[1])
        self.assertIn("assessment", fb["feedback"])
        self.assertIn("gaps", fb["coaching"])
        rep = json.loads(self.call("/api/report", {})[1])["report"]
        self.assertIn(rep["verdict"], ("Author", "Not Author", "Inconclusive"))
        code, page, _ = self.call("/report.html")
        self.assertEqual(code, 200)
        self.assertIn(b"Overall verdict", page)
        self.assertIn(b"Download report (HTML)", page)
        code, downloaded, headers = self.call("/report.html?download=1")
        self.assertEqual(code, 200)
        self.assertIn('attachment; filename="interview-report-candidate_01.html"', headers["Content-Disposition"])
        self.assertIn(b"Overall verdict", downloaded)
        self.assertIn(b"data:image/png;base64,", downloaded)
        self.assertNotIn(b"download-report", downloaded)  # saved report works without the local server
        rk = json.loads(self.call("/api/ranking", {})[1])["ranking"]
        self.assertEqual([r["candidate"] for r in rk["ranking"]], ["candidate_01"])

    def test_bad_input_is_refused(self):
        self.assertEqual(self.call("/api/start", {"candidate": "../../etc", "mode": "copilot"})[0], 400)
        self.assertEqual(self.call("/api/start", {"candidate": "candidate_01", "mode": "evil"})[0], 400)
        self.assertEqual(self.call("/nope")[0], 404)

    def test_page_does_not_build_html_from_text(self):
        with open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("innerHTML", src)
        self.assertNotIn("document.write", src)
        self.assertNotIn("eval(", src)


class Notebook(unittest.TestCase):
    def test_notebook_is_up_to_date_and_ends_with_the_required_cell(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import make_notebook
        with open(os.path.join(ROOT, "notebook", "ai_interviewer.ipynb"), encoding="utf-8") as fh:
            on_disk = json.load(fh)
        self.assertEqual(on_disk, make_notebook.build(), "run python tools/make_notebook.py")
        last = "".join(on_disk["cells"][-1]["source"]).split()
        self.assertEqual(last, ["from", "harness", "import", "run", "run(Copilot())"])


if __name__ == "__main__":
    unittest.main()