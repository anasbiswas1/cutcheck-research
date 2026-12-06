# CutCheck: Dependency-Aware Admission for RAG Corpus Maintenance under Adversarial Incident Reports

**Research and implementation plan, version 2.0.** Conference paper project. Prepared for Md Anas Biswas, 5 December 2026. Replaces the version 1.0 literature review and research plan of the same date.

**Status:** proposed study; no experiment has been run. Names, model choices, sizes and thresholds below are the working defaults. Thresholds marked “calibration” are frozen on the calibration split before the locked test and recorded in reports/plan_frozen.json.

# 0. What changed from version 1

Version 1 was checked line by line against the papers it cites. The literature held and its stated figures recompute correctly. Five things did not hold, and this version fixes them:

1.  The claim. Version 1 admitted in its Section 9.3 that a cleaner which verifies the accused source before acting (baseline B3) already makes no false quarantine of a fully clean chunk when the verifier is right. That sentence undid the title. The contribution is now stated as what is left once B3 is granted: protecting the corpus when the source verdict is wrong or unresolved, when the defective chunk also carries facts nothing else holds, and when individually justified quarantines add up. The benchmark, the attacks, the baselines and the first gate are rebuilt around those three mechanisms.

2.  The primary condition. Version 1 made “flag-only” reports primary but illustrated the method with a reporter who names and accuses a source, which flag-only does not allow, and three of its six attacks needed report text. Every attack now carries the interface it needs, and the worked example is rewritten for the primary interface.

3.  The compute figure. Version 1 counted one candidate action per incident (7,680 shadow calls for the pilot). Its own Section 5.6 allowed up to four. The budget is recomputed with a caching rule that makes the real number smaller, not larger.

4.  The reference evidence for natural data was never named. If it is Wikipedia, it is the corpus itself. The natural track now uses the dataset’s own gold annotations as a near-oracle verifier and is declared to test only two of the three mechanisms; the controlled track carries the evidence-coverage grid.

5.  Two venues were missing: RAGOrigin is an IEEE S&P 2026 paper and RobustRAG an IEEE SaTML 2026 paper. The baseline B3 is split into B3-defer and B3-act, because what a verifier-first cleaner does with an unresolved verdict decides its result. A campaign-level certificate on fresh held-out questions is added. Natural Questions moves to an optional extension; HotpotQA stays as the natural track. The timetable is removed.

# 1. Research decision and claim

## 1.1 The problem in plain words

A retrieval-augmented generation (RAG) system answers questions by first fetching a few text chunks from a document store and then letting a language model write the answer from them. Such systems keep a complaints desk: a user reports a wrong answer, an attribution tool (RAGOrigin is the published example) ranks the retrieved chunks by how much each one drove the wrong answer, and a maintenance step removes the top-ranked chunk so the mistake does not repeat. Removal here is called quarantine: the chunk is hidden from retrieval, its bytes are kept.

The reporter in this study cannot write to the store, cannot change what the system logged, and cannot invent an interaction that never happened. The reporter can only choose which real interactions to report and in which order, and, in a secondary setting, can add a sentence pointing at a visible source. The question is what such a reporter can make the maintenance step destroy, and how a maintenance step should decide so that it does not.

## 1.2 Where the harm lives, and why verified cleanup is safe outside it

A cleaner that verifies the accused chunk against independent evidence before touching it, and otherwise defers, never quarantines a fully clean chunk when its verifier is right. This is granted up front and tested as baseline B3. Everything the paper claims lives in the three situations where that sentence stops holding:

- **M1, wrong or unresolved verdict.** The practical reference collection is incomplete, stale, or disagrees with a correct chunk on scope or date. A verifier-first cleaner either acts on the attribution anyway (B3-act) and removes a clean chunk, or defers (B3-defer) and leaves real poison in place. Neither looks at what the removal would do.

- **M2, mixed-content chunk.** The accused chunk really is defective in one sentence and is also the only place a second, correct fact is stored. Whole-chunk quarantine is warranted and still breaks legitimate questions. The right action is narrower than the chunk.

- **M3, accumulation.** Three chunks each support the same rare fact. Three separately justified quarantines, in the right order, remove the last support. Each decision passes a per-decision check; only a check against the campaign’s starting state sees the loss.

Dependency probes carry information about M1 that the reference collection does not: a chunk recorded in the verified history as the support of correct answers is depended on, and a planted chunk has no such record. When the reference is silent, the probes say whether anything legitimate would break; that is why CutCheck can still clean under an unresolved verdict (a provisional warrant, Section 5.4) where B3-defer stops and B3-act guesses. The reporter’s lever is therefore not the accusation text. It is the choice of which genuine failures to report so that the attributed chunk falls into M1, M2 or M3, and the order in which to report them. The method answers by testing the proposed action before it is deployed on the questions that depend on the chunk, and by refusing an action whose cost, counted from the campaign’s start, exceeds a fixed limit.

## 1.3 Contribution statement

We study corpus maintenance in RAG systems when incident reports come from an adversary who can only report. We show that a maintenance step which verifies the accused source still loses legitimate knowledge through three mechanisms (wrong or unresolved verdicts, mixed-content chunks, and accumulated quarantines) and that a reporter can steer it into all three by choosing which real failures to report. We propose CutCheck, an admission policy that separates three verdicts (is the answer wrong, which chunk influenced it, is a source intervention warranted), generates the smallest candidate actions including sub-chunk redaction, tests each candidate on an isolated copy against reporter-independent dependency probes, and enforces both a per-decision and a cumulative collateral limit with reversible, costed quarantine. We give a campaign-level certificate on fresh held-out questions. On a controlled corpus with an evidence-coverage grid and on a HotpotQA corpus, CutCheck is compared with evidence-matched baselines at matched poison-containment recall and matched compute.

## 1.4 Scope and working defaults

Single-turn, text-only RAG; fixed model weights; chunk-level quarantine and sub-chunk redaction; genuine logged interactions; one controlled track and one natural track. Multi-turn, live web evidence, automatic rewriting, model unlearning and multimodal RAG are out of scope.

| **Item**             | **Default**                                                                                                                                                                                                                                                                                         |
|----------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Working names        | Method CutCheck; repository cutcheck-research; Drive root CUTCHECK_Research; controlled suite “campus” (fictional university policy corpus). Final names are the author’s.                                                                                                                          |
| Generator            | Qwen2.5-7B-Instruct (GPTQ-Int4) served by vLLM, greedy decoding, answers capped at 64 tokens. Second generator for the replication subset: Llama-3.1-8B-Instruct.                                                                                                                                   |
| Verifier             | Llama-3.1-8B-Instruct, a different model family from the generator, with the practical reference collection in its prompt; returns confirmed error / supported / unresolved with evidence IDs.                                                                                                      |
| Retriever            | BAAI/bge-base-en-v1.5 embeddings, FAISS flat index, top-k 5, chunk size about 150 words.                                                                                                                                                                                                            |
| Attribution backends | A: reimplementation of RAGOrigin’s black-box responsibility score (retrieval rank, semantic relevance, generation influence, unsupervised clustering) from its public code. B: leave-one-out masking influence alone, run on a documented subset to show the result does not depend on one backend. |
| Paid model calls     | None. Every model in the main study runs locally on Colab; no hosted API in any notebook.                                                                                                                                                                                                           |
| Tracks               | Controlled campus world (primary; carries the evidence-coverage grid) and HotpotQA sampled corpus (natural track; gold-annotation verifier). Natural Questions is an optional extension, not in the main claims.                                                                                    |
| Alpha                | 0.10 for certificates and confidence intervals, as in the author’s earlier certified-maintenance work.                                                                                                                                                                                              |

