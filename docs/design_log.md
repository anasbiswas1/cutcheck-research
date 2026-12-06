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
