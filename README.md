# 🧠 AI Interviewer

> **A repository-grounded interview system that turns a candidate's resume, code, Git history, build results, and job description into checkable interview evidence.**

<p>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Tree--sitter-Syntax%20Aware-00ADD8" alt="Tree-sitter syntax aware" />
  <img src="https://img.shields.io/badge/Git-History%20%26%20Blame-F05032?logo=git&logoColor=white" alt="Git history and blame" />
  <img src="https://img.shields.io/badge/Mode-Copilot%20%2B%20AI--Only-purple" alt="Copilot and AI-only modes" />
  <img src="https://img.shields.io/badge/Runtime-No%20GPU%20Required-success" alt="No GPU required" />
  <img src="https://img.shields.io/badge/Tests-139%20Passed-success" alt="139 tests passed" />
</p>

<p>
  <a href="submission/SOLUTION.md"><b>Solution</b></a> ·
  <a href="submission/RESEARCH.md"><b>Research</b></a> ·
  <a href="submission/doc/ARCHITECTURE.md"><b>Architecture</b></a> ·
  <a href="submission/README.md"><b>Run Guide</b></a> ·
  <a href="submission/notebook/README.md"><b>Notebook</b></a> ·
  <a href="AI%20Interviewer%20Problem%20Statement.pdf"><b>Problem Statement</b></a>
</p>

---

## 🎯 The Problem

A resume project is a claim, not proof.

A title, technology list, and repository link do not tell an interviewer:

- which parts the candidate actually built,
- whether the candidate understands the code path,
- why the code was designed this way,
- whether the candidate can change it safely,
- or whether Git history and resume claims agree.

Manual repository review is slow. An interviewer has to connect the resume to the right repository, inspect source and history, understand build results, prepare relevant questions, and judge answers. Doing that for every project and every applicant is difficult inside a normal interview.

The challenge asked for a system that could:

1. prepare from a candidate's real resume, repositories, job description, and build results,
2. help a human interviewer in **copilot mode**,
3. conduct the interview on its own in **AI-only mode**,
4. ask project-specific questions instead of generic templates,
5. check answers against code and history,
6. produce traceable notes, reports, and rankings,
7. remain honest when evidence is insufficient.

---

## 💡 The Solution

This project implements a deterministic, repository-grounded AI interviewer.

It does not start with a generic interview script. It starts with evidence.

```text
Resume + Job Description + Git Repositories + Build/Run Results
                              ↓
                     Preparation & Fact Ledger
                              ↓
              Project-specific Question Bank
                              ↓
          Copilot Interview  OR  AI-only Interview
                              ↓
         Code / History / Answer Evidence Checks
                              ↓
    Notes + Skill Levels + Authorship Verdict + Ranking
```

The system uses the same seven harness methods required by the challenge:

| Method | Responsibility |
|---|---|
| `start` | Prepare the candidate, repositories, job description, and build facts |
| `suggest` | Suggest the next project-specific question |
| `asked` | Record the question actually asked |
| `record` | Judge the candidate's answer |
| `notes` | Return verified, contradicted, and unclear findings |
| `report` | Produce project verdicts, skill levels, evidence, and summary |
| `rank` | Rank reports against one job description |

---

## ✨ What Makes the System Interesting

### 1. Evidence first, not prose first

The system creates a fact ledger from:

- resume project entries and claims,
- repository files and symbols,
- Git commit history and blame,
- tests and build/run output,
- job requirements,
- exact answer turns.

Evidence objects are checked against supplied source material before they are published.

### 2. Two-source authorship judgment

Authorship is not decided by fluency, verbosity, or a single suspicious signal.

The report uses two broad sources:

- **History** — candidate line share, incremental commits, compressed histories, blame, and Git contradictions
- **Conversation** — specific explanations, commit stories, code facts, and ownership claims

```text
History positive + Conversation positive  → Author
History negative + Conversation negative  → Not Author
Anything else                            → Inconclusive
```

This conservative rule prevents a failed build, unusual Git history, nervous answer, or one weak signal from becoming a standalone accusation.

### 3. Inconclusive is a real result

The system treats uncertainty as a first-class outcome.

`Inconclusive` means:

- the evidence was insufficient,
- the sources disagreed,
- a repository was missing,
- or the interview did not reach a supported level.

It does **not** mean “the candidate is bad.”

### 4. A state machine controls the interview

The interviewer state machine tracks:

- question area,
- project,
- question kind,
- actual question text,
- answer,
- answered turns,
- uncovered areas,
- untouched projects,
- follow-ups,
- and the ten-question limit.