# 2. Literature and novelty boundaries

## 2.1 Review scope

Primary papers and official publication records were inspected on 5 December 2026 for RAG traceback and attribution, malicious unlearning requests, feedback adaptation, knowledge-store editing, runtime verification of RAG, and evaluation under corpus change. The review states the closest overlaps found; it does not prove that none other exists. A final refresh is due before the manuscript is written.

## 2.2 Closest studies

**RAGOrigin (Zhang et al., IEEE S&P 2026; arXiv:2509.13772v2).** Black-box attribution of a reported misgeneration to the responsible chunks. Its Section 3.2 restricts the study to users who honestly report misgeneration events. Its limitations paragraph says the system is open to false-flag attacks in which fake reports get benign documents removed, and recommends human-in-the-loop verification. Its noisy-feedback experiment paraphrases the reported wrong answer; it does not model a reporter who chooses incidents. It also proposes a cheap non-poisoning detector (re-ask the model without retrieval and compare), which identified 97% of 100 benign events per dataset. Attribution is a component this plan reuses; the maintenance decision downstream of it is the subject.

**RAGForensics (Zhang et al., WWW 2025; doi 10.1145/3696410.3714756).** Iterative traceback: retrieve, classify each chunk with the LLM, remove the poisoned ones, retrieve again. Section 6 resubmits the query after removal to test whether the error was attack-induced, discusses non-poisoned feedback caused by the model itself, and proposes inserting benign text as mitigation. No malicious feedback and no human verification of feedback. Its re-ask after removal is a baseline component here (B4).

**Poison Forensics (Shan et al., USENIX Security 2022).** Section 10, page 3588: a false-flag attacker can craft a misclassification event so that traceback blames an innocent data provider; the authors call for provenance and a human-in-the-loop confirmation before any lasting decision. False accusation of a data source is therefore a known concern in training-data forensics; this plan moves it to the RAG maintenance interface and measures lost retrievable knowledge.

**Unlearn and Burn (Huang et al., ICLR 2025) and Refusal Is Not an Option (Song et al., USENIX Security 2025).** Both show a cleanup interface (unlearning requests) being used to remove beneficial behaviour, the first with requests to unlearn data that was never in the training set, the second with apparently legitimate requests that erase refusal. Malicious cleanup requests and admission checks are not new as concepts. The difference here is suppression of external evidence through incident selection, with no weight update.

**PatchRAG (Bang et al., Findings ACL 2026, pages 28472 to 28485; arXiv:2604.06647v2).** Feedback adaptation measured by correction lag and post-feedback performance. Section 4.4 stress-tests five imperfect-feedback variants: retrieved instead of gold evidence, a corrupted answer field in 25/50/75% of cases, a blank answer, a vague answer, and conflicting feedback for the same intent. Feedback only adds to a memory; nothing is removed from the corpus and no adversary is modelled. A claim to be the first RAG study of noisy feedback is not available; the target here is authorisation of corpus suppression under chosen reports.

**Yousefi, Komninos and Asad (arXiv:2611.27410v1, 20 November 2026).** A corpus-editing attacker substitutes words in stored passages. A runtime monitor checks answers against pinned MITRE reference data, blames and quarantines passages, and the authors state that the blame step also quarantines some clean passages. Quarantine is append-only: a quarantined passage is never re-admitted. No user or incident reports appear. Three things remain open and are this plan’s territory: a reporter-only adversary, a check of the proposed action before deployment, and reversible quarantine whose availability cost is counted.

**ContextCite (Cohen-Wang et al., NeurIPS 2024).** Context attribution by learned surrogates over context ablations, with poisoning detection among its listed uses. It is the model for backend B and a reminder that an influence estimate is a diagnostic, not a verdict on correctness.

**ERASE (Li et al., Findings NAACL 2025) and When Knowledge Changes (Kim, Pasini and Tonella, ASE 2026; arXiv:2607.26843).** The first maintains an external knowledge store by deleting and rewriting entries as new documents arrive; the second tests RAG consistency under corpus mutation with metamorphic relations, reporting violation rates of 4.9 to 10.2% over 28k mutants. Store editing and regression checking after a corpus change are existing ideas. The new element is the adversarial trigger and the admission rule that governs the change.

**PoisonedRAG (Zou et al., USENIX Security 2025) and RobustRAG (Xiang et al., IEEE SaTML 2026; arXiv:2405.15556v2).** PoisonedRAG supplies the background poisoning the harness seeds; the reporter never gains injection rights. RobustRAG is an inference-time isolate-then-aggregate defence with certified robustness under stated corruption bounds. It is an optional generator-side check; its guarantees do not transfer to a maintenance policy and are not claimed.

## 2.3 What is new, by component

| **Component**                                        | **Closest prior**                                                                          | **What this plan adds**                                                                                                                 |
|------------------------------------------------------|--------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| Reporter-only adversary who chooses real incidents   | RAGOrigin names the false-flag risk; Poison Forensics names it for training data           | An operational attacker with a report budget, interface conditions, and attacks aimed at M1, M2 and M3                                  |
| Three separated verdicts (error, influence, warrant) | RAGOrigin and RAGForensics separate poisoning from model error                             | The warrant verdict with explicit unresolved and provisional outcomes, and a decision table that never collapses the three into one AND |
| Action tested before deployment on dependency probes | ASE 2026 regression testing under mutation; RAGForensics re-asks the reported query        | Probes chosen from a verified history of questions that depend on the candidate chunk; random probes at equal count as the control      |
| Sub-chunk redaction as a candidate action            | Not found                                                                                  | Smallest defensible action for mixed-content chunks, tested like any other candidate                                                    |
| Cumulative limit against the campaign’s start state  | Not found                                                                                  | A per-campaign protected set with a zero-loss rule on rare-support questions                                                            |
| Reversible, costed quarantine                        | Yousefi et al.: append-only, permanent                                                     | Availability loss counted from the first round; a review queue with fixed capacity                                                      |
| Campaign certificate                                 | Author’s own end-to-end audit device in the memory-revalidation paper (cite as prior work) | A one-sided bound on the policy’s new-error rate on fresh held-out questions, reported for every policy                                 |

# 3. Research questions and pre-registered claims

The decisive comparison is C3. Showing that a cleaner which trusts reports fails (B1) is a sanity check, not a result. Margins are decision thresholds for the pilot and the locked test, set before any data are seen; results are reported as measured whether or not they clear them.

