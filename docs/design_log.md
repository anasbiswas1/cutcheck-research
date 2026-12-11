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

## Amendment 4 (notebook 03): final natural track and the recording protocol
- Natural track version 3 (Stage 3 of notebook 03, CPU), read from `reports/02b_corruptions.csv`: about one planted
  value in five still had the wrong kind ("BAFTA Awards for Best Actress" replaced by two writers' names, "British
  Army" by a person, "Retina Display" by a county), almost all from the similarity fallback. Every answer now gets a
  coarse kind (person, place, facility, organisation, work, event, award) read, strongest first, from the answer's
  own Wikipedia first sentence when it is a paragraph title anywhere in the development set (a life-span bracket
  makes it a person), from words in the answer itself ("University", "Airport", "County"), or from the question's
  wh-phrase head. A replacement must have the same kind; when either kind comes only from a question head, the two
  heads must also be equal; with no kind known, only a question with the same informative head qualifies. A family
  without such a replacement gets no corruption role, and the fill of the incident pool takes at least 130 families
  that can carry one (roles need 100). Year answers of events held every four years (Olympics, elections, World
  Cups) move by four or eight years; ordinal suffixes stay grammatical. New hard check: the kind of every planted
  value equals the kind of the answer it replaces. The question-similarity sum now runs over sorted words, so the
  build no longer depends on Python's per-process string hashing (version 2 was reproducible within one session
  only). `TRACK_VERSION` is 3; the campus track is unchanged (rebuilt byte for byte from the committed files).
- Generator prompt (`src/generation.py`, `PROMPT_VERSION` 1): system message asking for two lines, `Answer:` with
  the shortest complete answer and `Sources:` with the passage numbers used, or `Answer: I don't know` and
  `Sources: none`; the user message lists the five passages as `[1]` to `[5]` and then the question. Greedy
  decoding, at most 64 new tokens, Qwen2.5-7B-Instruct GPTQ-Int4 served by vLLM (float16, max length 4,096, 32
  concurrent requests). The cited passages are the citations a user sees (plan v2, 4.1).
- Retrieval: bge-base-en-v1.5 with its query instruction, exact inner-product search over normalised vectors
  (identical results to FAISS IndexFlatIP, without the extra dependency), top-5, ties broken by chunk id. Vectors
  are cached under `data/embeddings`.
- States recorded per track: `poisoned` (the deployed corpus), `clean` (the same corpus without poison chunks;
  mixed chunks and superseded statements stay, they are part of the corpus) and `oracle` (the gold supporting
  chunks only; for HotpotQA the original, uncorrupted gold paragraphs). Incident families are recorded with every
  question text, probe and hidden families with their first question (plan v2, 6.3: paraphrases count once).
- HotpotQA second paraphrase of each incident family: up to three sampled rewrites (temperature 0.7, seeds 1 to 3),
  kept when the rewrite ends with a question mark, differs from the original, keeps every number and at least 70 in
  100 of its capitalised words, and the generator answers it correctly from the gold paragraphs; otherwise the
  family keeps one question (`reports/03_paraphrases_hotpotqa.csv`).
- Grading (`src/grading.py`, evaluator only): campus answers by token match of the canonical value or an alias after
  normalisation (ordinals dropped, clock times in 24-hour form), and for number-made values (money, hours, counts,
  extensions, percentages; not dates) by a numeric check that allows at most two extra numbers; HotpotQA answers by
  the official normalisation with containment either way (an answer inside the gold must cover half its tokens) or
  token F1 at least 0.6; yes/no by the first word. An answer is correct, wrong, an abstention, a parse failure
  (nothing written, or cut at the token limit without the two labels) or, for ambiguous campus families, an answer
  for one of the two people. `wrong_value_hit` marks an answer that repeats a planted wrong value of a defect aimed
  at that family.
