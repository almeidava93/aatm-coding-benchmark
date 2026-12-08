"""Whole-dataset scores from runs split across configs, pooled run by run (#23).

``uv run python -m aatm_coding_benchmark.pooled A=cfg1,cfg2,cfg3 B=cfg4``

Each argument names a system and the configs whose runs together cover the whole
dataset, e.g. the untuned S0 ran as three configs, one per split. Run ``k`` of each
config is merged into run ``k`` of the system, then scored on every document of the
dataset, like a single ``documents: all`` config. The first two systems are compared
with a paired bootstrap.

Only scores are printed: no document text (README §2.4).
"""

import argparse
import statistics
import sys
from collections.abc import Sequence

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.selection import select_documents
from aatm_coding_benchmark.metrics import Codes, bootstrap_f1, paired_bootstrap_f1
from aatm_coding_benchmark.paths import CONFIGS_DIR
from aatm_coding_benchmark.report import RunScores, score_run
from aatm_coding_benchmark.runner import RUNS_DIR, RunRecord, load_records


def pooled_records(names: Sequence[str], runs: int) -> list[dict[str, RunRecord]]:
    """Run ``k`` of every config in `names`, merged, for ``k`` = 1..`runs`."""
    pooled = []
    for k in range(1, runs + 1):
        records: dict[str, RunRecord] = {}
        for name in names:
            part = load_records(RUNS_DIR / name / f"run{k}" / "results.jsonl")
            overlap = records.keys() & part.keys()
            if overlap:
                raise ValueError(f"{name} run {k} repeats {len(overlap)} documents")
            records |= part
        pooled.append(records)
    return pooled


def score_pooled(
    gold: dict[str, Codes], pooled: list[dict[str, RunRecord]]
) -> tuple[list[RunScores], list[Codes], list[list[Codes]]]:
    """Every pooled run scored on all of `gold`; a missing document is an error."""
    scores, predicted = [], []
    gold_sets: list[Codes] = []
    for k, records in enumerate(pooled, 1):
        missing = gold.keys() - records.keys()
        if missing:
            raise ValueError(f"pooled run {k} misses {len(missing)} documents")
        s, gold_sets, p = score_run(gold, records)
        scores.append(s)
        predicted.append(p)
    return scores, gold_sets, predicted


def mean_sd(values: Sequence[float]) -> str:
    return f"{statistics.mean(values):.1f} ± {statistics.stdev(values):.1f}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("systems", nargs="+", help="NAME=config1,config2,...")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()

    systems = {}
    for spec in args.systems:
        name, _, configs = spec.partition("=")
        systems[name] = configs.split(",")
    first = RunConfig.from_yaml(
        CONFIGS_DIR / "runs" / f"{next(iter(systems.values()))[0]}.yaml"
    )
    docs = select_documents(first.dataset, "all")
    gold = {d.doc_id: d.dx_codes for d in docs}

    print(f"{first.dataset}, whole dataset ({len(docs)} documents), {args.runs} runs")
    print("| System | P | R | F1 | F1 95% CI |")
    print("|---|---|---|---|---|")
    predictions = {}
    gold_sets: list[Codes] = []
    for name, configs in systems.items():
        scores, gold_sets, predicted = score_pooled(
            gold, pooled_records(configs, args.runs)
        )
        predictions[name] = predicted
        ci = bootstrap_f1(gold_sets, predicted)
        print(
            f"| {name} | {mean_sd([s.precision for s in scores])} "
            f"| {mean_sd([s.recall for s in scores])} "
            f"| {mean_sd([s.f1 for s in scores])} | {ci.low:.1f}–{ci.high:.1f} |"
        )
    if len(predictions) >= 2:
        (a, pa), (b, pb) = list(predictions.items())[:2]
        diff = paired_bootstrap_f1(gold_sets, pa, pb)
        print(f"\n{a} − {b}: {diff.estimate:+.1f} [{diff.low:+.1f}, {diff.high:+.1f}]")


if __name__ == "__main__":
    main()
