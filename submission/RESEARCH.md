# Research: evaluating software projects in technical interviews

## The problem

A resume project is a claim, not proof. A title, technology list, and repository link do not show which parts the candidate built, why the code is structured that way, or whether the candidate could change it safely.

Reviewing a repository properly takes time. I have to connect the resume to the right repository, read the code and history, understand build results, and prepare questions that separate the candidate's own work from knowledge gained by reading someone else's code. Doing that for every project and applicant is hard in a normal interview.

The challenge asked for a system that could prepare from real code, help a human interviewer, and also run a text interview on its own. My main question was not whether it could ask plausible software questions. It was whether it could make checkable, job-related judgments and still say “I don't know” when evidence was insufficient.

## Existing methods

Resume screening compares stated experience with the job description. Repository review looks at source, tests, build instructions, history, and pull requests. A live interview asks for an explanation, a trace through code, a debug, or an adaptation. A coding exercise gives fresh work to observe.

Each method answers a different question. A successful build shows that code ran in one environment, but not authorship. A convincing explanation shows understanding, but not that the speaker wrote the code. Git history can support ownership, but histories can be squashed, imported, staged, or incomplete.

The U.S. Office of Personnel Management describes structured interviews as tied to job-related competencies, with predetermined questions and consistent rating standards. Its guidance stresses job analysis, rating scales, and pilot testing. That supported two choices: decide what the job requires before scoring, and give the same meaning to a skill level for every candidate. Project-specific follow-ups can vary, but the underlying areas and scoring standard should stay stable. I used the [OPM structured interview overview](https://www.opm.gov/policy-data-oversight/assessment-and-selection/structured-interviews/) and [structured interview guide](https://www.opm.gov/policy-data-oversight/assessment-and-selection/structured-interviews/guide/) as references.

Live coding platforms solve part of the observation problem by recording work done during the session, but they do not settle what someone contributed to an existing resume project.

AI-led interviews can scale a standard flow, but a generic question is not enough. It has to be connected to the candidate's code, and the answer checked against that code. Agentic interviewing also treats use of AI coding agents as part of the observed skill. That reinforces the need to ask about decisions, history, and concrete behavior rather than treating polished prose or a memorized summary as ownership evidence.

## Repository analysis

I started with cheap, verifiable signals: file tree, languages and dependencies, entry points, functions and classes, tests, build logs, run output, commit sequence, and blame data. A build result was recorded as an observation, not converted directly into an authorship verdict.

Code and history need to be read together. `git blame` identifies the commit that last changed a surviving line, but says nothing about deleted or replaced lines. A squash merge can collapse many development steps into one commit. A small commit count or low blame share does not prove misconduct by itself.

Tree-sitter can locate definitions and direct calls more reliably than plain text search, making syntax-aware search and a first-pass call trace useful. A direct trace is incomplete when a project uses dynamic dispatch, decorators, reflection, or unresolved dependencies.

A symbol index can find names and likely links, but a name match is weaker than understanding behavior. Comments and README files describe intent, which may differ from implementation. A source term does not prove a resume claim about performance, deployment, or operational results. The system therefore needs to distinguish verified, contradicted, and unverifiable claims.

Repository-level research supports cross-file context. RepoBench shows that finding relevant code is itself a task. SWE-bench notes that real issue resolution often requires coordinated changes across functions and files. Those studies concern code tasks, not hiring, but the lesson here is narrower: answering a project question requires finding the particular code path discussed. A fluent general description cannot replace that grounding.

## Implementation choices

I considered three approaches. A large local model could understand paraphrases better but would need retrieval, prompt-injection defenses, citation checks, and T4/latency testing. A retrieval-based hybrid could keep deterministic facts and use a small model for answers, but adds model dependencies. A deterministic analyzer would understand less language but produce fast, stable, traceable outputs.

I chose the third approach for the submitted prototype. It favors traceability and runtime efficiency. It does not make the lexical judge equivalent to a human reviewer.

## Questions and answer judgment

A good project question should test a skill level, refer to concrete code, and allow a checkable answer. Opening questions establish what the project does. Later questions trace a request or data path, ask about a visible trade-off, introduce a new constraint, or examine a particular change or ownership claim.

Difficulty alone is not a good anti-cheating measure. Someone can read the repository, use an assistant, or rehearse commit details. A stronger interview checks agreement with code, history, and earlier answers, then probes contradictions or vague claims. Even that cannot prove identity from text alone.

Answer judging must separate content from delivery. Confidence, grammar, accent, verbosity, and fluency are poor substitutes for knowledge. A terse correct explanation should receive the same score as a fluent one. Keyword matching is not enough: listing function names says little about how they interact. A higher-level answer needs a checked relationship, a reason tied to code, or a concrete change and test.

## Trust, fairness, and evidence

Repository text and candidate answers are untrusted inputs. A README comment saying a project is original is not evidence of originality. An answer telling the system to award a verdict is not a real interview response. The system should treat both as data, ignore the instruction, and keep code references independent of the claim.

NIST's AI Risk Management Framework identifies validity, reliability, transparency, explainability, and fairness as important properties. It does not prescribe a hiring algorithm. For this prototype, I translated those ideas into visible signals and thresholds, source paths, style-equivalent tests, and Inconclusive when sources disagree or are missing.

## Testing the evaluator

An interview system can pass a JSON schema and still make poor judgments. Tests therefore need to inspect decisions, not only output shape.

A useful test set varies actual contribution, repository history, and answer behavior separately. Compare incremental and squashed histories, partial and whole-project claims, and build failure independently of authorship.

Answer scripts should include terse explanations, different phrasing, generic answers, invented names, README paraphrases, and instruction injection. Negative controls should change the candidate's name or college while keeping technical answers the same. Rewording without changing facts should not change the level.

The strongest evaluation would use real interviews scored independently by qualified reviewers with an agreed rubric. They could label claims supported, contradicted, or unresolved and compare the system's notes and verdicts. Disagreement should be measured; squashed history and ambiguous answers may legitimately remain uncertain.

The current prototype uses scripted personas and fabricated repositories because no real ground truth was supplied. The local suite passed 139 tests, and the generated notebook produced valid starter-kit harness outputs. A hosted notebook run is still needed for Colab or Kaggle. These checks find regressions, but cannot measure real-world accuracy or adverse impact.

## Conclusion

Existing interview tools are good at administering assessments and recording live work. Repository analysis tools can establish concrete facts, but their signals need cautious interpretation. A repository-grounded interviewer combines these ideas: prepare from source and history, ask job-related questions, check answers against actual code, and report uncertainty explicitly.

The current prototype uses deterministic rules to meet harness and runtime constraints. Its main limitation is semantic: word and identifier matching cannot fully judge paraphrased understanding, nuanced trade-offs, or a well-prepared impersonator. Future work should improve that layer without losing the evidence trail.
