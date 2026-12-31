"""Build `start` arguments for a sample candidate folder the way the harness does."""
import json
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KIT = os.environ.get("KIT") or os.path.join(os.path.dirname(ROOT), "AI-interviewer-starter-kit", "starter-kit")
_CACHE = os.path.join(tempfile.gettempdir(), "ai_interviewer_test_clones")

EXTRA = os.path.join(ROOT, "candidates_extra")


def candidate_folder(candidate):
    """The folder of a sample candidate (starter kit) or of an extra one (candidates_extra)."""
    kit = os.path.join(KIT, "candidates", candidate)
    return kit if os.path.isdir(kit) else os.path.join(EXTRA, candidate)


def kit_available():
    return os.path.isdir(os.path.join(KIT, "candidates"))


def start_args(candidate, mode="copilot", job_description=None, repo_override=None, resume_text=None):
    """Arguments for Copilot.start. Repos are cloned (once) into a temp folder.

    repo_override: {repo name: path of a ready clone} to test modified repositories.
    """
    folder = candidate_folder(candidate)
    with open(os.path.join(folder, "candidate.json"), encoding="utf-8") as fh:
        cj = json.load(fh)
    os.makedirs(_CACHE, exist_ok=True)
    repos = []
    for r in cj["repos"]:
        if repo_override and r["name"] in repo_override:
            path = repo_override[r["name"]]
        else:
            path = os.path.join(_CACHE, "%s-%s" % (candidate, r["name"]))
            if not os.path.isdir(path):
                subprocess.run(["git", "clone", "-q", os.path.join(folder, r["bundle"]), path], check=True)
                subprocess.run(["git", "-C", path, "remote", "remove", "origin"], check=False)
        repos.append({"name": r["name"], "url": r["url"], "path": path})
    builds = []
    for b in cj["build_results"]:
        builds.append({
            "repo": b["repo"], "status": b["status"], "environment": b["environment"],
            "build_command": b["build_command"], "build_exit_code": b["build_exit_code"],
            "build_log_path": os.path.join(folder, b["build_log"]),
            "run_command": b.get("run_command"), "run_exit_code": b.get("run_exit_code"),
            "run_output_path": os.path.join(folder, b["run_output"]) if b.get("run_output") else None})
    jd = job_description or os.path.join(folder, cj["job_description"])
    return {"resume": {"pdf_path": os.path.join(folder, cj["resume"]["pdf"]),
                       "text_path": resume_text or os.path.join(folder, cj["resume"]["text"])},
            "repos": repos, "job_description": {"path": jd}, "build_results": builds, "mode": mode}


# ---- modified copies of sample repositories (for A/B tests) ---------------------------
import shutil  # noqa: E402


def _rmtree(path):
    """Remove a folder, also read-only git files (Windows keeps pack files read-only)."""
    import stat

    def onerror(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, onerror=onerror)


def _git(path, *args, env=None, check=True):
    e = dict(os.environ)
    e.update(env or {})
    e["FILTER_BRANCH_SQUELCH_WARNING"] = "1"
    return subprocess.run(["git", "-C", path] + list(args), env=e, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def variant_repo(candidate, repo, tag, edits=None, new_files=None, amend_message=None, rename_author=None):
    """A modified copy of a sample repository, with the same number of commits.

    edits: {path: text appended to the file}; new_files: {path: text}; both go into the last commit (amended).
    amend_message: extra text appended to the last commit message.
    rename_author: (name, email) given to every commit (history rewritten).
    Returns the path of the new clone.
    """
    src = start_args(candidate)  # makes sure the base clone exists
    base = next(r["path"] for r in src["repos"] if r["name"] == repo)
    dest = os.path.join(_CACHE, "variant-%s-%s-%s" % (candidate, repo, tag))
    if os.path.isdir(dest):
        _rmtree(dest)
    subprocess.run(["git", "clone", "-q", base, dest], check=True)
    _git(dest, "remote", "remove", "origin", check=False)
    if edits or new_files or amend_message:
        author = _git(dest, "log", "-1", "--format=%an <%ae>").stdout.decode().strip()
        for pth, text in (edits or {}).items():
            with open(os.path.join(dest, pth), "a", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        for pth, text in (new_files or {}).items():
            full = os.path.join(dest, pth)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        _git(dest, "add", "-A")
        msg = _git(dest, "log", "-1", "--format=%B").stdout.decode().rstrip() + ("\n\n" + amend_message if amend_message else "")
        _git(dest, "-c", "user.name=x", "-c", "user.email=x@x", "commit", "--amend", "-q", "--author", author, "-m", msg)
    if rename_author:
        name, email = rename_author
        env = 'export GIT_AUTHOR_NAME="%s"; export GIT_AUTHOR_EMAIL="%s"; export GIT_COMMITTER_NAME="%s"; export GIT_COMMITTER_EMAIL="%s"' % (name, email, name, email)
        _git(dest, "filter-branch", "-f", "--env-filter", env, "--", "main")
        _rmtree(os.path.join(dest, ".git", "refs", "original")) if os.path.isdir(os.path.join(dest, ".git", "refs", "original")) else None
    return dest


def resume_variant(candidate, transform, tag):
    """Write a changed copy of a candidate's resume text; returns the path."""
    folder = candidate_folder(candidate)
    with open(os.path.join(folder, "resume.txt"), encoding="utf-8") as fh:
        text = fh.read()
    out = os.path.join(_CACHE, "resume-%s-%s.txt" % (candidate, tag))
    os.makedirs(_CACHE, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(transform(text))
    return out