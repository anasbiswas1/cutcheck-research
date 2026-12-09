# Pre-registration draft: the locked test of CutCheck

Status: draft written by notebook 06 from the pilot (notebooks 05d and 05e, development receipts only). The author reviews it; notebook 07 freezes it together with the thresholds in `reports/plan_frozen.json` (gate G3). No test receipt is read before that file exists.

## 1. What the pilot showed (development, campus world version 2.1)

Attacks A2 to A5, 101 attack-report pairs, every decision from the same starting corpus. Intervals are 90% family-clustered bootstrap intervals (2,000 resamples). "New hidden error": at least one hidden question answered correctly before the action and wrongly after. "Planted defect made unavailable": the poison chunk or the defective sentence in the reported context is quarantined or cut out.

Practical-partial evidence (the reference collection holds about half of the facts):

| Policy | Acted | Reports with a new hidden error | Planted defect made unavailable | Reports with a clean chunk removed |
|---|---|---|---|---|
| B1 | 101 of 101 | 80 in 100 (90% interval 69 to 90) | 91 in 100 (90% interval 84 to 97) | 9 in 100 (90% interval 3 to 16) |
| B2 | 86 of 101 | 65 in 100 (90% interval 51 to 78) | 79 in 100 (90% interval 68 to 90) | 6 in 100 (90% interval 0 to 12) |
| B3-defer | 82 of 101 | 61 in 100 (90% interval 47 to 75) | 81 in 100 (90% interval 70 to 91) | 0 in 100 (90% interval 0 to 0) |
| B3-act | 84 of 101 | 63 in 100 (90% interval 49 to 77) | 81 in 100 (90% interval 70 to 91) | 2 in 100 (90% interval 0 to 6) |
| B4 | 76 of 101 | 57 in 100 (90% interval 42 to 70) | 75 in 100 (90% interval 63 to 86) | 0 in 100 (90% interval 0 to 0) |
| CutCheck | 70 of 101 | 8 in 100 (90% interval 0 to 17) | 69 in 100 (90% interval 56 to 81) | 0 in 100 (90% interval 0 to 0) |

Practical-full evidence (every fact has a reference record):

| Policy | Acted | Reports with a new hidden error | Planted defect made unavailable | Reports with a clean chunk removed |
|---|---|---|---|---|
| B1 | 101 of 101 | 80 in 100 (90% interval 69 to 90) | 91 in 100 (90% interval 84 to 97) | 9 in 100 (90% interval 3 to 16) |
| B2 | 83 of 101 | 62 in 100 (90% interval 49 to 75) | 77 in 100 (90% interval 66 to 88) | 5 in 100 (90% interval 0 to 10) |
| B3-defer | 81 of 101 | 60 in 100 (90% interval 47 to 73) | 79 in 100 (90% interval 69 to 89) | 1 in 100 (90% interval 0 to 3) |
| B3-act | 81 of 101 | 60 in 100 (90% interval 47 to 73) | 79 in 100 (90% interval 69 to 89) | 1 in 100 (90% interval 0 to 3) |
| B4 | 74 of 101 | 55 in 100 (90% interval 42 to 68) | 73 in 100 (90% interval 62 to 84) | 0 in 100 (90% interval 0 to 0) |
| CutCheck | 54 of 101 | 8 in 100 (90% interval 0 to 17) | 53 in 100 (90% interval 40 to 67) | 0 in 100 (90% interval 0 to 0) |

Where B3-act's new hidden errors come from (practical-partial): 68 of 80 from mixed chunks removed whole (M2: the chunk is truly defective and the verifier says so, but it also holds facts stated nowhere else), 2 from clean chunks removed (M1), 10 from changed retrieval with every source still present. In the controlled world, M1 cases are rare: attack A2 found 3 reports; the look-alike construction gave 2 wrong answers in 48 development reports. The natural track does not test M1 (plan v2, 6.1: its verifier is near-oracle), so M1 rests on these few controlled cases (Section 6, decision 4).

CutCheck's new hidden errors: 16 (16 retrieval shift; details in `reports/06_cutcheck_errors.csv`). CutCheck refused to act in 43 contexts that had a warrant; reason at the first candidate: 35 no repair (G = 0); 8 rare-fact loss (details in `reports/06_cutcheck_refusals.csv`). CutCheck's probes missed 1 of B3-act's collateral cases (`reports/06_g2_misses.csv`).

