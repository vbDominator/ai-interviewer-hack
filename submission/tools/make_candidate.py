"""Make a candidate folder (starter-kit layout) from YOUR resume, a job description and your repositories.

    python tools/make_candidate.py --id my_test --resume my_resume.pdf --job job.md \\
        --repo https://github.com/me/projA=C:/code/projA --repo https://github.com/me/projB=C:/code/projB

    --resume    a PDF (text is extracted with pdftotext) or a .txt file (a simple PDF is generated from it)
    --job       a job description in markdown; default: the starter kit's ranking job description
    --repo      LINK=SOURCE, once per project. LINK is the repository address written in the resume, SOURCE is a local
                folder or a git address to clone. The source is cloned first, so your own repository is never touched.
    --build-cmd optional: a command run in a clone of every repo (for example "python -m compileall ."); its real result is
                recorded. Without it a "no build was run" record is written, which says so in its log.

The folder is written to candidates_extra/<id> and can then be used by
    bash scripts/demo.sh <id> [copilot|ai_only]     (terminal)
    python web/server.py                        (web page; the candidate appears in the list)

Resume format the parser understands: a PROJECTS heading, then for each project a title line (dates in brackets are
optional), the repository link on the next line, and bullet lines (-, *) with the claims. See the sample resumes.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.environ.get("KIT") or os.path.join(os.path.dirname(ROOT), "AI-interviewer-starter-kit", "starter-kit")


def git(*args, cwd=None, check=True):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def rmtree(path):
    import stat

    def onerror(func, p, _e):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, onerror=onerror)


def simple_pdf(text):
    """A minimal valid PDF holding the text (monospace, several pages). Only so that the harness finds a resume.pdf."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace").decode("latin-1")
    lines = []
    for raw in text.splitlines():
        raw = raw.rstrip()
        while len(raw) > 95:
            lines.append(raw[:95])
            raw = raw[95:]
        lines.append(raw)
    pages = [lines[i:i + 60] for i in range(0, max(1, len(lines)), 60)] or [[]]
    objs = []
    n_pages = len(pages)
    objs.append("<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join("%d 0 R" % (4 + 2 * i) for i in range(n_pages))
    objs.append("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, n_pages))
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    for i, page in enumerate(pages):
        body = "BT /F1 9 Tf 40 800 Td 12 TL\n" + "\n".join("(%s) Tj T*" % esc(l) for l in page) + "\nET"
        objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5 + 2 * i))
        objs.append("<< /Length %d >>\nstream\n%s\nendstream" % (len(body.encode("latin-1", "replace")), body))
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (i, o)).encode("latin-1", "replace")
    xref = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode()
    for off in offsets:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)).encode()
    return bytes(out)


def repo_name(link):
    base = link.rstrip("/").split("/")[-1]
    base = re.sub(r"\.git$", "", base).lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    return base or "repo"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id", required=True)
    ap.add_argument("--resume", required=True)
    ap.add_argument("--job")
    ap.add_argument("--repo", action="append", default=[], help="LINK=SOURCE (local folder or git address)")
    ap.add_argument("--build-cmd")
    ap.add_argument("--out", default=os.path.join(ROOT, "candidates_extra"))
    a = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", a.id):
        sys.exit("--id may only hold letters, digits, - and _")
    if not a.repo:
        sys.exit("give at least one --repo LINK=SOURCE (a resume without repositories can not be checked in code)")
    job = a.job or os.path.join(KIT, "ranking", "job_description.md")
    folder = os.path.join(a.out, a.id)
    if os.path.exists(folder):
        sys.exit("%s already exists; choose another --id or delete the folder" % folder)
    os.makedirs(os.path.join(folder, "repos"))
    os.makedirs(os.path.join(folder, "build_results"))

    # resume
    if a.resume.lower().endswith(".pdf"):
        shutil.copyfile(a.resume, os.path.join(folder, "resume.pdf"))
        done = subprocess.run(["pdftotext", "-layout", a.resume, "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if done.returncode != 0:
            sys.exit("pdftotext is needed to read the PDF (install poppler) or give the resume as a .txt file")
        text = done.stdout.decode("utf-8", "replace")
    else:
        with open(a.resume, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        with open(os.path.join(folder, "resume.pdf"), "wb") as fh:
            fh.write(simple_pdf(text))
    with open(os.path.join(folder, "resume.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    shutil.copyfile(job, os.path.join(folder, "job_description.md"))

    repos, builds = [], []
    tmp = tempfile.mkdtemp(prefix="make_candidate_")
    try:
        for spec in a.repo:
            if "=" not in spec:
                sys.exit("--repo must look like LINK=SOURCE, got %r" % spec)
            link, source = spec.split("=", 1)
            name = repo_name(link)
            if any(r["name"] == name for r in repos):
                sys.exit("two repositories would be called %r" % name)
            work = os.path.join(tmp, name)
            git("clone", "-q", "--no-hardlinks", source, work)
            git("branch", "-M", "main", cwd=work)
            git("bundle", "create", os.path.join(folder, "repos", name + ".bundle"), "HEAD", "main", cwd=work)
            repos.append({"name": name, "url": link, "bundle": "repos/%s.bundle" % name})
            bdir = os.path.join(folder, "build_results", name)
            os.makedirs(bdir)
            if a.build_cmd:
                done = subprocess.run(a.build_cmd, shell=True, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                log = done.stdout.decode("utf-8", "replace")
                ok = done.returncode == 0
                with open(os.path.join(bdir, "build.log"), "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(log or "(no output)\n")
                entry = {"repo": name, "status": "success" if ok else "failure", "environment": "local machine, run by tools/make_candidate.py",
                         "build_command": a.build_cmd, "build_exit_code": done.returncode, "build_log": "build_results/%s/build.log" % name}
                if ok:
                    entry.update({"run_command": "none", "run_exit_code": 0, "run_output": "build_results/%s/run_output.txt" % name})
                    with open(os.path.join(bdir, "run_output.txt"), "w", encoding="utf-8", newline="\n") as fh:
                        fh.write("No run step was configured for this local test.\n")
                else:
                    entry.update({"run_command": None, "run_exit_code": None, "run_output": None})
            else:
                with open(os.path.join(bdir, "build.log"), "w", encoding="utf-8", newline="\n") as fh:
                    fh.write("No build was run: this candidate was made locally for testing.\n")
                with open(os.path.join(bdir, "run_output.txt"), "w", encoding="utf-8", newline="\n") as fh:
                    fh.write("No run step was configured for this local test.\n")
                entry = {"repo": name, "status": "success", "environment": "none (no build was run)", "build_command": "none",
                         "build_exit_code": 0, "build_log": "build_results/%s/build.log" % name, "run_command": "none",
                         "run_exit_code": 0, "run_output": "build_results/%s/run_output.txt" % name}
            builds.append(entry)
    finally:
        rmtree(tmp)
        with open(os.path.join(folder, "candidate.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"id": a.id, "resume": {"pdf": "resume.pdf", "text": "resume.txt"}, "job_description": "job_description.md",
                       "repos": repos, "build_results": builds}, fh, indent=2)
            fh.write("\n")
        print("Candidate written to", folder)
        print("Run it:  bash scripts/demo.sh %s copilot    or    python web/server.py" % a.id)


if __name__ == "__main__":
    main()