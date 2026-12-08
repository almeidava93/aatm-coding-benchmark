# Error sample: s2_aci_final, test split

README §7. 50 errors of run 5 (of 168), drawn with seed 20261208, labelled with one cause each: drafted by Claude, reviewed by the author. The labelling sheet quotes the notes and stays in `data/analysis/` (git-ignored); only counts and codes are here.

| Cause | FP | FN | Total | Share |
|---|---:|---:|---:|---:|
| extraction | 11 | 7 | 18 | 36% |
| retrieval miss | 0 | 1 | 1 | 2% |
| selection error | 2 | 5 | 7 | 14% |
| specificity error | 2 | 1 | 3 | 6% |
| questionable gold: external cause | 11 | 0 | 11 | 22% |
| questionable gold: other | 6 | 4 | 10 | 20% |
| vocabulary gap | 0 | 0 | 0 | 0% |
| **all** | 32 | 18 | 50 | 100% |

## Codes per cause

- **extraction** (18): D2N091 FN Z0000, D2N109 FP S93402A, D2N113 FN B1920, D2N113 FP R5383, D2N130 FP M7022, D2N151 FN E119, D2N151 FN M25521, D2N158 FP Z7289, D2N177 FN Z09, D2N182 FN Z28310, D2N182 FP Z9350, D2N189 FP Z9861, D2N197 FP R519, D2N198 FP J0301, D2N198 FP M549, D2N199 FP S83401A, D2N203 FP Z961, D2N204 FN M25511
- **retrieval miss** (1): D2N116 FN M67813
- **selection error** (7): D2N090 FP R739, D2N091 FN M810, D2N102 FN N200, D2N133 FN G8929, D2N196 FP R030, D2N202 FN M7531, D2N203 FN H353211
- **specificity error** (3): D2N091 FP M13861, D2N127 FN S139XXD, D2N141 FP R269
- **questionable gold: external cause** (11): D2N096 FP Y9343, D2N115 FP V4960XD, D2N124 FP Y9367, D2N126 FP V00321A, D2N132 FP W228XXA, D2N160 FP W21211A, D2N162 FP W000XXA, D2N188 FP Y9355, D2N190 FP V181XXD, D2N190 FP Y93K1, D2N204 FP V00321A
- **questionable gold: other** (10): D2N110 FP E1140, D2N119 FN J4520, D2N123 FN E119, D2N123 FP E11319, D2N147 FN S4381XA, D2N155 FP E1140, D2N175 FP Z98890, D2N205 FN C3490, D2N205 FP C3412, D2N206 FP N201

## Patterns (written by hand from the labels)

- **Gold conventions explain 42% of the sample.** Half of these are external-cause codes, which the test gold never codes ([aci-bench_error_analysis.md](aci-bench_error_analysis.md), README §3). The other ten are mostly cases where S2's code has more support in the note than the gold code:
  - a more specific lung-cancer site (C34.12 against C34.90);
  - a ureteral stone (N20.1 against N20.0);
  - diabetes "with" neuropathy or retinopathy that the gold leaves out (E11.40, E11.319);
  - a gold code that isn't billable in FY2027 (Z98.89).
- **Extraction is the largest cause of S2's own errors (18 of 29).**
  - Most are false positives: history, status and review-of-systems items coded as current conditions (Z96.1, Z98.61, Z93.50, J03.01, R51.9).
  - Next come uncertain diagnoses ("I believe…", "consistent with…") coded as confirmed, where outpatient rules and the gold code the symptom (S93.402A against M25.572, M70.22, S83.401A).
  - The false negatives include encounter codes, which no entity type covers (Z00.00, Z09), and vaccination status (Z28.310).
- **Retrieval is rarely the problem.** Only one sampled false negative is a retrieval miss (M67.813). In five of the seven selection errors, false negatives all, the gold code was among the agent's search results and it chose another, often a less specific one: M81.8 for M81.0, N20.9 for N20.0, unspecified eye H35.3291 for H35.3211.
- **Coding rules decide two selection errors.** Hyperglycemia in a known diabetic should go to E11.65, not R73.9. R03.0 is excluded when hypertension is established, so the gold's I10 is right.
- **No vocabulary gaps.** Every sampled gold code is in the vocabulary release.
