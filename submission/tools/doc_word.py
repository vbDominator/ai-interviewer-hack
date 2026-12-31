"""Count the words of RESEARCH.md and SOLUTION.md against the limits of the problem statement.

    python tools/doc_words.py

Rules (problem statement): 2500 words is the target; up to 5000 is allowed, but then the document must
start with a paragraph that justifies the length. This tool only counts and warns. It never writes either file.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET, HARD = 2500, 5000


def words(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)  # code and diagram blocks are not prose
    return len(re.findall(r"\b[\w'-]+\b", text))


def main():
    status = 0
    for name in ("RESEARCH.md", "SOLUTION.md"):
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            print("%-12s missing (a submission without it is disqualified)" % name)
            status = 1
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()
        n = words(text)
        note = "ok"
        if n > HARD:
            note, status = "OVER THE HARD LIMIT of %d" % HARD, 1
        elif n > TARGET:
            head = " ".join(text.split()[:200]).lower()
            note = "over %d: needs a justification paragraph at the start (%s)" % (
                TARGET, "found" if ("justif" in head or "why" in head) else "NOT FOUND in the first 200 words")
            if "NOT FOUND" in note:
                status = 1
        print("%-12s %5d words  %s" % (name, n, note))
    return status


if __name__ == "__main__":
    sys.exit(main())