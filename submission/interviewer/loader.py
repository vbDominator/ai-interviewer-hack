"""Turn a candidate folder (starter-kit layout) into the arguments of Copilot.start.

Repositories come as git bundles; they are cloned once into a cache folder in the system temp directory.
"""
import json
import os
import subprocess
import tempfile

CACHE = os.path.join(tempfile.gettempdir(), "ai_interviewer_clones")


def candidate_ids(*roots):
    """{candidate id: folder} for every folder with a candidate.json under the given roots (later roots do not override)."""
    found = {}
    for root in roots:
        base = os.path.join(root, "candidates") if os.path.isdir(os.path.join(root, "candidates")) else root
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            folder = os.path.join(base, name)
            if os.path.isfile(os.path.join(folder, "candidate.json")) and name not in found:
                found[name] = folder
    return found


def start_args(folder, mode="copilot", cache=None):
    cache = cache or CACHE
    with open(os.path.join(folder, "candidate.json"), encoding="utf-8") as fh:
        cj = json.load(fh)
    name = os.path.basename(os.path.normpath(folder))
    os.makedirs(cache, exist_ok=True)
    repos = []
    for r in cj["repos"]:
        path = os.path.join(cache, "%s-%s" % (name, r["name"]))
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
    return {"resume": {"pdf_path": os.path.join(folder, cj["resume"]["pdf"]), "text_path": os.path.join(folder, cj["resume"]["text"])},
            "repos": repos, "job_description": {"path": os.path.join(folder, cj["job_description"])},
            "build_results": builds, "mode": mode}