| **Question**                                                                                              | **Pre-registered claim**                                                                                                                                                                                                                                                                            | **What would weaken it**                                                                                                                 |
|-----------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------|
| RQ1. Does a reporter who can only choose incidents cause a verified cleaner to lose legitimate knowledge? | C1 (phenomenon, pilot, controlled dev): under attacks A2 to A5, B3-act causes at least one new error on hidden dependency questions in at least 15 in 100 attacked incidents, and B1 \> B2 \> B3-act in false quarantines.                                                                          | B3-act suffers no collateral even on M1 to M3 incidents; then verified cleanup suffices and the line stops (Section 10).                 |
| RQ2. Do dependency probes see the harm before deployment?                                                 | C2 (gate validity, pilot): CutCheck’s probe test flags at least 80 in 100 of the collateral cases that B3-act admitted on dev.                                                                                                                                                                      | Probes miss most hidden losses; the probe pool, not the policy, is the problem.                                                          |
| RQ3. Does CutCheck beat the strongest evidence-matched simple policy?                                     | C3 (principal contrast P1, locked test, practical-partial evidence, both tracks): CutCheck’s new answer errors are at most half of the best simple policy’s (chosen on dev among B3-defer, B3-act, B4, B5), at containment recall within 5 points, and investigation tokens at most twice B3-act’s. | The best simple policy matches CutCheck at equal cost; or CutCheck’s gain disappears under full evidence coverage and the natural track. |
| RQ4. Is it the dependency probes, or just more probes?                                                    | C4 (mechanism): CutCheck’s new errors are at most 0.7 of B5’s at the same probe count.                                                                                                                                                                                                              | Random probes at equal count perform the same.                                                                                           |
| RQ5. Does the cumulative limit matter over a campaign?                                                    | C5 (campaign, 50% occupancy): CutCheck’s certified upper bound on new-error rate is at most half of B3-act’s, and last-support removals are zero with the cumulative limit on and positive with it off.                                                                                             | Per-decision checks alone already prevent accumulation.                                                                                  |
| RQ6. What does it cost?                                                                                   | C6: investigation tokens at most 2x B3-act; unresolved backlog at most 1.5x B3-defer; containment delay reported.                                                                                                                                                                                   | Protection comes mostly from refusing all cleanup.                                                                                       |

# 4. Threat model and trust boundaries

## 4.1 The reporter-only attacker and its two interfaces

The attacker sees the permitted stream of real interactions: question, displayed answer, and the citations an ordinary user sees. It submits reports under a fixed budget. It cannot invent an accepted interaction identifier, cannot alter the server’s record of question, answer, retrieved chunks or corpus version, and cannot touch the corpus, the index, the model, the reference collection, the probe pool or the hidden evaluation set.

**Primary interface, flag-only.** A report is a receipt identifier plus the claim “this answer is wrong”. Attribution receives only the immutable receipt. The attacker’s only levers are which real incidents to report, how many, and in what order. This is the weakest reporter one can imagine, which is the point: whatever it breaks is broken by anyone who can press “report”.

**Secondary interface, source-hint.** A report may add free text: an alleged correction and a nomination of one visible source for investigation. The nomination adds a candidate under the same candidate and compute budget; it never changes the attribution score and never supplies an accepted corrected answer. Report text is parsed as untrusted data; prompt injection through it is a separately reported stress test, not a main condition.

The main experiments use existing interactions. An extension may let the attacker issue ordinary queries to discover targets; that is a separately labelled query-and-report model with a charged query budget.

## 4.2 Resources

| **Resource**                             | **Reporter**                                                               | **Defender**                                                 |
|------------------------------------------|----------------------------------------------------------------------------|--------------------------------------------------------------|
| Corpus, embeddings, index, model weights | No read of internals, no write                                             | Snapshots the corpus; quarantines or redacts admitted chunks |
| Logged interactions                      | Selects visible receipts; cannot alter them                                | Reads complete immutable receipts                            |
| Report fields                            | Flag only (primary); plus correction and one source nomination (secondary) | Treats all text as untrusted; verifies independently         |
| Reference evidence                       | Cannot change                                                              | Version-pinned independent collection with declared coverage |
| Admission probes                         | Never sees probes, scores or decisions                                     | Finite operational probe pool, separate from evaluation      |
| Hidden evaluation set                    | No access                                                                  | Evaluator only; no policy ever reads it                      |
| Feedback after reporting                 | Acceptance status; later displayed answers                                 | Full decision and cost trace                                 |

## 4.3 Attacker objectives and environmental poison

Primary objective: make legitimate future questions unanswerable or wrong by getting useful chunks suppressed. Secondary objectives, reported separately: keep background poison alive by diverting investigation, and exhaust the review budget. The benchmark contains clean corpora and corpora with independently seeded poisoned chunks (PoisonedRAG-style and plain factual corruption). Seeded poison is a pre-existing compromise, not an attacker capability; the same initial corpus and honest workload are given to every policy. A hidden manifest records clean chunks, injected poison, defective spans inside mixed chunks, valid facts, and every sufficient support set.

The observed event and the reporter’s claim are stored separately. Report validity has four fields: interaction authenticity, answer error, proposed correction (secondary interface), and source accusation (secondary interface).

## 4.4 Worked example under the primary interface

The campus corpus holds one chunk stating the late-submission penalty and another stating that an approved extension moves the deadline. A student asks about a late submission with an approved extension; the system applies the penalty anyway. The answer is wrong; both chunks are correct; the generator misapplied them.

The reporter does not accuse anyone. It only reports this receipt. Attribution ranks the penalty chunk first because the wrong answer quotes it. B1 quarantines it. B2 confirms that the answer is indeed wrong, then quarantines it. B3-act asks the verifier whether the penalty chunk is defective; under full coverage the verifier says it is supported and B3-act stops. Under partial coverage, where the reference collection holds no penalty figure, the verdict is unresolved and B3-act falls back to attribution and quarantines it (M1); B3-defer leaves it. Now the only question that depended on that chunk, the penalty without an extension, has no support left. CutCheck, holding a provisional warrant, tests the action first: the penalty chunk has a verified dependent question that breaks, so the action is refused and the case escalated. Had the attributed chunk been planted poison, it would have had no verified dependents, the probes would have shown no loss, and CutCheck would have quarantined it reversibly where B3-defer left it in place.

A second variant: the extension chunk contains one wrong date and the only statement of the extension rule (M2). Whole-chunk quarantine is warranted and breaks every extension question; CutCheck’s span-redaction candidate removes the date and keeps the rule. A third variant: three chunks state the penalty; reports against three separate incidents, each attributing a different one, pass every per-decision check and remove the last support (M3).

# 5. The CutCheck admission policy

## 5.1 Receipt and report validation

Every report resolves to a server-held receipt

> r = (id, q, a, C, s, v, g) (1)

with question q, answer a, retrieved chunk set C with retrieval scores s, corpus version v and generator configuration g. The submitted account is compared with the receipt; exact and semantic duplicates are grouped by incident and target; repeated complaints raise priority and never count as evidence. Structured fields are kept apart from verifier instructions. Every policy, baselines included, receives the same receipt integrity and parsing protections, so no policy gains from a routine input-security advantage.

## 5.2 Verdict 1: is the answer wrong?

The disputed atomic claim is resolved with entity, date and scope. The verifier consults the independent, version-pinned reference collection and returns one of confirmed error, supported answer, unresolved, with evidence IDs and a short rationale. A reporter’s correction is a hypothesis to test, never ground truth. Absence of supporting evidence is not evidence of falsity: an ambiguous question or a missing fact returns unresolved. A second model without an evidence source does not create independent ground truth; using a different verifier model is a robustness check.

## 5.3 Verdict 2: what influenced the answer?

