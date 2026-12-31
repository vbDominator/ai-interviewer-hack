# Notebook submission

`ai_interviewer.ipynb` carries the `interviewer/` package inside it (zip, base64). It needs Python 3.11+, `git`, and the starter kit folder. Its setup cell installs the five pinned Tree-sitter packages from `requirements.txt` if they are missing or have different versions; this needs network access during setup. Interview execution itself makes no network calls.

Rebuild it after any change to `interviewer/`, because the copy inside the notebook does not update itself:

```
python tools/make_notebook.py     # a test (tests/test_phase9.py) fails when the notebook is out of date
```

## Check it locally (Git Bash, WSL, Linux or macOS), from inside the starter kit folder

```
python <path to submission>/tools/run_notebook.py                  # scripted interview, candidate_01
HARNESS_CANDIDATE=candidates/candidate_05 HARNESS_MODE=ai_only python <...>/tools/run_notebook.py
HARNESS_RANK_RUNS="runs/rk-a:runs/rk-b" python <...>/tools/run_notebook.py  # ranking (use ';' between folders on Windows)
```

Ranking needs both interviews to have been run with the same job description (`HARNESS_JOB_DESCRIPTION`).

## Kaggle
1. Add the starter kit folder to the notebook as a dataset (Add data, then Upload).
2. Upload `ai_interviewer.ipynb` as a new notebook (File, Import notebook).
3. Set the accelerator to a T4 GPU (the system does not use it, the setting is only asked for).
4. Run all cells. Then Share, and set the notebook to public (or the access the organisers ask for) and copy the link.

## Colab: upload, run, share
1. Use the prepared local `notebook/starter-kit.zip`. It includes the complete starter kit and its sample repositories' `.git` directories. If you need to rebuild it, run this from the `submission` folder and put the resulting zip in `notebook/`:

```powershell
python -c "import shutil; shutil.make_archive('starter-kit', 'zip', root_dir=r'..\AI-interviewer-starter-kit', base_dir='starter-kit')"
```

2. Open Colab and use **File > Upload notebook** to select `notebook/ai_interviewer.ipynb`.
3. Add a new code cell **above** the notebook's first code cell. Run this cell and select the `starter-kit.zip` you just made:

```python
from google.colab import files
import zipfile
files.upload()
with zipfile.ZipFile('/content/starter-kit.zip') as archive:
    archive.extractall('/content')
```

Confirm that `/content/starter-kit/harness/__init__.py` and `/content/starter-kit/candidates/candidate_01` exist.
4. If the event requires it, select **Runtime > Change runtime type > T4 GPU**. The implementation uses CPU only. Use **Runtime > Run all**. The setup cell installs pinned Tree-sitter dependencies, and the final cell runs `from harness import run; run(Copilot())`.
5. In the final output, check for **"No problems found in the replies"** and **"Exit code: 0"**. A local run of these notebook cells has already passed in copilot mode, AI-only mode, and ranking; the Colab run still needs to be performed.
6. Use **Share** to grant the access requested by the organisers, then copy the notebook URL. Add it to `doc/DELIVERABLES.md` and your submission form. Colab runtime files are temporary, so keep the starter-kit zip available for a new session.

The last cell is exactly `from harness import run` and `run(Copilot())`. The candidate, script, mode and output folder come from the environment variables of the harness, so that cell takes no arguments.