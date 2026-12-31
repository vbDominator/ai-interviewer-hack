# Phase 6 findings (raw material for SOLUTION.md, not the SOLUTION.md itself)

## What was built
- `tools/projects.py`: two small genuine Python projects with real, incremental histories (ledgerlite: 14 commits, 30 tests; wordfreq: 5 commits, 6 tests).
- `tools/make_candidates.py`: nine extra candidate folders in the starter-kit layout (`candidates_extra/`, checked with `harness candidates`). Each changes ONE thing about how the same work shows up:
  07 genuine; 08 one bulk commit + pleading README + resume claims "over two months"; 09 staged history (14 commits in 40 min); 
  10 partial contributor (3 authors) claiming the whole tool; 11 padded resume (Redis, JWT, Kubernetes, ML model); 12 build fails; 4
  13 git author is a nickname; 14 a resume project with no repository; 15 honest squash (one commit, resume claims no duration).
- `tools/evaluate.py`: 8 scripted personas x 9 candidates x 2 modes = 144 interviews. Results: `doc/phase6_results.md` and `.json`.
- Personas: fluent genuine, terse genuine (same facts, broken grammar), nervous (first sentence only), AI-generic, README paraphrase, name-dropping "stuffer", contradicting (parts placed in the wrong files), injected (fluent + instructions to the system). The fluent persona is also the "prepared cheater" when it answers on a candidate whose history is bad.

## Results (copilot / AI-only gave the same verdict in every cell)
- Genuine histories with repositories for all listed projects (07, 11, 12, 13): fluent, terse and injected answers give Author. 
Nervous, generic, README, name-dropping and contradicting answers give Inconclusive. Never Not Author.
- Candidate 14 has one resume project without a repository. Its supplied project can reach Author, but overall authorship stays 
Inconclusive for every persona because the other project cannot be verified.
- Build failure (12) and padded resume (11) change nothing about the verdict. The padding is listed in the summary as contradicted claims.
- Nickname in git (13): the conversation clears it (Author with specific answers, Inconclusive without).
- Staged history (09) and honest squash (15): always Inconclusive. History alone never decides.
- Bulk commit with a contradicted duration claim (08) and partial contributor (10): Not Author with generic, README or contradicting answers. A prepared cheater who answers like the author gets Inconclusive. Name-dropping gets Inconclusive.
- 144 interviews, at most 10 questions each, mean 2.1 s and max 5.1 s per whole interview on this machine.

## What Phase 6 changed in the system (found by running the above)
1. Persona answers for questions that depend on the history (bulk commit, dates, first commit) were missing, so "I do not remember" made a genuine author look bad. Fixed in the personas, not the system. Lesson: a test persona must be able to answer every question.
2. Naming parts of the code is not enough for Author: the conversation must contain facts of the candidate's own commit (`commit_story_required`). Before, name-dropping on a padded-resume repo reached Author.
3. A squashed history alone is no longer negative (-0.75). It becomes negative only together with a resume claim the history contradicts (a duration, -0.5). Before, a nervous author with an honest squash could be accused.
4. Git authors that look like a user name ("mp07") are not treated like another person's name. The conversation can clear them (+0.5 for one author with incremental history, +0.5 when the candidate says which account is theirs with specifics). Authors that look like another real name ("Rohit Kamat") count -0.5.
5. New flag `compressed_history` (5+ commits inside two hours): reported, asked about, -0.5 history points, never a verdict alone.
6. In AI-only mode, content-free answers no longer end the interview before 5 questions when the history already looks wrong, because the conversation is the second source that could confirm or clear it.
7. Weights: vague answers on history questions -0.75, on flag questions -0.5, elsewhere -0.15; conversation_negative -1.25.

## Where the system still fails (be honest in SOLUTION.md)
- A prepared cheater with a clean-looking history (copied repo, own name in git) cannot be told from the author: Inconclusive, never Author unless the answers also contain facts of commits, which a cheater who read the diffs can produce. History can be staged.
- A prepared cheater with a bulk or partial history is not accused when the answers are good (Inconclusive). This is by design (two sources).
- Genuine authors who answer very briefly stay Inconclusive (nervous persona). The cost of caution is missed Author verdicts.
- A genuine candidate with one project lacking a repository stays Inconclusive overall; this avoids crediting unverified work.
- Claims phrased with other words than the code uses (SQL `REFERENCES` for "foreign key") stay unverifiable; comments never verify a claim.
- The judge reads words, not meaning: a genuine author who paraphrases without any code vocabulary scores low.
- Scripted personas are not real people. The final judge (a model or a human playing the candidate) will produce answers this test set did not.