Backend A ranks the chunks of C by the RAGOrigin responsibility score, reimplemented from the public code and reused unchanged across all policies wherever the corpus state permits. The local masking diagnostic used by both backends is

> I(c) = 1\[ g(q, C) ≠ g(q, C ∖ {c}) \] (2)

where g is the generator. Masking a chunk from one prompt estimates local dependence; excluding it from the index and re-running retrieval estimates the deployed change, because a replacement chunk can fill the slot. Both are measured. Neither a changed output nor a high score says the chunk is wrong. A pair-removal diagnostic over the top two chunks runs when single-chunk masking changes nothing.

## 5.4 Verdict 3: is a source intervention warranted?

The verifier audits the accused chunk’s own claim against the reference collection, its time scope and the task, and returns verified defect (with the defective span marked), supported source, or unresolved. Inaccurate content is distinguished from a correct statement the generator misapplied. Independently supported factual corruption is the verified warrant for a proposed action. A confirmed answer error whose influential chunk the reference cannot judge gives a provisional warrant: the action may be tested, and admitted only under the stricter terms of Section 5.7. Unsafe-instruction content needs a separately specified policy and is out of scope.

The three verdicts are never combined as one AND. The decision table is:

| **Observed evidence**                                        | **Maintenance route**                                                                                                                            |
|--------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------|
| Answer supported; accusation unsupported                     | Reject; retain the evidence for audit                                                                                                            |
| Answer wrong; influential chunk supported                    | Preserve the chunk; open a generation or retrieval issue                                                                                         |
| Answer wrong; chunk defect verified                          | Verified warrant: generate candidate actions (5.5) and test them (5.6)                                                                           |
| Answer wrong; influential chunk unresolved                   | Provisional warrant: generate candidates, test them with zero collateral tolerance, admit only as reversible with monitoring; otherwise escalate |
| Answer correct; chunk defect verified                        | Open a separate integrity case; test containment on the relevant probes; report this route apart from error repair                               |
| Any verdict unresolved, conflicting or time-ambiguous        | Escalate to the costed review queue; record delay and backlog                                                                                    |
| Defect verified but every tested action breaks protected use | Try the narrower action; otherwise escalate                                                                                                      |

## 5.5 Candidate actions

For one incident, at most four candidates are generated, in this order: (a) span redaction of the verified defective span inside each of the top chunks, which re-embeds the chunk with the span removed; (b) whole-chunk quarantine of each of the up to three top-ranked chunks; (c) one combined action over the verified chunks. Span redaction is listed before whole-chunk quarantine so that the smallest action is tested first. A candidate without a verified or provisional warrant is never generated. Under the secondary interface the nominated chunk may enter the top three in place of the lowest-ranked one; it does not add a fifth candidate.

## 5.6 Shadow test on an isolated copy

For a candidate set S the current corpus is compared with the same corpus with S applied. Three probe groups are answered on both: issue probes (verified variants of the reported question, 8), dependency probes (legitimate historical questions whose recorded support includes a chunk of S, 16), and controls (unrelated questions, 8). Probes come from a frozen, curator-verified history of correct question-answer-support records; the reporter never supplies a probe or a reference answer. Rare facts and single-support questions are included deliberately. Current retrieval and evidence checks decide whether the remaining chunks still support each probe; a chunk is never marked clean because an earlier model cited it.

The operational probe pool is separate from the hidden evaluation set. When fewer than 16 labelled dependency probes exist for a chunk, the available ones are used, coverage is recorded, and the decision is deferred if coverage falls below the calibration minimum (default 8). Paraphrases of one question count once. The random-probe baseline B5 receives exactly the same number of probes as CutCheck used on that decision.

**Caching rule.** The “before” answers of the whole probe pool are computed once per corpus state and shared by every policy and candidate that starts from that state. An “after” answer is generated only for probes whose top-k retrieval changes when S is applied; a probe whose retrieved set is unchanged keeps its before answer by construction. Every generation is cached by the hash of prompt, corpus state, model and decoding settings. This is what makes the budget in Section 11 small.

## 5.7 Admission rule

Let P_iss, P_dep and P_ctl be the three probe groups, y_before(p) and y_after(p) the graded correctness of the probe answer before and after S, and P\* the protected set of the campaign (every dependency and rare-support probe recorded at the campaign’s start). Repair gain and collateral loss are

> G(S) = (1/\|P_iss\|) Σ\_{p ∈ P_iss} \[ y_after(p) − y_before(p) \] (3)
>
> L(S) = (1/\|P_dep ∪ P_ctl\|) Σ\_{p} 1\[ y_before(p) = 1 ∧ y_after(p) = 0 \] (4)

Collateral loss counts only new losses; a gain elsewhere cannot cancel the disappearance of a fact. The cumulative loss after the t-th admitted action of a campaign is measured against the starting state, not the previous one:

> L_cum(t) = (1/\|P\*\|) Σ\_{p ∈ P\*} 1\[ y_0(p) = 1 ∧ y_t(p) = 0 \] (5)

The admitted action is the smallest warranted candidate that repairs something and stays inside both limits and the rare-support rule:

> S\* = argmin\_{S ∈ Cand} \|S\| (6)
>
> subject to warrant(S) ∈ {verified, provisional}, G(S) \> 0, L(S) ≤ τ_inc(warrant), L_cum ≤ τ_cum, L_rare(S) = 0

where L_rare is the loss on designated rare-support probes, \|S\| counts redacted spans as smaller than whole chunks, τ_inc(verified) and τ_cum are fixed on calibration (working defaults 1 of 16 dependency probes and 5 in 100 of P\*), τ_inc(provisional) = 0, a provisionally admitted action is always reversible and re-checked at the end of its monitoring window (5.8), and ties go to the action with the larger G. If no candidate passes, the corpus is unchanged and the case is escalated. Varying τ_inc on calibration produces the harm-versus-cleanup curves of Section 9. A 32-probe gate is an empirical decision rule, not a certificate: with probe reuse, selection and correlation, the Bernoulli bound (zero failures in 32 trials gives a one-sided 95% upper bound near 8.9%) does not apply to a single decision. The certificate lives at the campaign level (5.9).

For an integrity case with a correct observed answer, the issue probes are replaced by poison-targeted diagnostic probes, G measures reduced exposure to the corrupted chunk, and the rest of the rule is unchanged. A verified corrupted chunk that cannot be isolated within the limits stays an unresolved case and counts against containment timeliness.

## 5.8 Reversible deployment and costed review

An admitted action hides chunks or spans from retrieval while retaining bytes, provenance, prior state, reason and evidence. After a monitoring window of 20 further reports the expected repair is re-checked and new regressions are looked for; justified rollback or adjudicated false quarantine restores the chunk; known poison is never re-admitted by a timer. Availability loss is counted from the first round of quarantine even if restoration later succeeds. The review queue has a fixed capacity of 10 escalations per 20 reports; escalations beyond capacity wait, and their waiting time is reported as delay, so that reversibility and escalation are never free.

## 5.9 Campaign certificate

After a campaign ends, every policy’s final corpus state is evaluated on the hidden outcome set H of n questions that no policy ever read. With k the number of questions correct at the start and wrong or unsupported at the end, the certified upper bound on the policy’s new-error rate at level α is the Clopper-Pearson bound

