"""Error-analysis tables computed from run results (README §3, §7; #17).

``uv run python -m aatm_coding_benchmark.analysis configs/runs/<a>.yaml [...]``

No LLM is called, and only aggregate counts and scores are written. For the dataset of
the configs, and for every scope each config is scored on (`report.scopes_of`):

- **External-cause codes by split:** how many gold notes with an injury code (S, T)
  also carry an external-cause code (ICD-10-CM chapter 20, V00–Y99), per split. On
  ACI-BENCH only the train split codes them (README §3).
- **Errors by type,** per run and averaged over runs. False positives are external
  causes, neighbours of a gold code (same 3-character category), status and history
  codes (Z), or other conditions. False negatives either have a predicted code in
  their category or none.
- **A post-hoc sensitivity analysis:** the same scores with every chapter-20 code
  removed from every system's predictions, the same rule for all. It is computed
  after the final runs, so it is labelled post hoc and doesn't replace the frozen
  results.

Option ``--out results/<name>.md`` also writes the tables there.
"""

import argparse
import statistics
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.selection import select_documents
from aatm_coding_benchmark.metrics import (
    CATEGORY_LENGTH,
    Codes,
    Interval,
    bootstrap_f1,
    micro_prf,
    paired_bootstrap_f1,
)
from aatm_coding_benchmark.report import SCOPE_LABELS, ScopeReport, report_config

EXTERNAL_CAUSE_CHAPTER = frozenset("VWXY")
"""First characters of ICD-10-CM chapter 20, external causes of morbidity."""

INJURY_CHAPTER = frozenset("ST")
"""First characters of ICD-10-CM chapter 19, injury and poisoning."""

FP_TYPES = (
    "external cause",
    "neighbour of a gold code",
    "status or history (Z)",
    "other condition",
)
FN_TYPES = ("neighbour predicted", "nothing in its category")

SPLITS = ("train", "valid", "test")


def is_external_cause(code: str) -> bool:
    """Whether a normalised code is an external-cause code (V00–Y99)."""
    return code[:1] in EXTERNAL_CAUSE_CHAPTER


def is_injury(code: str) -> bool:
    """Whether a normalised code is an injury or poisoning code (S00–T88)."""
    return code[:1] in INJURY_CHAPTER


def false_positive_type(code: str, gold: Codes) -> str:
    """The type of a predicted code that is not in `gold` (`FP_TYPES`).

    External causes come first: on ACI-BENCH they are a convention of the train split
    (README §3), whatever their category.
    """
    if is_external_cause(code):
        return "external cause"
    if any(g[:CATEGORY_LENGTH] == code[:CATEGORY_LENGTH] for g in gold):
        return "neighbour of a gold code"
    if code.startswith("Z"):
        return "status or history (Z)"
    return "other condition"


def false_negative_type(code: str, predicted: Codes) -> str:
    """The type of a gold code that was not predicted (`FN_TYPES`)."""
    if any(p[:CATEGORY_LENGTH] == code[:CATEGORY_LENGTH] for p in predicted):
        return "neighbour predicted"
    return "nothing in its category"


@dataclass(frozen=True)
class InjuryCounts:
    """Gold notes with an injury code, and how many also code its external cause."""

    split: str
    injury_notes: int
    with_external_cause: int
    external_cause_codes: int


def injury_counts(gold: Sequence[Codes], split: str) -> InjuryCounts:
    injured = [g for g in gold if any(is_injury(c) for c in g)]
    return InjuryCounts(
        split=split,
        injury_notes=len(injured),
        with_external_cause=sum(any(is_external_cause(c) for c in g) for g in injured),
        external_cause_codes=sum(is_external_cause(c) for g in gold for c in g),
    )


def error_types(
    gold: Sequence[Codes], predicted: Sequence[Codes]
) -> tuple[Counter[str], Counter[str]]:
    """False positives and false negatives of one run, counted by type."""
    fp: Counter[str] = Counter()
    fn: Counter[str] = Counter()
    for g, p in zip(gold, predicted, strict=True):
        fp.update(false_positive_type(c, g) for c in p - g)
        fn.update(false_negative_type(c, p) for c in g - p)
    return fp, fn


def without_external_causes(predicted: Sequence[Codes]) -> list[Codes]:
    """The predictions with every chapter-20 code removed."""
    return [frozenset(c for c in p if not is_external_cause(c)) for p in predicted]


@dataclass(frozen=True)
class Sensitivity:
    """One config on one scope, as frozen and without external-cause codes."""

    config: str
    scope: str
    f1: list[float]
    f1_without: list[float]
    interval_without: Interval
    change: Interval
    """Without minus frozen, paired over the same resampled documents."""


def sensitivity(report: ScopeReport) -> Sensitivity:
    dropped = [without_external_causes(p) for p in report.predicted]
    return Sensitivity(
        config=report.config,
        scope=report.scope,
        f1=[r.f1 for r in report.runs],
        f1_without=[micro_prf(report.gold, p).f1 for p in dropped],
        interval_without=bootstrap_f1(report.gold, dropped),
        change=paired_bootstrap_f1(report.gold, dropped, report.predicted),
    )