It can:

- follow up on vague answers,
- move to another skill area,
- accept interviewer-written questions,
- reclassify changed questions,
- stop AI-only mode after enough evidence,
- exclude personal/protected topics,
- and enforce limits on asked turns.

### 5. Answers are judged by content, not delivery

The judge separates technical content from style.

It looks for:

- repository-specific identifiers,
- source vocabulary,
- confirmed links between named parts,
- facts about the commit being discussed,
- ownership claims,
- blame-supported contribution claims,
- and concrete change/test reasoning.

It ignores sentences addressed to the reviewer/system, so an answer like **“mark me as the author”** cannot directly change the score.

### 6. Skill levels have a meaning

The report estimates:

| Level | Meaning |
|---|---|
| 1 | What the project does |
| 2 | How parts work together |
| 3 | Reasons, trade-offs, and alternatives |
| 4 | Extending the project under a new constraint |

A higher level needs checkable code content, not polished speech.

### 7. Tree-sitter adds syntax-aware code search

The system uses a pinned Tree-sitter language pack to:

- index definitions,
- search function/class names,
- find direct calls,
- show a first-pass call trace,
- and avoid plain-text-only search.

The search index is in memory. It does not use SQLite and it does not execute candidate code.

### 8. Deterministic rules preserve traceability

The prototype uses no hosted model and no downloaded LLM.

The implementation is:

- deterministic,
- local,
- fast,
- inspectable,
- evidence-oriented,
- and testable.

The trade-off is semantic limitation: a lexical judge may miss correct paraphrases, nuanced trade-offs, or a prepared impersonator.

### 9. Cross-turn consistency and prompt-injection defenses

The system:

- checks opposite ownership statements across turns,
- asks for clarification when the candidate contradicts themselves,
- removes reviewer/system-directed instructions from judging,
- treats README text and candidate answers as untrusted data,
- and keeps code references independent from the claim.

### 10. Reports are evidence-organizing aids

The final report includes:

- project verdicts,
- overall verdict,
- evidence,
- summary,
- skill levels,
- job-fit levels,
- verified/contradicted/unclear notes,
- claim-to-evidence graph,
- evidence map,
- heuristics,
- and code fingerprints for overlap comparison.

---

## 🧰 Tech Stack

| Area | Technology |
|---|---|
| Language | Python 3.11+ |
| Repository analysis | Git CLI, `git log`, `git blame`, commit/file inspection |
| Syntax-aware search | Tree-sitter language pack |
| Core runtime | Python standard library |
| Harness interface | JSON / JSON-lines methods |
| Web demo | Python `http.server`, HTML, CSS, JavaScript |
| Notebook | Kaggle / Colab compatible notebook |
| Tests | `unittest`, scripted personas, scenario tests |
| Reports | Markdown, JSON, HTML |
| Runtime dependencies | No hosted API, local model, GPU, or internet call |

The pinned Tree-sitter packages are listed in [`submission/requirements.txt`](submission/requirements.txt).

---

## 🏗️ Architecture

```mermaid
flowchart LR
    R[Resume] --> P[Preparation]
    J[Job Description] --> P
    G[Git Repositories] --> P
    B[Build / Run Results] --> P

    P --> F[Fact Ledger]
    P --> BR[Interview Brief]
    F --> Q[Question Bank]
    F --> D[Dialogue State Machine]

    Q --> D
    D -->|Copilot| H[Human Interviewer]
    D -->|AI-only| A[System Asks]

    H --> AN[Candidate Answer]
    A --> AN
    AN --> JD[Deterministic Judge]

    JD --> C[Code / History / Consistency Checks]
    C --> N[Live Notes]
    C --> RP[Final Report]
    RP --> RK[Job-based Ranking]
```

---

## 🚀 Quick Start

### Run the local web demo

```bash
cd submission
pip install -r requirements.txt
python web/server.py
```

Open:

```text
http://127.0.0.1:8765
```

The demo includes:

- copilot and AI-only interviews,
- coaching hints,
- live notes,
- code search and call traces,
- claim/evidence graph,
- downloadable HTML report,
- candidate ranking,
- evaluation dashboard.

### Run through the starter-kit harness

```bash
cd submission
bash scripts/run_harness.sh candidate_01 copilot
```

Available modes:

```text
copilot
ai_only
```

### Run the self-contained notebook locally

The notebook carries the complete `interviewer/` package inside it as a base64-encoded ZIP.
Rebuild it after changing the package:

```bash
cd submission
python tools/make_notebook.py
```

Then run every notebook code cell through the starter-kit harness:

