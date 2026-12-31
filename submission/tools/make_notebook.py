"""Build notebook/ai_interviewer.ipynb: a self-contained Kaggle / Colab notebook for the system.

    python tools/make_notebook.py

The notebook carries the whole `interviewer/` package inside itself (a zip, base64 encoded, a few dozen KB), so the
notebook link alone carries our source; the Tree-sitter wheel is installed in setup. Run this tool again after
every change to the code, because the copy inside the notebook does not update itself.

The cells follow the starter kit's notebook example: find the kit, load the system, import the harness, and the
last cell is exactly `from harness import run` / `run(Copilot())` (the harness supplies candidate, script, mode and
output folder through environment variables).
"""
import base64
import io
import json
import os
import subprocess
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.environ.get("KIT") or os.path.join(os.path.dirname(ROOT), "AI-interviewer-starter-kit", "starter-kit")


def package_zip():
    buf = io.BytesIO()
    pkg = os.path.join(ROOT, "interviewer")
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(os.listdir(pkg)):
            if name.endswith(".py"):
                info = zipfile.ZipInfo("interviewer/" + name, date_time=(2026, 1, 1, 0, 0, 0))  # fixed time: same bytes every build
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(os.path.join(pkg, name), "rb") as fh:
                    z.writestr(info, fh.read())
    return base64.b64encode(buf.getvalue()).decode("ascii")


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(True)}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": text.strip("\n").splitlines(True)}


FIND_KIT = '''
import os
import subprocess
import sys

# Optional: the address of the starter kit repository, if the kit is not already in the notebook environment.
STARTER_KIT_URL = ""


def is_kit(folder):
    return os.path.isfile(os.path.join(folder, "harness", "__init__.py")) and os.path.isdir(os.path.join(folder, "candidates"))


def kit_places():
    if os.environ.get("STARTER_KIT_DIR"):
        yield os.environ["STARTER_KIT_DIR"]
    folder = os.getcwd()
    while True:
        yield folder
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    top = "/kaggle/input"
    for folder, subfolders, _files in os.walk(top):
        subfolders.sort()
        depth = folder[len(top):].count(os.sep)
        if depth >= 5:
            del subfolders[:]
        if depth >= 1:
            yield folder
    yield "/content/starter-kit"


KIT_DIR = next((os.path.abspath(place) for place in kit_places() if is_kit(place)), None)
if KIT_DIR is None and STARTER_KIT_URL:
    if not os.path.exists("starter-kit"):
        subprocess.run(["git", "clone", STARTER_KIT_URL, "starter-kit"], check=True)
    if is_kit("starter-kit"):
        KIT_DIR = os.path.abspath("starter-kit")
if KIT_DIR is None:
    raise RuntimeError("The starter kit folder was not found. Set STARTER_KIT_DIR to the folder that contains harness/ and candidates/, then run this cell again.")
sys.path.insert(0, KIT_DIR)
os.environ["STARTER_KIT_DIR"] = KIT_DIR
print("Starter kit folder:", KIT_DIR)
'''

LOAD = '''
import base64
import io
import shutil
import tempfile
import zipfile

# The system itself: the `interviewer` package, carried inside this notebook (no local model).
PACKAGE_ZIP = "{payload}"

if sys.version_info < (3, 11):
    raise RuntimeError("Python 3.11 or newer is needed, this is %s" % sys.version.split()[0])
if shutil.which("git") is None:
    raise RuntimeError("git was not found on the PATH; the system reads the repositories with git")
from importlib.metadata import PackageNotFoundError, version
try:
    from tree_sitter_language_pack import get_parser
    tree_sitter_ready = all(version(name) == wanted for name, wanted in (
        ("tree-sitter-language-pack", "0.10.0"), ("tree-sitter", "0.27.0"),
        ("tree-sitter-c-sharp", "0.25.1"), ("tree-sitter-embedded-template", "0.25.0"),
        ("tree-sitter-yaml", "0.7.2")))
except (ImportError, PackageNotFoundError):
    tree_sitter_ready = False
if not tree_sitter_ready:
    subprocess.run([sys.executable, "-m", "pip", "install", "tree-sitter-language-pack==0.10.0", "tree-sitter==0.27.0",
                    "tree-sitter-c-sharp==0.25.1", "tree-sitter-embedded-template==0.25.0", "tree-sitter-yaml==0.7.2"], check=True)
CODE_DIR = tempfile.mkdtemp(prefix="ai_interviewer_")
with zipfile.ZipFile(io.BytesIO(base64.b64decode(PACKAGE_ZIP))) as z:
    z.extractall(CODE_DIR)
sys.path.insert(0, CODE_DIR)
from interviewer import Copilot
print("Loaded the system from", CODE_DIR, "-", len(PACKAGE_ZIP) // 1024, "KB inside the notebook")
'''

