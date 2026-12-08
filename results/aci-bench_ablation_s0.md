# Ablation: the effect of tuning on S0, ACI-BENCH test split (#23)

An ablation, not a primary result. S0, the model alone, ran 5 times on the 120 test notes in three versions: untuned (round 0, `s0_v1.md`), round 1 (`s0_v2.md`, code only what the assessment or plan addresses), and tuned (the frozen `s0_aci_final.yaml`, #16). The configs were tagged before the runs: `ablation-aci-untuned-v1` for test, and `ablation-aci-untuned-v2` for the untuned S0 on train and validation. The ablation chooses nothing, so it isn't tuning on test, and the frozen results stand. S1 and S2 were not run (on hold for cost). The ablation runs cost $7.41: $5.43 on test and $1.98 on train and validation. Their manifests are in `results/manifests/`.

## Test split (120 notes)

Micro scores ×100, mean ± SD over runs (README §6).

| Config | Runs | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 |
|---|---|---|---|---|---|---|---|
| s0_aci_ablation_r0 | 5 | 48.5 ± 1.2 | 76.6 ± 1.0 | 59.4 ± 1.2 | 53.8–64.8 | 69.7 ± 0.8 | 61.8 ± 1.4 |
| s0_aci_ablation_r1 | 5 | 63.9 ± 0.8 | 75.5 ± 0.2 | 69.2 ± 0.5 | 63.9–74.3 | 82.4 ± 0.7 | 63.4 ± 0.2 |
| s0_aci_final | 5 | 67.5 ± 1.6 | 78.3 ± 1.2 | 72.5 ± 1.4 | 67.4–77.2 | 83.9 ± 1.1 | 68.1 ± 1.3 |

Per document, mean over runs (README §6.2):

| Config | Documents | Failed | LLM calls | Input tokens | Output tokens | Cost (USD) | Seconds |
|---|---|---|---|---|---|---|---|
| s0_aci_ablation_r0 | 120 | 0 | 1.0 | 1,023 | 136 | 0.0046 | 2.8 |
| s0_aci_ablation_r1 | 120 | 0 | 1.0 | 1,090 | 116 | 0.0045 | 2.3 |
| s0_aci_final | 120 | 0 | 1.0 | 1,260 | 120 | 0.0050 | 2.7 |

Paired bootstrap differences in mean F1 (README §6.4):

| A − B | ΔF1 | 95% CI | Significant |
|---|---|---|---|
| s0_aci_ablation_r0 − s0_aci_ablation_r1 | -9.8 | -13.1 to -6.6 | yes |
| s0_aci_ablation_r0 − s0_aci_final | -13.1 | -16.3 to -10.1 | yes |
| s0_aci_ablation_r1 − s0_aci_final | -3.3 | -5.5 to -1.3 | yes |

## Whole dataset (207 notes): untuned S0 against the Symphony paper's baseline

The Symphony paper reports GPT-5.4 without tools on the whole dataset. To compare like with like, untuned S0 also ran on the train (67) and validation (20) notes. Run *k* of its three configs (`s0_aci_ablation_r0`, `_train`, `_valid`) is pooled into run *k* on all 207 notes and scored like a `documents: all` config:

```
uv run python -m aatm_coding_benchmark.pooled tuned=s0_aci_final untuned=s0_aci_ablation_r0,s0_aci_ablation_r0_train,s0_aci_ablation_r0_valid
```

| S0, whole dataset | P | R | F1 | F1 95% CI |
|---|---|---|---|---|
| Untuned (round 0) | 46.7 ± 0.8 | 71.6 ± 0.2 | 56.5 ± 0.7 | 52.4–60.5 |
| Tuned (frozen) | 64.7 ± 0.6 | 72.6 ± 0.7 | 68.4 ± 0.5 | 64.3–72.4 |
| *Symphony paper: GPT-5.4, no tools (quoted)* | *42.5 ± 1.2* | *74.2 ± 1.8* | *54.0 ± 1.4* | |
| *Symphony paper: Symphony (quoted)* | *56.0 ± 2.0* | *75.0 ± 1.2* | *64.1 ± 1.7* | |

Tuned − untuned on the whole dataset: +11.9 F1 [9.7, 14.1].

## What it shows

- **Tuning raised S0 by 13.1 F1 on test** (59.4 → 72.5, 95% CI of the gain 10.1–16.3). Round 1 alone gives 9.8 of it; rounds 2–3 add a further 3.3, also significant.
- **The gain is precision.** Precision went from 48.5 to 67.5; recall barely moved (76.6 → 78.3). The untuned prompt codes conditions the visit didn't address.
- **The tuning effect is larger than any difference between systems.** Untuned S0 (59.4) is about 10 points below the frozen S1 (68.5) and S2 (69.1). Tuned S0 (72.5) is level with them (no significant difference on test, `aci-bench_final.md`).
- **Untuned S0 reproduces the Symphony paper's GPT-5.4 baseline.** On the whole dataset it scores 56.5 F1 (95% CI 52.4–60.5), against the paper's 54.0. The error profile is the same: high recall and low precision (ours 71.6 / 46.7; the paper's 74.2 / 42.5).
- **Prompt tuning moves the baseline past Symphony.** Tuned, the same model alone scores 68.4 on the whole dataset, above Symphony's 64.1. The paper's gain over its no-tools baseline is 10.1 F1; tuning the baseline's prompt alone gains 11.9 here.
  - One caveat for the comparison: the paper's numbers are quoted, not re-run.
  - A second caveat: our whole-dataset scores include the tuning and validation notes that chose the tuned prompt. On the test split, which no tuning decision saw, the gain is larger (13.1).
