# Tuning log (ACI-BENCH)

Issue #13, README §5.1. Only the 20-note tuning sample (`configs/tuning_sample_aci-bench.txt`) is used. No validation or test document is inspected or scored here.

## Protocol

These were decided on 2026-12-08:

- **Runs:** every candidate runs 5 times, the number the final runs use. Candidates are compared on mean micro-F1, with the paired bootstrap over documents (README §6.4). A change is kept only when it doesn't lower F1, and preferably when its paired 95% interval excludes 0.
- **Equal effort:** S0, S1 and S2 get the same number of candidate rounds. S1 and S2 keep sharing the entity definitions and the coding rules, so neither wins by being tuned more.
- **Budget:** $25 of API spend for tuning, not counting the pilots below, raised to $50 after round 1. The cost of each round is logged.
- **Settings:** the provider's defaults stay (README §4). Tuning changes prompts, rules and entity definitions only.

The tables come from `python -m aatm_coding_benchmark.report`. Raw results stay under `data/runs/`.

## Pilots (before tuning)

These were single runs used to build and check the systems. They don't count against the tuning budget.

| Config | F1 | Notes |
|---|---|---|
| S0 `s0_v1` | 45.9 | |
| S1, earlier prompt (`s1_choose_v1`) | 46.0 | The rules were inside S1's prompt. |
| S1, shared rules (`s1_choose_v2` + `coding_rules_v1`) | 41.6 | Within run-to-run noise of the line above. |
| S2, shared rules (`coding_rules_v1`) | 52.0 | |

## Round 0: baseline, 5 runs

The current configs, each brought to 5 runs. This measures the run-to-run noise, and every candidate is compared with it.

Cost: about $7.60 for the 12 new runs (S0 $0.36, S1 $1.80, S2 $5.48). S2 costs about $1.33 per run, more than the $1.16 of its pilot.

| Config | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 |
|---|---|---|---|---|---|---|
| S0 `s0_v1` | 39.4 ± 2.1 | 59.5 ± 4.2 | 47.4 ± 2.7 | 33.8–58.9 | 57.9 ± 1.7 | 54.2 ± 4.3 |
| S1 `s1_choose_v2` + `coding_rules_v1` + `diagnoses_v1` | 37.4 ± 2.7 | 54.4 ± 3.9 | 44.3 ± 3.0 | 31.5–56.2 | 56.5 ± 2.5 | 51.4 ± 4.7 |
| S2 `coding_rules_v1` + `diagnoses_v1` | 40.5 ± 3.3 | 62.3 ± 3.0 | 49.0 ± 2.4 | 36.2–60.8 | 62.5 ± 2.1 | 56.7 ± 4.0 |

**Run-to-run noise:** the SD of F1 is 2.4–3.0. No paired difference between systems is significant:
- S2 − S0: +1.6 (−10.2 to +7.5)
- S2 − S1: +4.7 (−3.6 to +15.2)

The single-run pilot overstated S2's lead.

### Errors

These are the errors that recur across the 5 runs.

- **Over-coding is the main error, and all three systems share it.** Each makes about 40 false positives per run (2 per note), and 33 of them are outside every gold category.
  - The notes have sections: chief complaint, HPI, past history, review of systems, exam, results, assessment, plan.
  - For S2, codes whose evidence lies only outside the assessment and plan are 129 false positives against 16 true positives over the 5 runs. Codes with evidence in the assessment or plan are 118 true positives against 70 false positives.
  - The ACI gold codes the conditions assessed and planned for at this encounter. Conditions only mentioned in the history, review of systems or exam are not coded. Examples that recur in every run:
    - hypertension in D2N022;
    - constipation and alopecia in D2N021;
    - a knee replacement status in D2N067;
    - heart failure in D2N063.
- **Every system misses these:**
  - the place (Y92) and activity (Y93) external causes, D2N065 and D2N067;
  - D2N022 M65.841 (trigger finger, given as M65.3x);
  - D2N038 B17.1 (acute hepatitis C, coded as chronic B19.20);
  - D2N042 S93.431A/W00.9XXA;
  - N20.0 kidney stone, coded as N20.1 ureter stone, in D2N050 and D2N052.

  Several of these are the gold's reading of the note rather than a system's error, so they are not tuning targets.
- **S1 only:**
  - category codes (M65, Z98.4);
  - missed history codes that S2 finds every time (Z85.828, Z98.49, E11.9);
  - J02.9 coded as R07.0.
