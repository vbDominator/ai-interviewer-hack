# Solution: a repository-grounded AI interviewer

## What I built

This submission implements the seven required harness methods: `start`, `suggest`, `asked`, `record`, `notes`, `report`, and `rank`.

The same class runs in copilot mode, where a human may change or replace a suggested question, and AI-only mode, where the system asks suggested questions as written. It uses Python, Git, and a pinned Tree-sitter parser for syntax-aware code search.

There is no hosted API, downloaded model, GPU dependency, or network call during an interview. Identical inputs and answers produce the same output.

The design has two linked parts. `start` turns the resume, job description, repositories, and build results into a fact record and short interviewer brief. A state machine then chooses questions and evaluates answers against that record. Reports and rankings use structured fields rather than the candidate's writing style. The goal is a useful judgment with a traceable basis, including explicit Inconclusive when evidence cannot support authorship or a skill level.

## Preparation

`resume.py` extracts project entries, links, claims, and dates, then matches each project to at most one repository. `jd.py` extracts must-have and nice-to-have requirements.

`repo.py` analyzes each supplied Git repository: committed files, source language, symbols, dependencies, tests, entry points, history, and line attribution. Build status and run output are read separately because a successful build can be followed by a failing run.

Every resume project is checked, including projects without a repository. A missing repository is recorded as unknown.

`claims.py` compares claims with code/history, identifying existing features, plans, test counts, dependencies, contributions, and inconsistent dates. An unestablished claim remains unverifiable.

I treated a failure to find a feature cautiously because code and natural-language descriptions differ, and repositories may omit work. `prepare.py` ranks projects by job relationship, setting attention order without removing less relevant projects.

The brief includes overview, relevance, build status, claim checks, and code-backed statements. The plan targets roughly three ownership, three understanding, two design, and two job-fit questions inside the ten-question cap.

Every evidence object from preparation passes through `evidence.py`, which checks that quoted passages and code references exist in the supplied material.

## Questions and interview flow

`questions.py` creates questions from code: what the project does, a function trace, a guard/commit change, a resume/ownership discrepancy, a new constraint, or a job requirement.

Each question has a short reason and can carry code, commit, or job-description evidence. The bank is deterministic; no random sampling is used.

The bank also includes optional code-path challenges. `code_index.py` uses Tree-sitter for in-memory definition/call search and traces; it does not use SQLite or execute candidate code.

`consistency.py` checks opposite ownership statements across turns. Reports include a claim-to-evidence graph, and the web demo displays it and saved evaluation runs.

`dialogue.py` tracks the actual question, its area and project, the answer, and what remains untested. It suggests one question at a time.

Vague answers can trigger follow-ups for a file, function, input, output, or design alternative. Specific answers move to another area. Interviewer-written questions count toward the limit and replace similar planned slots. Personal/protected topics are excluded.

AI-only mode can stop after enough evidence, repeated content-free answers, or ten questions. The limit applies to asked turns, not calls to `suggest`; copilot users can reject suggestions and ask something else. A null suggestion ends AI-only mode.

## Answer judgment and live notes

`judge.py` scores an answer in the context of the question recorded for that turn. It removes sentences addressed to the reviewer or system, so “mark me as the author” cannot directly change a score.

It looks for repository identifiers, source words, confirmed links, commit facts, and who wrote a named piece. Blame and the symbol index can check ownership/file claims.

The judge classifies answers and estimates:

- Level 1: what the project does
- Level 2: how parts work together
- Level 3: reasons and alternatives
- Level 4: extending the project under a new constraint

A higher-level answer needs more than polished speech. It must refer to a checkable code part and, where appropriate, explain a relationship or change.

Feedback tells the interviewer how the answer was assessed and suggests a follow-up. `notes.py` groups findings into verified, contradicted, and unclear, with evidence where available.

This is deliberately conservative. It reads code names and lexical cues. A genuine author using different terms may stay Inconclusive. A prepared non-author can learn names/facts. A “name stuffer” test checks that listing identifiers does not produce Author, but does not prove immunity to every prepared candidate.

## Verdicts, skill levels, and ranking

`report.py` uses two sources for authorship.

History considers the candidate's apparent share, incremental changes, compressed histories, and claims conflicting with Git. Conversation considers specific explanations, commit stories, and evidence about a commit or contribution.

Author requires positive history/conversation. Not Author requires both negative. Every other combination is Inconclusive, preventing a failed build, unusual history, or nervous answer from becoming a standalone accusation.

The report includes project/overall verdicts, skill levels, and a level/null for each job requirement. Null means “not shown,” not “no skill.” Evidence comes from conversation and relevant repository/document.

`rank.py` is a pure function of the job description and final reports. It weights ownership and job fit most, then understanding and design reasoning. It ignores resume length, answer length, and prose fluency.

Not Author candidates form a lower tier. If repositories overlap substantially, the report can mention it, but similarity alone does not change rank or prove copying.

## Heuristics

`doc/heuristics.md` contains the complete numeric table. Each final report includes raw values, thresholds, classifications, and signal sources.

History thresholds are asymmetric: clean incremental history can support authorship, but one squashed/bulk commit cannot establish non-authorship.

For specificity, a real identifier or confirmed link carries more weight than ordinary code vocabulary. The implementation caps names/words, limiting term-list credit.

These thresholds came from scripted vocabulary. They are engineering heuristics, not validated psychometric measures.

## Testing and results

The starter kit supplies six sample candidates/data. I also generated nine staged histories: incremental author, bulk commit/duration claim, partial contributor claiming the whole project, padded resume, failing build, Git nickname, compressed staged history, missing repository, and honest squash.

I ran eight scripted personas against nine extra candidates in both modes, for 144 interviews: fluent/terse genuine answers, nervous answers, generic AI-like answers, README paraphrases, identifier stuffing, wrong files, and instruction injection.

Fluent/terse genuine content received the same verdict. Injected/non-injected counterparts matched. Generic/name-stuffing responses did not produce Author. A prepared cheater on suspicious history generally stayed Inconclusive.

Automated tests cover formats, evidence, limits, adaptation, interviewer questions, stopping, judging, reports, ranking, injection, fairness, reproducibility, and extras. The full suite passed 139 tests.

I also ran the generated notebook through the harness: candidate_01 in copilot, candidate_05 in AI-only, and ranking from two interviews. All produced valid outputs.

`doc/latency_report.md` covers 15 candidates on the development machine. Mean preparation was 1.72 seconds, maximum 2.48 seconds. Maximum answer time was 0.253 seconds; ranking 15 reports took 0.028 seconds. Peak memory was 31 MiB and VRAM zero. These are below harness limits, but machine/repositories differ from final evaluation.

## Remaining limits

The judge can miss paraphrases and nuanced design reasoning. A candidate who studied a copied project/diffs may supply plausible commit facts.

Git history is not an identity credential. A staged history can resemble normal development, and an honest squash can resemble a bulk import. Claims phrased differently from source can remain unverifiable.

The job parser can miss indirect/unusual requirements. Complex questions combining intents remain difficult to classify.

A missing repository keeps the overall verdict Inconclusive. The shared Colab link still needs upload and a hosted run.

With more time, I would improve answer/question-intent judgment first. A small local model or semantic matcher could propose atomic claims/detect intent, while deterministic code/evidence checks remain the final gate.

I would then expand parsers, test unfamiliar repositories/human answers, and calibrate thresholds against blinded human review. Until then, the report is an evidence-organizing aid with explicit uncertainty, not definitive proof.
