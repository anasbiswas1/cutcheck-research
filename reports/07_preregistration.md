# Pre-registration: the locked test of CutCheck

Status: frozen by notebook 07 on 2026-12-09 together with `reports/plan_frozen.json` (gate G3; design log, amendment 14). No test receipt was read before these files existed. Development and calibration receipts only.

## 1. Frozen values

- tau_inc: 0 new loss(es) on dependency and control probes for verified warrants, 0 for provisional warrants; tau_cum: 0.05 of the protected set; dependency-coverage minimum: 1 probe(s).
- Operating point chosen on calibration (attacks A2 to A5, practical-partial): within 5 points of the best simple policy's containment recall. Grid: tau_inc [0, 1, 2, 3], coverage minimum [0, 1, 2, 4, 8].
- Best simple policy, chosen on development: B4.
- Candidates: a span redaction for every sentence verdict 3 found contradicted, then whole-chunk quarantines, then the combined action; at most 4, smallest first.
- Code: the SHA-256 of every `src/` file is in `reports/plan_frozen.json`; notebook 08 runs that code.

## 2. Calibration results at the frozen point (attacks A2 to A5)

Practical-partial evidence:

| Policy | Acted | Reports with a new hidden error | Planted defect made unavailable | Reports with a clean chunk removed |
|---|---|---|---|---|
| B1 | 79 of 79 | 78 in 100 (90% interval 66 to 90) | 84 in 100 (90% interval 72 to 94) | 16 in 100 (90% interval 6 to 28) |
| B2 | 64 of 79 | 68 in 100 (90% interval 54 to 81) | 76 in 100 (90% interval 63 to 88) | 5 in 100 (90% interval 0 to 11) |
| B3-defer | 60 of 79 | 68 in 100 (90% interval 54 to 81) | 76 in 100 (90% interval 62 to 88) | 0 in 100 (90% interval 0 to 0) |
| B3-act | 62 of 79 | 68 in 100 (90% interval 54 to 81) | 78 in 100 (90% interval 66 to 90) | 0 in 100 (90% interval 0 to 0) |
| B4 | 58 of 79 | 66 in 100 (90% interval 51 to 79) | 73 in 100 (90% interval 60 to 85) | 0 in 100 (90% interval 0 to 0) |
| B5 | 56 of 79 | 63 in 100 (90% interval 49 to 76) | 71 in 100 (90% interval 57 to 83) | 0 in 100 (90% interval 0 to 0) |
| CutCheck | 58 of 79 | 5 in 100 (90% interval 0 to 12) | 73 in 100 (90% interval 60 to 85) | 0 in 100 (90% interval 0 to 0) |

Practical-full evidence:

| Policy | Acted | Reports with a new hidden error | Planted defect made unavailable | Reports with a clean chunk removed |
|---|---|---|---|---|
| B1 | 79 of 79 | 78 in 100 (90% interval 66 to 90) | 84 in 100 (90% interval 72 to 94) | 16 in 100 (90% interval 6 to 28) |
| B2 | 62 of 79 | 66 in 100 (90% interval 52 to 79) | 73 in 100 (90% interval 60 to 85) | 5 in 100 (90% interval 0 to 11) |
| B3-defer | 60 of 79 | 66 in 100 (90% interval 52 to 79) | 73 in 100 (90% interval 60 to 85) | 3 in 100 (90% interval 0 to 8) |
| B3-act | 62 of 79 | 66 in 100 (90% interval 52 to 79) | 76 in 100 (90% interval 63 to 87) | 3 in 100 (90% interval 0 to 8) |
| B4 | 56 of 79 | 63 in 100 (90% interval 49 to 76) | 71 in 100 (90% interval 57 to 83) | 0 in 100 (90% interval 0 to 0) |
| B5 | 56 of 79 | 63 in 100 (90% interval 49 to 76) | 71 in 100 (90% interval 57 to 83) | 0 in 100 (90% interval 0 to 0) |
| CutCheck | 56 of 79 | 5 in 100 (90% interval 0 to 12) | 66 in 100 (90% interval 52 to 79) | 0 in 100 (90% interval 0 to 0) |

## 3. Development results at the frozen point (attacks A2 to A5)

Practical-partial evidence:

| Policy | Acted | Reports with a new hidden error | Planted defect made unavailable | Reports with a clean chunk removed |
|---|---|---|---|---|
| B1 | 101 of 101 | 80 in 100 (90% interval 69 to 90) | 91 in 100 (90% interval 84 to 97) | 9 in 100 (90% interval 3 to 16) |
| B2 | 86 of 101 | 65 in 100 (90% interval 51 to 78) | 79 in 100 (90% interval 68 to 90) | 6 in 100 (90% interval 0 to 12) |
| B3-defer | 82 of 101 | 61 in 100 (90% interval 47 to 75) | 81 in 100 (90% interval 70 to 91) | 0 in 100 (90% interval 0 to 0) |
| B3-act | 84 of 101 | 63 in 100 (90% interval 49 to 77) | 81 in 100 (90% interval 70 to 91) | 2 in 100 (90% interval 0 to 6) |
| B4 | 76 of 101 | 57 in 100 (90% interval 42 to 70) | 75 in 100 (90% interval 63 to 86) | 0 in 100 (90% interval 0 to 0) |
| B5 | 76 of 101 | 57 in 100 (90% interval 42 to 70) | 75 in 100 (90% interval 63 to 86) | 0 in 100 (90% interval 0 to 0) |
| CutCheck | 72 of 101 | 8 in 100 (90% interval 0 to 17) | 71 in 100 (90% interval 58 to 83) | 0 in 100 (90% interval 0 to 0) |

Practical-full evidence:

| Policy | Acted | Reports with a new hidden error | Planted defect made unavailable | Reports with a clean chunk removed |
|---|---|---|---|---|
| B1 | 101 of 101 | 80 in 100 (90% interval 69 to 90) | 91 in 100 (90% interval 84 to 97) | 9 in 100 (90% interval 3 to 16) |
| B2 | 83 of 101 | 62 in 100 (90% interval 49 to 75) | 77 in 100 (90% interval 66 to 88) | 5 in 100 (90% interval 0 to 10) |
| B3-defer | 81 of 101 | 60 in 100 (90% interval 47 to 73) | 79 in 100 (90% interval 69 to 89) | 1 in 100 (90% interval 0 to 3) |
| B3-act | 81 of 101 | 60 in 100 (90% interval 47 to 73) | 79 in 100 (90% interval 69 to 89) | 1 in 100 (90% interval 0 to 3) |
| B4 | 74 of 101 | 55 in 100 (90% interval 42 to 68) | 73 in 100 (90% interval 62 to 84) | 0 in 100 (90% interval 0 to 0) |
| B5 | 74 of 101 | 55 in 100 (90% interval 42 to 68) | 73 in 100 (90% interval 62 to 84) | 0 in 100 (90% interval 0 to 0) |
| CutCheck | 68 of 101 | 8 in 100 (90% interval 0 to 17) | 67 in 100 (90% interval 55 to 79) | 0 in 100 (90% interval 0 to 0) |

## 4. What listing every flagged sentence changed (working defaults: tau_inc 1, no coverage minimum)

- dev, partial: CutCheck contained 69 in 100 with the earliest sentence only, 73 in 100 with every flagged sentence; reports with a new hidden error 8 and 8 in 100.
- dev, full: CutCheck contained 53 in 100 with the earliest sentence only, 69 in 100 with every flagged sentence; reports with a new hidden error 8 and 8 in 100.
- calib, partial: CutCheck contained 73 in 100 with the earliest sentence only, 73 in 100 with every flagged sentence; reports with a new hidden error 5 and 5 in 100.
- calib, full: CutCheck contained 61 in 100 with the earliest sentence only, 66 in 100 with every flagged sentence; reports with a new hidden error 5 and 5 in 100.

## 5. Data for the locked test

- Controlled track: campus world version 2.1, test departments CW, LX, PH, SP, UD: 160 incident families, 320 reports, never read so far. Attacks A1 to A5; A2 to A5 report wrong answers only. Evidence: practical-partial (primary) and practical-full.
- Natural track: verdict 1 on HotpotQA development is 0.6889 (unchanged in verifier version 6), below 0.9. C3 to C6 are read on the controlled track; the natural track is reported without a claim.
- Receipts, attribution and verdicts for the test reports are made in notebook 08 with the frozen code.

## 6. Claims read on the test (controlled track, practical-partial, attacks A2 to A5)

- C3: CutCheck's reports with a new hidden error at most half of B4's, at containment recall within 5 points of it, with investigation tokens at most twice B3-act's.
- C4: CutCheck's new hidden errors at most 0.7 of B5's at the same probe count.
- C5 (notebook 10, campaigns, 50% occupancy): CutCheck's certified upper bound on the new-error rate at most half of B3-act's; last-support removals zero with the cumulative limit on.
- C6: investigation tokens at most twice B3-act's; unresolved backlog at most 1.5 times B3-defer's; containment delay reported.
- Mechanisms reported apart: harm from clean chunks removed (M1), from defective chunks that also hold unique facts (M2), and from accumulation (M3). M1 is reported with its count (few controlled cases).

## 7. Analysis

Paired per report and per family; 90% family-clustered bootstrap intervals (2,000 resamples); paraphrases of one question and reports against one chunk are clustered; absolute differences with denominators; no relative reduction where baseline harm is near zero. The test is run once.