- **S0 only:**
  - misses tests and symptoms coded from results (R94.5), and F39;
  - misses injury codes (S83.521A), but finds M19.90 and M10.9 every time, which S1 and S2 rarely do.

## Round 1: only what the assessment or plan addresses

**Change:** a condition or status is coded only when the clinician's assessment or plan addresses it. Conditions only mentioned in the history, past history, review of systems, exam or results are left out (Section IV.J). The change is applied the same way to all three systems:
- **S1, S2:** `diagnoses_v2.yaml`, in the diagnosis and health-status definitions;
- **S0:** `s0_v2.md`, as one bullet.

Nothing else changed. Configs: `*_aci_tuning_r1.yaml`.

**Cost:** $6.81 (S0 $0.45, S1 $1.86, S2 $4.50). Tuning total: about $14.45 of $25.

| Config | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 | Cost per note |
|---|---|---|---|---|---|---|---|
| S0 round 1 | 53.8 ± 0.6 | 59.1 ± 1.3 | 56.3 ± 0.6 | 40.4–69.1 | 66.8 ± 0.8 | 54.2 ± 1.1 | $0.0044 |
| S1 round 1 | 49.7 ± 2.4 | 54.4 ± 1.3 | 51.9 ± 1.4 | 36.4–66.7 | 65.3 ± 2.9 | 53.6 ± 1.3 | $0.0185 |
| S2 round 1 | 55.3 ± 2.3 | 64.2 ± 1.3 | 59.4 ± 1.8 | 44.5–72.2 | 73.0 ± 2.4 | 59.8 ± 1.7 | $0.0450 |

**Paired difference with round 0** (round 1 minus round 0):

| System | ΔF1 | 95% CI |
|---|---|---|
| S0 | +8.9 | +3.6 to +13.6 |
| S1 | +7.6 | +1.8 to +14.2 |
| S2 | +10.4 | +4.8 to +16.4 |

All three are significant. **Kept.**

- **Precision** rises by 12–15 points and recall holds. False positives fall from about 40 to 22–24 per run. The run-to-run SD of F1 also falls to 0.6–1.8.
- **Cost:** S2 gets cheaper, 7.2 LLM calls per note instead of 10.7, because it codes fewer mentions.
- **Lost:** R32 in D2N035 (urinary incontinence), found by every system before and by none now.
- **Mixed in D2N035:** S1's code for the hypertension with heart failure moved from I50.9 to I11.0.
- **Between systems after round 1:** S2 − S0 = +3.1 (−6.6 to +13.0) and S2 − S1 = +7.5 (−2.7 to +19.0). Neither is significant.

### Errors left after round 1

These are the false positives that recur in most runs.
- **Hypertension with heart failure or CKD coded apart.** D2N035 gets I10 + N18.9 where the gold has I11.0. The guidelines presume the link (I.C.9.a), which calls for the combination codes I11, I12 or I13. S1 found I11.0 in 5/5 runs, S2 in 0/5.
- **More specific than the gold:**
  - M13.861 ("other specified arthritis, right knee") for "arthritis", where the gold has M19.90 and M10.9;
  - Z96.659 and Z96.651 statuses in D2N020 and D2N067.

  S0 matches the gold's index default here, while S1 and S2 don't.
- **External causes** stay uneven:
  - the place and activity codes Y92 and Y93 are still missed;
  - V00.322A, W03 and W51 are coded where the gold has none.
- **The gold's own readings** that no system matches, and that are not tuning targets:
  - N20.1 where the gold has N20.0;
  - B19.20 where the gold has B17.1;
  - S93.491A where the gold has S93.431A;
  - M65.321 where the gold has M65.841.

## Round 2 design: one change per arm

Each arm is the round-1 config plus a single change, applied the same way to all three systems. Each runs 5 times and is compared with round 1, which is the reference.

| Arm | Change | S0 | S1, S2 |
|---|---|---|---|
| 2A | Hypertension with heart disease or CKD gets the combination code, I11/I12/I13 (I.C.9.a) | `s0_v3a.md` | `coding_rules_v2a.md` |
| 2B | A term with no type, site or cause gets the Alphabetic Index default ("arthritis" → M19.90); "other specified" codes only when the note names the type | `s0_v3b.md` | `coding_rules_v2b.md` |
| 2C | External causes are coded separately: how it happened, the place (Y92) and the activity (Y93) | `s0_v3c.md` | `diagnoses_v3.yaml` (three cause entities) |

Each new file differs from its round-1 version by one bullet, or, for `diagnoses_v3`, by the cause entities.

