"""Report tables from run results (README §6, §8).

``uv run python -m aatm_coding_benchmark.report configs/runs/<a>.yaml [...]``

For each config, every run under ``data/runs/<config name>/run<N>/`` is scored on:

- the config's documents (the tuning sample, a split, or the whole dataset);
- the test split too, when the config covers the whole dataset, so one set of runs
  gives both the primary (test) and the comparison (whole dataset) results, and the
  gap between them.

Each scope gets:

- micro P / R / F1, category F1 and macro-F1, as mean ± SD over runs (README §5.2);
- a bootstrap 95% CI of the mean F1 over runs (README §6.4);
- failures, LLM calls, tokens, cost and latency per document (README §5.3, §6.2);
- paired bootstrap differences in F1 between the configs scored on the same
  documents (README §6.4).

For the whole dataset, the paper's Table 3 results are shown alongside (README §8).

Diagnoses (ICD-10-CM) are the primary scores. On MDACE, procedures (ICD-10-PCS) are
scored too, as a secondary endpoint, in sections of their own (README §1), and every
section gets the evidence-span scores of its correctly predicted codes
(`aatm_coding_benchmark.spans`, README §6.3).
Options:

- ``--out results/<name>.md``: also write the tables there (aggregates only, README
  §2.4);
- ``--allow-incomplete``: report runs that have not coded every document. A missing
  document is scored as an empty prediction, so this is for a look at a run in
  progress, not for results.
"""

import argparse
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aatm_coding_benchmark.config import DocumentSet, RunConfig
from aatm_coding_benchmark.data.models import CodeSystem, Document
from aatm_coding_benchmark.data.selection import select_documents
from aatm_coding_benchmark.metrics import (
    Codes,
    Interval,
    align,
    bootstrap_f1,
    category_prf,
    macro_f1,
    micro_prf,
    paired_bootstrap_f1,
)
from aatm_coding_benchmark.runner import RUNS_DIR, RunRecord, load_records, predictions
from aatm_coding_benchmark.spans import SpanScores, correct_code_spans, span_scores

PAPER_TABLE_3: dict[str, list[tuple[str, str, str, str]]] = {
    # Symphony for Medical Coding (arXiv:2603.29709), Table 3, full codes: micro
    # R / P / F1 ×100, mean ± SD over 5 runs, as quoted in README §8.
    "aci-bench": [
        ("GPT-5.4, no tools", "74.2 ± 1.8", "42.5 ± 1.2", "54.0 ± 1.4"),
        ("Claude Opus 4.6, with tools", "60.3", "58.1", "59.0 ± 6.1"),
        ("Symphony", "75.0 ± 1.2", "56.0 ± 2.0", "64.1 ± 1.7"),
    ],
}

CODE_SYSTEMS: dict[str, tuple[CodeSystem, ...]] = {
    "aci-bench": ("ICD-10-CM",),
    "mdace": ("ICD-10-CM", "ICD-10-PCS"),
}
"""The code systems scored for each dataset; the first is the primary one."""

SCOPE_LABELS = {
    "tuning": "tuning sample",
    "train": "train split",
    "valid": "validation split",
    "test": "test split",
    "all": "whole dataset",
}


class IncompleteRunError(RuntimeError):
    """A run has not coded every document of its config."""


@dataclass(frozen=True)
class RunScores:
    """The scores and costs of one run on one scope."""

    precision: float
    recall: float
    f1: float
    category_f1: float
    macro_f1: float
    documents: int
    failed: int
    llm_calls: float
    input_tokens: float
    output_tokens: float
    cost_usd: float | None
    seconds: float


@dataclass(frozen=True)
class ScopeReport:
    """One config on one scope, over all its runs."""

    config: str
    scope: str
    runs: list[RunScores]
    gold: list[Codes]
    predicted: list[list[Codes]]
    """Per run, the predicted code sets aligned with `gold`."""
    f1_interval: Interval
    code_system: CodeSystem = "ICD-10-CM"
    spans: list[SpanScores] | None = None
    """Per run, the evidence-span scores; MDACE only."""


