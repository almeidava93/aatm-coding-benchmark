# aatm coding benchmark

This study evaluates [aatm](https://github.com/precisiondata/aatm) on document-level medical coding, using the public benchmarks from *Symphony for Medical Coding* (Edin, Motzfeldt, Flachs & Maaløe, 2026, [arXiv:2603.29709](https://arxiv.org/abs/2603.29709)).

The question: **given a whole clinical note, how well do aatm pipelines assign the right set of ICD-10-CM (and ICD-10-PCS) codes, at what cost, and how do they compare with the systems reported in that paper?**

> **Status (2026-12-08): the study is complete on ACI-BENCH.** The results are in `results/`: the final runs, the error analysis, the Tabular List audit and the S0 tuning ablation. Sections marked *(planned)* describe work that was not built.
>
> **MDACE was prepared but not evaluated.** Its data, inpatient definitions, procedure coding and span metrics are built and tested (§2.2, §5.1, §6.3), but no system was run on it. MIMIC-III text may only go to an LLM endpoint that keeps no data (§2.4). The study's endpoint, the OpenAI API, keeps data, and no endpoint without retention was available for GPT-5.4. Running MDACE with another model would not compare with the ACI-BENCH results.

---

## 1. Scope

| | In scope | Out of scope |
|---|---|---|
| Task | Assign a set of codes to each document | Coding each mention without scoring the document; ranking codes |
| Code systems | ICD-10-CM (diagnoses); ICD-10-PCS (procedures, MDACE only) | CPT, NHS ICD-10 |
| Setting | **Full-code**: any valid code in the vocabulary can be predicted (Symphony paper, Tables 3 and 6) | Restricted-code setting (Table 2): optional, see §9 |
| Datasets | ACI-BENCH (evaluated); MDACE (prepared, not evaluated: see Status) | NEURO, ED, AMB (proprietary) |

**Primary endpoint:** micro-F1 (×100) for ICD-10-CM on the test split of ACI-BENCH (and of MDACE, not evaluated). The same metric on the whole datasets is reported for comparison with published results (§5.1).
**Secondary endpoints:** cost and latency per document; the effect of tuning (§5.1, S0 only). Planned but not evaluated: ICD-10-PCS micro-F1 and evidence-span quality on MDACE.

---

## 2. Datasets

### 2.1 ACI-BENCH with ICD-10-CM labels

- **Notes:** [wyim/aci-bench](https://github.com/wyim/aci-bench). These are simulated doctor–patient outpatient dialogues with clinical notes.
- **Labels:** [amazon-science/toward-clinical-coding-verification-adaptation](https://github.com/amazon-science/toward-clinical-coding-verification-adaptation) (Yuan et al., EMNLP 2025 Industry). Professional coders annotated each note twice and resolved disagreements. Licensed CC BY-NC 4.0.
- **Assembly:** run `merge_aci_annotations.py` from the labels repo against `aci-bench/data/challenge_data`. It produces `train.jsonl` (67 notes), `valid.jsonl` (20) and `test.jsonl` (120).
- **Input text:** the clinical note. The dialogue is not used, matching the paper's note-based setting.

### 2.2 MDACE (prepared, not evaluated)

- **Labels and evidence spans:** [solventum-oss/MDACE](https://github.com/solventum-oss/MDACE). This is the repo formerly at `3mcloud/MDACE`, which the paper cites. We use `data/Inpatient/ICD-10/1.0` (302 charts) and the official splits in `splits/Inpatient/MDace-ev-{train,val,test}.csv`.
- **Notes:** MIMIC-III v1.4 `NOTEEVENTS.csv` from [PhysioNet](https://physionet.org/content/mimiciii/). It requires a credentialed account and the signed data use agreement.
- **Assembly:** `python -m aatm_coding_benchmark.data.mdace` reads `data/raw/mdace/` and `data/raw/mimic-iii/NOTEEVENTS.csv.gz` and writes `data/processed/mdace/{train,val,test}.jsonl`. It does what MDACE's `inject-note-text.py` does, matching each note by `ROW_ID`, without rewriting the MDACE files. Following the Symphony paper, it then **concatenates all annotated notes of an encounter into one document**:
  - in chart order: by `CHARTTIME`, or for notes with a date and no time (such as discharge summaries) at the end of their `CHARTDATE`, then by `ROW_ID`;
  - each note under a header line `=== <category> (<description>) ===`;
  - with evidence offsets moved into the concatenated text.
- **Prepared data:** it matches Table 1 exactly (§2.3). 183 of the 302 encounters have a single annotated note; the largest has 8. The median document is about 14,000 characters, and the longest about 79,000.

### 2.3 Expected sizes (sanity check)

The prepared data must reproduce Table 1 of the paper before any model is run. We checked the released label files: the paper's code counts match **all splits combined** and no single split.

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

The paper never says which split it evaluated on. The exact match with the whole datasets, the Table 1 caption ("across all splits"), and the fact that Symphony is not trained all indicate that the paper evaluated on the **whole datasets**. Any mismatch in our prepared data is documented in `docs/data_card.md` *(planned)*.

The MDACE ICD-10 files also contain 2 ICD-9-CM annotations (`E860`, `E861`). Loaders filter annotations by `code_system`, keeping only `ICD-10-CM` and `ICD-10-PCS`.

### 2.4 Data handling

- Raw and prepared data live under `data/`, which is **never committed**. MIMIC-III notes must not be redistributed under the PhysioNet data use agreement. Only scripts, configs, label-free manifests and aggregate results are versioned.
- **MDACE text is only sent to LLM endpoints allowed by the PhysioNet responsible-use policy for MIMIC**: deployments that don't retain data (e.g. Azure OpenAI, AWS Bedrock, Google Vertex AI) or local models. Consumer APIs are used on ACI-BENCH only. As a result, the model grid may differ between the two datasets, as it does in the paper.

---

## 3. Label normalisation

Gold and predicted codes go through the same function before scoring:

1. Uppercase, strip whitespace, and compare codes without dots (`E11.65` → `E1165`).
2. Remove duplicates within each document, since we score sets of codes.
3. Look up each gold code in the local OMOP vocabulary (`concept.concept_code`, `vocabulary_id` in `ICD10CM` / `ICD10PCS`).

Gold codes that are missing from, or invalid in, the vocabulary release used here are **kept in the gold set** and reported separately as a *vocabulary coverage* rate. They put a ceiling on achievable recall, and that ceiling is stated with the results. They are not removed.

The same applies to gold codes that are valid but **non-billable** in this release, meaning a more specific code exists below them. On ACI-BENCH, all 225 gold codes are valid in ICD10CM FY2027, but 5 are non-billable: `R51`, `G35`, `D05.1`, `B17.1` and `Z98.89`. A system that follows the guideline to code to the highest specificity will miss them.

### External-cause codes differ by split

On ACI-BENCH, the gold codes external causes (ICD-10-CM chapter 20, V00–Y99: how, where and during what activity an injury happened) in the train split only:

| Split | Notes with an injury code (S/T) | Of those, with an external-cause code |
|---|---|---|
| train | 13 | 13 (24 codes) |
| valid | 6 | 0 |
| test | 17 | 0 |

The splits follow different conventions. Both are valid: the official guidelines make external-cause reporting voluntary unless a payer or state requires it (Section I.C.20). Yuan et al. describe the annotation only as double expert coding with arbitration. They give no guidelines and don't say whether the splits were coded alike, and Symphony doesn't mention the difference.

On the test split, every external-cause code a system outputs is a false positive. S1 and S2 code external causes by design (their entity definitions and the shared coding rules), and S0 rarely does. This was found after the final runs, so the frozen results are not changed. The error analysis (§7) adds a post-hoc sensitivity analysis instead: the same scores with chapter-20 codes removed from every system's output. It is labelled as post hoc. The validation split's gold already showed the pattern (0 of 6 injury notes), and a count of gold codes by type before the freeze would have caught it.

### Vocabulary release

| Vocabulary | Version in `.aatm/omop.db` |
|---|---|
| ICD10CM | FY2027 code descriptions |
| ICD10PCS | 2027 |
| SNOMED | 2026-02-01 International; 2026-03-01 US; 2026-04-08 UK |

The gold labels were assigned with older ICD-10-CM releases. Codes that were deleted or split since then account for part of the coverage gap.

The Tabular List audit (§7) reads the FY2027 ICD-10-CM Tabular List XML from CDC/NCHS. It is a free download, unzipped into `data/raw/icd10cm-2027/`:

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

For ICD-10-PCS on MDACE, S2 targets `ICD10PCS`; most of its concepts are standard in OMOP.

**Document-level aggregation (S1, S2):** the extractor returns mentions of diagnoses or procedures, each with an exact character span. Each mention is coded. The document's prediction is the set of distinct codes. Mentions the coder returns no code for are dropped. The span behind each code is kept as evidence (§6.3).

**Model.** Every system uses **GPT-5.4** through the OpenAI API, the model of the paper's strongest no-tools baseline. Within S1 and S2 the same model does both extraction and coding. Holding the model fixed means the systems differ only in their pipeline.

**Generation settings.** No temperature or reasoning effort is set, so the provider's defaults apply, the same for every system. The paper doesn't report its settings.

**Mentions (S1, S2).** S1 and S2 extract and code the same mentions:
- The extractor returns the encounter's diagnoses, each with its details and causes of injury, and its health statuses. The entity definitions are in `configs/definitions/diagnoses_v1.yaml`.
- Uncertain diagnoses are not coded (outpatient guidelines, Section IV.H).
- Each mention is coded on its own:
  - a diagnosis, with its details;
  - a cause of injury, with the injury it caused;
  - a health status.
- Each mention yields at most one code. A mention that needs several codes is only partly coded, for example a combination code that needs an additional code, or an injury's external cause, activity and place.

**Coding rules (S1, S2).** `configs/prompts/coding_rules_v1.md` holds the ICD-10-CM rules:
- the most specific code the note supports, never a category;
- the 7th character for injury codes;
- chapter 20 for causes of injury;
- Z codes for status and history;
- no code rather than a wrong one.

S1 and S2 get this text word for word, both in their system prompt, so the two differ only in their pipeline. Each run manifest records the rules file, its hash and the exact system prompt.

**S1 in detail.**
- Each mention is searched among ICD-10-CM names only: a diagnosis together with its details, a cause of injury or a health status on its own. The search returns the top 30.
- For each mention, the model sees the mention, its line of the note and the candidates. Its system prompt is S1's task (`configs/prompts/s1_choose_v2.md`) followed by the coding rules.
- It returns one code or null. A code that was not among the candidates is rejected. Non-billable codes are kept and labelled, as in S0.

**S2 in detail.**
- Each mention goes to aatm's agent as a `CodingContext`:
  - `text`: the mention;
  - `related`: its details, or the injury a cause led to;
  - `sentence`: its line of the note;
  - `target`: the kind of code wanted, in the same words S1's model sees.
- The coding rules are the agent's `instructions`. aatm appends them to its own system prompt, under *Task instructions*.
- The agent has these tools: semantic and lexical search, code lookup, concept details, and the hierarchy. It gets aatm's default budget: up to 8 tool calls per mention and 10 results per search.
- aatm rejects a category once and lists its more specific codes.
- Every code the agent finishes with is output, whatever its confidence (high, medium or low). The confidence is kept for analysis. A code found for several mentions keeps every span and its highest confidence.

**Retriever.** S1 and S2 use the `embeddinggemma-300M` index in pgvector built by `aatm init`, which runs locally. The index must record EmbeddingGemma's prompts and the vocabulary of each name. S1 and S2 refuse an index that records neither; `aatm init` rebuilds it with *Overwrite*.

The exact model ID, retriever and generation settings are recorded in each run's config.

**Budget.** Before any final run, each system runs once on the tuning sample (§5.1) to measure tokens and cost per document. The cost of the final runs is estimated from those figures and approved before they start.

---

## 5. Experimental protocol

### 5.1 Development and test discipline

These systems are not trained, but prompts, entity definitions and settings still get tuned.

- **Tuning set:** a random sample of the `train` split, used to iterate on prompts, entity definitions and settings: **20 of the 67 ACI-BENCH notes** (and 30 of the 181 MDACE encounters, drawn but not used for tuning: see *MDACE: no tuning* below). It is drawn once with a fixed seed. Its document IDs are saved in `configs/tuning_sample_<dataset>.txt`, and its size and seed are recorded in the run manifest.
- **Validation set:** the whole `val` split (20 ACI-BENCH notes, 60 MDACE encounters). Candidate configurations are compared on it to choose the one to freeze. It is scored, but not inspected document by document, so that it does not turn into a second tuning set.
- **Test documents are never inspected or scored before the final runs.**
- **Freeze:** before the final runs, each system's configuration is frozen in a versioned config file, and the commit is tagged.
- **Final runs:** each frozen configuration runs once, 5 times over (§5.2), on the whole dataset. The results are then scored on two sets of documents:
  1. **Test split (primary result):** 120 ACI-BENCH notes and 61 MDACE encounters. No tuning decision has seen these documents.
  2. **Whole dataset (comparison with other benchmarks):** 207 ACI-BENCH notes and 302 MDACE encounters. This matches the evaluation set of the Symphony paper (§2.3). It includes the tuning and validation documents, so it is labelled as such and is not the primary result.

Both numbers come from the same runs, so reporting both costs nothing extra. The gap between them is reported too. A whole-dataset score clearly above the test score (bootstrap intervals that don't overlap, §6.4) suggests that tuning has inflated it.

**MDACE: no tuning** (decided, then not run: see Status). The systems are not tuned on MDACE, which tests them on a new setting without per-dataset adjustment and keeps MIMIC text out of the development loop.
- **Definitions without tuning.** MDACE charts are inpatient, so they need their own definitions and rules: the outpatient ones of ACI-BENCH don't apply (an uncertain diagnosis at discharge, for example, is coded as if established). These are written once from the ICD-10-CM inpatient guidelines (Sections I–III) and the ICD-10-PCS guidelines. They carry over the system designs chosen on ACI-BENCH, such as combination codes. They were reviewed and frozen on 2026-12-08 (`configs/definitions/mdace_inpatient_v1.yaml`, `configs/prompts/coding_rules_inpatient_v1.md`, `configs/prompts/s0_mdace_v1.md`, and S1's task prompt `configs/prompts/s1_choose_inpatient_v1.md`), before any MDACE run and without looking at the MDACE gold, not even counts of gold codes by type. Nothing is changed after seeing MDACE output.
- **No tuning or validation runs.** The tuning sample and the `val` split are not used to choose anything.
- **A smoke test** runs each system once on a few train encounters before the final runs. Only failures, timeouts, tokens and cost are read: no scores and no per-document output. It may fix crashes, but not prompts or definitions.
- **Final runs** go on all 302 encounters, 5 times each. Since no document was used for development, **the whole dataset is the primary MDACE result**; the official test split (61 encounters) is reported alongside.
- **Comparison with ACI-BENCH.** ACI-BENCH results are tuned and MDACE results are not, so a difference between the datasets mixes the change of setting with the missing tuning.

**Tuning ablation (S0 only, #23).** This measures how much tuning changed S0, using the same protocol as the final runs, 5 runs each. It chooses nothing, so the frozen results stand.
- **What ran:** the untuned prompt (round 0) and round 1 on the test split, and the untuned prompt on the train and validation splits too.
- **Whole-dataset score:** the untuned runs are pooled run by run (`aatm_coding_benchmark.pooled`) and compared with the Symphony paper's GPT-5.4 baseline.
- **Tags:** the configs are tagged `ablation-aci-untuned-v1` and `-v2`.
- **Results:** `results/aci-bench_ablation_s0.md`.
- **Not run:** the ablation for S1 and S2.

### 5.2 Repeated runs

- Every configuration is run **5 times**. Results are reported as mean ± SD, as in the paper.
- **Result caching (`CachedCoder`) is turned off between repeats.** Otherwise repeats 2–5 would reuse repeat 1's results and the SD would be meaningless. Caching may be used during development.
- Temperature and other settings are fixed per model and logged. Where a provider accepts a seed, it is set per repeat and logged.

### 5.3 What is logged per document and run

- predicted codes with their evidence spans, confidence score and rationale
- the agent trace (searches and tool calls)
- tokens, LLM calls, tool calls, wall-clock seconds, and estimated cost
- errors (`CodedText.error`, provider failures). **A document that fails still counts:** it is scored as an empty prediction. Failure rates are reported.

### 5.4 Run manifest

Every run writes a manifest with:
- the git commit of this repo
- the aatm commit
- the vocabulary versions (§3)
- SHA-256 hashes of the prepared datasets
- the full config (models, settings, prompts, entity definitions)
- the date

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
- **Cost and efficiency:** mean tokens, cost (USD) and latency per document.
- **Vocabulary coverage** of the gold labels (§3).

### 6.3 Evidence spans (MDACE: built, not evaluated)

For correctly predicted codes, the predicted evidence spans are compared with MDACE's gold evidence spans, using the measures the paper reports (its Table 7). The paper doesn't define them, so they are defined here, before any MDACE run (`aatm_coding_benchmark.spans`):

- **Unit:** a correctly predicted code of a document, in the prediction and the gold of the same code system. Diagnoses and procedures are scored separately.
- **Coverage:** the share of correctly predicted codes with at least one predicted span.
- The other measures are over the codes that have a span. The paper's hit rates are given "among" those.
  - **Span IoU:** the best intersection over union, in characters, of any predicted span with any gold span. MDACE often annotates a code at several places and doesn't annotate every mention, so a system needs to point at only one of them.
  - **Hit rate:** the share of these codes whose span IoU is > 0 (any overlap) and > 0.5.
  - **Character-level F1:** per code, the precision and recall of the characters its predicted spans cover against the characters all its gold spans cover.
- Span IoU and character F1 are averaged over codes, and every value is reported ×100, as mean ± SD over runs.

The paper also reports ROUGE-L between the spans. It is not computed here.

### 6.4 Uncertainty and comparisons

- **95% confidence intervals:** non-parametric bootstrap over documents (10,000 resamples), computed on each run and pooled across the 5 repeats.
- **System comparisons:** paired bootstrap on the same documents. A difference is called significant only when the 95% interval of the paired difference excludes 0.
- **The paper's numbers are quoted, not re-run.** Comparisons with them are indicative only (§8).

---

## 7. Error analysis

On the test sets, sample 50 errors per dataset with a fixed seed and label each with one cause:

1. **Extraction miss:** the condition or procedure was never extracted.
2. **Retrieval miss:** the right code never appeared among the candidates.
3. **Selection error:** the right code was a candidate, but another was chosen.
4. **Specificity error:** the right category, but the wrong subcode.
5. **Questionable gold:** the prediction is defensible and the gold label is arguable.
6. **Vocabulary gap:** the gold code is missing from or invalid in the vocabulary release.

The distribution of causes is reported with examples.

Two analyses support the labels; both are rule-based and use no LLM:

- **Tabular List audit** (`aatm_coding_benchmark.tabular`). It checks every code set, the gold included, against the ICD-10-CM Tabular List (FY2027 XML from CDC/NCHS) and flags:
  - codes that have more specific codes below them;
  - a missing or disallowed 7th character;
  - Excludes1 pairs coded together;
  - "use additional code" and "code first" notes with no matching code in the set.
- **Error types and a post-hoc sensitivity analysis** (`aatm_coding_benchmark.analysis`). It counts false positives by type (external cause, Z code, neighbour of a gold code, other condition) and scores every system with its external-cause codes removed (§3), next to the frozen scores.

The sample is drawn and summarised with `aatm_coding_benchmark.error_sample`. Its labelling sheet quotes the notes, so it stays in `data/analysis/`; the counts go in `results/`.

---

## 8. Reference results and comparability

These are the full-code results from Table 3 of the Symphony paper: micro R / P / F1, ×100, mean ± SD over 5 runs.

| Dataset | System | R | P | F1 |
|---|---|---|---|---|
| ACI | GPT-5.4, no tools | 74.2 ± 1.8 | 42.5 ± 1.2 | 54.0 ± 1.4 |
| ACI | Claude Opus 4.6, with tools | 60.3 | 58.1 | 59.0 ± 6.1 |
| ACI | Symphony | 75.0 ± 1.2 | 56.0 ± 2.0 | **64.1 ± 1.7** |
| MDACE | GPT-5.4, no tools | 66.0 ± 1.9 | 43.1 ± 1.3 | 52.1 ± 1.4 |
| MDACE | Gemini 3.1 Pro, with tools | 60.0 ± 0.6 | 46.4 ± 0.4 | 52.3 ± 0.5 |
| MDACE | Symphony | 61.8 ± 1.7 | 49.6 ± 1.0 | **55.0 ± 0.2** |

Our results can't be compared with these one-to-one:

- The paper does not publish prompts, generation settings, tool definitions or the exact ACI-BENCH subset.
- Vocabulary releases differ (§3).
- MDACE was not evaluated (see Status), so the paper's MDACE rows have no counterpart here.
- The paper does not say which split it evaluated on. Our conclusion that it used the whole datasets rests on the match with Table 1 (§2.3). Our whole-dataset results are therefore the ones to compare with this table. Our primary (test-split) results are on a smaller set of documents.
- In the paper's restricted-code results (Table 2), most baseline numbers were copied from other papers, which may have used their own test splits. Those comparisons may not be on the same documents.

---

## 9. Optional extensions

- **Restricted-code setting** (paper Table 2): limit predictions to the codes that appear in each dataset's gold labels.
- **Variants of the extraction step**: compare entity definitions and extractor models, holding the coder fixed.
- **Using the dialogue** instead of the note as input on ACI-BENCH.

---

## 10. Repository layout

```
configs/
    runs/             one YAML per system × dataset × document set (frozen before test)
    tuning_sample_*.txt   committed tuning-sample IDs (§5.1)
data/                 git-ignored
    raw/, processed/  downloaded and prepared datasets
    runs/<config>/run<N>/  results.jsonl (per document) and manifest.json
docs/                 data card and decisions log (planned)
src/aatm_coding_benchmark/
    codes.py          code normalisation (§3)
    data/             document model, dataset loaders, document selection
    sampling.py       the tuning sample
    systems/          S0–S2, and the oracle/empty sanity systems
    config.py         run configs
    runner.py, run.py the run harness and its command line
    manifest.py       the run manifest (§5.4)
    metrics.py        micro/macro P/R/F1, category scores, bootstrap
    report.py         the result tables of §6 and §8, from the runs
results/              summary tables, aggregates only (planned)
tests/
```

Per-document results stay under `data/runs/`, which is git-ignored, because they contain evidence spans from the documents. Only aggregate tables go in `results/`.

Run a config with:

```powershell
uv run python -m aatm_coding_benchmark.run configs/runs/<name>.yaml
```

Options: `--runs 2 3` runs only those run numbers, `--limit N` runs a smoke test on N documents, and `--concurrency N` overrides the config's concurrency. An interrupted run resumes when the same command is run again. A run whose config, system or documents have changed is refused instead of being mixed with the old results.

## 11. Reproducing *(planned)*

```powershell
uv sync
# 1. Build the vocabulary database and index with aatm init (ICD10CM, ICD10PCS, SNOMED)
# 2. Download the datasets (§2) into data/raw/
# 3. Prepare the data and check the Table 1 sizes
# 4. Run a frozen config 5 times and summarise
```

---

## References

- Edin, Motzfeldt, Flachs, Maaløe. *Symphony for Medical Coding: A Next-Generation Agentic System for Scalable and Explainable Medical Coding.* arXiv:2603.29709, 2026.
- Yim et al. *ACI-BENCH: a Novel Ambient Clinical Intelligence Dataset for Benchmarking Automatic Visit Note Generation.* Scientific Data, 2023.
- Yuan, Shing, Strong, Shivade. *Toward Reliable Clinical Coding with Language Models: Verification and Lightweight Adaptation.* EMNLP 2025 Industry Track.
- Cheng et al. *MDACE: MIMIC Documents Annotated with Code Evidence.* ACL 2023.
- Johnson et al. *MIMIC-III, a freely accessible critical care database.* Scientific Data, 2016.
