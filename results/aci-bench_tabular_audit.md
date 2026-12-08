# Tabular List audit

ICD-10-CM Tabular List FY2027 (`icd10cm-tabular_-2027.xml`, sha256 `d778c97a5bb9da7d71645610e277f8db3bd302befa3b08d71dd5043715a74b2a`), from https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2027/icd10cm-table-and-index-2027.zip. Counts are means per run; the gold is counted once. Most "use additional code" and "code first" notes list optional codes, so an unsatisfied note is not an error by itself.

## aci-bench, whole dataset

| Code sets | Codes | Invalid | Excludes1 pairs | Use additional code: satisfied | Code first: satisfied |
|---|---|---|---|---|---|
| gold | 438.0 | 5.0 | 0.0 | 10.0 of 410.0 | 10.0 of 116.0 |
| s0_aci_final | 491.2 | 5.8 | 3.0 | 13.2 of 427.4 | 13.0 of 139.2 |
| s1_aci_final | 443.0 | 50.6 | 2.4 | 3.6 of 338.0 | 3.2 of 96.2 |
| s2_aci_final | 509.8 | 1.4 | 3.4 | 6.6 of 416.8 | 2.4 of 96.8 |

Invalid codes, by reason, and Excludes1 pairs (code + the code its note excludes), mean per run:

| Code sets | Invalid, by reason | Excludes1 pairs |
|---|---|---|
| gold | has more specific codes 5 | — |
| s0_aci_final | has more specific codes 4.6, not in the Tabular List 1.2 | M5450+S39012A (0.8), M542+M5030 (0.6), G542+M5030 (0.4), G542+M47812 (0.4), Z720+F17290 (0.4), M542+M5010 (0.2), F17290+Z720 (0.2) |
| s1_aci_final | has more specific codes 34.6, 7th character missing 16 | M5450+S39012A (1.4), M138+M170 (0.6), M542+M503 (0.4) |
| s2_aci_final | has more specific codes 1.4 | M5450+S39012A (1.6), M542+M5030 (0.6), E1140+E13621 (0.6), R739+E1165 (0.2), E08621+E11621 (0.2), E11621+E08621 (0.2) |

Missing companion codes: a note the gold satisfies for a code the system also predicts, but the system doesn't (code + the gold's companion code), mean per run:

| System | Missing companions | Pairs |
|---|---|---|
| s0_aci_final | 1.2 | I509+I110 (0.8), N1830+E1122 (0.4) |
| s1_aci_final | 5.0 | I110+I509 (2), E11621+L97519 (1), I509+I110 (0.6), I110+I5021 (0.4), N1830+E1122 (0.4), I130+N1830 (0.2), I130+I509 (0.2), L97419+E11621 (0.2) |
| s2_aci_final | 5.0 | I110+I509 (2), E11621+L97519 (1), I509+I110 (0.8), E11621+L97419 (0.4), N1830+E1122 (0.2), N1830+I130 (0.2), I130+N1830 (0.2), I130+I509 (0.2) |

## aci-bench, test split

| Code sets | Codes | Invalid | Excludes1 pairs | Use additional code: satisfied | Code first: satisfied |
|---|---|---|---|---|---|
| gold | 247.0 | 2.0 | 0.0 | 4.0 of 273.0 | 4.0 of 42.0 |
| s0_aci_final | 286.6 | 4.8 | 1.4 | 7.6 of 267.8 | 7.2 of 66.2 |
| s1_aci_final | 267.8 | 25.0 | 1.4 | 3.2 of 218.8 | 2.8 of 42.6 |
| s2_aci_final | 308.4 | 1.4 | 2.2 | 4.8 of 264.4 | 2.4 of 39.6 |

Invalid codes, by reason, and Excludes1 pairs (code + the code its note excludes), mean per run:

| Code sets | Invalid, by reason | Excludes1 pairs |
|---|---|---|
| gold | has more specific codes 2 | — |
| s0_aci_final | has more specific codes 3.6, not in the Tabular List 1.2 | M5450+S39012A (0.8), Z720+F17290 (0.4), F17290+Z720 (0.2) |
| s1_aci_final | has more specific codes 17.6, 7th character missing 7.4 | M5450+S39012A (1.4) |
| s2_aci_final | has more specific codes 1.4 | M5450+S39012A (1.6), R739+E1165 (0.2), E08621+E11621 (0.2), E11621+E08621 (0.2) |

Missing companion codes: a note the gold satisfies for a code the system also predicts, but the system doesn't (code + the gold's companion code), mean per run:

| System | Missing companions | Pairs |
|---|---|---|
| s0_aci_final | 0.4 | N1830+E1122 (0.4) |
| s1_aci_final | 0.8 | N1830+E1122 (0.4), I130+N1830 (0.2), I130+I509 (0.2) |
| s2_aci_final | 0.8 | N1830+E1122 (0.2), N1830+I130 (0.2), I130+N1830 (0.2), I130+I509 (0.2) |
