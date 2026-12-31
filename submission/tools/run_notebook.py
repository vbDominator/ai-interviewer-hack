"""Run the code cells of notebook/ai_interviewer.ipynb in order, in this process, the way a notebook would.

    python tools/run_notebook.py                    # from inside the starter kit folder (or set STARTER_KIT_DIR)

Used to check that the notebook works from the first cell to the last. The evaluation environment variables
(HARNESS_CANDIDATE, HARNESS_SCRIPT, HARNESS_MODE, HARNESS_OUT, HARNESS_RANK_RUNS) are honoured by the last cell.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    with open(os.path.join(ROOT, "notebook", "ai_interviewer.ipynb"), encoding="utf-8") as fh:
        nb = json.load(fh)
    scope = {"__name__": "__main__"}
    for i, cell in enumerate(c for c in nb["cells"] if c["cell_type"] == "code"):
        exec(compile("".join(cell["source"]), "<cell %d>" % (i + 1), "exec"), scope)


if __name__ == "__main__":
    sys.exit(main())