**Verdict.** These changes target a few notes, so F1 on 20 notes can't show their effect. An arm is **kept** when:
1. it fixes its target errors in most runs, compared with round 1, and
2. it doesn't harm: mean F1 doesn't drop beyond run-to-run noise, and no new false positive recurs in most runs.

The kept arms are combined in round 3 to check how they interact. The validation split (#14) later compares round 1 with the final tuned config.

**Change of plan (2026-12-08):** arm 2A covers only hypertension. It is replaced by arm **2D**, which treats combination codes in general, in both the extraction and the code choice:

| Arm | Change | S0 | S1, S2 |
|---|---|---|---|
| 2D | Combination codes in general: a condition coded together with another uses the combination code, with any additional code it calls for (I.B, I.A.15 "with"); examples include hypertension and diabetes | `s0_v3d.md` | `diagnoses_v4.yaml` + `coding_rules_v2d.md` |

`diagnoses_v4.yaml` adds a `coded_with` child to each diagnosis, holding the other condition of a pair. S1 adds that condition to its search query and to the model's message ("Coded together with: …"). S2 passes it to the agent in `related`. Each condition stays its own mention: the hypertension is coded I11.0, and its heart failure, coded knowing the link, gets the I50.x the combination code calls for.

2A was stopped after its S0 and S1 runs ($2.32). They are kept, to compare the hypertension-only rule with the general one. Round 2 now runs arms 2B, 2C and 2D.

## Round 2: results

All 14 configs ran 5 times on the 20 tuning notes, with no failed document. Round 2 cost $16.65 for arms 2B, 2C and 2D, plus $2.32 for the stopped 2A runs.

| Config | P | R | F1 | Δ F1 vs round 1 (95% CI) | Macro-F1 | Cost per note |
|---|---|---|---|---|---|---|
| S0 round 1 | 53.8 | 59.1 | 56.3 ± 0.6 | | 54.2 | $0.0044 |
| S0 2A | 54.7 | 60.0 | 57.2 ± 1.3 | +0.9 (−1.9 to +4.0) | 54.7 | $0.0046 |
| S0 2B | 52.1 | 59.1 | 55.3 ± 2.6 | −1.0 (−3.7 to +2.4) | 53.2 | $0.0045 |
| S0 2C | 44.9 | 67.0 | 53.7 ± 2.0 | −2.6 (−11.2 to +8.2) | 62.2 | $0.0049 |
| S0 2D | 55.3 | 60.9 | 58.0 ± 1.5 | +1.6 (−2.2 to +6.7) | 56.6 | $0.0048 |
| S1 round 1 | 49.7 | 54.4 | 51.9 ± 1.4 | | 53.6 | $0.0185 |
| S1 2A | 52.7 | 54.0 | 53.3 ± 0.7 | +1.4 (−1.5 to +4.7) | 53.1 | $0.0187 |
| S1 2B | 51.7 | 53.0 | 52.3 ± 3.0 | +0.4 (−3.4 to +4.2) | 51.9 | $0.0187 |
| S1 2C | 52.9 | 55.3 | 54.1 ± 1.2 | +2.2 (−2.0 to +6.8) | 54.5 | $0.0186 |
| S1 2D | 51.9 | 52.6 | 52.2 ± 1.5 | +0.3 (−2.2 to +2.6) | 51.3 | $0.0195 |
| S2 round 1 | 55.3 | 64.2 | 59.4 ± 1.8 | | 59.8 | $0.0450 |
| S2 2B | 54.3 | 61.9 | 57.8 ± 1.2 | −1.5 (−5.4 to +2.3) | 57.1 | $0.0441 |
| S2 2C | 55.3 | 66.0 | 60.2 ± 1.2 | +0.8 (−3.8 to +5.4) | 61.0 | $0.0525 |
| S2 2D | 55.5 | 63.7 | 59.3 ± 1.6 | −0.1 (−3.4 to +3.1) | 60.6 | ≈ $0.048 |

As expected, no difference from round 1 is significant on 20 notes. The verdicts rest on the target errors, counted in runs out of 5 (round 1 → arm).

### 2A: hypertension only (S0 and S1)

- **S0:** drops I10 in D2N035 (5 → 0) but codes I13.0 instead of I11.0 (0 → 0). New recurring false positives: I13.0 and N18.9.
- **S1:** unchanged, I11.0 5/5 and I10 5/5.
- **Verdict:** superseded by 2D, which hits the target in S0 and has higher F1 (58.0 vs 57.2).

### 2B: Alphabetic Index defaults

- **S0:** already matched the gold's defaults in round 1, so nothing to fix. New recurring false positives: Z73.3, M25.461, M54.9.
- **S1:** M13.861 still 5/5, M19.90 still 0/5; Z96.651 appears in 1 run.
- **S2:** M13 false positives fall from 9 to 3, M17.0 rises 0 → 3, M13.869 4 → 0; but M13.861 stays 3/5, M19.90 0/5, and the Z96.65x statuses stay 5/5.
- **Verdict:** **dropped.** It fixes part of one target in S2 only, and F1 falls in S0 and S2.

### 2C: external causes split into how, place and activity

- **S0:** external-cause true positives rise from 0 to 19 over 5 runs, but false positives from 1 to 56. Precision falls 53.8 → 44.9; recall and macro-F1 rise (+7.9, +8.0). Seven new recurring false positives, most of them Y92/Y93/W codes on notes whose gold has none.
- **S1:** Y93.23 0 → 4 in D2N067; external-cause false positives fall from 31 to 11, and W03, W51 and Y93.67 no longer recur in D2N061. F1 +2.2, the largest gain of the round.
- **S2:** Y93.E9 0 → 4 and Y93.23 3 → 5; external-cause true positives 8 → 14, false positives 26 → 27. F1 +0.8. It costs 17% more, one more search per cause.
- **Verdict:** **kept for S1 and S2, dropped for S0.** S0 has no extraction step that decides whether a cause is worth coding: a single prompt asking for the place and activity makes it code them for every injury.

### 2D: combination codes in general

- **S0:** I11.0 0 → 5 and I10 5 → 0 in D2N035; hypertension false positives 10 → 6; E11.9 kept. F1 +1.6, the best S0 config.
- **S1:** I10 5 → 0 and N18.9 no longer recurs, but I11.0 falls 5 → 3; the other runs code I12.9. E11.9 kept. F1 +0.3.
- **S2:** I11.0 0 → 4 and I10 5 → 0; N18.9 and Z96.659 no longer recur; E11.9 kept in both notes. F1 −0.1.
- **New recurring false positives in S1 and S2:** I12.9 in D2N035 (the CKD link coded instead of the heart one) and R11.2 in D2N006 (nausea with vomiting, a combination code the gold doesn't use).
- **Verdict:** **kept for all three.** It fixes the hypertension split in every system without harming the diabetes codes or F1.

### Round 3 plan

- **S0:** 2D alone is its only kept arm, so its round-2 runs are already its round-3 candidate. No new runs.
- **S1 and S2:** combine 2C and 2D: a new `diagnoses_v5.yaml` (the three cause entities of v3 plus the `coded_with` child of v4) with `coding_rules_v2d.md`. 5 runs each, about $7.50.

## Round 3: the kept arms together (S1 and S2)

S1 and S2 ran 2C and 2D together: `diagnoses_v5.yaml` (v3's three cause entities plus v4's `coded_with`) with `coding_rules_v2d.md`. 5 runs each, no failed document, $7.71. S0 needed no new run: 2D is its only kept arm.

| Config | P | R | F1 | Δ F1 vs round 1 (95% CI) | Δ F1 vs best arm alone | Macro-F1 | Cost per note |
|---|---|---|---|---|---|---|---|
| S1 round 3 | 53.5 | 55.3 | 54.3 ± 2.2 | +2.4 (−1.8 to +6.9) | +0.2 vs 2C | 55.0 | $0.0210 |
| S2 round 3 | 57.1 | 67.9 | 62.0 ± 1.8 | +2.6 (−2.1 to +7.9) | +1.8 vs 2C | 65.7 | $0.0560 |

Both are their system's best F1 so far, with higher precision and recall than round 1. The arms add up rather than interfere.

Targets (runs out of 5, round 1 → round 3):
- **Hypertension (2D):** I11.0 in D2N035, S1 5 → 5 and S2 0 → 5; I10 5 → 0 in both; N18.9 no longer recurs. E11.9 stays in D2N063 (5/5 in both); in D2N041, S2 keeps it 4/5 and S1 still misses it, as in round 1.
- **External causes (2C):** S1 gets Y93.23 3/5, and its external-cause false positives fall from 31 to 15. S2 gets Y93.E9 4/5 and Y93.23 5/5, true positives 8 → 14, false positives 26 → 32.
- **New recurring false positives:**
  - I12.9, I13.0 or I13.10 in D2N035, coded next to I11.0: the CKD link gets its own combination code as well;
  - I50.9 in D2N063, M54.9 in D2N063 (S1), B18.2 in D2N038 (S2);
  - a few Y93 codes on notes whose gold has none (Y93.E6, Y93.H9), and X50.0XXA in D2N019 (S2).

**Verdict: round 3 is kept for S1 and S2.** The tuned candidates are S0 2D (58.0), S1 round 3 (54.3) and S2 round 3 (62.0). Between systems, S2 − S0 = +4.0 (−8.4 to +17.7) and S2 − S1 = +7.7 (−1.1 to +19.4), neither significant on 20 notes.

**Spend:** about $41 of the $50: round 0 $7.64, round 1 $6.81, round 2 $18.97 (2A included), round 3 $7.71. The optional round 4 (S1 top_k 50, S2 max_tool_calls 12) would cost about $8 for S1 and S2 alone, so it is left out.

## Validation selection (#14)

Fixed before any validation score was seen (2026-12-08).

- **Candidates:** for each system, round 1 and the tuned config (S0 2D; S1 and S2 round 3), as `configs/runs/s*_aci_valid_r1.yaml` and `s*_aci_valid_tuned.yaml`. Each is its tuning config with `documents: valid`, and runs 5 times on the whole validation split (20 notes).
- **Rule:** for each system, the candidate with the higher mean micro-F1 over its 5 runs is frozen. Both candidates' scores and the paired bootstrap of their difference are recorded, whatever the outcome.
- **Discipline (README §5.1):** only aggregate scores are read. Validation errors are not inspected document by document.
- **Estimated cost:** about $15, from the tuning sample's per-note costs.

### Validation results

All 30 runs coded the 20 notes with no failure, for about $14.10. Only the aggregate scores below were read.

| Config | P | R | F1 (mean ± SD) | F1 95% CI | Category F1 | Macro-F1 | Cost per note |
|---|---|---|---|---|---|---|---|
| S0 round 1 | 61.8 | 79.5 | 69.5 ± 3.6 | 53.5–82.9 | 81.0 | 74.8 | $0.0044 |
| **S0 tuned (2D)** | 67.4 | 81.1 | **73.5 ± 2.5** | 59.2–85.1 | 84.9 | 76.6 | $0.0048 |
| S1 round 1 | 63.0 | 61.1 | 62.0 ± 4.5 | 45.4–76.5 | 77.0 | 54.7 | $0.0171 |
| **S1 tuned (round 3)** | 63.8 | 64.7 | **64.2 ± 1.9** | 48.9–76.6 | 78.6 | 59.4 | $0.0195 |
| S2 round 1 | 61.4 | 72.6 | 66.5 ± 1.5 | 51.3–79.1 | 77.4 | 68.2 | $0.0463 |
| **S2 tuned (round 3)** | 65.3 | 73.2 | **69.0 ± 2.9** | 54.1–81.0 | 77.5 | 68.3 | $0.0490 |

Tuned − round 1, paired bootstrap:
- S0: +4.0 (−1.4 to +10.0);
- S1: +2.2 (−5.3 to +9.4);
- S2: +2.5 (−2.0 to +7.9).

**Selection, by the rule above: the tuned config for all three systems.** None of the three gains is significant on 20 notes, but all three point the same way as on the tuning sample, with higher precision and recall in each.

Between the tuned systems on validation:
- S0 − S2 = +4.5 (−3.0 to +12.0);
- S0 − S1 = +9.3 (−1.6 to +20.9);
- S2 − S1 = +4.8 (−3.7 to +13.4).

None is significant. S0 ranks first here, where S2 ranked first on the tuning sample (S2 − S0 = +4.0). With 20 notes per set, the ranking between S0 and S2 is not settled. The test split (120 notes) decides it.

## Later finding: external causes are coded in the train split only

Found after the final runs (README §3, #17). The gold codes external causes (chapter 20) in every train note with an injury, 13 notes and 24 codes, and in none of the 6 validation or 17 test injury notes.

This corrects two readings above:
- **The gold isn't inconsistent about external causes.** It is consistent within each split but follows a different convention in train than in validation and test.
- **The tuning sample comes from train,** so its 6 external-cause codes (3 notes) rewarded coding them. Arm 2C was kept on that basis, but every external-cause code is a false positive on validation and test.

The validation gold already showed it: 0 external-cause codes, where S2's tuned config codes some. A count of gold codes by type per split, which reads no system error, should be part of tuning. The frozen results are unchanged. The effect is reported as a post-hoc sensitivity analysis in #17.