def mean_sd(values: Sequence[float]) -> str:
    """``mean ± SD`` (sample SD), or the value alone for a single run."""
    if len(values) == 1:
        return f"{values[0]:.1f}"
    return f"{statistics.mean(values):.1f} ± {statistics.stdev(values):.1f}"


def per_document(total: float, documents: int) -> float:
    return total / documents if documents else 0.0


def record_cost(record: RunRecord, prices: dict[str, Any]) -> float | None:
    """The record's cost: its tokens at the config's prices, so every run of every
    system is priced alike; without prices, the cost the run recorded."""
    if prices:
        return record.usage.cost(prices)
    return record.cost_usd


def score_run(
    gold: dict[str, Codes],
    records: dict[str, RunRecord],
    prices: dict[str, Any] | None = None,
    code_system: CodeSystem = "ICD-10-CM",
) -> tuple[RunScores, list[Codes], list[Codes]]:
    """Score one run's codes of `code_system` on the documents of `gold`."""
    in_scope = {d: r for d, r in records.items() if d in gold}
    _, gold_sets, predicted = align(gold, predictions(in_scope, code_system))
    micro = micro_prf(gold_sets, predicted)
    n = len(gold)
    costs = [record_cost(r, prices or {}) for r in in_scope.values()]
    scores = RunScores(
        precision=micro.precision,
        recall=micro.recall,
        f1=micro.f1,
        category_f1=category_prf(gold_sets, predicted).f1,
        macro_f1=macro_f1(gold_sets, predicted),
        documents=n,
        failed=sum(r.failed for r in in_scope.values()),
        llm_calls=per_document(sum(r.usage.calls for r in in_scope.values()), n),
        input_tokens=per_document(
            sum(r.usage.input_tokens for r in in_scope.values()), n
        ),
        output_tokens=per_document(
            sum(r.usage.output_tokens for r in in_scope.values()), n
        ),
        cost_usd=(
            None
            if any(c is None for c in costs)
            else per_document(sum(c or 0.0 for c in costs), n)
        ),
        seconds=per_document(sum(r.seconds for r in in_scope.values()), n),
    )
    return scores, gold_sets, predicted


def scopes_of(config: RunConfig) -> list[DocumentSet]:
    """The config's own documents, plus the test split for the whole dataset."""
    return (
        [config.documents, "test"] if config.documents == "all" else [config.documents]
    )


def report_config(
    config: RunConfig,
    runs_dir: Path = RUNS_DIR,
    documents: dict[str, list[Document]] | None = None,
    allow_incomplete: bool = False,
    code_system: CodeSystem = "ICD-10-CM",
) -> list[ScopeReport]:
    """Score every run of `config` on each of its scopes, for one code system.

    Args:
        documents: Documents per scope, to skip loading the dataset (tests).

    Raises:
        FileNotFoundError: if the config has no run.
        IncompleteRunError: if a run misses documents, unless `allow_incomplete`.
    """
    run_dirs = sorted(
        (p for p in (runs_dir / config.name).glob("run*") if p.is_dir()),
        key=lambda p: int(p.name.removeprefix("run")),
    )
    all_records = [load_records(p / "results.jsonl") for p in run_dirs]
    all_records = [r for r in all_records if r]
    if not all_records:
        raise FileNotFoundError(f"No run of {config.name} under {runs_dir}")

    prices = {model: p.model_dump() for model, p in config.prices.items()}
    reports = []
    for scope in scopes_of(config):
        docs = (documents or {}).get(scope) or select_documents(config.dataset, scope)
        gold = {
            d.doc_id: d.dx_codes if code_system == "ICD-10-CM" else d.px_codes
            for d in docs
        }
        runs: list[RunScores] = []
        predicted: list[list[Codes]] = []
        gold_sets: list[Codes] = []
        spans: list[SpanScores] = []
        for number, records in enumerate(all_records, 1):
            missing = set(gold) - set(records)
            if missing and not allow_incomplete:
                raise IncompleteRunError(
                    f"{config.name} run {number} has not coded {len(missing)} of "
                    f"{len(gold)} documents of the {SCOPE_LABELS[scope]}"
                )
            scores, gold_sets, run_predicted = score_run(
                gold, records, prices, code_system
            )
            runs.append(scores)
            predicted.append(run_predicted)
            if config.dataset == "mdace":
                spans.append(run_span_scores(docs, records, code_system))
        reports.append(
            ScopeReport(
                config=config.name,
                scope=scope,
                runs=runs,
                gold=gold_sets,
                predicted=predicted,
                f1_interval=bootstrap_f1(gold_sets, predicted),
                code_system=code_system,
                spans=spans or None,
            )
        )
    return reports


