"""Scoring of document-level code sets (README §6).

Each document has a set of gold codes and a set of predicted codes. Scores are pooled
over documents (micro) and reported ×100.

`align` turns gold and predicted codes keyed by document ID into aligned lists. It
normalises every code with `normalize_code` and scores a document with no prediction
as an empty set, so a failed document counts against the system (README §5.3).

The bootstrap resamples documents. With several runs of the same system, each
resample scores every run on the same documents and averages them, so the interval is
for the mean over runs, the number reported (README §5.2, §6.4).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from aatm_coding_benchmark.codes import normalize_code

Codes = frozenset[str]
"""A document's set of normalised codes."""

N_RESAMPLES = 10_000
BOOTSTRAP_SEED = 20261207
CATEGORY_LENGTH = 3


@dataclass(frozen=True)
class PRF:
    """Micro precision, recall and F1 (×100), with the counts they come from."""

    precision: float
    recall: float
    f1: float
    tp: int
    fp: int
    fn: int


@dataclass(frozen=True)
class Interval:
    """A point estimate with its bootstrap confidence interval."""

    estimate: float
    low: float
    high: float
    confidence: float

    def __contains__(self, value: float) -> bool:
        return self.low <= value <= self.high


def align(
    gold: Mapping[str, Iterable[str]],
    predicted: Mapping[str, Iterable[str]],
) -> tuple[list[str], list[Codes], list[Codes]]:
    """Document IDs, gold and predicted code sets, aligned and normalised.

    Documents are in sorted ID order. A gold document with no prediction gets an
    empty prediction.

    Raises:
        ValueError: if a prediction is for a document that has no gold codes entry.
    """
    unknown = set(predicted) - set(gold)
    if unknown:
        raise ValueError(f"Predictions for unknown documents: {sorted(unknown)[:5]}")
    doc_ids = sorted(gold)
    gold_sets = [_normalize_all(gold[d]) for d in doc_ids]
    predicted_sets = [_normalize_all(predicted.get(d, ())) for d in doc_ids]
    return doc_ids, gold_sets, predicted_sets


def micro_prf(gold: Sequence[Codes], predicted: Sequence[Codes]) -> PRF:
    """Micro precision, recall and F1 over all documents (README §6.1).

    A metric whose denominator is 0 is 0: precision with no prediction, recall with
    no gold code.
    """
    tp, fp, fn = (int(c.sum()) for c in _counts(gold, predicted))
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    return PRF(precision, recall, _ratio(2 * tp, 2 * tp + fp + fn), tp, fp, fn)


def macro_f1(gold: Sequence[Codes], predicted: Sequence[Codes]) -> float:
    """Mean F1 (×100) of the codes present in the gold sets (README §6.2).

    Codes only ever predicted, never gold, have no F1 of their own: they lower the
    precision of no code. They are already counted by the micro scores.
    """
    _check_lengths(gold, predicted)
    labels = sorted(set().union(*gold))
    if not labels:
        return 0.0
    scores = []
    for label in labels:
        tp = sum(label in g and label in p for g, p in zip(gold, predicted))
        fp = sum(label not in g and label in p for g, p in zip(gold, predicted))
        fn = sum(label in g and label not in p for g, p in zip(gold, predicted))
        scores.append(_ratio(2 * tp, 2 * tp + fp + fn))
    return sum(scores) / len(scores)


def to_categories(codes: Codes) -> Codes:
    """The 3-character categories of the codes, e.g. ``E119`` -> ``E11``."""
    return frozenset(code[:CATEGORY_LENGTH] for code in codes)


def category_prf(gold: Sequence[Codes], predicted: Sequence[Codes]) -> PRF:
    """Micro scores on 3-character categories (README §6.2).

    Separates "wrong disease" from "right disease, wrong subcode": a document with
    gold E1165 and prediction E119 is a miss here only if the category differs.
    """
    return micro_prf(
        [to_categories(g) for g in gold], [to_categories(p) for p in predicted]
    )