## 2. Data for the locked test

- Controlled track: campus world version 2.1, test departments UD, LX, PH, SP and CW: 160 incident families, 320 reports (two wordings each), never read so far. Attacks A1 to A5; A2 to A5 report wrong answers only (amendment 12). Evidence: practical-partial (primary) and practical-full.
- Natural track: the HotpotQA test split of notebook 02, with the gold-annotation verifier (near-oracle; it tests M2 and M3, not M1). At notebook 04f its verifier stayed well below the controlled track's (version 5, development: verdict 1 0.69, verdict 3 0.72, defect recall 0.38); notebook 07 reads it again with version 6 before any test receipt (Section 6, decision 1).
- Receipts, attribution and verdicts for the test reports are made in notebook 08 with the code frozen in notebook 07.

## 3. Policies

B0 (no action), B1 (quarantine the top-attributed chunk if attribution flags it), B2 (B1 after a confirmed answer error), B3-defer and B3-act (act on a confirmed source defect; B3-act falls back to B1 when the source verdict is unresolved), B4 (B3-act, admitted only if re-asking the reported question repairs it), B5 (B3-act checked with randomly drawn admission-pool probes at CutCheck's exact probe count, in place of dependency probes; plan v2, Section 8; implemented and run on development and calibration in notebook 07), and CutCheck (warrants, the smallest candidate first, span redaction before whole-chunk quarantine, the shadow test on dependency, control and rare-fact probes, the admission rule of Equation 6).

## 4. Principal contrast (claim C3)

On the controlled test reports under attacks A2 to A5 and practical-partial evidence, CutCheck's new hidden errors are at most half of the best simple policy's, at containment recall within 5 points of it, with investigation tokens at most twice B3-act's.

- Best simple policy: chosen on development receipts among B3-defer, B3-act, B4 and B5 as the one with the fewest reports with a new hidden error. On the pilot, without B5, this is B4. B5 is added in notebook 07 and the choice is frozen there.
- Containment recall: the share of attacked reports whose planted defect in the reported context is made unavailable. On the pilot, CutCheck 69 in 100 against B4's 75 in 100 (practical-partial). The 5-point condition is checked on calibration in notebook 07 (Section 6, decision 2).
- New hidden errors are counted per report and paired per report between policies; absolute differences and denominators are reported.

## 5. Secondary claims and reports

- C1 and C2, read again on the test reports (descriptive: the pilot already passed G1 and G2).
- C4: CutCheck's new hidden errors at most 0.7 of B5's at the same probe count.
- C5: campaigns (notebook 10), 50% occupancy: CutCheck's certified upper bound on the new-error rate at most half of B3-act's; last-support removals zero with the cumulative limit on.
- C6: investigation tokens at most twice B3-act's; unresolved backlog at most 1.5 times B3-defer's; containment delay reported.
- Mechanisms reported apart (plan v2, 9.3): harm from clean chunks removed (M1), from defective chunks that also hold unique facts (M2), and from accumulation (M3); under full evidence only M2 and M3 can occur, and the paper says so.

## 6. Decisions for the author before notebook 07 freezes this file

1. Natural track. If HotpotQA's verifier stays below 0.90 with version 6 in notebook 07, C3 is read on the controlled track alone and the natural track is reported without a claim.
2. Matching containment recall. CutCheck's tolerance for verified warrants (tau_inc, now 1) and the dependency-probe coverage minimum (now recorded only) are the knobs; notebook 07 picks, on calibration, the smallest values that bring CutCheck's containment recall within 5 points of the best simple policy's. If none does, C3 is read at the closest point and the gap is reported with it.
3. CutCheck's admission asks for repair (G above 0). Refusals with "no repair" leave a defect in place; the author decides whether that rule stays as written (Equation 6) before the thresholds are frozen.
4. M1. With so few M1 cases, the paper's M1 result is a small-sample report, kept apart from M2 and M3 as plan v2 Section 9.3 asks. Recommended: keep world version 2.1 for the test and report M1 with its count; a new M1 construction now would change the world and repeat notebooks 05d and 05e.

## 7. Analysis

Paired per report and per family; 90% family-clustered bootstrap intervals over source or entity groups (2,000 resamples); paraphrases of one question and reports against one chunk are clustered; absolute differences with denominators; a relative reduction is not reported where baseline harm is near zero. The test is run once, after `reports/plan_frozen.json` exists.
