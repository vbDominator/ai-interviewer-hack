"""Aggregate the saved scripted evaluation for a transparent dashboard."""
import json
import os


def dashboard(path):
    if not os.path.isfile(path):
        return {"available": False, "message": "Run python tools/evaluate.py to generate results."}
    with open(path, encoding="utf-8") as handle:
        rows = json.load(handle)
    verdicts = {v: sum(r["verdict"] == v for r in rows) for v in ("Author", "Not Author", "Inconclusive")}
    questions = [r["questions"] for r in rows]
    seconds = [r["seconds"] for r in rows]
    personas = {}
    for persona in sorted({r["persona"] for r in rows}):
        subset = [r for r in rows if r["persona"] == persona]
        personas[persona] = {"scenarios": len(subset),
                             "verdicts": {v: sum(r["verdict"] == v for r in subset) for v in verdicts},
                             "average_questions": round(sum(r["questions"] for r in subset) / len(subset), 1)}
    return {"available": True, "source": os.path.basename(path), "scenarios": len(rows),
            "verdicts": verdicts, "question_limit_pass": sum(q <= 10 for q in questions),
            "average_questions": round(sum(questions) / len(rows), 1) if rows else 0,
            "average_seconds": round(sum(seconds) / len(rows), 2) if rows else 0,
            "personas": personas,
            "rows": [{k: r[k] for k in ("candidate", "persona", "mode", "verdict", "questions", "seconds")}
                     for r in rows]}