def run_span_scores(
    docs: Sequence[Document], records: dict[str, RunRecord], code_system: CodeSystem
) -> SpanScores:
    """One run's evidence-span scores over the documents it coded."""
    pairs = [
        pair
        for doc in docs
        if doc.doc_id in records and not records[doc.doc_id].failed
        for pair in correct_code_spans(doc, records[doc.doc_id].codes, code_system)
    ]
    return span_scores(pairs)


def spans_table(reports: Sequence[ScopeReport]) -> list[str]:
    """Evidence-span scores of correctly predicted codes, mean ± SD over runs."""
    lines = [
        (
            "| Config | Correct codes | Coverage | Hit rate IoU > 0 | Hit rate IoU > 0.5 "
            "| Character F1 | Span IoU |"
        ),
        "|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        if not r.spans:
            continue
        lines.append(
            f"| {r.config} | {mean_sd([float(x.correct) for x in r.spans])} "
            f"| {mean_sd([x.coverage for x in r.spans])} "
            f"| {mean_sd([x.hit_any for x in r.spans])} "
            f"| {mean_sd([x.hit_half for x in r.spans])} "
            f"| {mean_sd([x.char_f1 for x in r.spans])} "
            f"| {mean_sd([x.mean_iou for x in r.spans])} |"
        )
    return lines if len(lines) > 2 else []


def scores_table(reports: Sequence[ScopeReport]) -> list[str]:
    lines = [
        "| Config | Runs | P | R | F1 | F1 95% CI | Category F1 | Macro-F1 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        ci = r.f1_interval
        lines.append(
            f"| {r.config} | {len(r.runs)} "
            f"| {mean_sd([s.precision for s in r.runs])} "
            f"| {mean_sd([s.recall for s in r.runs])} "
            f"| {mean_sd([s.f1 for s in r.runs])} "
            f"| {ci.low:.1f}–{ci.high:.1f} "
            f"| {mean_sd([s.category_f1 for s in r.runs])} "
            f"| {mean_sd([s.macro_f1 for s in r.runs])} |"
        )
    return lines


def cost_table(reports: Sequence[ScopeReport]) -> list[str]:
    lines = [
        (
            "| Config | Documents | Failed | LLM calls | Input tokens | Output tokens "
            "| Cost (USD) | Seconds |"
        ),
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        costs = [s.cost_usd for s in r.runs]
        cost = (
            "n/a"
            if any(c is None for c in costs)
            else f"{statistics.mean(c or 0.0 for c in costs):.4f}"
        )
        lines.append(
            f"| {r.config} | {r.runs[0].documents} "
            f"| {sum(s.failed for s in r.runs)} "
            f"| {statistics.mean(s.llm_calls for s in r.runs):.1f} "
            f"| {statistics.mean(s.input_tokens for s in r.runs):,.0f} "
            f"| {statistics.mean(s.output_tokens for s in r.runs):,.0f} "
            f"| {cost} | {statistics.mean(s.seconds for s in r.runs):.1f} |"
        )
    return lines


def comparisons_table(reports: Sequence[ScopeReport]) -> list[str]:
    """Paired bootstrap differences in mean F1, for every pair of configs."""
    lines = ["| A − B | ΔF1 | 95% CI | Significant |", "|---|---|---|---|"]
    for i, a in enumerate(reports):
        for b in reports[i + 1 :]:
            if a.gold != b.gold:
                continue
            diff = paired_bootstrap_f1(a.gold, a.predicted, b.predicted)
            significant = "yes" if 0.0 not in diff else "no"
            lines.append(
                f"| {a.config} − {b.config} | {diff.estimate:+.1f} "
                f"| {diff.low:+.1f} to {diff.high:+.1f} | {significant} |"
            )
    return lines if len(lines) > 2 else []


def gap_table(reports: Sequence[ScopeReport]) -> list[str]:
    """Whole dataset minus test split, per config that has both."""
    by_key = {(r.config, r.scope, r.code_system): r for r in reports}
    lines = [
        "| Config | F1, whole dataset | F1, test split | Gap |",
        "|---|---|---|---|",
    ]
    for (config, scope, system), whole in by_key.items():
        test = by_key.get((config, "test", system))
        if scope != "all" or test is None:
            continue
        w = statistics.mean(s.f1 for s in whole.runs)
        t = statistics.mean(s.f1 for s in test.runs)
        name = config if system == "ICD-10-CM" else f"{config} ({system})"
        lines.append(f"| {name} | {w:.1f} | {t:.1f} | {w - t:+.1f} |")
    return lines if len(lines) > 2 else []


def paper_table(dataset: str) -> list[str]:
    rows = PAPER_TABLE_3.get(dataset, [])
    if not rows:
        return []
    lines = [
        (
            "The paper's Table 3 (quoted, not re-run; comparisons are indicative, README "
            "§8):"
        ),
        "",
        "| System | R | P | F1 |",
        "|---|---|---|---|",
    ]
    lines += [f"| {s} | {r} | {p} | {f} |" for s, r, p, f in rows]
    return lines


def render(configs: Sequence[RunConfig], reports: Sequence[ScopeReport]) -> str:
    """The report as Markdown: one section per dataset and scope."""
    out = ["# Results", ""]
    datasets = {c.name: c.dataset for c in configs}
    keys = []
    for r in reports:
        key = (datasets[r.config], r.scope, r.code_system)
        if key not in keys:
            keys.append(key)
    for dataset, scope, system in keys:
        group = [
            r
            for r in reports
            if (datasets[r.config], r.scope, r.code_system) == (dataset, scope, system)
        ]
        n = group[0].runs[0].documents
        procedures = system == "ICD-10-PCS"
        title = f"{dataset}, {SCOPE_LABELS[scope]} ({n} documents)"
        out += [f"## {title}" + (", procedures (ICD-10-PCS)" if procedures else ""), ""]
        out += ["Micro scores ×100, mean ± SD over runs (README §6).", ""]
        out += scores_table(group) + [""]
        if not procedures:
            out += ["Per document, mean over runs (README §6.2):", ""]
            out += cost_table(group) + [""]
        evidence = spans_table(group)
        if evidence:
            out += [
                (
                    "Evidence spans of correctly predicted codes, ×100, mean ± SD over "
                    "runs (README §6.3). Hit rates, character F1 and span IoU are over "
                    "the codes with a span:"
                ),
                "",
            ]
            out += evidence + [""]
        comparisons = comparisons_table(group)
        if comparisons:
            out += ["Paired bootstrap differences in mean F1 (README §6.4):", ""]
            out += comparisons + [""]
        if scope == "all" and not procedures:
            out += paper_table(dataset) + [""]
    gaps = gap_table(reports)
    if gaps:
        out += ["## Whole dataset vs test split", ""] + gaps + [""]
    return "\n".join(out).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("configs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--allow-incomplete", action="store_true")
    args = parser.parse_args()

    configs = [RunConfig.from_yaml(p) for p in args.configs]
    reports = [
        report
        for config in configs
        for system in CODE_SYSTEMS[config.dataset]
        for report in report_config(
            config, allow_incomplete=args.allow_incomplete, code_system=system
        )
    ]
    text = render(configs, reports)
    # The tables use ±, − and ×: print them in UTF-8 whatever the console's code page.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
