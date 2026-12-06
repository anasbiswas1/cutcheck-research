# cutcheck-research

CutCheck: dependency-aware admission for RAG corpus maintenance under adversarial incident reports. A
retrieval-augmented generation system keeps a complaints desk: a user reports a wrong answer, an attribution tool
names the chunk that drove it, and a maintenance step hides that chunk from retrieval. A reporter who can only
choose which real failures to report, and in which order, can steer a verifier-first cleaner into three kinds of
loss: a wrong or unresolved source verdict, a defective chunk that also holds a fact stored nowhere else, and a
run of individually justified quarantines that removes the last support of a rare fact. CutCheck separates three
verdicts (is the answer wrong, which chunk influenced it, is a source intervention warranted), generates the
smallest candidate actions including sub-chunk redaction, tests each candidate on an isolated copy against
reporter-independent dependency probes, enforces a per-decision and a cumulative collateral limit with
reversible, costed quarantine, and reports a campaign-level certificate on fresh held-out questions.

## Layout
- `notebooks/` numbered, independently runnable; each ends with the standard commit cell
- `src/` shared modules: `config`, `campus` (the fictional university truth table and the benchmark roles),
  `render` (chunks: primary documents, restatements, mixed chunks, poison, superseded statements, filler),
  `reference` (registry cards at full, partial and sparse coverage), `questions` (incident families, admission
  probes, hidden outcome set), `benchmark` (build, structural checks, files), `hotpot` (the natural track), `retrieval` (embeddings and
  exact top-k search), `generation` (prompts, parsing, vLLM serving, the generation store), `grading` (answer
  grading and the HotpotQA answer judge, evaluator only), `workload` (receipts, outcomes and the recording summaries),
  `attribution` (RAGOrigin re-implemented from the public code; leave-one-out masking), `verifier` (verdicts 1 and 3
  against the reference collection)
- `benchmark/campus/` the committed controlled track: `corpus.jsonl` and `reference_*.jsonl` are the files a
  policy may read; every other file there is for the evaluator only
- `benchmark/hotpotqa/` the committed natural track, sampled from the HotpotQA distractor development set (Yang et
  al., EMNLP 2018; CC BY-SA 4.0): `corpus.jsonl` and `reference_gold.jsonl` are policy-visible
- `reports/` result CSV and JSON files written by the notebook that produced them
- `figures/` paper figures
- `docs/` the research plan (`plan_v2.md`) and the design log of changes made after it
- `tests/` CPU tests (`python -m pytest -q tests`)
- `data/`, `external/` generation and score stores, indexes, model caches and third-party code such as the public
  RAGOrigin repository (gitignored)

## License
MIT
