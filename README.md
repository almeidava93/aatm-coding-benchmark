# aatm coding benchmark

This study evaluates [aatm](https://github.com/precisiondata/aatm) on document-level medical coding, using the public benchmarks from *Symphony for Medical Coding* (Edin, Motzfeldt, Flachs & Maaløe, 2026, [arXiv:2603.29709](https://arxiv.org/abs/2603.29709)).

The question: **given a whole clinical note, how well do aatm pipelines assign the right set of ICD-10-CM codes, at what cost, and how do they compare with the systems reported in that paper?**

This README is the study's report. It covers the methods (§1–§6), the results (§7), the comparison with the paper (§8), and what the results mean (§9). The tables in §7 come from the files in [`results/`](results/), and the tuning record is in [`docs/tuning_log.md`](docs/tuning_log.md).

> **Status (2026-12-08): complete on ACI-BENCH.** MDACE was prepared but not evaluated. Its data, inpatient definitions, procedure coding and span metrics are built and tested (§2.2, §5.1, §6.3), but no system was run on it. MIMIC-III text may only go to an LLM endpoint that keeps no data (§2.4). The study's endpoint, the OpenAI API, keeps data, and no endpoint without retention was available for GPT-5.4. Running MDACE with another model would not compare with the ACI-BENCH results.

## Summary of findings

Three systems were run on ACI-BENCH (207 outpatient notes), all with GPT-5.4. Each was tuned on 20 train notes, selected on validation, frozen, and run 5 times.
- **S0:** the model alone.
- **S1:** extraction, then embedding retrieval, then one choice per mention.
- **S2:** extraction, then aatm's coding agent.

1. **On the test split (120 notes), the three tuned systems are level.** Micro-F1 is S0 72.5, S2 69.1 and S1 68.5. No paired difference is significant: S0 − S2 = +3.4 [−1.7, +8.7].
2. **The model alone is the cheapest by far.** S0 costs $0.005 per note, S1 $0.021 and S2 $0.055. The agent costs about 11 times as much as S0, for no measurable gain on this dataset.
3. **Prompt tuning matters more than the choice of pipeline.** Tuning raised S0 by 13.1 F1 on test (59.4 → 72.5). That is far more than any difference between the tuned systems. Almost all of the gain is precision: the untuned prompt codes conditions the visit didn't address.
4. **Untuned S0 reproduces the paper's GPT-5.4 baseline.** On the whole dataset it scores 56.5 F1, against the paper's 54.0, with the same profile of high recall and low precision. Tuned, the same model scores 68.4, and S2 scores 66.2. Both are above the paper's Symphony (64.1). This comparison is indicative: the paper's numbers are quoted, not re-run, and our whole-dataset scores include the notes the systems were tuned on.
5. **The gold labels follow different conventions by split.** External causes of injury (ICD-10-CM chapter 20) are coded in every train injury note and in no validation or test injury note. Tuning on train taught S1 and S2 to code them, which costs S2 about 41 false positives per test run. Removing them post hoc raises S2 to 74.6 and S1 to 72.2, but the systems still don't differ significantly.
6. **Most of S2's errors are not retrieval errors.** In a sample of 50 test errors:
   - 42% are gold conventions where S2's code is defensible;
   - 36% are extraction errors (history or uncertain conditions coded, encounter codes missed);
   - only 1 is a retrieval miss.
7. **The agent produces valid codes; the one-shot pipeline doesn't.** Per run on the whole dataset, S1 outputs 50.6 codes that aren't valid (categories, or injury codes missing the 7th character), S0 5.8 and S2 1.4.

---

## 1. Scope

| | In scope | Out of scope |
|---|---|---|
| Task | Assign a set of codes to each document | Coding each mention without scoring the document; ranking codes |
| Code systems | ICD-10-CM (diagnoses); ICD-10-PCS (procedures, MDACE only, not evaluated) | CPT, NHS ICD-10 |
| Setting | **Full-code**: any valid code in the vocabulary can be predicted (Symphony paper, Tables 3 and 6) | Restricted-code setting (Table 2): see §10 |
| Datasets | ACI-BENCH (evaluated); MDACE (prepared, not evaluated: see Status) | NEURO, ED, AMB (proprietary) |

**Primary endpoint:** micro-F1 (×100) for ICD-10-CM on the ACI-BENCH test split. The same metric on the whole dataset is reported for comparison with published results (§5.1).
**Secondary endpoints:** cost and latency per document; the effect of tuning (§5.1, S0 only). Planned but not evaluated: ICD-10-PCS micro-F1 and evidence-span quality on MDACE.

---

## 2. Datasets

### 2.1 ACI-BENCH with ICD-10-CM labels

- **Notes:** [wyim/aci-bench](https://github.com/wyim/aci-bench). These are simulated doctor–patient outpatient dialogues with clinical notes.
- **Labels:** [amazon-science/toward-clinical-coding-verification-adaptation](https://github.com/amazon-science/toward-clinical-coding-verification-adaptation) (Yuan et al., EMNLP 2025 Industry). Professional coders annotated each note twice and resolved disagreements. Licensed CC BY-NC 4.0.
- **Assembly:** run `merge_aci_annotations.py` from the labels repo against `aci-bench/data/challenge_data`. It produces `train.jsonl` (67 notes), `valid.jsonl` (20) and `test.jsonl` (120), which go in `data/processed/aci-bench/`.
- **Input text:** the clinical note. The dialogue is not used, matching the paper's note-based setting.

### 2.2 MDACE (prepared, not evaluated)

- **Labels and evidence spans:** [solventum-oss/MDACE](https://github.com/solventum-oss/MDACE). This is the repo formerly at `3mcloud/MDACE`, which the paper cites. We use `data/Inpatient/ICD-10/1.0` (302 charts) and the official splits in `splits/Inpatient/MDace-ev-{train,val,test}.csv`.
- **Notes:** MIMIC-III v1.4 `NOTEEVENTS.csv` from [PhysioNet](https://physionet.org/content/mimiciii/). It requires a credentialed account and the signed data use agreement.
- **Assembly:** `python -m aatm_coding_benchmark.data.mdace` reads `data/raw/mdace/` and `data/raw/mimic-iii/NOTEEVENTS.csv.gz` and writes `data/processed/mdace/{train,val,test}.jsonl`. It does what MDACE's `inject-note-text.py` does, matching each note by `ROW_ID`, without rewriting the MDACE files. Following the Symphony paper, it then **concatenates all annotated notes of an encounter into one document**:
  - in chart order: by `CHARTTIME`, or for notes with a date and no time (such as discharge summaries) at the end of their `CHARTDATE`, then by `ROW_ID`;
  - each note under a header line `=== <category> (<description>) ===`;
  - with evidence offsets moved into the concatenated text.
- **Prepared data:** it matches Table 1 exactly (§2.3). 183 of the 302 encounters have a single annotated note; the largest has 8. The median document is about 14,000 characters, and the longest about 79,000.

### 2.3 Sizes, checked against the paper

The prepared data had to reproduce Table 1 of the paper before any model was run. Both datasets do. The paper's code counts match **all splits combined** and no single split.

| Dataset | Split | Documents | Unique ICD-10-CM | Unique ICD-10-PCS |
|---|---|---|---|---|
| ACI-BENCH | train | 67 | 112 | — |
| | valid | 20 | 31 | — |
| | test | 120 | 132 | — |
| | **all** | **207** | **225** | — |
| MDACE | train | 181 | 684 | 87 |
| | val | 60 | 296 | 31 |
| | test | 61 | 320 | 43 |
| | **all** | **302** | **904** | **118** |

The paper never says which split it evaluated on. Three things indicate that it evaluated on the **whole datasets**: the exact match with the whole datasets, the Table 1 caption ("across all splits"), and the fact that Symphony is not trained.

The MDACE ICD-10 files also contain 2 ICD-9-CM annotations (`E860`, `E861`). Loaders filter annotations by `code_system`, keeping only `ICD-10-CM` and `ICD-10-PCS`.

### 2.4 Data handling

- Raw and prepared data live under `data/`, which is **never committed**. MIMIC-III notes must not be redistributed under the PhysioNet data use agreement. Only scripts, configs, label-free manifests and aggregate results are versioned.
- **MDACE text may only be sent to LLM endpoints allowed by the PhysioNet responsible-use policy for MIMIC**: deployments that don't retain data (e.g. Azure OpenAI, AWS Bedrock, Google Vertex AI) or local models. The OpenAI API used here is not one of them, which is why MDACE was not run.

---

## 3. Label normalisation

Gold and predicted codes go through the same function before scoring:

1. Uppercase, strip whitespace, and compare codes without dots (`E11.65` → `E1165`).
2. Remove duplicates within each document, since we score sets of codes.
3. Look up each gold code in the local OMOP vocabulary (`concept.concept_code`, `vocabulary_id` in `ICD10CM` / `ICD10PCS`).

Gold codes that are missing from, or invalid in, the vocabulary release used here are **kept in the gold set**. They put a ceiling on achievable recall, and they are not removed. On ACI-BENCH, all 225 gold codes are in ICD10CM FY2027, so there are no vocabulary gaps.

The same applies to gold codes that are valid but **non-billable** in this release, meaning a more specific code exists below them. On ACI-BENCH, 5 gold codes are non-billable: `R51`, `G35`, `D05.1`, `B17.1` and `Z98.89`. A system that follows the guideline to code to the highest specificity will miss them.

### External-cause codes differ by split

On ACI-BENCH, the gold codes external causes (ICD-10-CM chapter 20, V00–Y99: how, where and during what activity an injury happened) in the train split only:

| Split | Notes with an injury code (S/T) | Of those, with an external-cause code | External-cause codes |
|---|---|---|---|
| train | 13 | 13 | 24 |
| valid | 6 | 0 | 0 |
| test | 17 | 0 | 0 |

The splits follow different conventions. Both are valid: the official guidelines make external-cause reporting voluntary unless a payer or state requires it (Section I.C.20). Yuan et al. describe the annotation only as double expert coding with arbitration. They give no guidelines and don't say whether the splits were coded alike, and Symphony doesn't mention the difference. [`docs/external_cause_examples.md`](docs/external_cause_examples.md) gives matched examples. In one, the same ankle sprain from slipping on ice is coded with three external-cause codes in train and none in test.

On the test split, every external-cause code a system outputs is a false positive. This was found after the final runs, so the frozen results are not changed. §7.7 adds a post-hoc sensitivity analysis instead. The validation gold already showed the pattern (0 of 6 injury notes), and a count of gold codes by type before the freeze would have caught it.

### Vocabulary release

| Vocabulary | Version in `.aatm/omop.db` |
|---|---|
| ICD10CM | FY2027 code descriptions |
| ICD10PCS | 2027 |
| SNOMED | 2026-02-01 International; 2026-03-01 US; 2026-04-08 UK |

The Tabular List audit (§7.6) reads the FY2027 ICD-10-CM Tabular List XML from CDC/NCHS. It is a free download, unzipped into `data/raw/icd10cm-2027/`:

| File | sha256 |
|---|---|
| [`icd10cm-table-and-index-2027.zip`](https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2027/icd10cm-table-and-index-2027.zip) (21 MB) | `99b5c2be16ff53eab861cc0be4b1dacba27f687b8ff4bc700679944355037ee0` |
| `icd10cm-tabular_-2027.xml` (extracted) | `d778c97a5bb9da7d71645610e277f8db3bd302befa3b08d71dd5043715a74b2a` |

---

## 4. Systems under test

All systems use `aatm.llm`, so prompts, models and usage accounting are handled the same way everywhere. aatm is pinned to commit [`a2346c4`](https://github.com/precisiondata/aatm/commit/a2346c43ddf3f0061b331b61e63862087fe4cbf3). That commit:
- codes to classification vocabularies ([precisiondata/aatm#121](https://github.com/precisiondata/aatm/issues/121));
- indexes every vocabulary's own names with a vocabulary filter ([precisiondata/aatm#123](https://github.com/precisiondata/aatm/issues/123));
- embeds names and queries with EmbeddingGemma's document and query prompts ([precisiondata/aatm#125](https://github.com/precisiondata/aatm/issues/125));
- lets the concept search agent take task instructions in its system prompt ([precisiondata/aatm#127](https://github.com/precisiondata/aatm/issues/127)).

| ID | System | Pipeline |
|---|---|---|
| **S0** | Direct LLM | The model reads the document and returns ICD-10-CM codes. No retrieval and no tools. This corresponds to the paper's "no tools" baselines. Predicted codes not in the vocabulary count as false positives. |
| **S1** | Retrieval pipeline | aatm extractor → embedding search among ICD-10-CM names (top 30) → one LLM call per mention chooses a candidate or none. Searches ICD-10-CM directly like S2, but without an agent: one search and one choice, with no reformulation. |
| **S2** | Agentic, direct to the classification vocabulary | aatm extractor → `AgenticCoder(..., standard=False)` with `vocabularies=["ICD10CM"]`: per mention, an agent searches with tools until it finds the code or concludes there is none. **The main system.** |

**Frozen configurations** (tag `frozen-aci-v1`; tuning in §7.1):

| System | Config | Prompt and rules | Entity definitions |
|---|---|---|---|
| S0 | [`s0_aci_final.yaml`](configs/runs/s0_aci_final.yaml) | `s0_v3d.md` | — |
| S1 | [`s1_aci_final.yaml`](configs/runs/s1_aci_final.yaml) | `s1_choose_v2.md` + `coding_rules_v2d.md`, top 30 | `diagnoses_v5.yaml` |
| S2 | [`s2_aci_final.yaml`](configs/runs/s2_aci_final.yaml) | `coding_rules_v2d.md`, 8 tool calls, top 10 | `diagnoses_v5.yaml` |

**Document-level aggregation (S1, S2):** the extractor returns mentions of diagnoses, each with an exact character span. Each mention is coded. The document's prediction is the set of distinct codes. Mentions the coder returns no code for are dropped. The span behind each code is kept as evidence (§6.3).

**Model.** Every system uses **GPT-5.4** (`openai/gpt-5.4-2026-03-05`) through the OpenAI API, the model of the paper's strongest no-tools baseline. Within S1 and S2 the same model does both extraction and coding. Holding the model fixed means the systems differ only in their pipeline.

**Generation settings.** No temperature, reasoning effort or seed is set, so the provider's defaults apply, the same for every system. The paper doesn't report its settings.

**Mentions (S1, S2).** S1 and S2 extract and code the same mentions:
- The extractor returns the encounter's diagnoses and health statuses, each with its details, and the causes of an injury. The frozen definitions (`diagnoses_v5.yaml`) do three things:
  - they code only what the assessment or plan addresses;
  - they split external causes into how, where and during what activity the injury happened;
  - they give each diagnosis a `coded_with` child, for a condition it is coded together with.
- Uncertain diagnoses are not coded (outpatient guidelines, Section IV.H).
- Each mention yields at most one code.

**Coding rules (S1, S2).** `configs/prompts/coding_rules_v2d.md` holds the ICD-10-CM rules:
- the most specific code the note supports, never a category;
- the 7th character for injury codes;
- chapter 20 for causes of injury;
- Z codes for status and history;
- combination codes, with any additional code they call for;
- no code rather than a wrong one.

S1 and S2 get this text word for word in their system prompt, so the two differ only in their pipeline. Each run manifest records the rules file, its hash and the exact system prompt. S0's prompt (`s0_v3d.md`) carries the same tuning changes, except the external-cause split (§7.1).

**S1 in detail.**
- Each mention is searched among ICD-10-CM names only: a diagnosis together with its details, a cause of injury or a health status on its own. The search returns the top 30.
- For each mention, the model sees the mention, its line of the note and the candidates. Its system prompt is S1's task (`configs/prompts/s1_choose_v2.md`) followed by the coding rules.
- It returns one code or null. A code that was not among the candidates is rejected. Non-billable codes are kept and labelled, as in S0.

**S2 in detail.**
- Each mention goes to aatm's agent as a `CodingContext`:
  - `text`: the mention;
  - `related`: its details, the condition it is coded with, or the injury a cause led to;
  - `sentence`: its line of the note;
  - `target`: the kind of code wanted, in the same words S1's model sees.
- The coding rules are the agent's `instructions`. aatm appends them to its own system prompt, under *Task instructions*.
- The agent has these tools: semantic and lexical search, code lookup, concept details, and the hierarchy. It gets aatm's default budget: up to 8 tool calls per mention and 10 results per search.
- aatm rejects a category once and lists its more specific codes.
- Every code the agent finishes with is output, whatever its confidence (high, medium or low). The confidence is kept for analysis. A code found for several mentions keeps every span and its highest confidence.

**Retriever.** S1 and S2 use the `embeddinggemma-300M` index in pgvector built by `aatm init`, which runs locally. The index must record EmbeddingGemma's prompts and the vocabulary of each name. S1 and S2 refuse an index that records neither; `aatm init` rebuilds it with *Overwrite*.

**MDACE (not run).** For ICD-10-PCS, S2 targets `ICD10PCS`, S1 searches it, and S0 returns procedures in their own field. The inpatient definitions and prompts are frozen (§5.1).

---

## 5. Experimental protocol

### 5.1 Development and test discipline

These systems are not trained, but prompts, entity definitions and settings still get tuned.

- **Tuning set:** a random sample of the `train` split, used to iterate on prompts and entity definitions: **20 of the 67 ACI-BENCH notes**.
  - It is drawn once with a fixed seed, and its document IDs are saved in [`configs/tuning_sample_aci-bench.txt`](configs/tuning_sample_aci-bench.txt).
  - The three systems got the same number of tuning rounds, and every change was applied to all three.
  - The budget was $25, raised to $50 after round 1 ([`docs/tuning_log.md`](docs/tuning_log.md)).
- **Validation set:** the whole `valid` split (20 notes). For each system, round 1 and the tuned config were run on it, and the one with the higher mean F1 was frozen. The rule was fixed before any validation score was seen. Validation was scored, but not inspected document by document, so that it did not turn into a second tuning set.
- **Test documents were never inspected or scored before the final runs.**
- **Freeze:** before the final runs, each system's configuration was frozen in a versioned config file, and the commit was tagged `frozen-aci-v1`.
- **Final runs:** each frozen configuration ran 5 times (§5.2) on the whole dataset. The results are scored on two sets of documents:
  1. **Test split (primary result):** 120 notes. No tuning decision has seen them.
  2. **Whole dataset (comparison with the paper):** 207 notes. This matches the evaluation set of the Symphony paper (§2.3). It includes the tuning and validation documents, so it is labelled as such and is not the primary result.

  A whole-dataset score clearly above the test score would suggest that tuning had inflated it. §7.3 reports the gap.
- **Budget:** each system's cost per note on the tuning sample was used to estimate the cost of the final runs, which was approved before they started.

**Tuning ablation (S0 only).** This measures how much tuning changed S0, with the same protocol as the final runs, 5 runs each. It chooses nothing, so the frozen results stand.
- **What ran:** the untuned prompt (round 0) and round 1 on the test split, and the untuned prompt on the train and validation splits too.
- **Whole-dataset score:** the untuned runs are pooled run by run (`aatm_coding_benchmark.pooled`) and compared with the Symphony paper's GPT-5.4 baseline.
- **Tags:** the configs were tagged `ablation-aci-untuned-v1` and `-v2` before the runs.
- **Not run:** the ablation for S1 and S2.

**MDACE: no tuning** (decided, then not run: see Status). The systems would not be tuned on MDACE. That tests them on a new setting without per-dataset adjustment, and keeps MIMIC text out of the development loop.
- **Definitions without tuning.** MDACE charts are inpatient, so they need their own definitions and rules: an uncertain diagnosis at discharge, for example, is coded as if established.
  - They were written once from the ICD-10-CM inpatient guidelines (Sections I–III) and the ICD-10-PCS guidelines, carrying over the system designs chosen on ACI-BENCH.
  - They were frozen on 2026-12-08 without looking at the MDACE gold: `configs/definitions/mdace_inpatient_v1.yaml`, `configs/prompts/coding_rules_inpatient_v1.md`, `configs/prompts/s0_mdace_v1.md` and `configs/prompts/s1_choose_inpatient_v1.md`.
- **Plan:**
  - a smoke test reading only failures and cost;
  - then 5 final runs on all 302 encounters. The whole dataset would be the primary MDACE result, with the official test split (61 encounters) alongside.

  A tuning sample of 30 train encounters was drawn ([`configs/tuning_sample_mdace.txt`](configs/tuning_sample_mdace.txt)) but not used.

### 5.2 Repeated runs

- Every configuration is run **5 times**. Results are reported as mean ± SD, as in the paper.
- **Result caching is off.** Systems refuse aatm's `CachedCoder`. Otherwise repeats 2–5 would reuse repeat 1's results and the SD would be meaningless.

### 5.3 What is logged per document and run

- predicted codes with their evidence spans, confidence score and rationale
- the agent trace (searches and tool calls)
- tokens, LLM calls, wall-clock seconds, and estimated cost
- errors (`CodedText.error`, provider failures). **A document that fails still counts:** it is scored as an empty prediction. No document failed in the final runs.

### 5.4 Run manifest

Every run writes a manifest with:
- the git commit of this repo
- the aatm commit
- the vocabulary versions (§3)
- SHA-256 hashes of the prepared datasets
- the full config (models, settings, prompts, entity definitions)
- the date

The manifests of the final and ablation runs are in [`results/manifests/`](results/manifests/).

---

## 6. Metrics

### 6.1 Primary: micro precision, recall and F1

Let $G_d$ be the gold code set and $P_d$ the predicted code set for document $d$. The sums below run over all documents $d$:

$$
P = \frac{\sum_d |P_d \cap G_d|}{\sum_d |P_d|}, \qquad
R = \frac{\sum_d |P_d \cap G_d|}{\sum_d |G_d|}, \qquad
F_1 = \frac{2PR}{P + R}
$$

All values are reported ×100. Matching uses exact codes after normalisation (§3).

### 6.2 Secondary metrics

- **Macro-F1** over codes present in the gold set, for sensitivity to rare codes.
- **Category-level micro-F1**, where codes are truncated to their 3-character category (e.g. `E11`). This separates "wrong disease" errors from "right disease, wrong level of detail" errors.
- **Cost and efficiency:** mean LLM calls, tokens, cost (USD) and latency per document. Costs use OpenAI's standard-tier prices ($2.50 per million input tokens, $15.00 per million output). Cached input is not distinguished, so costs are slight overestimates.

### 6.3 Evidence spans (MDACE: built, not evaluated)

For correctly predicted codes, the predicted evidence spans are compared with MDACE's gold evidence spans, using the measures the paper reports (its Table 7). The paper doesn't define them, so they were defined here before any MDACE run (`aatm_coding_benchmark.spans`):

- **Unit:** a correctly predicted code of a document, in the prediction and the gold of the same code system. Diagnoses and procedures are scored separately.
- **Coverage:** the share of correctly predicted codes with at least one predicted span.
- The other measures are over the codes that have a span:
  - **Span IoU:** the best intersection over union, in characters, of any predicted span with any gold span. MDACE often annotates a code at several places and doesn't annotate every mention, so a system needs to point at only one of them.
  - **Hit rate:** the share of these codes whose span IoU is > 0 (any overlap) and > 0.5.
  - **Character-level F1:** per code, the precision and recall of the characters its predicted spans cover against the characters all its gold spans cover.
- Span IoU and character F1 are averaged over codes, and every value is reported ×100, as mean ± SD over runs. ROUGE-L, which the paper also reports, is not computed.

### 6.4 Uncertainty and comparisons

- **95% confidence intervals:** non-parametric bootstrap over documents (10,000 resamples), computed on each run and pooled across the 5 repeats.
- **System comparisons:** paired bootstrap on the same documents. A difference is called significant only when the 95% interval of the paired difference excludes 0.
- **The paper's numbers are quoted, not re-run.** Comparisons with them are indicative only (§8).

---

## 7. Results

All scores are micro-F1 ×100, mean ± SD over 5 runs, unless stated. Square brackets are 95% intervals of a paired difference.

### 7.1 Tuning (20 train notes)

Details and per-note error notes are in [`docs/tuning_log.md`](docs/tuning_log.md). Each round ran every candidate 5 times on the tuning sample.

| Round | Change | S0 | S1 | S2 |
|---|---|---|---|---|
| 0 | Baseline (`s0_v1`, `diagnoses_v1`, `coding_rules_v1`) | 47.4 ± 2.7 | 44.3 ± 3.0 | 49.0 ± 2.4 |
| 1 | Code only what the assessment or plan addresses | 56.3 ± 0.6 | 51.9 ± 1.4 | 59.4 ± 1.8 |
| 2–3 | Combination codes (all); external causes split into how, where and activity (S1, S2) | **58.0 ± 1.5** | **54.3 ± 2.2** | **62.0 ± 1.8** |

- **Round 0** showed that over-coding was the main error of all three systems: about 2 false positives per note, most of them conditions only mentioned in the history, review of systems or exam. The gold codes what the encounter assessed and planned.
- **Round 1** fixed that, and was the only significant change: +8.9 (S0), +7.6 (S1) and +10.4 (S2) F1 over round 0, all with paired intervals excluding 0. Precision rose by 12–15 points and recall held.
- **Round 2** tested one change per arm. On 20 notes no arm moved F1 significantly, so arms were judged by whether they fixed their target errors in most runs without new recurring false positives.
  - **2B**, Alphabetic Index defaults, was dropped.
  - **2D**, combination codes such as I11.0 for hypertension with heart failure, was kept for all three.
  - **2C**, external causes split into how, where and activity, was kept for S1 and S2 and dropped for S0. In S0 it made the model code place and activity for every injury: external-cause false positives went from 1 to 56 over 5 runs.
- **Round 3** combined the kept arms for S1 and S2.

Tuning cost about $41 of the $50 budget.

### 7.2 Validation selection (20 valid notes)

| System | Round 1 | Tuned | Tuned − round 1 |
|---|---|---|---|
| S0 | 69.5 ± 3.6 | **73.5 ± 2.5** | +4.0 [−1.4, +10.0] |
| S1 | 62.0 ± 4.5 | **64.2 ± 1.9** | +2.2 [−5.3, +9.4] |
| S2 | 66.5 ± 1.5 | **69.0 ± 2.9** | +2.5 [−2.0, +7.9] |

The tuned config scored higher for every system, so it was frozen for all three. No gain is significant on 20 notes, but all three point the same way as on the tuning sample. The ranking changed: S2 led on the tuning sample (S2 − S0 = +4.0) and S0 led on validation (S0 − S2 = +4.5), neither significantly. Validation cost $14.10.

### 7.3 Final results

**Test split (120 notes): the primary result** ([`results/aci-bench_final.md`](results/aci-bench_final.md))

| System | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 |
|---|---|---|---|---|---|---|
| S0 | 67.5 ± 1.6 | 78.3 ± 1.2 | **72.5 ± 1.4** | 67.4–77.2 | 83.9 ± 1.1 | 68.1 ± 1.3 |
| S1 | 65.9 ± 1.6 | 71.4 ± 1.1 | 68.5 ± 1.2 | 63.3–73.6 | 78.8 ± 0.6 | 64.8 ± 2.3 |
| S2 | 62.2 ± 0.9 | 77.7 ± 1.7 | 69.1 ± 1.1 | 63.5–74.3 | 78.9 ± 0.4 | 68.1 ± 2.5 |

| A − B | ΔF1 [95% CI] | Significant |
|---|---|---|
| S0 − S1 | +4.0 [−1.4, +9.4] | no |
| S0 − S2 | +3.4 [−1.7, +8.7] | no |
| S1 − S2 | −0.5 [−3.7, +2.6] | no |

**Whole dataset (207 notes): for comparison with the paper**

| System | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 |
|---|---|---|---|---|---|---|
| S0 | 64.7 ± 0.6 | 72.6 ± 0.7 | **68.4 ± 0.5** | 64.3–72.4 | 79.7 ± 0.3 | 57.1 ± 1.2 |
| S1 | 62.5 ± 1.5 | 63.2 ± 0.9 | 62.9 ± 1.2 | 58.5–67.2 | 75.8 ± 0.6 | 52.1 ± 1.4 |
| S2 | 61.6 ± 1.0 | 71.6 ± 1.5 | 66.2 ± 1.2 | 62.1–70.2 | 76.6 ± 0.6 | 59.0 ± 1.6 |

| A − B | ΔF1 [95% CI] | Significant |
|---|---|---|
| S0 − S1 | +5.6 [+1.2, +9.9] | yes |
| S0 − S2 | +2.2 [−1.6, +6.2] | no |
| S1 − S2 | −3.3 [−6.2, −0.5] | yes |

**Whole dataset against test.** Every system scores *lower* on the whole dataset than on test: S0 by 4.0, S1 by 5.6, S2 by 2.8. So tuning has not inflated the whole-dataset scores; the 87 train and validation notes are harder for these systems. One likely reason is the train split's external-cause codes, which S0 doesn't code and S1 and S2 code only in part.

**Cost and speed** (per note, whole dataset, mean over runs; no document failed):

| System | LLM calls | Input tokens | Output tokens | Cost (USD) | Seconds |
|---|---|---|---|---|---|
| S0 | 1.0 | 1,256 | 119 | 0.0049 | 2.7 |
| S1 | 3.6 | 6,262 | 329 | 0.0206 | 5.6 |
| S2 | 8.0 | 16,904 | 869 | 0.0553 | 13.8 |

The final runs cost $83.62: S0 $5.09, S1 $21.30, S2 $57.23. With tuning and validation, the study cost about $139, plus $7.41 for the ablation.

### 7.4 The effect of tuning (S0 ablation)

[`results/aci-bench_ablation_s0.md`](results/aci-bench_ablation_s0.md). The same S0 in three versions, 5 runs each on the 120 test notes:

| S0 prompt | P | R | F1 | F1 95% CI |
|---|---|---|---|---|
| Untuned (round 0, `s0_v1.md`) | 48.5 ± 1.2 | 76.6 ± 1.0 | 59.4 ± 1.2 | 53.8–64.8 |
| Round 1 (`s0_v2.md`) | 63.9 ± 0.8 | 75.5 ± 0.2 | 69.2 ± 0.5 | 63.9–74.3 |
| Tuned (frozen, `s0_v3d.md`) | 67.5 ± 1.6 | 78.3 ± 1.2 | 72.5 ± 1.4 | 67.4–77.2 |

- Tuned − untuned: **+13.1 [+10.1, +16.3]**. Round 1 gives +9.8 [+6.6, +13.1] of it, and round 2 a further +3.3 [+1.3, +5.5]. All three steps are significant.
- The gain is precision: 48.5 → 67.5, with recall about the same (76.6 → 78.3).

**Whole dataset.** Untuned S0 also ran on the train and validation notes, and the runs were pooled into 5 runs on all 207 notes:

| S0, whole dataset | P | R | F1 | F1 95% CI |
|---|---|---|---|---|
| Untuned | 46.7 ± 0.8 | 71.6 ± 0.2 | 56.5 ± 0.7 | 52.4–60.5 |
| Tuned (frozen) | 64.7 ± 0.6 | 72.6 ± 0.7 | 68.4 ± 0.5 | 64.3–72.4 |
| *Paper: GPT-5.4, no tools* | *42.5 ± 1.2* | *74.2 ± 1.8* | *54.0 ± 1.4* | |

Tuned − untuned on the whole dataset: +11.9 [+9.7, +14.1].

### 7.5 Errors by type

[`results/aci-bench_error_analysis.md`](results/aci-bench_error_analysis.md) (`aatm_coding_benchmark.analysis`). Each false positive is classed as an external cause, a neighbour of a gold code (same 3-character category), a status or history code (Z), or another condition. Test split, mean per run:

| System | Gold found | FP: external cause | FP: neighbour of gold | FP: Z code | FP: other condition | FP total | FN: neighbour predicted | FN: nothing in category | FN total |
|---|---|---|---|---|---|---|---|---|---|
| S0 | 193.4 | 1.8 | 33.8 | 8.8 | 48.8 | 93.2 | 27.4 | 26.2 | 53.6 |
| S1 | 176.4 | 26.4 | 28.4 | 8.0 | 28.6 | 91.4 | 25.2 | 45.4 | 70.6 |
| S2 | 191.8 | 41.0 | 27.8 | 16.4 | 31.4 | 116.6 | 26.4 | 28.8 | 55.2 |

The test gold has 247 codes.
- **S0** has the most "other condition" false positives: it codes conditions no gold code is near.
- **S2** has the most external-cause and Z-code false positives.
- **S1** misses most: 45.4 gold codes per run with nothing predicted in their category, against 26.2 for S0 and 28.8 for S2.

A quarter to a third of each system's false positives are neighbours of a gold code: the right disease at the wrong level of detail. They are the gap between category F1 and F1 in §7.3.

### 7.6 Tabular List audit

[`results/aci-bench_tabular_audit.md`](results/aci-bench_tabular_audit.md) (`aatm_coding_benchmark.tabular`). Every code set, the gold included, was checked against the FY2027 ICD-10-CM Tabular List. Whole dataset, mean per run:

| Code sets | Codes | Invalid | Of which: category with more specific codes | Of which: 7th character missing | Excludes1 pairs | Missing companion codes |
|---|---|---|---|---|---|---|
| gold | 438.0 | 5.0 | 5 | 0 | 0.0 | — |
| S0 | 491.2 | 5.8 | 4.6 | 0 | 3.0 | 1.2 |
| S1 | 443.0 | 50.6 | 34.6 | 16 | 2.4 | 5.0 |
| S2 | 509.8 | 1.4 | 1.4 | 0 | 3.4 | 5.0 |

S0's other 1.2 invalid codes per run are not in the Tabular List at all.

- **Validity.** S1's model often chooses a category from its candidates, or an injury code without its 7th character. S2's agent rarely does, because aatm rejects categories and points to the codes below them. S0 rarely does either.
- **Excludes1 pairs.** The gold has none, and each system has 2–3 per run. The most common is low back pain coded with a lumbar sprain (M54.50 + S39.012A).
- **Missing companion codes.** These are "use additional code" or "code first" notes that the gold satisfies for a code the system also predicts, where the system leaves out the companion.
  - Examples: I11.0 without its heart-failure code I50.9, and E11.621 without the ulcer code L97.519.
  - S1 and S2 miss 5.0 per run, and S0 1.2.
  - Each mention yields one code, so a companion code needs its own mention ([precisiondata/aatm#129](https://github.com/precisiondata/aatm/issues/129)).

### 7.7 External causes: post-hoc sensitivity analysis

Every chapter-20 code (V00–Y99) was removed from every system's predictions after the final runs. This is not a result of the frozen configurations (§3).

| System | Test: frozen | Test: without external causes | Change | Whole dataset: frozen | Whole dataset: without |
|---|---|---|---|---|---|
| S0 | 72.5 ± 1.4 | 72.7 ± 1.4 | +0.2 [+0.0, +0.7] | 68.4 ± 0.5 | 68.5 ± 0.6 |
| S1 | 68.5 ± 1.2 | 72.2 ± 1.3 | +3.7 [+2.2, +5.5] | 62.9 ± 1.2 | 65.0 ± 1.1 |
| S2 | 69.1 ± 1.1 | **74.6 ± 1.2** | +5.5 [+3.5, +7.8] | 66.2 ± 1.2 | **69.7 ± 1.3** |

Without external causes, S2 has the highest point estimate on both sets.
- **Test:** no difference between systems is significant. S2 − S0 = +1.8 [−3.3, +6.8] and S0 − S1 = +0.5 [−4.8, +6.0].
- **Whole dataset:** S2 beats S1 (+4.7 [+1.9, +7.5]) and doesn't differ from S0 (S2 − S0 = +1.2 [−2.6, +4.9]).

### 7.8 Error sample

[`results/aci-bench_error_sample.md`](results/aci-bench_error_sample.md) (`aatm_coding_benchmark.error_sample`). 50 of S2's 168 errors in one test run (run 5, drawn with seed 20261208) were labelled with one cause each. Claude drafted the labels and the author reviewed them.

| Cause | FP | FN | Total | Share |
|---|---:|---:|---:|---:|
| Extraction: the condition was extracted wrongly, or not at all | 11 | 7 | 18 | 36% |
| Retrieval miss: the gold code never appeared among the candidates | 0 | 1 | 1 | 2% |
| Selection error: the gold code was a candidate, another was chosen | 2 | 5 | 7 | 14% |
| Specificity error: right category, wrong subcode | 2 | 1 | 3 | 6% |
| Questionable gold: external cause | 11 | 0 | 11 | 22% |
| Questionable gold: other | 6 | 4 | 10 | 20% |
| Vocabulary gap | 0 | 0 | 0 | 0% |
| **All** | 32 | 18 | 50 | 100% |

- **Gold conventions explain 42% of the sample.** Half are external causes. The other ten are mostly cases where S2's code has more support in the note than the gold's:
  - a more specific lung-cancer site (C34.12 against C34.90);
  - a ureteral stone rather than a kidney stone (N20.1 against N20.0);
  - diabetes with neuropathy or retinopathy that the gold leaves out (E11.40, E11.319);
  - a gold code that isn't billable in FY2027 (Z98.89).
- **Extraction is the largest cause of S2's own errors** (18 of 29).
  - Most are false positives: history, status and review-of-systems items coded as current conditions.
  - Next come uncertain diagnoses coded as confirmed, where the gold codes the symptom.
  - The false negatives include encounter codes (Z00.00, Z09), which no entity type covers.
- **Retrieval is rarely the problem.** Only one false negative is a retrieval miss. In five of the seven selection errors, all false negatives, the gold code was among the agent's search results and it chose another, often a less specific one.

### 7.9 MDACE

MDACE was not run (see Status). What is ready:
- the prepared data, checked against the paper (§2.2, §2.3);
- the frozen inpatient definitions and prompts (§5.1);
- procedure coding in all three systems;
- the span metrics (§6.3).

All of it is covered by tests.

---

## 8. Comparison with the Symphony paper

Full-code results from Table 3 of the paper (micro R / P / F1 ×100, mean ± SD over 5 runs), next to ours on the whole dataset:

| System | R | P | F1 |
|---|---|---|---|
| *Paper:* GPT-5.4, no tools | 74.2 ± 1.8 | 42.5 ± 1.2 | 54.0 ± 1.4 |
| *Paper:* Claude Opus 4.6, with tools | 60.3 | 58.1 | 59.0 ± 6.1 |
| *Paper:* Symphony | 75.0 ± 1.2 | 56.0 ± 2.0 | 64.1 ± 1.7 |
| S0, untuned (ablation) | 71.6 ± 0.2 | 46.7 ± 0.8 | 56.5 ± 0.7 |
| S0, tuned | 72.6 ± 0.7 | 64.7 ± 0.6 | 68.4 ± 0.5 |
| S1, tuned | 63.2 ± 0.9 | 62.5 ± 1.5 | 62.9 ± 1.2 |
| S2, tuned | 71.6 ± 1.5 | 61.6 ± 1.0 | 66.2 ± 1.2 |

The paper's MDACE rows (GPT-5.4 52.1, Gemini 3.1 Pro with tools 52.3, Symphony 55.0) have no counterpart here.

Our results can't be compared with these one-to-one:

- The paper does not publish prompts, generation settings, tool definitions or the exact ACI-BENCH subset.
- The paper does not say which split it evaluated on. Our conclusion that it used the whole dataset rests on the match with Table 1 (§2.3).
- Our tuned systems were tuned on 20 of these 207 notes and selected on 20 more. As far as the paper says, its systems were not tuned on ACI-BENCH. Our test-split scores are free of this, but the paper has no test-split scores to compare them with.
- Vocabulary releases may differ (§3).
- In the paper's restricted-code results (Table 2), most baseline numbers were copied from other papers, which may have used their own test splits.

---

## 9. Discussion

### 9.1 What the results show

**A tuned prompt to the model alone matches the pipelines on ACI-BENCH.**
- On the test split, S0 (72.5), S2 (69.1) and S1 (68.5) don't differ significantly, and S0 has the highest point estimate.
- On the whole dataset, S0 and S2 both beat S1, and don't differ from each other.
- S0 gets there with one LLM call per note. It is about 11 times cheaper and 5 times faster than S2.

That fits the dataset. ACI-BENCH notes are short outpatient notes, about 1,260 input tokens for S0, with about two gold codes each (247 codes in 120 test notes). Most of the codes are common: hypertension, diabetes, joint pain, sprains. GPT-5.4 knows them without looking them up, and S0 outputs few invalid codes (5.8 per run, §7.6).

Vocabulary search should help most with rare or very specific codes that the model doesn't recall. ACI-BENCH has few of them, and the error sample found only one retrieval miss.

**What decides the score is which conditions to code, not how to find their codes.** Three results point this way:
- **Tuning:** round 1's one rule, code only what the assessment or plan addresses, gained 8–10 F1 in every system. Nothing after it changed F1 significantly.
- **The ablation:** the untuned S0 has the same recall as the tuned one and 19 points less precision.
- **The error sample:** S2's own errors are mostly extraction (conditions wrongly included or left out), and the gold's conventions account for almost as many errors again.

For aatm, the lever on this dataset is the extraction step and its entity definitions, more than the agent's search.

**The agent's value over the one-shot pipeline is validity and recall.** S2 outputs valid codes (1.4 invalid per run, against S1's 50.6) and finds more gold codes (recall 77.7 against 71.4 on test). On the whole dataset S2 beats S1 by 3.3 F1, significantly, so aatm's category rejection does its job. S2 still falls short in two ways:
- it often chooses a less specific code among results that contain the right one (§7.8);
- it codes one code per mention, which loses companion codes (§7.6).

**Benchmark labels shape the ranking.** The external-cause convention alone moves S2 by 5.5 F1 and S1 by 3.7 on test, more than any difference between systems. It happened because tuning on train rewarded external causes that validation and test never code. A system's score on ACI-BENCH therefore depends partly on whether it happens to share each split's annotation choices.

42% of the sampled S2 errors are such choices. Some are arguably errors in the gold: a non-billable code, or a less specific code where the note supports a specific one. Small differences on this benchmark, ours or the paper's, should be read with that in mind.

**The paper's baseline is a prompting baseline.** Untuned S0 reproduces the paper's GPT-5.4 no-tools score (56.5 against 54.0) and its error profile, high recall and low precision. Tuning that prompt on 20 notes gained 11.9 F1 on the whole dataset and 13.1 on test. That is more than Symphony's 10.1 over the same baseline.

This doesn't show that Symphony is no better than a tuned prompt. We didn't run Symphony, and its numbers come without tuning on ACI-BENCH. It shows that an untuned single prompt is a weak reference point. A fair comparison of coding systems needs the baseline's prompt tuned with the same effort.

### 9.2 Limitations

- **Sample size.** 120 test notes give 95% intervals of about ±5 F1, both per system and for paired differences. Differences of 3–4 F1 between systems can't be resolved.
- **One model, default settings.** Every system uses GPT-5.4 with the provider's defaults. Another model, or another reasoning effort, may rank the pipelines differently. A weaker model that recalls fewer codes may need retrieval more.
- **One dataset of simulated outpatient notes.** ACI-BENCH notes are short and come from simulated visits. Inpatient documents, such as MDACE's (median about 14,000 characters), have more codes per document and rarer codes, where retrieval may matter more. MDACE was prepared but not run.
- **Tuning measured for S0 only.** The ablation shows how much tuning changed S0. On the tuning sample, S1 and S2 gained about as much from round 1 (§7.1), but their untuned test scores weren't measured.
- **Tuning on a small sample with a different label convention.**
  - 20 train notes can't show the effect of changes that target a few notes.
  - They also carried the train split's external-cause convention into S1 and S2.
  - A count of gold codes by type per split should have been part of tuning (§3).
- **The error sample** is 50 errors from one run of one system, labelled by one reviewer from Claude's drafts.
- **Possible contamination.** ACI-BENCH has been public since 2023, and its ICD-10-CM labels since 2025. GPT-5.4 may have seen them. That would affect all three systems, and S0 most directly.
- **The paper's numbers are quoted, not re-run** (§8).
- **Costs** use list prices with no discount for cached input, so they are upper bounds.

### 9.3 Conclusions

On ACI-BENCH with GPT-5.4, aatm's agentic coder (S2) reaches 69.1 F1 on the test split and 66.2 on the whole dataset. That is above every system in the Symphony paper's Table 3, with the caveats of §8. But a tuned prompt to the same model alone does as well, for a tenth of the cost.

The main levers were the decision of what to code and the benchmark's label conventions, not the code search. Whether the agent's vocabulary search pays off should be tested where the model's own recall of codes runs out: longer inpatient documents, rarer codes, or smaller models.

---

## 10. Possible extensions

- **MDACE**, with an LLM endpoint that keeps no data (§2.4). The data, definitions and metrics are ready.
- **The tuning ablation for S1 and S2**, to measure their untuned test scores.
- **Restricted-code setting** (paper Table 2): limit predictions to the codes that appear in each dataset's gold labels.
- **Variants of the extraction step**: compare entity definitions and extractor models, holding the coder fixed.
- **Using the dialogue** instead of the note as input on ACI-BENCH.

---

## 11. Repository layout

```
configs/
    runs/                 one YAML per system × dataset × document set
    prompts/, definitions/  prompts, coding rules and entity definitions, versioned
    tuning_sample_*.txt   committed tuning-sample IDs (§5.1)
data/                     git-ignored
    raw/, processed/      downloaded and prepared datasets
    runs/<config>/run<N>/ results.jsonl (per document) and manifest.json
    analysis/             the error-sample labelling sheet (quotes notes)
docs/
    tuning_log.md         every tuning round: its errors, cost and decision
    external_cause_examples.md  matched examples of the split conventions (§3)
results/                  aggregate tables and run manifests only
src/aatm_coding_benchmark/
    codes.py              code normalisation (§3)
    vocabulary.py         vocabulary lookups
    data/                 document model, ACI-BENCH and MDACE loaders, document selection
    sampling.py           the tuning sample
    systems/              S0–S2, and the oracle/empty sanity systems
    config.py             run configs
    runner.py, run.py     the run harness and its command line
    manifest.py           the run manifest (§5.4)
    metrics.py            micro/macro P/R/F1, category scores, bootstrap
    spans.py              evidence-span metrics (§6.3)
    report.py             the result tables of §7, from the runs
    pooled.py             pools runs across document sets (§7.4)
    analysis.py           errors by type and the sensitivity analysis (§7.5, §7.7)
    tabular.py            the Tabular List audit (§7.6)
    error_sample.py       draws and summarises the error sample (§7.8)
tests/
```

Per-document results stay under `data/`, which is git-ignored, because they contain evidence spans from the documents. Only aggregate tables go in `results/`.

## 12. Reproducing

Put `OPENAI_API_KEY` in `.env`, then install the environment:

```powershell
uv sync
```

1. Build the vocabulary database and the `embeddinggemma-300M` index with `aatm init` (ICD10CM, ICD10PCS, SNOMED; §3).
2. Prepare ACI-BENCH (§2.1) into `data/processed/aci-bench/`, and unzip the Tabular List (§3) into `data/raw/icd10cm-2027/`.
3. Check out the frozen tag and run each final config 5 times:

```powershell
git checkout frozen-aci-v1
```

```powershell
uv run python -m aatm_coding_benchmark.run configs/runs/s0_aci_final.yaml
```

Do the same for `s1_aci_final.yaml` and `s2_aci_final.yaml`.
- Options: `--runs 2 3` runs only those run numbers, `--limit N` runs a smoke test on N documents, and `--concurrency N` overrides the config's concurrency.
- An interrupted run resumes when the same command is run again.
- A run whose config, system or documents have changed is refused, instead of being mixed with the old results.

4. Build the tables:

```powershell
uv run python -m aatm_coding_benchmark.report configs/runs/s0_aci_final.yaml configs/runs/s1_aci_final.yaml configs/runs/s2_aci_final.yaml --out results/aci-bench_final.md
```

```powershell
uv run python -m aatm_coding_benchmark.analysis configs/runs/s0_aci_final.yaml configs/runs/s1_aci_final.yaml configs/runs/s2_aci_final.yaml --out results/aci-bench_error_analysis.md
```

```powershell
uv run python -m aatm_coding_benchmark.tabular configs/runs/s0_aci_final.yaml configs/runs/s1_aci_final.yaml configs/runs/s2_aci_final.yaml --out results/aci-bench_tabular_audit.md
```

5. The error sample: draw the sheet into `data/analysis/`, label it by hand, then summarise it:

```powershell
uv run python -m aatm_coding_benchmark.error_sample configs/runs/s2_aci_final.yaml
```

```powershell
uv run python -m aatm_coding_benchmark.error_sample configs/runs/s2_aci_final.yaml --summarise --out results/aci-bench_error_sample.md
```

6. The S0 ablation: run the four `s0_aci_ablation_*` configs, then pool the whole-dataset score:

```powershell
uv run python -m aatm_coding_benchmark.pooled tuned=s0_aci_final untuned=s0_aci_ablation_r0,s0_aci_ablation_r0_train,s0_aci_ablation_r0_valid
```

The final runs cost about $84 at the prices in §6.2. GPT-5.4 is not deterministic at the provider's defaults, so scores will vary, by about the SDs reported.

---

## References

- Edin, Motzfeldt, Flachs, Maaløe. *Symphony for Medical Coding: A Next-Generation Agentic System for Scalable and Explainable Medical Coding.* arXiv:2603.29709, 2026.
- Yim et al. *ACI-BENCH: a Novel Ambient Clinical Intelligence Dataset for Benchmarking Automatic Visit Note Generation.* Scientific Data, 2023.
- Yuan, Shing, Strong, Shivade. *Toward Reliable Clinical Coding with Language Models: Verification and Lightweight Adaptation.* EMNLP 2025 Industry Track.
- Cheng et al. *MDACE: MIMIC Documents Annotated with Code Evidence.* ACL 2023.
- Johnson et al. *MIMIC-III, a freely accessible critical care database.* Scientific Data, 2016.