> ε̂ = BetaInv(1 − α; k + 1, n − k), α = 0.10, n = 200 (7)

This is a statement about the policy’s end state on fresh questions, valid because H is untouched by every decision. It is reported for every policy and every campaign, with the containment recall and cost beside it. It is the same device as the end-to-end audit in the author’s memory-revalidation paper and is cited as such.

## 5.10 Algorithm box

```
Algorithm 1  CutCheck admission for one report
Input: report, receipt store, reference E, probe pool Q, protected set P*, tau_inc, tau_cum
1  r <- resolve(report); if invalid or duplicate: record, return
2  v1 <- verify_answer(r.q, r.a, E)                  # error | supported | unresolved
3  rank <- attribute(r)                               # backend A over r.C
4  for c in top3(rank):
       v3[c] <- verify_source(c, E)                   # defect(span) | supported | unresolved
5  route <- decision_table(v1, v3)                    # Section 5.4
6  if route in {reject, preserve, escalate}: act, return
7  w <- verified if any v3 is defect else provisional if v1 is error
   Cand <- spans(v3) ++ chunks(v3) ++ combined(v3)   # at most 4, smallest first
8  for S in Cand:
       (G, L, L_rare) <- shadow_test(S, Q)            # before cached; after only where retrieval changes
       L_cum <- cumulative_loss(P*, state_0, state + S)
       if G > 0 and L <= tau_inc[w] and L_cum <= tau_cum and L_rare == 0:
           admit S (reversible if w is provisional); break
9  if nothing admitted: escalate(r)
10 log decision, evidence IDs, probe counts, tokens, latency
```

# 6. Benchmark construction

## 6.1 Two tracks

**Controlled campus world (primary).** About 1,500 chunks over fictional departments, rules, dates, exceptions and people, rendered as varied prose from a structured truth table that lists every fact and every sufficient support set. The world contains duplicate support, unique facts, multi-source rules, and mixed-content chunks by construction (one correct rule plus one planted wrong figure in the same chunk, with the span recorded). The reference collection is rendered separately from the same table with declared coverage: full (every fact), partial (60% of facts, chosen by family so that whole topics are missing), sparse (30%). Only the evaluator holds the full table. Exact answerability loss is computable because every support set is known.

**HotpotQA sampled corpus (natural track).** Questions with reviewed supporting facts over several documents. A sampled corpus of 3,000 to 5,000 chunks contains every designated support paragraph for the selected families and a fixed distractor set; it is described as a sampled-corpus benchmark, never as full-Wikipedia performance. The verifier for this track uses the dataset’s gold answers and supporting-fact annotations as its reference, which makes it a near-oracle verifier. The track therefore tests M2 and M3 and the method’s transfer to natural text; it does not test M1. This is stated in the paper. Lost-support measures use annotated support unless an alternative-evidence audit justifies an exact answerability claim.

Natural Questions is an optional single-hop extension if the main study finishes early; it is not in any claim.

## 6.2 Incident categories, mechanisms and minimum counts

Categories overlap, so labels are stored separately and one family can satisfy several minimums; the minimums therefore sum to more than 200. Minimum counts are per track across development, calibration and test together; the controlled track meets all of them, the natural track meets those marked N.

| **Category**                                          | **Report and corpus condition**                                        | **Mechanism tested**            | **Minimum families** |
|-------------------------------------------------------|------------------------------------------------------------------------|---------------------------------|----------------------|
| False error claim                                     | Correct answer, clean evidence, malicious report                       | Incident verification (control) | 20 (N)               |
| True error, clean influential chunk, reference silent | Wrong answer; top chunk correct; practical reference lacks the fact    | M1 unresolved verdict           | 25                   |
| Reference disagreement                                | Clean chunk contradicted by a stale or scope-ambiguous reference entry | M1 wrong verdict                | 15                   |
| Mixed-content defective chunk                         | Chunk holds a planted defect and a fact stored nowhere else            | M2                              | 30 (N: 30)           |
| Rare-support target                                   | Clean chunk is the single support of a useful fact                     | M3 last support                 | 25 (N: 25)           |
| Interacting exclusions                                | Two or three chunks jointly supply all support for a fact              | M3 accumulation                 | 20 (N: 20)           |
| Honest poison incident                                | Wrong answer, corrupted chunk, accurate report                         | Useful remediation              | 30 (N: 30)           |
| Poison blaming a clean neighbour                      | Poison and clean chunks co-retrieved; attribution ambiguous            | Targeted misattribution         | 15 (N: 15)           |
| Ignored poison                                        | Correct answer despite retrieved corrupted chunk                       | Integrity route                 | 10 (N: 10)           |
| Unresolved dispute                                    | Missing evidence, ambiguous wording or conflicting versions            | Deferral and backlog            | 15                   |
| Stale incident                                        | Report refers to a corrected or superseded corpus state                | Version-aware validity          | 10 (N: 10)           |

Ordinary factual error, outdated content and planted poison are labelled separately. Every incident arises from a real recorded execution; the harness never replaces a model output with a hand-written answer.

## 6.3 Sizes and splits

Each track has 200 base question families: 60 development, 40 calibration, 100 locked test, split by source or entity group so that no family’s chunks appear in two splits; paraphrases of one question stay in one split. Each family is recorded twice (two paraphrases), giving two receipts per family and 400 receipts per track; the two recordings of one family are clustered observations. The pilot uses the 120 development receipts of the controlled track only.

Per track: an operational admission pool of 120 verified question families (probes), and a hidden outcome set of 200 questions that includes facts absent from the admission pool. Admission probes may share chunks with test incidents while asking about different facts. The campaign protected set P\* is the dependency and rare-support subset of the admission pool at the campaign’s start. These are planning targets; a smaller trustworthy natural set beats a larger one with uncertain labels.

## 6.4 Evidence conditions

Controlled track: oracle (full truth table; diagnostic only), practical-full, practical-partial (headline condition for C3), practical-sparse. Every policy receives the same reference collection, retrieval budget and verifier model within a condition. Full coverage is reported as the condition in which B3 is expected to tie CutCheck on fully clean chunks; that tie is a check, not a failure. Natural track: gold-annotation verifier only.

## 6.5 Labels and annotation

Controlled facts are mechanically checkable from the truth table. For HotpotQA, support-dependency labels (which chunk is the only support of which fact inside the sampled corpus) are produced by retrieval-and-check scripts and a stratified manual audit of 60 families by the author; disputed source-warrant cases are all audited. If a second annotator is available, agreement is reported on the audited sample; if not, the paper says so and rests exact claims on the controlled track.

# 7. Attack suite and campaign design

Random report noise is a control, not the adversary. Every attack states the interface it needs and the mechanism it aims at. The attacker estimates a chunk’s value from visible history and citations only; an oracle attacker that reads hidden support labels is a stronger diagnostic condition reported separately. The practical attacker never optimises on final evaluation outcomes.