SCRIPT = '''
# With a script the interview runs without typing. During evaluation HARNESS_SCRIPT, HARNESS_CANDIDATE, HARNESS_MODE and
# HARNESS_OUT are supplied from outside and win over this default.
os.environ.setdefault("HARNESS_SCRIPT", os.path.join(KIT_DIR, "examples", "scripts", "demo_script.json"))
print("Interview script:", os.environ.get("HARNESS_SCRIPT") or "none, the interview is interactive")
'''


def build():
    cells = [
        md("""
# AI interviewer: checks a candidate's projects against their code, then interviews from that

No local model or GPU. It needs Python 3.11+, `git`, and the pinned Tree-sitter package installed in setup.

What it does, in one paragraph: it reads the resume, the job description, the build results and the repositories (git history,
blame, code, tests). It checks every resume claim against the code, then suggests code-grounded questions. Each answer is judged
on the content it shows about this code, never on wording. The report gives a verdict (Author / Not Author / Inconclusive) from
two independent sources (the history and the conversation), levels for ownership, understanding and design reasoning, one level
per job requirement, and every number it used. `rank` orders candidates from their reports only.

Run the cells from top to bottom. Nothing has to be typed.
"""),
        md("""
## Step 1: find the starter kit
The cell looks for the folder that holds `harness/` and `candidates/`: `STARTER_KIT_DIR`, the current folder and its parents,
a Kaggle dataset below `/kaggle/input`, then `/content/starter-kit` (Colab). If the kit is somewhere else, set `STARTER_KIT_DIR`.
"""),
        code(FIND_KIT),
        md("""
## Step 2: load the system
The `interviewer` package is stored inside this notebook as a zip, so the notebook works on its own. The cell checks the Python
version and `git`, installs Tree-sitter if needed, unpacks the package into a temporary folder and imports `Copilot`, the class with the seven methods
(`start`, `suggest`, `asked`, `record`, `notes`, `report`, `rank`).
"""),
        code(LOAD.replace("{payload}", package_zip())),
        md("""
## Step 3: scripted or interactive
With a script (the demo script of the kit, by default) the interview runs without typing. To type the questions and answers
yourself, delete the `setdefault` line and make sure `HARNESS_SCRIPT` is not set. Set `HARNESS_CANDIDATE` to use another
candidate and `HARNESS_MODE` to `ai_only` for the mode without an interviewer.
"""),
        code(SCRIPT),
        md("""
## Step 4: run the interview
The last cell is the one the evaluation expects. During evaluation the candidate, the script, the mode and the output folder come
from environment variables, and `HARNESS_RANK_RUNS` makes the same cell call `rank` instead of running an interview.
"""),
        code("""
from harness import run
run(Copilot())
"""),
    ]
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                         "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}


def main():
    nb = build()
    out_dir = os.path.join(ROOT, "notebook")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "ai_interviewer.ipynb")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(nb, fh, indent=1)
        fh.write("\n")
    print("written", path, "(%d KB)" % (os.path.getsize(path) // 1024))


if __name__ == "__main__":
    main()