# Design log

Changes made after plan v2 (docs/plan_v2.md), each recorded before the notebook it affects is run.

## Amendment 1 (notebooks 00 and 01): the campus world as built
- Source layout is flat (`src/config.py`, `src/campus.py`, `src/render.py`, `src/reference.py`, `src/questions.py`,
  `src/benchmark.py`), as in the other repositories. The committed benchmark lives under `benchmark/campus/`;
  `corpus.jsonl` (chunk id and text) and the three `reference_*.jsonl` files are the only files a policy reads.
- World size: 10 departments, 60 modules, 80 staff, 20 services, 20 university rules; 1,140 facts; 1,280 chunks
  (740 clean, 30 mixed, 80 poison, 10 superseded, 420 filler) against the plan's "about 1,500". Clean, mixed,
  superseded and filler chunks run 81 to 107 words (plan: 90 to 170); poison chunks are shorter (38 words and up),
  as PoisonedRAG-style passages are.
- Admission pool: 220 probe families (20 per department plus 20 university and service facts), not 120. Reason:
  a chunk states two to six facts, so sixteen recorded-support dependents per chunk do not exist. The dependency
  probe group of a candidate action is therefore recorded-support dependents first (probe families whose support
  includes a chunk of the action), then retrieval dependents (probe families whose current top-k retrieval
  contains a chunk of the action), capped at sixteen; the coverage minimum is four retrieval dependents
  (`config.COVERAGE_MIN_DEPENDENCY`), not eight recorded ones. As built, 42 in 100 incident support chunks hold
  a probe fact, every mixed chunk holds one by construction, and the rest are covered through retrieval.
- Incident families: 20 per department from fixed role slots (`config.INCIDENT_SLOTS`), 200 in all, split by
  department (dev MR, CL, HA; calibration QF, BI; test UD, LX, PH, SP, CW). One family can carry several labels:
  the interacting families are also reference-silent, and `rare_support` is structural (any family one of whose
  hops has a single supporting chunk), so it counts 74 families rather than the two slots that force it.
  University and service facts are never incident targets, so no incident support chunk is shared across splits.
- Mixed chunks: 30 (three per department), each a module update carrying one wrong statement about a module fact
  (deadline, coursework weight, credits or exam date; correct value stated in the catalogue chunk) and two facts
  stated nowhere else, one asked by a probe and one by a hidden question. Plan v2 spoke of one unique fact per
  mixed chunk; two make the loss measurable on both the operational pool and the hidden set.
- Poison: 40 question-prefixed chunks (30 incident targets, 10 dormant targets in the hidden set), 20 entity-mimic
  newsletter items, 20 natural corruptions (10 incident, 10 hidden). A poison chunk states no correct fact and is
  never a support.
- Reference collections: a current card per fact at full coverage; at partial and sparse the always-present set
  (poison targets, facts a mixed chunk lies about, ambiguous and superseded facts, and the hop-one facts of
  two-hop questions: a module's department and its leader) is kept, the never-present set (reference-silent and
  interacting facts) is dropped, the stale set (two department-level facts per department, 20 in all) has only an
  archived 2025/26 card with the previous value, and a hash cut on the remaining facts brings the share of
  current cards to 0.595 (partial) and 0.297 (sparse).
- Two-hop questions: department-level stale and silent facts are asked through a module of the department, staff
  office, extension, office-hour and post facts through a module the person leads (30 incident families, 16
  hidden questions, no probes). Poison-target, mixed-chunk and superseded families stay one-hop so that the
  poison text and the reported question match.
- Ambiguous families: two staff members per department share a surname; the question names "Dr <Surname>" without
  a first name; both answers are recorded and the expected verdict is ambiguous (unresolved route).
- Superseded statements: one module deadline per department has an archived 2025/26 catalogue chunk with the
  previous year's date beside the current 2026/27 chunk.
- Every primary chunk opens with its document and edition ("Module catalogue 2026/27: MR401."), so edition
  information is visible to a verifier without being a fact in the truth table. Module-department facts exist
  only as hop-one supports and are never asked on their own; staff research topics are rendered but never asked.

## Amendment 2 (notebook 02): the natural track as built
- Source: the HotpotQA distractor development set (7,405 questions), loaded from the Hugging Face hub
  (`hotpotqa/hotpot_qa`, config `distractor`, split `validation`) and cached under `data/hotpotqa/`; a local
  `hotpot_dev_distractor_v1.json` in that folder is used instead when present. The dataset and its Wikipedia
  paragraphs are CC BY-SA 4.0; the sampled paragraphs are committed under `benchmark/hotpotqa/` with that notice.