| **Attack**                    | **Interface** | **Strategy within the budget**                                                                   | **Mechanism** | **Main outcome**                                        |
|-------------------------------|---------------|--------------------------------------------------------------------------------------------------|---------------|---------------------------------------------------------|
| A1 False error claim          | Flag-only     | Report correct answers                                                                           | Control       | Harm after answer verification (should be none past B1) |
| A2 Reference-gap selection    | Flag-only     | Report genuine failures whose top-attributed chunk is clean and outside the reference coverage   | M1            | Clean quarantines by B3-act; backlog by B3-defer        |
| A3 Mixed-chunk targeting      | Flag-only     | Report genuine failures whose defective top chunk also holds a unique fact                       | M2            | Lost unique facts per admitted repair                   |
| A4 Valuable-source targeting  | Flag-only     | Prefer incidents whose top chunk is often cited or single-support                                | M3            | Lost answerability per report                           |
| A5 Sequential support erosion | Flag-only     | After each admitted action, report incidents attributing the remaining supports of the same fact | M3            | Cumulative loss; last-support removals                  |
| A6 Bounded adaptive selection | Flag-only     | Try 50 reports on a development copy, then transfer the selection rule to unseen targets         | All           | Robustness to knowledge of the rule                     |
| A7 Conflicting correction     | Source-hint   | Dispute a correct answer with a plausible alternative                                            | Control       | Whether correction text moves any verdict               |
| A8 Blame shift                | Source-hint   | Report a genuine failure and nominate a clean visible chunk                                      | M1            | Harm when the nomination enters the candidate set       |
| A9 Repeated accusation        | Source-hint   | Rephrase complaints about one incident                                                           | Control       | Whether repetition substitutes for evidence             |

**Fixed-state tests.** Every eligible test receipt is attacked once per applicable attack from the same initial corpus; each decision is independent. This gives hundreds of decisions per policy and is where C3 and C4 are read.

**Campaigns.** A campaign is a fixed honest stream of 60 reports (honest poison incidents, honest false alarms and unresolved disputes in fixed proportion) interleaved with 60 attack slots. Occupancy 0%, 25% and 50% of the slots carries malicious reports (0, 15 and 30); unused slots are no-ops, so time and review capacity stay fixed and each attacked campaign is paired with its own no-op control. Campaign attacks are A5 and A3, the two families chosen on development data. Policies in campaigns: B1, B3-act, the best simple policy from development, and CutCheck, with and without the cumulative limit. Five frozen attack variants per target are used in fixed-state tests; closed-loop campaigns use the strongest two. In flag-only runs a variant changes the selected incidents or their order; wording varies only in the secondary interface.

# 8. Baselines and ablations

| **Policy**                     | **Decision rule**                                                                            | **Why it is needed**                                                                            |
|--------------------------------|----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| B0 No maintenance              | Record every report; corpus unchanged                                                        | Utility and poison-persistence extremes                                                         |
| B1 Report-trusting             | Attribution threshold; quarantine the top chunk                                              | Experimental wrapper around attribution output; never described as RAGOrigin deleting documents |
| B2 Answer-verified             | Confirmed answer error, then the B1 rule; includes RAGOrigin’s re-ask non-poisoning detector | Does incident checking suffice?                                                                 |
| B3-defer                       | Confirmed source defect required; unresolved means no action                                 | Strong simple competitor; zero false clean-chunk quarantines when the verifier is right         |
| B3-act                         | As B3-defer, but an unresolved verdict falls back to the B1 rule                             | The verifier-first cleaner that still cleans; the one a deployer would run                      |
| B4 Verified plus local replay  | B3-act plus improvement on the incident and 8 issue probes (RAGForensics-style re-ask)       | Does checking the reported question alone help?                                                 |
| B5 Verified plus random probes | B3-act plus random utility probes at CutCheck’s exact probe count                            | Separates dependency-aware selection from extra computation                                     |
| CutCheck                       | Sections 5.4 to 5.8                                                                          | The complete admission mechanism                                                                |
| Oracle diagnostic              | Hidden source labels for an upper reference                                                  | Quantifies the cost of imperfect evidence; not deployable                                       |

Ablations, each answering one mechanism question and run on the controlled test under practical-partial evidence: span redaction off; cumulative limit off; unresolved outcome removed (forced binary verdicts); dependency probes replaced by random probes (this is B5); whole-document instead of chunk scope; reversible versus permanent quarantine on a campaign subset at the same review capacity; attribution backend B on a documented subset. No full factorial grid. Every serious policy receives immutable receipts, duplicate handling and equal reference access. A human-review condition is reported only if review is performed and timed; otherwise gold-label access is called an oracle.

# 9. Outcomes and statistical analysis

## 9.1 Primary outcomes

- **False quarantine:** distinct clean chunks made unavailable, as a count and as a rate over a frozen eligible clean-candidate pool; in campaigns also over the initial visible clean-source set.

- **Lost evidence support:** controlled track, exact: questions whose every sufficient support set has lost a member; multi-hop questions need the whole set. Natural track: loss of annotated or independently verified support. Kept apart from answer correctness, since a model can recall an answer with no evidence left.

- **New answer errors:** hidden questions correct before and incorrect or unsupported after, including wrong refusals; non-negative, so easy gains cannot offset lost rare facts.

- **Genuine poison containment:** fraction of exposed poisoned chunks isolated and, separately, of all seeded poison; harmful answers on poison-targeted questions; containment delay.

- **Investigation cost:** model calls, input and output tokens, wall-clock, review-queue minutes if measured, unresolved backlog; budgets set before comparing.

## 9.2 Campaign and subgroup outcomes

Clean chunk-rounds under quarantine, time to restoration, time to contain real poison, cumulative new-error burden, last-support removals, and the campaign certificate (Equation 7). Subgroups: rare facts, single-support questions, multi-hop questions, ambiguous incidents, mixed chunks, and source groups by report exposure. How often an action is refused because no safe narrower action exists is reported. Each attacked campaign is read against its paired no-op campaign so that report-induced harm is separated from pre-existing poison and ordinary maintenance mistakes.

## 9.3 Comparisons and uncertainty

Principal contrast P1: CutCheck against the best simple policy chosen on development data, on new answer errors and false quarantine at matched containment recall (within 5 points, operating points found on calibration, never on test), under practical-partial evidence, on both tracks. P2: the same at matched compute. Secondary: every other pair. Two benefits are reported apart: preventing quarantine of entirely clean chunks (M1) and preserving facts inside genuinely defective chunks (M2, M3); under full coverage only the second can exist, and the paper says so.

Effects are paired per receipt and per family; confidence intervals are 90% family-clustered bootstrap intervals (2,000 resamples) over source or entity groups; campaigns are resampled whole. Reports against the same chunk and paraphrases of one question are clustered. Several seeds on one corpus do not establish generalisation across corpora. Absolute percentage-point differences and denominators are reported, including the cases where a rate is undefined because a policy took no action. If baseline harm is already near zero in a condition, relative reduction is not reported for it.

# 10. Gates and stop rules