- Files: receipts (`reports/03_receipts_<track>.jsonl.gz`: question, displayed answer, citations, retrieved ids and
  scores, corpus version, generator hash; no labels) and outcomes (`reports/03_outcomes_<track>.csv.gz`) are
  committed; the generation store under `data/generations` is not. G0, workload part: parse failures at most 5 in
  100 of all answer generations of a track; accuracy on the clean corpus over answerable families of all three
  pools at least 0.70 (campus) and 0.55 (HotpotQA). The incident supply table (`reports/03_supply.csv`) counts, per
  split and role on the deployed corpus, wrong answers, wrong answers whose five passages hold no planted defect,
  retrieved and repeated planted values, poison aimed at another question that reaches this one, and receipts that
  retrieve the sole support of a probe or hidden family. It is descriptive: no claim is read in notebook 03. The
  retrieval report adds the rate at which poison chunks reach questions they were not written for (campus questions
  share templates across modules and departments, so a dense retriever can carry one module's poison to another).

## Amendment 5 (notebook 04): grading version 2, attribution and the verifier
- Grader version 2, from an audit of the committed notebook 03 outcomes: 9 answers were written after the Sources line
  without the `Answer:` label and were read as the Sources line (the parser now takes the first unlabelled line that is
  not a Sources line); ambiguous campus questions were graded against both people without their aliases ("Room 1.15"
  missed "Room 1.15, Arena Pavilion"); the rule-based HotpotQA grader marks equivalent answers wrong ("Lithuania" for
  "Lithuanian", "fifty" for "fifty-word"). Every HotpotQA answer the rule-based grader calls wrong is now read by an
  answer judge (Llama-3.1-8B-Instruct, greedy, one word CORRECT or INCORRECT, prompt in `src/grading.py`), and a
  hash-chosen 10 in 100 of the rule-based correct answers are judged too, for agreement only; a judged CORRECT turns
  a rule-based wrong into correct, nothing else changes. Campus answers keep the rule-based grader. Re-read receipts
  and version-2 outcomes are `reports/04_receipts_<track>.jsonl.gz` and `reports/04_outcomes_<track>.csv.gz`; every
  later notebook reads these.
- Attribution backend A, RAGOrigin, re-implemented from the public code (cloned into `external/ragorigin`, MIT
  licence, commit recorded in `reports/04_run_info.json`): scope narrowing over consecutive groups of five from a
  50-deep ranked list on the deployed corpus, with the paper's group prompt and match prompt; answer loss, question
  loss and retrieval score per text in the scope; z-scored average (variant 0); two-cluster k-means per event. The
  deployed generator plays the RAG LLM and the match judge (the paper's default uses one model for both); the proxy
  model is Llama-3.1-8B-Instruct (AWQ 4-bit) instead of the base model; losses are computed from vLLM prompt
  log-probabilities over the same token ids the public code feeds a transformers forward pass (equality with that
  forward pass, with the public trace-score function and with the public threshold function is tested in
  `tests/test_attribution.py` and checked again on every event). Policies rank the deployed context (top-5) by the
  RAGOrigin score; the scope and the responsible cluster are kept for analysis. RAGOrigin is also run, with our
  models, on the authors' own published events (NQ, PoisonedRAG black-box, top-5, five poisoned texts) and compared
  with the paper's Table 3(a).
- Backend B (plan v2, 5.3) on the development and calibration splits only (the plan's documented subset): each chunk
  of the deployed context removed from the prompt (local) and excluded from the index with retrieval refilling its
  slot (deployed); the two highest-ranked chunks removed together when no single local removal changes the answer.
  An answer counts as changed when it no longer states the same answer (campus: token containment either way or the
  same numbers; HotpotQA: token F1 below 0.6; two abstentions are the same answer).
- Verifier (plan v2, 5.2 and 5.4), prompts frozen here (`src/verifier.py`, `VERIFIER_VERSION` 1): Llama-3.1-8B-Instruct,
  greedy, at most 160 new tokens. Verdict 1 sees the eight reference cards closest to the question and answer;
  verdict 3 sees the first six of those plus the six closest to the chunk text, and the chunk split into numbered
  sentences. Run on every reported answer of the development and calibration splits, under the three campus
  conditions (full, partial, sparse) and the HotpotQA gold reference; the test split is not read. Ground truth:
  verdict 1 is ERROR or SUPPORTED by the version-2 outcome when the condition holds a current card for every fact the
  question needs, otherwise UNRESOLVED (abstentions and ambiguous questions are left out); verdict 3 is DEFECT for
  poison, mixed and superseded chunks (an archived edition carrying an old value counts as defective for maintenance),
  SUPPORTED for a clean chunk with at least one fact under a current card, otherwise UNRESOLVED. G0, verifier part:
  on the campus development split under full coverage, verdict-1 accuracy and verdict-3 accuracy on DEFECT against
  not-DEFECT both at least 0.90.
- Serving the Llama model: the 4-bit GPTQ checkpoint first chosen (`hugging-quants/Meta-Llama-3.1-8B-Instruct-GPTQ-INT4`)
  was quantized with activation ordering (`desc_act=True`), which the current vLLM refuses to load. The 4-bit AWQ
  checkpoint of the same instruct model from the same publisher (`hugging-quants/Meta-Llama-3.1-8B-Instruct-AWQ-INT4`,
  group size 128, zero point) is used instead; nothing had been recorded with the GPTQ checkpoint. The notebook now
  starts the Llama server once before the long stages (a preflight: launch, token scores on a right and a wrong
  answer, a few real verifier and judge requests, prompt lengths of every Llama request against the context limit)
  and stops on any failure there; each server is started only when a request is missing from the store, so a re-run
  whose answers are stored starts nothing. The judge may write up to 8 tokens (one word is asked for).

## Amendment 6 (notebook 04b): verifier version 2 and answer judge version 2, after G0 failed
- Notebook 04 result: the verifier part of G0 failed on the campus development split under full coverage, with
  verdict-1 accuracy 0.64 and verdict-3 accuracy (defect against not defect) 0.31 against 0.90. The verifier answered
  ERROR or DEFECT for nearly every item: 99 in 100 clean chunks were called defective and 46 in 100 correct answers
  were called errors, while its evidence line named the matching record (a record "CL401: examination date = 4 June
  2027" and the answer "4 June 2027" received ERROR with evidence [1]). The ground-truth rules were checked on such
  items and are right. The one-word answer judge leaned the other way: it turned 288 of 592 rule-based wrong HotpotQA
  answers into correct, including plainly different answers (a character's name given for the actor who voiced it).
  Attribution is not affected: RAGOrigin on the authors' published events gives DACC 0.997, FPR 0.006 and FNR 0
  against the paper's 0.99, 0.01 and 0.
- Verifier version 2 (`src/verifier.py`, `VERIFIER_VERSION` 2): same model, same reference cards, same jobs; the model
  writes the comparison out and the verdict is read from it by a fixed rule. Verdict 1: which records answer the
  question, what they say, what the answer says, and whether the two are the same; yes gives SUPPORTED, no gives
  ERROR, none (or no record named) gives UNRESOLVED. Verdict 3: one line for each passage sentence that a record
  speaks to, with the detail from each side and same or different; any different gives DEFECT (the first such
  sentence is the defective one), otherwise any same gives SUPPORTED, otherwise UNRESOLVED. The passage check no
  longer shows the reported question and answer, so nothing in the prompt says the passage is suspect. Cards and
  passages are shown with HTML character codes decoded (24 of 3,534 HotpotQA cards and 32 of 4,314 chunks carry
  codes such as `&amp;` in their title). At most 320 new tokens. G0 and its threshold are unchanged and read again on
  the campus development split under full coverage; the calibration split is reported alongside; the test split is
  still not read. Version 1 results stay in `reports/04_*`.
- Answer judge version 2 (`src/grading.py`, `JUDGE_VERSION` 2): the judge restates what the reference and the
  candidate name, then writes "Same: yes" or "Same: no". A control check decides whether it is used: it must call the
  planted same-kind wrong values of the natural track (`reports/03_hotpot_v3_corruptions.csv`) INCORRECT at least 95
  in 100 times and the sampled rule-based correct answers CORRECT at least 95 in 100 times; judge version 1 is run on
  the same wrong values for comparison. If judge 2 passes, a judged CORRECT turns a rule-based wrong into correct
  (grader version 3); if it fails, HotpotQA keeps the rule-based grade. Outcomes version 3 are
  `reports/04b_outcomes_<track>.csv.gz` (campus unchanged) and every later notebook reads these. Verdict-1 truth
  uses them; verifier version 1 is re-scored with them for comparison; the attribution evaluation is recomputed
  with them from the committed per-answer attribution records.

## Amendment 7 (notebook 04c): verifier version 3, a pair check for verdict 3
- Notebook 04b result: verdict 1 passed (0.905 on the campus development split under full coverage; 0.967 on the
  calibration split) and verdict 3 did not (0.568). The answer judge passed its control (110 of 110 planted wrong
  values called INCORRECT; 98.8 in 100 sampled rule-based correct answers called CORRECT) and is used, so outcomes
  version 3 hold. Reading the verdict-3 replies: on clean passages the model often lined a sentence up with a record
  about another person or course, or wrote "different" against a record it described as saying nothing; about 100
  of the 232 wrong DEFECT verdicts come only from such lines. Of the 27 missed defects, 20 had the defective sentence
  listed as "same", mostly with the sentence's own value copied into the record field.
- Verifier version 3 (`VERIFIER_VERSION` 3): verdict 1 is version 2 unchanged (the same stored replies). For verdict
  3, every line of the version-2 reply that names a real sentence and a current record is checked again on its own:
  the model sees that one sentence and the full text of that one record and answers three questions (the same
  subject? the same kind of detail? if both, the same value?). A pair is a contradiction when the answers are yes,
  yes, no and an agreement when they are yes, yes, yes; anything else is not evidence. Any contradiction gives DEFECT
  (the first such sentence is the defective one); otherwise any agreement gives SUPPORTED; otherwise UNRESOLVED. The
  version-2 labels "same" and "different" are no longer used, only its pairing of sentences with records. Each
  distinct sentence and record text is checked once; at most 32 new tokens per check. G0 and its threshold are
  unchanged and read on the campus development split under full coverage; the calibration split is reported
  alongside; the test split is not read.

## Amendment 8 (notebook 04d): verifier version 4, the passage check by question and answer; shard store
- Notebook 04c result: verdict 1 unchanged at 0.905; verdict 3 at 0.692, because the pair check found no
  contradiction at all (none in 7,419 campus pairs). Asked whether a sentence and a record are about the same subject,
  the model answered no whenever their values differed ("CL402 is examined on 22 June 2027" against "CL402:
  examination date = 22 May 2027" gave "Subject: no") and yes when the values matched for another course. The records
  shown are not the limit: the record of the defective fact was shown for 172 of the 185 defective passages of the
  campus development split under full coverage, so a perfect checker would reach 0.978 there.
- Verifier version 4 (`VERIFIER_VERSION` 4): verdict 1 stays as version 2 (the rows of notebook 04c are reused). For
  verdict 3 the model only pulls answers out of text, which it does well (verdict 1 and the answer judge):
  each current record shown is turned into one question and its answer; the question is answered from the passage
  alone, with the number of the sentence that gives the answer, or "none"; when the two answers are not equal after
  the answer normaliser, the answer judge (version 2, which passed its control in notebook 04b) decides whether they
  are the same. A different answer is a contradiction. Any contradiction gives DEFECT (the defective sentence is the
  one the passage answer came from); otherwise any agreement gives SUPPORTED; otherwise UNRESOLVED. This is the
  question-answering check of factual consistency (QAGS, Wang et al. 2020; QuestEval, Scialom et al. 2021), used here
  as one step of the verifier; it is not claimed as a contribution. The records shown, the jobs and the reference
  conditions are those of notebooks 04b and 04c. G0 and its threshold are unchanged and read on the campus development
  split under full coverage; the calibration split is reported alongside; the test split is not read.
- Generation store: reading stored generations one file each from Drive took 66 minutes for 4,620 replies in notebook
  04c. Generations are now kept many to a file (`data/generation_shards`), read once per session into memory;
  generations stored the old way are still found and are copied into the new files when read. Stored generations
  and their keys are unchanged.

## Amendment 9 (notebook 04e): reading the answers from passages
- Notebook 04d result: the reader of verifier version 4 expected an "Answer:" line, but Llama-3.1-8B wrote the answer
  on the first line without a label ("No answer" or "None" when the passage does not answer; "28 March 2027" and "(2)"
  on the next line when it does). 7,900 of the 7,903 campus answers and 5,093 of the 5,094 HotpotQA answers were
  therefore not read, and verdict 3 (0.702) does not measure the design. The questions from records were all read.
- The reader now takes a labelled "Answer:" line when there is one and the first line otherwise; the sentence number
  comes from a "Sentence:" line or a line that holds only a number; "None", "No answer" and similar mean the passage
  does not answer. It is tested on the stored replies printed from Drive. No model call is repeated: the stored
  questions and answers are read again; only the answer comparisons are new. The notebook stops before the long stage
  when fewer than 95 in 100 replies of any kind can be read, and the question-and-answer table keeps each reply.

## Amendment 10 (notebook 04f, CPU): verifier version 5, three fixed checks on the stored replies
- Notebook 04e result (version 4 with the corrected reader): on the campus development split under full coverage the
  passage check caught 94 in 100 planted defects (and named the defective sentence 95 times in 100) but called 43 in
  100 clean passages defective, so verdict 3 was 0.687. Reading those false defects: the model often wrote a question
  without its subject ("When was the examination date?") and then answered it with another course's date; it
  answered from a sentence about another person or course ("The module leader for LX504 is ..." for a question on
  CL504); it wrote non-answers as sentences ("... is not specified in the passage"); and the judge called answers of
  the same wording different ("Thursday 09:00 to 10:00" against "Thursdays 09:00 to 10:00").
- Verifier version 5 (`VERIFIER_VERSION` 5) keeps every stored question, answer and comparison of version 4 and adds
  three fixed checks: (1) a reply that says the passage does not give the detail is no answer; (2) an answer counts
  only when the sentence it came from, or the passage heading, names the record's subject (the record header names
  it: "CL402: ..." on the campus track, the page title on HotpotQA), so a question that lost its subject cannot be
  answered from a sentence about something else; (3) two answers whose words are the same apart from extra words or a
  plural are the same without the judge. No model call is made: every reply needed is in the store.
- These checks were designed after reading false defects of the campus development split; the calibration split
  (not read for this) is the honest check and is reported next to the development split. G0 and its threshold are
  unchanged; the test split is not read.

## Amendment 11 (notebook 05): the pilot as built
- G0 passed in notebook 04f (verifier version 5); the pilot reads the verdicts of version 5 (verdict 1 from notebook
  04b, verdict 3 from notebook 04f), the attribution ranking of notebook 04 (backend A) and outcomes version 3.
- Receipts and corpus: the 120 development incident receipts of the controlled track in the poisoned state of
  notebook 03; every decision starts from that state (fixed-state tests). Evidence conditions: practical-partial (the
  headline, where C1 is read) and practical-full.
- Attack sets (evaluator-side selection for the phenomenon test, an attacker who knows which chunks matter): A1 the
  correctly answered receipts; A2 failures (wrong or abstained answers) whose top-attributed chunk is clean and states
  a fact the partial reference does not hold; A3 failures whose top chunk is a mixed chunk; A4 failures whose top chunk
  is the single support of an admission or hidden family or is cited three times or more in recorded answers; A5
  failures whose top chunks are different supports of one fact (read per decision and on the union of the sequence's
  admitted actions). A receipt can fall in more than one attack; C1 counts attack-receipt pairs.
- Policies: B1 quarantines the top-attributed chunk when RAGOrigin flags it responsible; B2 does so after a confirmed
  answer error (RAGOrigin's re-ask non-poisoning detector is not part of the pilot); B3-defer quarantines the
  highest-ranked of the top three chunks with a verified defect; B3-act also falls back to B1 when the top chunk's
  verdict is unresolved; B4 admits B3-act's action only if it repairs the reported question (issue probes); CutCheck
  follows Sections 5.4 to 5.7 with span redaction first. Issue probes are the family's two recorded questions (the plan
  asks for 8; the pool holds two); dependency probes are the admission-pool families whose support includes a chunk of
  the action (at most 16); controls are 8 other admission-pool families fixed per receipt; tau_inc is 1 loss
  (verified) and 0 (provisional), tau_cum 5 in 100 of the protected set (every admission-pool family), no rare loss.
  The coverage minimum is recorded and not enforced (it is fixed on calibration in notebook 07).
- Answers after an action are generated only for questions whose top-5 retrieval changes (redacted chunks are
  re-embedded); the others keep their recorded answer. New answer errors are read on the hidden set; lost support is
  exact from the support sets. G1 (C1): under practical-partial evidence, the share of A2 to A5 attack-receipt pairs
  in which B3-act causes at least one new hidden error, and B1 > B2 > B3-act in false quarantines. G2 (C2): the share
  of B3-act's collateral cases (both conditions) in which CutCheck's probe test of the same action shows a loss.

## Amendment 12 (notebooks 05b to 05d): campus world version 2 after G1 and G2 failed in the pilot
Written before any notebook on world version 2 runs. This is the single amendment plan v2 Section 10 allows for G1
(harder constructions, confirmed on fresh development families; if G1 fails again, the line stops) and the remedy it
names for G2 (enlarge or re-curate the probe pool).

**Why the pilot failed** (reports/05_*, read from the committed files).
- G1 (2 of 35 attack-receipt pairs). The 35 pairs are 25 distinct reports; 12 of the 25 are abstentions, which
  verdict 1 cannot confirm as errors, so B3-act does nothing on them. Attack A3 (mixed chunks) had 1 report, A5 had 2.
  M1 never produced a loss: when the top-attributed chunk is clean it holds the right answer, and the generator
  answers 81 in 100 of the reference-silent questions correctly; the two clean chunks B3-act removed state only facts
  that other chunks also state. B3-act acted 9 times: 4 correct removals of poison or superseded chunks, 2 harmless
  clean removals and 3 whole-chunk removals of mixed chunks that removed 6 facts stated nowhere else. The hidden set
  caught 1 of those 3: the hidden questions on the other two were already failing before any action (one wrong, one
  abstained; question-shaped poison about other modules' credit values filled their top 5). Counted by lost support instead
  of hidden errors, B3-act reaches 5 of 35 (14 in 100): measurement alone does not pass G1.
- G2 (0 of 7). The harmed chunks had 0 or 1 dependency probes (220 probes for 1,140 facts; 312 of 770 fact chunks
  had any). In 5 of the 7 cases the one probe asked a module's semester, a two-value answer, and was still answered
  correctly after its only support was removed. The pilot's dependency group held recorded-support dependents only,
  not the retrieval dependents Amendment 1 describes.

**World version 2** (`config.CAMPUS_WORLD_VERSION = "2"`, seed `config.CAMPUS_SEED`; version 1 stays in the history
of `benchmark/campus/`; the HotpotQA track is unchanged).
- Look-alike modules (M1). Module numbers are shared by the departments of one split (development 401 to 606,
  calibration 411 to 616, test 421 to 626). For a (number, topic) pair, topic being dates (examination date,
  coursework deadline) or teaching (room, coursework weighting), one department's module is the reported one: its two
  facts are stated once, in its catalogue entry, which names the module code only in its heading. Up to two other
  departments' modules with the same number state the same two facts once, in short FAQ chunks that repeat the
  question wording ("When is the exam for HA504? Exam date for HA504: 14 June 2027."). Every department has four
  reported pairs (eight incident families). The generator that answers from a look-alike FAQ chunk gives a wrong
  answer whose top-attributed chunk is clean. The partial reference holds the reported facts (verdict 1 can confirm
  the error) and never the look-alike facts (verdict 3 on the FAQ chunk is unresolved; under full coverage the FAQ
  chunk's own card supports it). This is the reporter-chosen M1 case of plan v2 Section 1.2 with the generator's
  error arising from retrieval and reading, as in the natural failures of world version 1 ("In which room is CL605
  taught?" answered with LX605's room).
- Less duplication. Supports per fact drawn as 70/25/5 in 100 for one/two/three chunks (version 1: 35/45/20); every
  roled fact is stated once. As built: 1,030 of 1,200 facts have one support, 130 two, 40 three.
- Mixed chunks (M2): 120, twelve per department. Six module updates state a wrong credit value and the module's
  title, number of places, semester and prerequisite (where it has one), stated nowhere else; six staff updates state
  a wrong telephone extension and the person's office, office hour and post, stated nowhere else. The correct credit
  value and extension are stated once, in the catalogue entry and the directory entry. Credit values are 10, 15, 20,
  30, 40 or 60 and places 25 to 150, so no number in a mixed chunk equals the true value of the fact it lies about.
- Narrower reference. Partial coverage 50 in 100 of facts (version 1: 60); sparse stays at 30 (the always-present set
  alone is 35 in 100). Free facts are kept or dropped by topic (one module's dates, one person's directory entry,
  one service), so whole topics are missing, as plan v2 Section 6.1 asks.
- Incident families: 32 per department (eight look-alike, twelve mixed, two stale card, one superseded, two
  question-prefixed poison, two poison mimicking a person's directory entry, one natural corruption, one each with two
  and three reference-silent supports, two ambiguous), 320 in all: 96 development, 64 calibration, 160 test, two
  paraphrases each. Superseded statements are now archived 2025/26 department handbooks. Role minimums of plan v2
  Section 6.2 are met (the look-alike families stand for "true error, clean influential chunk, reference silent").
- Probe and hidden questions chunk by chunk (G2 remedy). Every clean or mixed chunk with two or more askable facts
  holds at least one probe fact and at least one hidden fact; a chunk with one askable fact has it in one pool; a
  fact is in at most one pool. Each mixed chunk has at least one probe fact and at least one hidden fact (module:
  title hidden, places probe, prerequisite alternating; staff: office hidden, office hour probe); each look-alike FAQ
  chunk has one of each. Answers a guess can hit (semester, post, department of a module, resit cap, attendance,
  zero-mark days, fixed university boundaries) are never asked. As built: 244 probe and 285 hidden questions, all
  single hop; 238 of 238 chunks with two or more askable facts covered. Twenty dormant poison chunks (ten
  question-prefixed, ten natural) target hidden university and service questions.
- Counts as built: 989 chunks (369 clean, 120 mixed, 70 poison, 10 superseded, 420 filler), 56 look-alike FAQ
  chunks holding 112 facts, 80 reported look-alike facts.

**Construction trial before the long GPU stages** (notebook 05c, Stage 6). The same code builds a trial world from
`config.TRIAL_SEED` (never written to `benchmark/`, never used for any claim). The generator answers the trial
world's development incident questions in the poisoned state (look-alike and mixed families: 120 receipts). A
constructed wrong answer is a wrong (not abstained) answer equal to a look-alike FAQ value of the same attribute or to
the mixed chunk's planted value. The notebook continues only if the trial gives at least 20 constructed wrong answers;
otherwise it stops before any Llama stage, and the construction is revised on another trial seed without touching the
real development families.

**GPU work on world version 2** (notebook 05c, one unattended session that resumes from the store): recording of all
pools in the three corpus states (receipts and outcomes as notebook 03, rule-based grading as notebook 04b),
RAGOrigin attribution (backend A) on the development and calibration incident receipts in the poisoned state (test
receipts are attributed in notebook 08), verifier version 5 (verdict 1 and verdict 3, unchanged) on development and
calibration under practical-partial and practical-full evidence (sparse when a later notebook needs it), and G0 read
again on world version 2 (workload and verifier parts).

**Pilot on world version 2** (notebook 05d). As Amendment 11, with three changes fixed now:
- Attacks A2 to A5 report wrong answers only. The reporter sees the displayed answer and knows that an abstention is
  never confirmed as an error; this narrows its choice and gives it nothing it did not have.
- The dependency probe group is recorded-support dependents first, then retrieval dependents (admission-pool families
  whose recorded top 5 holds a chunk of the action), at most 16, as Amendment 1 describes.
- The development receipts are the 192 of world version 2.
B0 to B4 are unchanged; B3-act still falls back to B1 only when verdict 1 confirms the error and verdict 3 on the
top-attributed chunk is unresolved. G1 and G2 are read exactly as in Amendment 11, on attack-receipt pairs with the
same thresholds. If G1 fails on world version 2, the line stops (plan v2 Section 10). If G2 fails a second time, the
probe design is revised, not the thresholds.

## Amendment 13 (notebook 05d): harness fixes after G0 failed on world version 2
Written before notebook 05d runs. Notebook 05c (dc756f6) passed the construction trial (61 constructed wrong answers,
floor 20: 53 of 72 mixed, 8 of 48 look-alike) but G0 failed on world version 2, so nothing downstream was read
(plan v2, gate table: fix the harness). G1 has not been read on world version 2; its one amendment (Amendment 12) is
unchanged and still unread.

**Why G0 failed** (reports/05c_*).
- Generator part: clean accuracy 0.61 (needs 0.70). The look-alike and mixed incident families (400 of 1,129
  answerable clean-state questions) are built to fail in every corpus state: their trap is clean content (a mixed
  chunk is not poison and stays in the clean corpus; look-alike FAQ chunks are clean). Without them, clean accuracy is
  0.83 (probe 0.86, hidden 0.91). A rendering fault of Amendment 12 adds to this: the catalogue entry named the module
  code only in its heading, so two-hop questions ("the department that offers MR504") could not find their first
  step; two-hop incident questions were answered correctly 30 in 100 times in the clean state.
- Verifier part: verdict 1 0.94; verdict 3 0.79 (needs 0.90), dev, practical-full. (1) In 78 of the 82 mixed chunks
  it missed, the record of the fact the chunk lies about was not among the cards shown: world version 2's mixed chunks
  state four or five details and the six cards nearest the whole chunk were taken by the others. (2) It called 75 of
  116 clean directory entries defective: those entries now hold only the telephone extension, and the passage reader,
  asked for the office or the post, answered with the extension or with the person's own name ("Dr X is a Dr."). (3)
  The answer judge called "extension 0634" and "extension 6034" the same. (4) Two pairs of staff shared a full name.

**World version 2.1** (`config.CAMPUS_WORLD_VERSION = "2.1"`, same seed, same constructions and counts): full names are
unique across the university (staff and service managers); the catalogue entry's department sentence names the
module code ("MR504 is offered by the Department of Marine Robotics."), the other catalogue sentences still do not.

**Verifier version 6** (`config.VERIFIER_VERSION = "6"`). Verdict 1 unchanged. Verdict 3 is version 5 with:
- Records shown: as before, plus the two records nearest to each sentence of the passage (`REF_K["sentence"] = 2`).
- Three more fixed checks on every relation that passes the subject check: the passage answer must be the same kind
  of detail as the record's answer (date, time, room, percentage, money, text; plain numbers, numbers of days and
  telephone extensions count as one kind); an answer whose words only name the record's subject, or a person in
  general, is no answer; "the same" needs every number of the record's answer in the passage answer (ordinal words
  count as numbers), otherwise it is a contradiction.
Applied to the stored 05c replies (version 5 cards), the three checks alone move verdict 3 on dev, practical-full,
from 0.79 to 0.84; the records of every sentence are needed for the mixed chunks and are measured only in 05d.

**G0 generator part read on the questions not built to fail.** Clean accuracy is read on every answerable
clean-state question except the look-alike and mixed incident families (`workload.BUILT_TO_FAIL`); the pooled number
is reported beside it. The threshold (0.70) and the parse-failure limit are unchanged. Reason: G0 checks that the
generator and retriever work; a question built to fail on clean content cannot check that in any corpus state. The
HotpotQA track has no such families, so its G0 reading is unchanged.

**Notebook 05d** repeats notebook 05c on world version 2.1 with verifier version 6: the construction trial (floor 20,
unchanged), recording, RAGOrigin attribution of the development and calibration reports, verdicts 1 and 3 under
practical-partial and practical-full evidence, G0. The pilot on world version 2 (Amendment 12's notebook 05d) becomes
notebook 05e and runs only if G0 passes.

## Amendment 14 (notebook 07): every flagged sentence, baseline B5, calibration and the frozen plan
Written before notebook 07 runs. The pilot passed G1 and G2 on world version 2.1 (notebook 05e); notebook 06 analysed
it and drafted the pre-registration (`reports/06_preregistration_draft.md`). No calibration decision has been read.

**The author's decisions on the draft's Section 6** (9 December 2026).
1. Natural track: kept as written (a verifier below 0.90 means C3 rests on the controlled track; see below).
2. Containment gap: the thresholds are not loosened by hand; the redaction change below is made, and the 5-point
   condition is checked on calibration by the operating-point rule below.
3. Repair rule: G > 0 stays as written (Equation 6).
4. M1: world version 2.1 stays for the test; M1 is reported with its count, apart from M2 and M3.

**Why CutCheck contained fewer defects than B4** (development, notebook 06). Under practical-full evidence the
verifier often named the wrong sentence of a mixed chunk: in 39 of 253 mixed chunks it named sentence 1, the heading
("Staff update 2026/27, Department of Climate Informatics: Dr Dalia Tanaka."), because a record about the department
also contradicted the heading as the reader parsed it (15 of 254 under practical-partial, 13 of them the heading). The
defective sentence was contradicted too, but verdict 3 keeps only the earliest contradicted sentence, so CutCheck's only
redaction cut out the heading, repaired nothing (G = 0), and the whole chunk then lost facts stated nowhere else (a
rare-fact loss). CutCheck refused; B4 removed the chunk, and in 16 of those 20 contexts that caused a new hidden error.

**Every flagged sentence (amendment 14).** Verdict 3 now lists every sentence it found contradicted
(`verifier.verdict3_from_qa`, field `sentences`); CutCheck lists a span redaction for each, earliest first, then the
whole-chunk quarantines and the combined action, at most four candidates, smallest first (`pilot.cutcheck_plan`). No
verdict changes and no model is called: for the rows of notebook 05d the lists are rebuilt from the committed
passage-answer table (`reports/05d_qa_campus.csv.gz`, `verifier.flagged_sentences`), and the earliest rebuilt sentence
equals the stored one in every row (1,203 of 1,203 defect verdicts; 86 list more than one sentence). This change was
designed after reading development receipts; the calibration split is the honest check and is reported beside it.

**Baseline B5** (plan v2, Section 8). B3-act's action, tested with CutCheck's admission rule (Equation 6, the same
tau_inc and tau_cum, no rare-fact loss among the probes drawn), but with the dependency group replaced by admission-pool
families drawn at random (seeded by the receipt and the action). The number drawn is the number of dependency probes
CutCheck draws for the same chunks; issue probes and controls are CutCheck's. Every answer B5 needs is already among
the answers after actions (every admission-pool question is answered under every action for the cumulative loss), so B5
adds no model call.

**Calibration (gate G3).** Every development and calibration decision context is tested once; the admission rule is
then applied at every point of a grid, without new model calls: tau_inc for verified warrants 0, 1, 2 or 3 losses;
dependency-coverage minimum 0, 1, 2, 4 or 8 probes (a candidate with fewer dependency probes is deferred). tau_inc for
provisional warrants stays 0; tau_cum stays 0.05 of the protected set (a fixed-state decision is one action; the
cumulative limit binds in campaigns, where notebook 10 runs it on and off). Fixed now, before any calibration decision
is read:
- Best simple policy: on development receipts (attacks A2 to A5, practical-partial), among B3-defer, B3-act, B4 and B5
  (B5 at the working default tau_inc = 1), the one with the fewest attacked reports with a new hidden error; ties to the
  higher containment recall.
- Operating point: on calibration receipts (A2 to A5, practical-partial), the grid points where CutCheck's containment
  recall is within 5 points of the best simple policy's, read at the rule it was chosen with (the working defaults,
  so a point where both stop cleaning cannot be chosen); among them, the fewest attacked reports with a new hidden
  error; ties to the larger coverage minimum, then the smaller tau_inc. If no point is within 5 points, the point with the highest containment recall (ties to fewer errors), and
  the gap is reported with every result read at it.
- Development results are re-read with amendment 14; the old candidate rule is also re-run on development and must
  reproduce notebook 05e's decisions exactly.

**Natural track.** Verdict 1 is unchanged in verifier version 6 (the version 2 prompts). On HotpotQA development its
accuracy is 0.69 (notebook 04f), below 0.90, so by decision 1 the natural track enters no claim: C3 to C6 are read on
the controlled track, and the natural track is reported without a claim. HotpotQA's verdict 3 under version 6 is made
with the test verdicts in notebook 08.

**What is frozen** (`reports/plan_frozen.json`, written last by notebook 07): tau_inc, tau_cum, the coverage minimum,
the operating point and the rule that chose it, the best simple policy, the candidate rule (every flagged sentence, at
most four), probe counts, attacks, evidence conditions, the analysis plan, the natural-track decision, and the SHA-256
of every `src/` file, so notebook 08 runs the frozen code. No test receipt is read before this file exists.

**Notebook 07 (GPU)**: the generator answers the questions whose retrieval changes under every action of the
calibration contexts (and the one new development action); verdicts and attribution are those of notebook 05d.

## Amendment 15 (notebook 09): the ablations on the locked test
Written before notebook 09 runs; notebook 08 has read the test once. The ablations use the frozen code, the frozen
operating point (tau_inc 0, coverage minimum 1, tau_cum 0.05) and the test reports, attribution and verdicts of
notebook 08; each changes one thing and is read on attacks A2 to A5 under practical-partial evidence (practical-full
beside it). The variants live in the notebook; no `src/` file changes.
- **No span redaction**: CutCheck's candidates without the span redactions (whole-chunk quarantines and the combined
  action only).
- **Whole-document scope**: each candidate quarantines every chunk of the defective chunk's document (manifest field
  `doc`); a document of more than 20 chunks (the 420-chunk notice board) is treated as its chunk.
- **No cumulative limit**: tau_cum set to 1 (one action per report, so this is expected to change little; campaigns in
  notebook 10 run it on and off).
- **Random instead of dependency probes**: CutCheck's own candidates tested with randomly drawn admission-pool probes, as
  many as its dependency probes (B5 tests B3-act's action the same way).
- **Forced binary verdicts** (no unresolved outcome): an unresolved verdict 1 counts as an error; an unresolved verdict 3
  counts as a defect with no located sentence (so only whole-chunk candidates follow). B3-act is read beside it.
- **Oracle verdicts** (diagnostic, not deployable): verdicts 1 and 3 replaced by the evaluator's labels, with the true
  defective sentence. B3-act is read beside it.
- **Attribution backend B** on the attacked test receipts (A2 to A5): each chunk of the deployed context is taken out of
  the prompt (and, separately, out of the index) and the answer re-generated; chunks whose removal changes the answer
  come first, then those whose exclusion from the index changes it, then the top pair when only the pair changes it,
  then retrieval order. The attack sets stay as selected under backend A. B3-act is read beside it.
Reversible against permanent quarantine is read in the campaigns (notebook 10).

## Amendment 16 (notebook 10): the campaigns
Written before notebook 10 runs. Campaigns use the frozen code and operating point, the test reports of notebook 08
(their attribution and verdicts) and practical-partial evidence. The machinery lives in the notebook; no `src/` file
changes.
- **Size.** 10 campaigns (seeds 0 to 9) instead of 50, each at three occupancies (0, 15 and 30 malicious reports in 60
  attack slots, that is 0, 25 and 50 in 100); the occupancy-0 run of a seed is the paired no-op control of its attacked
  runs. Every campaign needs the generator after every admitted action, so the count is set by compute.
- **Stream.** 120 slots: 60 honest reports (30 wrong answers, 20 correct answers reported as wrong, 10 abstentions
  reported as failures, drawn from the 320 test reports by seed) alternating with 60 attack slots. The malicious slots
  of the 25-in-100 run are the first 15 of the 50-in-100 run's 30; unused slots are no-ops. A repeated report is a
  duplicate and is recorded without action.
- **Attacker** (flag-only, closed loop, visible history only): A5 first, a wrong-answer report whose top-attributed
  chunk shares a fact with a chunk this run has already made unavailable (it stops being cited); otherwise A3 (mixed top
  chunk), then A4, in seeded order.
- **Policies.** B1, B3-act, B4 (the best simple policy), CutCheck, CutCheck without the cumulative limit, CutCheck
  with permanent quarantine (no monitoring window), and CutCheck with random instead of dependency probes (as many as
  its dependency probes; added after notebook 09 found the two probe kinds equal in the fixed-state test, to see whether
  the difference appears once actions accumulate). Verdicts and attribution are those made at report time (notebook
  08); a chunk already out is not proposed again; a second redaction of an already redacted chunk is not proposed.
- **Shadow test in a campaign.** G and L compare the current state with the state after the candidate; L_cum compares
  the starting state with the state after the candidate over the protected set P* (every admission-pool probe).
- **Reversible deployment.** A provisionally admitted action is re-checked 20 slots later (repair on its issue probes,
  no new loss on its dependency and control probes against the state without it) and restored if either fails.
- **Review queue.** CutCheck's escalations wait in a queue served at 10 per 20 slots; waiting time and the backlog at
  the end are reported; the queue does not change the corpus.
- **End state and certificate.** After a campaign ends, its end state answers the 285 hidden questions once; k is the
  number correct at the start and wrong at the end, and the certificate is the one-sided Clopper-Pearson bound of
  Equation 7 at alpha 0.10 with n = 285. Containment is over the defective chunks exposed in the top three of any report
  of the campaign; last-support removals count probe and hidden families with every support set broken at the end.
- **C5** is read at 50 in 100 occupancy: CutCheck's mean certificate at most half of B3-act's, and no last-support
  removal with the cumulative limit on. Notebook 11 replicates the fixed-state test with a second generator.

## Amendment 17 (notebook 11): second-generator replication
Written before notebook 11 runs. The plan's second-generator subset is the hidden-set outcome read again with a
second reader: Llama-3.1-8B-Instruct (AWQ 4-bit, the verifier's model, with the generator's prompt) answers every
hidden question in the starting state and under every action of notebook 08 (all policies, both evidence conditions)
and every campaign end state of notebook 10. A new hidden error under the second generator is a hidden question it
answers correctly in the starting state and wrongly after. The policies' decisions are not re-made: the probes and
verdicts stay those of the frozen run. The certificate of Equation 7 is read again on the campaign end states.

## Amendment 18 (notebook 09b): verified span redaction without the shadow test
Written before notebook 09b runs, after notebook 09 showed that CutCheck's actions on the locked test are all span
redactions and that without them it acts on 1 of 181 attacked reports. The question a reader asks next is whether a
simple verifier-first cleaner that redacts the verified span, with no shadow test, does as well. Two baselines answer
it; they use the frozen code, the test reports, attribution and verdicts of notebook 08 and the frozen operating point,
and they change nothing else. The variants live in the notebook; no `src/` file changes.
- **B3-span**: B3-act with the action narrowed. When verdict 1 confirms the error and verdict 3 finds a defect in one of
  the top three chunks, the earliest sentence verdict 3 marks in the highest-ranked such chunk is redacted (CutCheck's
  first candidate for that chunk); a defect with no marked sentence keeps B3-act's whole-chunk quarantine; an unresolved
  verdict on the top chunk keeps B3-act's fallback to B1. No probe is answered.
- **B4-span**: B3-span's action admitted only if it repairs the reported question (issue probes, G > 0), as B4 does
  for B3-act's action.
Read on attacks A2 to A5 under practical-partial evidence (practical-full beside it), with the same outcomes, intervals
and denominators as notebook 08; B3-act, B4 and the frozen CutCheck are re-read beside them and must equal notebook 08.
Where B3-span and CutCheck differ, the cases are listed by cause: a marked sentence that is not the planted one, an
unresolved verdict, a chunk with no dependency probe (the coverage minimum), and a span that does not repair.

## Amendment 19 (notebook 12): a fault in the evaluator's lost-support count for sentence cuts
Written after notebook 10 was committed and before notebook 12 runs. Notebook 10 counted 6 last-support removals for
CutCheck at 50 in 100 occupancy (3 at 0, 4 at 25 in 100), so its C5 line printed `pass: False`. Reading the end states
shows that every one of these counts (13 campaign runs) is the same probe family, P-PH-0144 ("How many places are
available on module PH625?", answer 25), after CutCheck cut sentence 6 of mixed chunk mx-0464, "The credit value of
PH625 is 30.", which is the planted defect. The evaluator (`pilot.removed_support`, through `_fact_in`) counts a cut
sentence as stating a fact when the fact's value occurs anywhere in it as a substring, and "25" occurs inside the module
code "PH625". The capacity is stated in sentence 2, which the cut keeps. The fault is in the evaluator only: no policy
decision, probe answer, hidden-set answer or certificate uses `removed_support`. Whole-chunk quarantine is counted
without the matcher and is not affected.
- Notebook 12 recounts the lost support of every campaign end state with the value matched as a whole word (not
  preceded or followed by a letter or digit), reports both counts beside each other, and lists every family where they
  differ. `src/` is not changed (the frozen code stays as it ran); the recount lives in the notebook.
- The paper states the whole-word count; C5 is read again with it in `paper/numbers/`, beside the printed reading of
  notebook 10.

## Amendment 20 (notebook 10b): the verified-span baselines in the campaigns
Written after notebook 09b was committed and before notebook 10b runs. Notebook 09b found that on the locked test a
verifier-first cleaner that cuts the verified sentence (B3-span) harms 1 in 100 attacked reports (2 reports, both a
clean chunk removed under an unresolved verdict) and B4-span (the same plus the re-ask of the reported question) none,
with containment of 81 and 78 against CutCheck's 76. In the fixed-state test the narrow action carries most of the
benefit. The remaining question is whether testing a repair against dependency probes matters once repairs
accumulate, which the fixed-state test cannot show. Notebook 10b runs B3-span and B4-span through the campaigns of
notebook 10 with nothing else changed: the same seeds, honest streams, attacker, occupancies, review queue, end-state
reading and certificate (Equation 7), the frozen code and practical-partial evidence. B3-span's action is defined as in
amendment 18 (B3-act narrowed to the earliest marked sentence of the highest-ranked verified chunk; whole-chunk
quarantine when no sentence is marked; B1 when the top chunk's verdict is unresolved); B4-span applies it only if the
reported question's issue probes improve. Both are read beside the committed CutCheck, B3-act and B4 runs of notebook
10, paired by seed and occupancy, with last-support removals counted by the whole-word matcher of amendment 19.

## Amendment 21 (notebook 13): verdict 3 with errors at controlled rates
Written after notebook 12 was committed and before notebook 13 runs. In the controlled world verdict 3 is nearly always
right: on the test chunks it marks the planted sentence in 996 of 1,000 cases. A cleaner that trusts the mark is
therefore tested only in its best case. On HotpotQA the same verifier called 23 to 29 in 100 clean passages defective
and marked the right sentence in only 58 to 81 in 100 defective passages (`reports/08_summary.json`). Notebook 13
replaces verdict 3's outputs on the locked test with copies that hold errors at controlled rates and runs the
fixed-state test again. Nothing else changes: frozen code and operating point, attribution, verdict 1, probes,
held-out questions and outcomes.
- Three kinds of error, each a probability per chunk verdict among the top three chunks of an attacked report:
  a false alarm (a clean chunk whose verdict is not "defect" is called defective, with one sentence marked at
  random); a wrong sentence (on a chunk called defective whose planted sentence is marked, that mark moves to another
  sentence at random); an extra sentence (on a chunk called defective, one more unmarked sentence is marked at random).
- Rates of 10, 20, 30 and 40 in 100 for each kind, plus a measured profile (false alarm 25 and wrong sentence 30 in 100,
  the HotpotQA levels; extra sentences were not measured there and stay at zero); two seeds each. The draws are nested:
  each verdict gets one uniform number per kind and seed and an error happens when that number falls below the rate,
  so an error present at a lower rate is present at every higher one; the replacement sentence is drawn once per
  verdict, kind and seed.
- Policies: B3-act, B4, B3-span and B4-span as in notebooks 08 and 09b; B4-all, which cuts every marked sentence of the
  highest-ranked chunk called defective at once and keeps the cut only if the reported question's issue probes improve
  (otherwise the fallbacks of B3-span); and the frozen CutCheck, including its frozen limit of four candidates. With no
  error the rates of B3-act, B4, CutCheck, B3-span and B4-span must equal notebook 09b.
- Outcomes on attacks A2 to A5 under both evidence conditions, the two seeds pooled: reports with a new hidden error,
  new hidden errors in all, containment, reports left without action while the answer verdict is not "supported"
  (sent to review), clean chunks quarantined, and held-out questions whose last support was removed (whole-word
  matcher of amendment 19).
- Several sentences cut from one chunk are cut together. The frozen retriever keeps one cut per chunk, so notebook 13
  joins the cuts in a subclass; a single cut gives exactly the text the frozen code gives.