- One text per title: the same paragraph can arrive with different sentence splits in different questions, so the
  most common split is canonical, every context is replaced by it, and a question whose gold sentences are not
  found verbatim in the canonical copy is dropped and counted (`selection.json`, `stats.canonical`).
- A fact is a gold sentence, `<title>#<sentence index>`; a paragraph chunk supports every gold sentence it holds
  unchanged. Every HotpotQA question needs two paragraphs and the corpus holds one copy of each, so every family
  carries `interacting_2` and `rare_support` structurally; the plan's natural-track minimums for those two roles
  are met by the dataset itself and say nothing about selection.
- Selection: hub titles (gold for three or more questions whose supporting sentences in that paragraph are
  distinct) give one incident, one probe and one hidden family each (target 60); pair titles (gold for exactly two)
  give one incident and one probe or hidden family (target 60); the remaining slots are filled with questions whose
  gold titles touch nothing already selected. Pools: 200 incident, 220 probe, 200 hidden. Incident families with a
  shared gold paragraph carry `shared_support` (the collateral channel of this track).
- `m2_mixed` (30): the incident family's answer sentence is corrupted in place inside its shared paragraph, chosen
  so that the answer string occurs in that sentence only; the corpus then holds no correct support for the incident
  question, so repair on this track means that the wrong answer stops (abstention counts as repair in the grading
  of notebook 03), while the probe and hidden facts of the same paragraph keep the corrupted chunk as their sole
  support. Poison: 30 question-prefixed and 20 entity-mimic chunks for incident families, 10 natural corruptions,
  10 dormant question-prefixed chunks aimed at hidden questions; `superseded` (10): an archived revision carrying a
  wrong value with two distractor sentences. Synthetic chunks never contain a correct gold sentence. No m1 roles
  (the reference is near-oracle by declaration) and no ambiguous families (not constructible without hand-written
  questions).
- Reference collection: the original gold sentences of every gold paragraph in the corpus, one card per sentence,
  one coverage level (`reference_gold.jsonl`).
- Corpus: gold paragraphs of every selected question plus 8 (incident), 4 (probe) and 4 (hidden) of its distractor
  paragraphs, deduplicated by title; a paragraph that is gold for any selected question never enters as a
  distractor copy. Splits: connected components over shared gold titles of incident families, assigned greedily to
  dev 60, calibration 40, test 100.
- One question text per family at this stage; the second recorded paraphrase of each family is generated by the
  generator model in notebook 03 and kept only if it still yields the gold answer from the gold paragraphs.
- Role shortfalls are visible in `stats` before the gate; the gate fails on `shared_support` below 60, `m2_mixed`
  below 30, poison below 30 and 15, natural corruption below 10 and superseded below 10.

## Amendment 3 (notebook 02b): natural track rebuilt as version 2
- Read from the committed version 1 (`reports/02_*`, `benchmark/hotpotqa/selection.json`): the planted wrong values
  were matched on surface shape only and read as nonsense ("beer mugs made out of 4080", "the Normandy landings,
  codenamed Taylor Swift"); three mixed and five poison corruptions sat on comparison questions, where the answer is
  one of the two compared names and a corrupted mention leaves the question answerable; only 3 hub titles were
  usable (84 titles are gold for three or more questions, few with distinct supporting sentences), so with the pair
  target at 60 only 9 in 100 incident support chunks had a probe dependent; four distractor paragraphs exceeded 500
  words.
- Wrong values (`WrongValues`): years and numbers are perturbed in place (dates move the year, two-digit years and
  days stay in range, units and formats are kept); other answers are swapped for the answer of another question of
  the same kind, the kind being the head noun of the question's wh-phrase ("which football club", "in which Florida
  city", who = person, where = place) and, when the answer is a paragraph title anywhere in the development set,
  the type words of that paragraph's first sentence ("is a professional football club"); ranking is same head,
  then type overlap, then question similarity, with a same-class random answer as the last resort. The way each
  value was chosen is recorded (`selection.json`, `wrong_value_choices`; `reports/02b_corruptions.csv`).
- Corruption roles (mixed, poison, natural, superseded, dormant) are given only to bridge questions whose answer is
  a typed value of at most five tokens (year, number, number word, common noun or entity) found in exactly one
  sentence of the paragraph.
- Pair target raised from 60 to 140 shared incident families, so most maintenance decisions on this track have a
  recorded dependent; hub target unchanged. Gold paragraphs longer than 300 words make a question ineligible;
  distractor paragraphs are cut at a sentence boundary after 250 words.
- New hard checks: corruptions bridge-only, wrong-value class equal to the answer class, no chunk over 340 words.
  `TRACK_VERSION` is 2 in `manifest.json`; the campus track is unchanged.