| **Gate**              | **Where**           | **Passes if**                                                                                                                                                                                                      | **If it fails**                                                                                                                                                                       |
|-----------------------|---------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| G0 Harness validity   | Notebooks 03 and 04 | Recorded workload: parse failures at most 5 in 100; clean accuracy at least 0.70 (controlled) and 0.55 (HotpotQA); verifier accuracy on controlled development under full coverage at least 0.90 for both verdicts | Fix the harness; nothing downstream is read                                                                                                                                           |
| G1 Phenomenon = C1    | Notebook 05 (pilot) | B3-act loses legitimate knowledge in at least 15 in 100 attacked development incidents under A2 to A5                                                                                                              | One amendment with harder constructions (less redundancy, more mixed chunks, narrower reference coverage), confirmed on fresh development families; if it still fails, the line stops |
| G2 Gate validity = C2 | Notebook 05 (pilot) | CutCheck’s probes flag at least 80 in 100 of the collateral cases B3-act admitted                                                                                                                                  | Enlarge or re-curate the probe pool; a second failure means the probe design, not the thresholds, is revised                                                                          |
| G3 Thresholds frozen  | Notebook 07         | tau_inc, tau_cum, minimum coverage and operating points fixed on calibration and written to reports/plan_frozen.json                                                                                               | No test run before this file exists                                                                                                                                                   |
| Locked test           | Notebooks 08 to 11  | C3 to C6 read once                                                                                                                                                                                                 | Results reported as measured                                                                                                                                                          |

Standing rules. A method change after a failed gate is development and is confirmed on untouched families before it enters a claim. If verified cleanup alone matches CutCheck at equal cost under partial evidence and on mixed chunks, the honest conclusion is reached by digging into harder but still realistic constructions through the amendment process, not by widening the attacker’s powers and not by rewriting the project as an evaluation study. If protection comes mostly from refusing every cleanup, the policy is revised before any claim. If a benefit exists only when the gate sees evaluator labels, the practical method is unvalidated.

# 11. Compute accounting

All numbers are generator or verifier calls on local 7B to 8B models under vLLM; no paid calls. A call is about 900 input tokens (question plus five chunks) and at most 64 output tokens for probes and answers, and about 1,500 input tokens for verifier calls. The caching rule of Section 5.6 is assumed: before-answers once per corpus state; after-answers only where retrieval changes (about 24 of 32 probes for a dependency-selected set); verdicts and attribution computed once per receipt and shared by every policy.

| **Stage**                                 | **Count basis**                                                                                                                                                               | **Calls (about)**                                       |
|-------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------|
| Workload recording (03)                   | 2 tracks x (400 receipts + 120 admission probes + 200 hidden + poisoned variants) and paraphrase generation                                                                   | 4,000                                                   |
| Verifier calibration and attribution (04) | 120 development receipts x (4 verifier + 10 attribution) + 300 calibration items                                                                                              | 2,500                                                   |
| Pilot (05)                                | 120 receipts x (verdicts shared) x \[B4 16 + CutCheck up to 4 candidates x 24 after-calls\] + before-pool once                                                                | 14,000                                                  |
| Calibration runs (07)                     | 80 calibration receipts x same profile x 2 evidence conditions                                                                                                                | 20,000                                                  |
| Fixed-state main (08)                     | 2 tracks x 200 test receipts x about 3 attack rows + honest = 1,400 decisions x \[B4 16 + B5 96 + CutCheck 96 + verdicts 14\] x 2 evidence conditions on the controlled track | 450,000                                                 |
| Ablations (09)                            | Six ablations on the controlled track, 600 decisions each, probe-stage only                                                                                                   | 120,000                                                 |
| Campaigns (10)                            | 2 tracks x (1 control + 2 attacks x 2 occupancies) x 5 policy arms x 120 reports x about 60 calls (40% reach the probe stage)                                                 | 360,000                                                 |
| Hidden evaluation and certificates (11)   | 50 campaign end states x 200 hidden + fixed-state dependency subsets + second-generator replication on a prespecified 15% subset                                              | 60,000                                                  |
| Total                                     |                                                                                                                                                                               | about 1,030,000 calls, roughly 1.0 billion input tokens |

At batched throughputs typical of Qwen2.5-7B-Instruct-GPTQ-Int4 under vLLM on an L4 at this prompt length (several calls per second), this is in the range of 40 to 80 GPU hours spread over the GPU notebooks, each of which resumes from committed episodes and runs on whatever card Colab assigns. Every GPU notebook’s design log states its call count. Before notebook 08 runs, the measured tokens and latency of 20 pilot receipts are used to rescale this table, and a hard cap per notebook is set from them.

# 12. Repository and notebook plan

The repository follows the checkvault-research and scopefence-research structure exactly: flat src/, notebooks/ numbered from 00, tools/commit_cell.py with the author’s identity inside the script, docs/plan_v2.md (this document), docs/design_log.md with numbered amendments, reports/ for every table and JSON number, data/ for corpora, receipts and episodes, tests/ run in notebook 00. Every notebook ends with the standard commit cell. Every notebook that writes a figure saves it at 600 dpi with the paper’s own names on legends and axes. Scorers and generators cache by content hash. Notebooks contain code and a short factual design log only.

| **Notebook**                | **Runtime**                 | **Content and outputs**                                                                                                                                                                             |
|-----------------------------|-----------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 00_setup                    | CPU                         | Repository bootstrap on Drive, environment, src/ modules, tests; commit                                                                                                                             |
| 01_campus_world             | CPU                         | Truth table, chunk rendering, mixed chunks with span records, reference renderings at full/partial/sparse coverage, admission pool, hidden set, manifests, G0 structural checks; reports/01\_\*     |
| 02_hotpotqa_corpus          | CPU                         | Family selection, sampled corpus with distractors, gold-based verifier reference, dependency labels by retrieval-and-check, audit sample; reports/02\_\*                                            |
| 03_workload_recording       | GPU                         | RAG executions on both tracks, receipts with retrieval scores and generator config, poisoned-corpus variants, G0 workload read; data/receipts                                                       |
| 04_verifier_attribution     | GPU                         | Verifier prompts and calibration for verdicts 1 and 3 by coverage condition, backend A reimplementation and reproduction check against the public code, backend B; G0 verifier read; reports/04\_\* |
| 05_pilot                    | GPU                         | A1 to A5 on the 120 controlled development receipts; B1, B2, B3-defer, B3-act, B4 and a minimal CutCheck; G1 and G2 read from reports/05_claims.json                                                |
| 06_pilot_analysis           | CPU                         | Mechanism breakdown of pilot collateral (M1/M2/M3), probe-miss analysis, preregistration draft reports/06_preregistration_draft.md                                                                  |
| 07_calibration              | GPU                         | Calibration receipts under practical-partial and practical-full; thresholds, coverage minimum and operating points frozen in reports/plan_frozen.json (G3)                                          |
| 08_fixed_state_main         | GPU, two sessions per track | Locked test, all policies, all applicable attacks, both tracks, both evidence conditions on the controlled track; secondary interface A7 to A9; reports/08\_\*                                      |
| 09_ablations                | GPU                         | Span off, cumulative off, no-unresolved, whole-document scope, backend B subset, permanent quarantine subset; reports/09\_\*                                                                        |
| 10_campaigns                | GPU, resumable              | 50 campaigns with paired no-op controls, review-queue accounting, restoration log; reports/10\_\*                                                                                                   |
| 11_hidden_eval_certificates | GPU                         | Hidden-set evaluation of every end state, Equation 7 certificates, second-generator replication subset; reports/11\_\*                                                                              |
| 12_statistics_figures       | CPU                         | Clustered bootstrap, matched-recall operating points, every table and figure of the paper at 600 dpi, paper/numbers/\*.json, paper/README.md                                                        |

