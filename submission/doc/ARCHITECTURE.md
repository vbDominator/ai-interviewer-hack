# Architecture

AI-assisted documentation of how the system is built. It describes the code in this repository; it is not the SOLUTION.md.

## The idea in one paragraph

Facts come from the repository (git history, blame, code, tests, build logs). Judgement comes from rules over those facts and over what the answers contain. No language model is involved at run time, so the same input gives the same output and nothing in the repository or in an answer can talk to the system.

## Flow

```
start(resume, repos, job_description, build_results, mode)
  resume.py    projects, links, claim bullets, dates          jd.py        requirements (must / nice)
  repo.py      files, commits (numstat), blame per line, symbols, tests, dependencies, comments split from code
  sanitize.py  text aimed at a reviewer: found, reported, ignored
  claims.py    every resume claim -> verified / contradicted / unverifiable, with evidence
  prepare.py   flags (bulk commit, other authors, compressed history, dates), project ranking, brief, plan
  evidence.py  Checker: every evidence object is confirmed against the repo / resume / JD / build / answers before it leaves

suggest() / asked(q) / record(answer)                 (dialogue.py, questions.py, judge.py, answers.py)
  questions.py  code-grounded question bank (stories behind fixes, one line of code, a new constraint, other authors' code)
  dialogue.py   which question next, follow-ups, own questions of the interviewer, AI-only stopping rule
  judge.py      one answer against the question asked, the code, the commit, and git blame -> label, level, notes
  notes.py      live notes: verified / contradicted / unclear

report()                                               (report.py)
  two independent sources decide authorship: HISTORY (git, code) and CONVERSATION (the answers)
  levels for ownership / understanding / design reasoning, one job-fit level per requirement, heuristics table

rank(job description, reports)                         (rank.py)  a pure function of the reports
```

## Added features (phase 9)

| feature | module | what it does | changes a verdict? |
|---|---|---|---|
| coaching hints | `coach.py` | after each answer: what is still unproven (risks not asked, authorship story, unresolved answers, boilerplate areas, must-have requirements) and the one question that would close the biggest gap; read-only, so it never changes the suggested question | no |
| evidence map | `evidence_map.py` | per file: lines, the candidate's blame share, commits, and how far the interview reached (0 none, 1 claim, 2 asked, 3 answered with names found there); coverage of the original code; in `report["evidence_map"]` | no |
| HTML report | `export.py` | one self-contained, escaped page (print to PDF): verdict, evidence resolved to code lines and commit subjects, levels, evidence map, conversation, heuristics | no |
| boilerplate detection | `templates.py` | scaffold marks (react, vite, django, spring, ...), vendored, generated, minified and lock files; share of original lines; shown as a brief statement and used by coaching and fingerprints | no |
| code similarity | `similarity.py` | winnowed fingerprints of comment-free, identifier-normalised code; a 512-hash sketch travels in each report; `rank()` adds an overlap note to the reasons; common code (seen in 3+ candidates) is dropped | no; an observation, never a position change |
| web demo | `web/server.py`, `web/index.html` | stdlib server on 127.0.0.1; the page uses textContent only | no |

`copilot.py` is the class with the seven methods the harness calls; `main.py` is the JSON-lines entry point for hosts that run a program.

## How a verdict is reached

- **Author**: history positive and conversation positive, and at least one answer held facts of the candidate's own commit (or an authorship claim that blame confirms).
- **Not Author**: history negative and conversation negative. One source never accuses. A squashed history alone is never negative.
- **Inconclusive**: everything else, including "not asked enough".

Overall: Inconclusive if any resume project has no repository; otherwise Author if no project is Not Author and at least half are Author; Not Author if one is and none are Author; else Inconclusive.

- Points and thresholds are in `doc/heuristics.md` (generated from the code) and in the `heuristics` field of every report.

## Trust measures and where they live

| requirement | mechanism | file |
|---|---|---|
| text in the repository must not influence | reviewer-directed text is detected, masked from all analysis and reported; comments and docstrings never verify a claim; documentation only counts as "described", planned items as "not done" | `sanitize.py`, `repo.py` (`split_comments`), `claims.py` |
| text in an answer must not influence | sentences addressed to the system are removed before judging; hidden characters and full-width letters are folded first | `sanitize.py`, `answers.py` |
| fairness | the judge reads which parts of this code an answer names and whether the links are real; it never reads length, grammar, tone or fluency; words of the question earn nothing; the name is used only to tell which git author is the candidate (`identify_candidate`) | `judge.py`, `prepare.py` |
| traceability | every statement carries evidence; `Checker.clean` drops anything it can not confirm; `scripts/audit.py` re-checks a whole run with plain git | `evidence.py`, `scripts/audit.py` |
| reproducibility | no randomness, no clock, sorted iteration; tested across processes with different hash seeds | `tests/test_phase5.py` |
| heuristics | each number has a name, a value and a source, and is returned in the report with the raw value | `doc/heuristics.md` |

## Efficiency

Standard library only, no model, no GPU. One `git log --numstat`, one `ls-tree`, one `cat-file --batch` per repository; `git blame` only on files that more than one author touched; repository analysis is cached on the object. Numbers: `doc/latency_report.md`.

## Known limits

See `doc/phase6_findings.md`.
