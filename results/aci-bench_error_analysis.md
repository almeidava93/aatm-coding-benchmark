# Error analysis

## aci-bench: external-cause codes in the gold, by split (README §3)

| Split | Notes with an injury code (S/T) | Of those, with an external-cause code | External-cause codes |
|---|---|---|---|
| train | 13 | 13 | 24 |
| valid | 6 | 0 | 0 |
| test | 17 | 0 | 0 |

## aci-bench, whole dataset

Errors by type, mean per run. A false positive is an external cause, a neighbour of a gold code (same 3-character category), a status or history code (Z), or another condition.

| Config | Gold found | external cause | neighbour of a gold code | status or history (Z) | other condition | FP total | neighbour predicted | nothing in its category | FN total |
|---|---|---|---|---|---|---|---|---|---|
| s0_aci_final | 318.0 | 2.8 | 57.8 | 20.6 | 92.0 | 173.2 | 49.0 | 71.0 | 120.0 |
| s1_aci_final | 277.0 | 39.6 | 56.0 | 11.8 | 58.6 | 166.0 | 55.6 | 105.4 | 161.0 |
| s2_aci_final | 313.8 | 65.0 | 46.4 | 26.2 | 58.4 | 196.0 | 49.4 | 74.8 | 124.2 |

**Post-hoc sensitivity analysis:** every chapter-20 code (V00–Y99) removed from every system's predictions, after the final runs. Not a result of the frozen configurations.

| Config | F1, frozen | F1 without external-cause codes | 95% CI | Change [95% CI] |
|---|---|---|---|---|
| s0_aci_final | 68.4 ± 0.5 | 68.5 ± 0.6 | 64.2–72.5 | +0.0 [-0.4, +0.4] |
| s1_aci_final | 62.9 ± 1.2 | 65.0 ± 1.1 | 60.5–69.4 | +2.2 [+1.1, +3.3] |
| s2_aci_final | 66.2 ± 1.2 | 69.7 ± 1.3 | 65.5–73.9 | +3.5 [+1.9, +5.2] |

Paired differences between systems, without external-cause codes (post hoc):

| A − B | ΔF1 [95% CI] | Significant |
|---|---|---|
| s0_aci_final − s1_aci_final | +3.4 [-0.8, +7.8] | no |
| s0_aci_final − s2_aci_final | -1.2 [-4.9, +2.6] | no |
| s1_aci_final − s2_aci_final | -4.7 [-7.5, -1.9] | yes |

## aci-bench, test split

Errors by type, mean per run. A false positive is an external cause, a neighbour of a gold code (same 3-character category), a status or history code (Z), or another condition.

| Config | Gold found | external cause | neighbour of a gold code | status or history (Z) | other condition | FP total | neighbour predicted | nothing in its category | FN total |
|---|---|---|---|---|---|---|---|---|---|
| s0_aci_final | 193.4 | 1.8 | 33.8 | 8.8 | 48.8 | 93.2 | 27.4 | 26.2 | 53.6 |
| s1_aci_final | 176.4 | 26.4 | 28.4 | 8.0 | 28.6 | 91.4 | 25.2 | 45.4 | 70.6 |
| s2_aci_final | 191.8 | 41.0 | 27.8 | 16.4 | 31.4 | 116.6 | 26.4 | 28.8 | 55.2 |

**Post-hoc sensitivity analysis:** every chapter-20 code (V00–Y99) removed from every system's predictions, after the final runs. Not a result of the frozen configurations.

| Config | F1, frozen | F1 without external-cause codes | 95% CI | Change [95% CI] |
|---|---|---|---|---|
| s0_aci_final | 72.5 ± 1.4 | 72.7 ± 1.4 | 67.7–77.4 | +0.2 [+0.0, +0.7] |
| s1_aci_final | 68.5 ± 1.2 | 72.2 ± 1.3 | 66.9–77.4 | +3.7 [+2.2, +5.5] |
| s2_aci_final | 69.1 ± 1.1 | 74.6 ± 1.2 | 69.0–79.8 | +5.5 [+3.5, +7.8] |

Paired differences between systems, without external-cause codes (post hoc):

| A − B | ΔF1 [95% CI] | Significant |
|---|---|---|
| s0_aci_final − s1_aci_final | +0.5 [-4.8, +6.0] | no |
| s0_aci_final − s2_aci_final | -1.8 [-6.8, +3.3] | no |
| s1_aci_final − s2_aci_final | -2.3 [-5.6, +0.9] | no |