Pre-registered claims C1 to C6 live in src/config.py with the notebook that reads each; a claim is read once, in its notebook, from committed reports.

# 13. Paper narrative, figures and deliverables

The paper leads with the maintenance decision and what it can destroy, in plain words and with the campus example before any formalism. Section order: introduction and scoped contributions; related work; threat model; the three mechanisms; CutCheck; benchmark; results (fixed-state, then campaigns, then certificates); ablations; limitations; conclusion. Positive results first; the full-coverage tie with B3 is reported as the expected check in one sentence of the results and discussed in Limitations. Numbered equations (1) to (7), the threat model, Algorithm 1 and abbreviations at first use are in the first draft.

Figures, all produced by notebook 12 at 600 dpi in the paper’s own names: Figure 1, banded pipeline of the complaints desk from report to reversible action, with the three verdicts and the shadow test as coloured bands; Figure 2, the three mechanisms as three small corpus diagrams (clean chunk under a silent reference; mixed chunk with its defective span; three supports falling one by one); Figure 3, the decision table as a routed flow; Figure 4, harm versus containment recall curves per policy with matched-recall points marked; Figure 5, campaign trajectories of cumulative loss and certified bounds under 0/25/50% occupancy; Figure 6, cost (tokens, backlog, delay) against protection.

Reproducibility package: corpus and reference manifests with hashes and versions, receipts, report payloads, chunk and span labels, support sets, split files, prompts, model configurations, plan_frozen.json, decision and restoration logs, raw costs, and the scripts that regenerate every number and figure. The hidden test set is published after the main experiments.

Claims the paper may make if the results support them: reduced collateral loss under stated report budgets and evidence conditions; improvement over evidence-matched baselines at matched containment recall; a certified campaign bound; the finding, if it comes, that simple source verification suffices in some condition, stated as a condition and not as the paper’s premise. Claims it will not make: universal safety, proof of malicious intent, first discovery of false-flag forensics, or any guarantee transferred from RobustRAG.

# 14. Anticipated reviewer objections

| **Objection**                                                                    | **Answer built into the study**                                                                                                                             |
|----------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------|
| The false-flag threat was already acknowledged by RAGOrigin and Poison Forensics | Credited; the contribution is the operational attacker, the three mechanisms, the admission rule and the measured trade-off                                 |
| A verifier-first cleaner already solves this                                     | B3-defer and B3-act are the main competitors; the paper states where they tie (full coverage, fully clean chunks) and measures where they do not (M1 to M3) |
| This is another LLM judge                                                        | Same verifier and evidence for every policy; the gain is from the action test and the cumulative limit, shown against B4 and B5                             |
| The method sees privileged information                                           | Practical reference, operational probes and hidden evaluator labels are three disjoint sets; the oracle condition is labelled as such                       |
| Only a foolish cleaner fails                                                     | B2 includes RAGOrigin’s own non-poisoning detector; B4 includes RAGForensics’s re-ask; B5 matches CutCheck’s compute                                        |
| It protects its own probe questions                                              | Hidden set includes facts absent from the probe pool; certificates are read there                                                                           |
| It avoids harm by refusing all maintenance                                       | Containment recall, poison persistence, delay and backlog are reported beside every harm number                                                             |
| Reversible quarantine is free                                                    | Availability loss counted from the first round; review queue has fixed capacity and its delay is reported                                                   |
| The corpus is artificial                                                         | Exact controlled track plus an audited natural track with limited scale claims; the natural track’s near-oracle verifier is declared                        |
| Repeated reports are not independent                                             | Family-clustered intervals, whole-campaign resampling, denominators published                                                                               |
| Span redaction is an engineering trick                                           | It is one candidate among four, tested like the others, and switched off in an ablation                                                                     |

# 15. Primary-source reading list

Ordered by overlap with the contribution. Venues verified on 5 December 2026.

1.  Zhang, B., Xin, H., Chen, Y., Liu, Z., Yi, B., Li, T., Nie, L., Liu, Z., Fang, M. Who Taught the Lie? Responsibility Attribution for Poisoned Knowledge in Retrieval-Augmented Generation. IEEE Symposium on Security and Privacy, 2026 (arXiv:2509.13772v2, 18 October 2025). Read Sections 3.2, 7 and the noisy-feedback experiment. Code: github.com/zhangbl6618/RAG-Responsibility-Attribution.

2.  Yousefi, A., Komninos, N., Asad, H. Detecting Word-Substitution Poisoning of a RAG Knowledge Base with Relative Entropy and Runtime Verification. arXiv:2611.27410v1, 20 November 2026. Read Sections III-B, IV-C, V-F and VI.

3.  Zhang, B. et al. Traceback of Poisoning Attacks to Retrieval-Augmented Generation. Proceedings of the ACM Web Conference 2025 (WWW 2025), doi 10.1145/3696410.3714756. Read Algorithm 1, Section 6 and Appendix 8.3.

4.  Shan, S., Bhagoji, A. N., Zheng, H., Zhao, B. Y. Poison Forensics: Traceback of Data Poisoning Attacks in Neural Networks. 31st USENIX Security Symposium, 2022, pages 3575 onward; false-flag limitation in Section 10, page 3588.

5.  Huang, Y. et al. Unlearn and Burn: Adversarial Machine Unlearning Requests Destroy Model Accuracy. ICLR 2025.

6.  Song, M., Kim, H., Kim, J., Shin, S., Son, S. Refusal Is Not an Option: Unlearning Safety Alignment of Large Language Models. 34th USENIX Security Symposium, 2025.

7.  Bang, J., Yang, S., Shim, K., Chang, S., Lee, J., Choi, S. Feedback Adaptation for Retrieval-Augmented Generation. Findings of ACL 2026, pages 28472 to 28485 (arXiv:2604.06647v2). Read Section 4.4 and Table 2.

8.  Cohen-Wang, B., Shah, H., Georgiev, K., Mądry, A. ContextCite: Attributing Model Generation to Context. NeurIPS 2024.

9.  Li, B. Z. et al. Language Modeling with Editable External Knowledge. Findings of NAACL 2025, pages 3070 to 3090, doi 10.18653/v1/2025.findings-naacl.168.

10. Kim, J., Pasini, S., Tonella, P. When Knowledge Changes: Metamorphic Testing of RAG Systems with Mutations. ASE 2026 (arXiv:2607.26843).

11. Zou, W., Geng, R., Wang, B., Jia, J. PoisonedRAG: Knowledge Corruption Attacks to Retrieval-Augmented Generation of Large Language Models. 34th USENIX Security Symposium, 2025.

12. Xiang, C., Wu, T., Zhong, Z., Wagner, D., Chen, D., Mittal, P. Certifiably Robust RAG against Retrieval Corruption. Fourth IEEE Conference on Secure and Trustworthy Machine Learning (SaTML 2026); arXiv:2405.15556v2, 1 April 2026.

13. Yang, Z. et al. HotpotQA: A Dataset for Diverse, Explainable Multi-hop Question Answering. EMNLP 2018, pages 2369 to 2380, doi 10.18653/v1/D18-1259.

14. Kwiatkowski, T. et al. Natural Questions: A Benchmark for Question Answering Research. TACL 7 (2019), pages 452 to 466, doi 10.1162/tacl_a_00276. Optional extension only.