def bootstrap_f1(
    gold: Sequence[Codes],
    runs: Sequence[Sequence[Codes]],
    *,
    n_resamples: int = N_RESAMPLES,
    confidence: float = 0.95,
    seed: int = BOOTSTRAP_SEED,
) -> Interval:
    """Mean micro-F1 over runs, with a percentile bootstrap CI over documents.

    Args:
        gold: The gold code set of each document.
        runs: For each run, the predicted code set of each document, aligned with
            `gold`. One run gives the usual single-run interval.
    """
    weights = _resample_weights(len(gold), n_resamples, seed)
    estimate, resampled = _mean_f1(gold, runs, weights)
    return _interval(estimate, resampled, confidence)


def paired_bootstrap_f1(
    gold: Sequence[Codes],
    runs_a: Sequence[Sequence[Codes]],
    runs_b: Sequence[Sequence[Codes]],
    *,
    n_resamples: int = N_RESAMPLES,
    confidence: float = 0.95,
    seed: int = BOOTSTRAP_SEED,
) -> Interval:
    """The difference in mean micro-F1, system A minus system B, with its CI.

    Both systems are scored on the same resampled documents (README §6.4). The
    difference is significant when the interval excludes 0: ``0 not in interval``.
    """
    weights = _resample_weights(len(gold), n_resamples, seed)
    estimate_a, resampled_a = _mean_f1(gold, runs_a, weights)
    estimate_b, resampled_b = _mean_f1(gold, runs_b, weights)
    return _interval(estimate_a - estimate_b, resampled_a - resampled_b, confidence)


# --- Helpers ---

IntArray = npt.NDArray[np.int64]
FloatArray = npt.NDArray[np.float64]


def _normalize_all(codes: Iterable[str]) -> Codes:
    if isinstance(codes, str):
        raise TypeError("Codes must be an iterable of strings, not a string")
    return frozenset(normalize_code(code) for code in codes)


def _check_lengths(gold: Sequence[Codes], predicted: Sequence[Codes]) -> None:
    if len(gold) != len(predicted):
        raise ValueError(
            f"{len(gold)} gold documents but {len(predicted)} predictions: "
            "use align() first"
        )


def _ratio(numerator: float, denominator: float) -> float:
    return 100 * numerator / denominator if denominator else 0.0


def _counts(
    gold: Sequence[Codes], predicted: Sequence[Codes]
) -> tuple[IntArray, IntArray, IntArray]:
    """True positives, false positives and false negatives of each document."""
    _check_lengths(gold, predicted)
    tp = np.array([len(g & p) for g, p in zip(gold, predicted)], dtype=np.int64)
    fp = np.array([len(p - g) for g, p in zip(gold, predicted)], dtype=np.int64)
    fn = np.array([len(g - p) for g, p in zip(gold, predicted)], dtype=np.int64)
    return tp, fp, fn


def _resample_weights(n_docs: int, n_resamples: int, seed: int) -> IntArray:
    """How many times each document is drawn in each resample: (resamples, docs)."""
    if n_docs == 0:
        raise ValueError("No documents to resample")
    rng = np.random.default_rng(seed)
    return rng.multinomial(n_docs, np.full(n_docs, 1 / n_docs), size=n_resamples)


def _f1(
    tp: npt.NDArray[np.int64], fp: npt.NDArray[np.int64], fn: IntArray
) -> FloatArray:
    denominator = 2 * tp + fp + fn
    return np.divide(
        200 * tp,
        denominator,
        out=np.zeros(denominator.shape, dtype=np.float64),
        where=denominator > 0,
    )


def _mean_f1(
    gold: Sequence[Codes], runs: Sequence[Sequence[Codes]], weights: IntArray
) -> tuple[float, FloatArray]:
    """Mean micro-F1 over runs on the data, and on each resample."""
    if not runs:
        raise ValueError("No runs to score")
    on_data, on_resamples = [], []
    for predicted in runs:
        tp, fp, fn = _counts(gold, predicted)
        on_data.append(micro_prf(gold, predicted).f1)
        on_resamples.append(_f1(weights @ tp, weights @ fp, weights @ fn))
    return float(np.mean(on_data)), np.mean(on_resamples, axis=0)


def _interval(estimate: float, resampled: FloatArray, confidence: float) -> Interval:
    if not 0 < confidence < 1:
        raise ValueError(f"Confidence must be in (0, 1), got {confidence}")
    tail = 100 * (1 - confidence) / 2
    low, high = np.percentile(resampled, [tail, 100 - tail])
    return Interval(estimate, float(low), float(high), confidence)