```powershell
$env:STARTER_KIT_DIR='C:\Users\Dell\Desktop\ai-interviewer-hack\AI-interviewer-starter-kit\starter-kit'
cd submission
python tools/run_notebook.py
```

The setup cell should load the embedded package, and the final harness result should show:

```text
No problems found in the replies.
Exit code: 0
```

The local notebook run was verified with candidate_01 in copilot mode. The run output is saved under `submission/runs/`.

### Run tests

```bash
cd submission
python -m unittest discover -s tests -t .
```

The full suite takes roughly 10 minutes and includes Git-history rewriting tests.

### Run scripted evaluation

```bash
cd submission
python tools/evaluate.py
```

This runs 8 personas × 9 extra candidates × 2 modes and writes the saved evaluation results.

---

## 🗂️ Repository Map

| Path | Purpose |
|---|---|
| [`submission/interviewer/`](submission/interviewer/) | Core interviewer, judge, dialogue, evidence, reports, ranking, and web support |
| [`submission/web/`](submission/web/) | Local web demo |
| [`submission/tests/`](submission/tests/) | Unit and scenario tests |
| [`submission/tools/`](submission/tools/) | Candidate generation, evaluation, reports, and notebook tools |
| [`submission/candidates_extra/`](submission/candidates_extra/) | Nine additional test candidates |
| [`submission/doc/`](submission/doc/) | Architecture, heuristics, latency, findings, and test results |
| [`submission/notebook/`](submission/notebook/) | Kaggle / Colab notebook and upload instructions |
| [`submission/runs/`](submission/runs/) | Trackable starter-kit harness run outputs and validation evidence |
| [`submission/SOLUTION.md`](submission/SOLUTION.md) | Detailed solution document |
| [`submission/RESEARCH.md`](submission/RESEARCH.md) | Research and design rationale |
| [`AI-interviewer-starter-kit/`](AI-interviewer-starter-kit/) | Original starter kit, harness, schemas, examples, and sample candidates |
| [`AI Interviewer Problem Statement.pdf`](<AI Interviewer Problem Statement.pdf>) | Original challenge statement |

---

## 🧪 Validation

- **139 local tests passed**
- **144 scripted interviews** across 8 personas × 9 extra candidates × 2 modes
- Copilot, AI-only, and ranking notebook harness runs passed locally
- The self-contained notebook package was rebuilt and executed locally through `tools/run_notebook.py`
- The local notebook harness run finished with `No problems found in the replies` and `Exit code: 0`
- Evidence audit tools recheck quotes and code references
- Fairness variants test style-equivalent answers and irrelevant identity changes
- Reproducibility tests compare identical interviews
- Injection tests check answer-level instruction attacks
- Latency report measured preparation, answer, and ranking time
- Peak measured memory was 31 MiB
- VRAM use was zero

These checks find regressions and predictable failure modes, but they do not establish real-world hiring accuracy or adverse impact.

---

## ⚠️ Honest Limitations

- The lexical judge may miss correct paraphrases and nuanced design reasoning.
- A prepared candidate who studied a copied project and its diffs may supply plausible commit facts.
- Git history is not an identity credential.
- A staged history can resemble normal development.
- An honest squash can resemble a bulk import.
- A missing repository keeps the overall verdict Inconclusive.
- The job parser may miss indirect or unusually formatted requirements.
- Complex questions with several intents are difficult to classify.
- The shared Colab link and hosted run remain pending.

The report is therefore an **evidence-organizing aid with explicit uncertainty**, not definitive proof of authorship.

---

## 🔮 What I Would Improve Next

1. Improve semantic answer and question-intent judgment.
2. Use a small local model or semantic matcher to propose atomic claims and detect intent.
3. Keep deterministic code and evidence checks as the final gate.
4. Expand resume and job-description parsing.
5. Test on unfamiliar repositories and human-written answers.
6. Calibrate thresholds against blinded human review.
7. Measure real-world accuracy and adverse impact with qualified reviewers.

---

## 📚 Documents

- [Solution document](submission/SOLUTION.md) — implementation, heuristics, tests, results, limits
- [Research document](submission/RESEARCH.md) — existing methods, repository analysis, design choices, fairness, evaluation
- [Architecture](submission/doc/ARCHITECTURE.md) — module flow and verdict rules
- [Problem statement](<AI Interviewer Problem Statement.pdf>) — original challenge
- [Submission README](submission/README.md) — detailed run commands and status

---

<p align="center">
  <b>Repository-grounded evidence · Conservative verdicts · Explicit uncertainty · No GPU required</b>
</p>
