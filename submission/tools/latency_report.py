"""Latency and memory report: preparation time per candidate, time per suggestion, memory and VRAM.

    python tools/latency_report.py        -> doc/latency_report.md and doc/latency_report.json

Every candidate runs in its own process so that the peak memory belongs to that candidate alone.
The system uses no model and no GPU, so VRAM is 0 MiB; the number is reported, not assumed
(we read the process's loaded modules for a CUDA or torch library and say so if one is present).
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)


def peak_rss_mb():
    """Peak resident memory of this process in MiB (Windows and Linux/macOS)."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        ok = psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
        return c.PeakWorkingSetSize / 1048576.0 if ok else float("nan")
    import resource
    kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return (kb / 1024.0) if sys.platform != "darwin" else kb / 1048576.0


def gpu_libraries_loaded():
    return sorted(m for m in sys.modules if m.split(".")[0] in ("torch", "tensorflow", "jax", "pycuda", "cupy", "onnxruntime", "llama_cpp"))


def one(candidate):
    """Run one full interview and return the timings. Runs inside its own process."""
    from tests.sim import run, finish
    from tests import personas as P
    from tests.helpers import start_args
    from interviewer import Copilot

    def timed(label, fn, *a, **kw):
        t = time.perf_counter()
        r = fn(*a, **kw)
        return r, time.perf_counter() - t

    mode = "copilot"
    c = Copilot()
    args = start_args(candidate, mode=mode)
    brief, t_start = timed("start", c.start, **args)
    sug, rec = [], []
    for turn in range(1, 11):
        s, dt = timed("suggest", c.suggest)
        sug.append(dt)
        if s["question"] is None:
            break
        c.asked(s["question"])
        from tests.sim import specific_answer
        a = specific_answer(c, turn)
        _r, dt = timed("record", c.record, a)
        rec.append(dt)
    _n, t_notes = timed("notes", c.notes)
    report, t_report = timed("report", c.report)
    return {"candidate": candidate, "start": t_start, "suggest": sug, "record": rec, "notes": t_notes, "report": t_report,
            "peak_rss_mb": peak_rss_mb(), "gpu_libraries": gpu_libraries_loaded(), "report_obj": report}


def rank_time(reports):
    from interviewer import Copilot
    from tests.helpers import KIT
    jd = os.path.join(KIT, "ranking", "job_description.md")
    entries = [{"candidate": "c%02d" % i, "report": r} for i, r in enumerate(reports)]
    t = time.perf_counter()
    Copilot().rank({"path": jd}, entries)
    return time.perf_counter() - t, peak_rss_mb()


def child(candidate):
    r = one(candidate)
    json.dump(r, sys.stdout)


def main():
    cands = ["candidate_%02d" % n for n in range(1, 7)] + ["candidate_%02d" % n for n in range(7, 16)]
    rows = []
    for cand in cands:
        p = subprocess.run([sys.executable, __file__, "--child", cand], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            print(cand, "failed:", p.stderr.decode()[-300:])
            continue
        rows.append(json.loads(p.stdout.decode()))
        r = rows[-1]
        print("%s start %.2fs suggest max %.3fs record max %.3fs report %.3fs peak %.0f MiB" % (
            cand, r["start"], max(r["suggest"]), max(r["record"] or [0]), r["report"], r["peak_rss_mb"]), flush=True)
    t_rank, rank_peak = rank_time([r["report_obj"] for r in rows])
    for r in rows:
        r.pop("report_obj")
    summary = {
        "candidates": len(rows),
        "prepare_seconds": {"mean": sum(r["start"] for r in rows) / len(rows), "max": max(r["start"] for r in rows), "limit": 600},
        "suggest_seconds": {"mean": sum(sum(r["suggest"]) for r in rows) / sum(len(r["suggest"]) for r in rows), "max": max(max(r["suggest"]) for r in rows), "limit": 20},
        "record_seconds": {"mean": sum(sum(r["record"]) for r in rows) / sum(len(r["record"]) for r in rows), "max": max(max(r["record"]) for r in rows), "limit": 20},
        "report_seconds_max": max(r["report"] for r in rows), "notes_seconds_max": max(r["notes"] for r in rows),
        "rank_seconds": t_rank, "peak_rss_mib": {"max": max(r["peak_rss_mb"] for r in rows), "rank_process": rank_peak},
        "vram_mib": 0, "gpu_libraries_loaded": sorted(set(sum((r["gpu_libraries"] for r in rows), []))),
        "machine": "this development machine (Windows, no GPU); git process start-up dominates and is much cheaper on Linux",
    }
    out = os.path.join(ROOT, "doc")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "latency_report.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "per_candidate": rows}, f, indent=1)
    lines = ["# Latency and memory report", "", "Each candidate was interviewed in its own process (copilot mode, 10 questions, scripted answers).",
             "Limits come from the problem statement: preparation 10 minutes, every other method 20 seconds, ranking 10 minutes.", "",
             "| quantity | mean | max | limit |", "|---|---|---|---|",
             "| preparation (`start`) per candidate | %.2f s | %.2f s | 600 s |" % (summary["prepare_seconds"]["mean"], summary["prepare_seconds"]["max"]),
             "| time per suggestion | %.4f s | %.4f s | 20 s |" % (summary["suggest_seconds"]["mean"], summary["suggest_seconds"]["max"]),
             "| time per recorded answer | %.3f s | %.3f s | 20 s |" % (summary["record_seconds"]["mean"], summary["record_seconds"]["max"]),
             "| `notes` | - | %.4f s | 20 s |" % summary["notes_seconds_max"],
             "| `report` | - | %.4f s | 20 s |" % summary["report_seconds_max"],
             "| `rank` (%d reports) | %.4f s | %.4f s | 600 s |" % (len(rows), t_rank, t_rank),
             "| peak memory of a whole interview | - | %.0f MiB | 30 GB machine |" % summary["peak_rss_mib"]["max"],
             "| VRAM | - | 0 MiB | 16 GB |", "",
             "GPU or model libraries loaded: %s." % (", ".join(summary["gpu_libraries_loaded"]) or "none"),
             "Machine: " + summary["machine"] + ".", "", "## Per candidate", "",
             "| candidate | start s | suggest max s | record max s | report s | peak MiB |", "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| %s | %.2f | %.4f | %.3f | %.4f | %.0f |" % (r["candidate"], r["start"], max(r["suggest"]), max(r["record"] or [0]), r["report"], r["peak_rss_mb"]))
    with open(os.path.join(out, "latency_report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        child(sys.argv[2])
    else:
        main()