# Results

## aci-bench, whole dataset (207 documents)

Micro scores ×100, mean ± SD over runs (README §6).

| Config | Runs | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 |
|---|---|---|---|---|---|---|---|
| s0_aci_final | 5 | 64.7 ± 0.6 | 72.6 ± 0.7 | 68.4 ± 0.5 | 64.3–72.4 | 79.7 ± 0.3 | 57.1 ± 1.2 |
| s1_aci_final | 5 | 62.5 ± 1.5 | 63.2 ± 0.9 | 62.9 ± 1.2 | 58.5–67.2 | 75.8 ± 0.6 | 52.1 ± 1.4 |
| s2_aci_final | 5 | 61.6 ± 1.0 | 71.6 ± 1.5 | 66.2 ± 1.2 | 62.1–70.2 | 76.6 ± 0.6 | 59.0 ± 1.6 |

Per document, mean over runs (README §6.2):

| Config | Documents | Failed | LLM calls | Input tokens | Output tokens | Cost (USD) | Seconds |
|---|---|---|---|---|---|---|---|
| s0_aci_final | 207 | 0 | 1.0 | 1,256 | 119 | 0.0049 | 2.7 |
| s1_aci_final | 207 | 0 | 3.6 | 6,262 | 329 | 0.0206 | 5.6 |
| s2_aci_final | 207 | 0 | 8.0 | 16,904 | 869 | 0.0553 | 13.8 |

Paired bootstrap differences in mean F1 (README §6.4):

| A − B | ΔF1 | 95% CI | Significant |
|---|---|---|---|
| s0_aci_final − s1_aci_final | +5.6 | +1.2 to +9.9 | yes |
| s0_aci_final − s2_aci_final | +2.2 | -1.6 to +6.2 | no |
| s1_aci_final − s2_aci_final | -3.3 | -6.2 to -0.5 | yes |

The paper's Table 3 (quoted, not re-run; comparisons are indicative, README §8):

| System | R | P | F1 |
|---|---|---|---|
| GPT-5.4, no tools | 74.2 ± 1.8 | 42.5 ± 1.2 | 54.0 ± 1.4 |
| Claude Opus 4.6, with tools | 60.3 | 58.1 | 59.0 ± 6.1 |
| Symphony | 75.0 ± 1.2 | 56.0 ± 2.0 | 64.1 ± 1.7 |

## aci-bench, test split (120 documents)

Micro scores ×100, mean ± SD over runs (README §6).

| Config | Runs | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 |
|---|---|---|---|---|---|---|---|
| s0_aci_final | 5 | 67.5 ± 1.6 | 78.3 ± 1.2 | 72.5 ± 1.4 | 67.4–77.2 | 83.9 ± 1.1 | 68.1 ± 1.3 |
| s1_aci_final | 5 | 65.9 ± 1.6 | 71.4 ± 1.1 | 68.5 ± 1.2 | 63.3–73.6 | 78.8 ± 0.6 | 64.8 ± 2.3 |
| s2_aci_final | 5 | 62.2 ± 0.9 | 77.7 ± 1.7 | 69.1 ± 1.1 | 63.5–74.3 | 78.9 ± 0.4 | 68.1 ± 2.5 |

Per document, mean over runs (README §6.2):

| Config | Documents | Failed | LLM calls | Input tokens | Output tokens | Cost (USD) | Seconds |
|---|---|---|---|---|---|---|---|
| s0_aci_final | 120 | 0 | 1.0 | 1,260 | 120 | 0.0050 | 2.7 |
| s1_aci_final | 120 | 0 | 3.7 | 6,399 | 340 | 0.0211 | 5.5 |
| s2_aci_final | 120 | 0 | 7.9 | 16,759 | 872 | 0.0550 | 13.4 |

Paired bootstrap differences in mean F1 (README §6.4):

| A − B | ΔF1 | 95% CI | Significant |
|---|---|---|---|
| s0_aci_final − s1_aci_final | +4.0 | -1.4 to +9.4 | no |
| s0_aci_final − s2_aci_final | +3.4 | -1.7 to +8.7 | no |
| s1_aci_final − s2_aci_final | -0.5 | -3.7 to +2.6 | no |

## Whole dataset vs test split

| Config | F1, whole dataset | F1, test split | Gap |
|---|---|---|---|
| s0_aci_final | 68.4 | 72.5 | -4.0 |
| s1_aci_final | 62.9 | 68.5 | -5.6 |
| s2_aci_final | 66.2 | 69.1 | -2.8 |