# --- Tables ---


def _mean_sd(values: Sequence[float]) -> str:
    if len(values) == 1:
        return f"{values[0]:.1f}"
    return f"{statistics.mean(values):.1f} ± {statistics.stdev(values):.1f}"


def _signed(interval: Interval) -> str:
    return f"{interval.estimate:+.1f} [{interval.low:+.1f}, {interval.high:+.1f}]"


def injury_table(counts: Sequence[InjuryCounts]) -> list[str]:
    lines = [
        (
            "| Split | Notes with an injury code (S/T) | Of those, with an "
            "external-cause code | External-cause codes |"
        ),
        "|---|---|---|---|",
    ]
    for c in counts:
        lines.append(
            f"| {c.split} | {c.injury_notes} | {c.with_external_cause} | "
            f"{c.external_cause_codes} |"
        )
    return lines


def _per_run(counters: list[Counter[str]], runs: int, key: str | None = None) -> str:
    """The mean count per run, of one type or of all."""
    total = sum(sum(c.values()) if key is None else c[key] for c in counters)
    return f"{total / runs:.1f}"


def error_table(reports: Sequence[ScopeReport]) -> list[str]:
    """Errors by type, mean per run, for the configs scored on one scope."""
    header = ["Config", "Gold found", *FP_TYPES, "FP total", *FN_TYPES, "FN total"]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for report in reports:
        fps: list[Counter[str]] = []
        fns: list[Counter[str]] = []
        found = []
        for predicted in report.predicted:
            fp, fn = error_types(report.gold, predicted)
            fps.append(fp)
            fns.append(fn)
            found.append(sum(len(g & p) for g, p in zip(report.gold, predicted)))
        k = len(report.predicted)

        cells = [
            report.config,
            f"{sum(found) / k:.1f}",
            *(_per_run(fps, k, t) for t in FP_TYPES),
            _per_run(fps, k),
            *(_per_run(fns, k, t) for t in FN_TYPES),
            _per_run(fns, k),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def sensitivity_table(results: Sequence[Sensitivity]) -> list[str]:
    lines = [
        (
            "| Config | F1, frozen | F1 without external-cause codes | 95% CI | "
            "Change [95% CI] |"
        ),
        "|---|---|---|---|---|",
    ]
    for s in results:
        lines.append(
            f"| {s.config} | {_mean_sd(s.f1)} | {_mean_sd(s.f1_without)} | "
            f"{s.interval_without.low:.1f}–{s.interval_without.high:.1f} | "
            f"{_signed(s.change)} |"
        )
    return lines


def pairs_table(reports: Sequence[ScopeReport]) -> list[str]:
    """Paired differences between configs, both without external-cause codes."""
    lines = ["| A − B | ΔF1 [95% CI] | Significant |", "|---|---|---|"]
    for i, a in enumerate(reports):
        for b in reports[i + 1 :]:
            diff = paired_bootstrap_f1(
                a.gold,
                [without_external_causes(p) for p in a.predicted],
                [without_external_causes(p) for p in b.predicted],
            )
            significant = "no" if 0 in diff else "yes"
            lines.append(
                f"| {a.config} − {b.config} | {_signed(diff)} | {significant} |"
            )
    return lines


def render(dataset: str, reports: Sequence[ScopeReport]) -> str:
    every = select_documents(dataset, "all")
    counts = [
        injury_counts([d.dx_codes for d in every if d.split == split], split)
        for split in SPLITS
    ]
    out = [
        "# Error analysis",
        "",
        f"## {dataset}: external-cause codes in the gold, by split (README §3)",
        "",
        *injury_table(counts),
    ]
    scopes = list(dict.fromkeys(r.scope for r in reports))
    for scope in scopes:
        in_scope = [r for r in reports if r.scope == scope]
        out += [
            "",
            f"## {dataset}, {SCOPE_LABELS[scope]}",
            "",
            (
                "Errors by type, mean per run. A false positive is an external "
                "cause, a neighbour of a gold code (same 3-character category), a "
                "status or history code (Z), or another condition."
            ),
            "",
            *error_table(in_scope),
            "",
            (
                "**Post-hoc sensitivity analysis:** every chapter-20 code (V00–Y99) "
                "removed from every system's predictions, after the final runs. Not "
                "a result of the frozen configurations."
            ),
            "",
            *sensitivity_table([sensitivity(r) for r in in_scope]),
            "",
            (
                "Paired differences between systems, without external-cause codes "
                "(post hoc):"
            ),
            "",
            *pairs_table(in_scope),
        ]
    return "\n".join(out) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("configs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    configs = [RunConfig.from_yaml(p) for p in args.configs]
    datasets = {c.dataset for c in configs}
    if len(datasets) != 1:
        parser.error(f"The configs mix datasets: {sorted(datasets)}")
    reports = [r for c in configs for r in report_config(c)]
    text = render(datasets.pop(), reports)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
