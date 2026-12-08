"""Evidence-span scores on MDACE (README §6.3, #20).

The Symphony paper reports these measures (its Table 7) without defining them, so
they are defined here, once, before any MDACE run:

- **Unit:** a correctly predicted code of a document: in both the prediction and the
  gold of the same code system. Wrong codes have no gold span to compare with.
- **Coverage:** the share of correctly predicted codes with at least one predicted
  span.
- The other measures are over the covered codes only (the paper's hit rates are
  "among" those), comparing the code's predicted spans with its gold spans in that
  document:
  - **Span IoU:** the best intersection over union, in characters, of any predicted
    span with any gold span. A code is often annotated at several places and a system
    need only point at one of them (MDACE's spans don't cover every mention).
  - **Hit rate:** the share of covered codes whose span IoU is > 0 (any overlap) and
    > 0.5.
  - **Character-level F1:** precision and recall of the characters covered by the
    code's predicted spans against those covered by its gold spans, then F1, per code.
- Span IoU and character F1 are averaged over covered codes; every value is ×100.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from aatm_coding_benchmark.data.models import CodeSystem, Document
from aatm_coding_benchmark.systems.base import PredictedCode

Span = tuple[int, int]
"""``[begin, end)`` character offsets into the document's text."""


@dataclass(frozen=True)
class SpanScores:
    correct: int
    """Correctly predicted codes."""
    covered: int
    """Of those, the codes with a predicted span."""
    coverage: float
    hit_any: float
    """Share of covered codes with span IoU > 0."""
    hit_half: float
    """Share of covered codes with span IoU > 0.5."""
    char_f1: float
    mean_iou: float


def iou(a: Span, b: Span) -> float:
    overlap = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    union = (a[1] - a[0]) + (b[1] - b[0]) - overlap
    return overlap / union if union else 0.0


def best_iou(predicted: Sequence[Span], gold: Sequence[Span]) -> float:
    return max((iou(p, g) for p in predicted for g in gold), default=0.0)


def characters(spans: Iterable[Span]) -> set[int]:
    return {i for begin, end in spans for i in range(begin, end)}


def char_f1(predicted: Sequence[Span], gold: Sequence[Span]) -> float:
    p, g = characters(predicted), characters(gold)
    overlap = len(p & g)
    if not overlap:
        return 0.0
    precision, recall = overlap / len(p), overlap / len(g)
    return 2 * precision * recall / (precision + recall)


def correct_code_spans(
    document: Document,
    codes: Sequence[PredictedCode],
    code_system: CodeSystem = "ICD-10-CM",
) -> list[tuple[list[Span], list[Span]]]:
    """(predicted spans, gold spans) of each correctly predicted code of a document."""
    gold: dict[str, list[Span]] = {}
    for e in document.evidence:
        if e.code_system == code_system:
            gold.setdefault(e.code, []).append((e.begin, e.end))
    predicted: dict[str, list[Span]] = {}
    for c in codes:
        if c.code_system == code_system and c.code in gold:
            spans = predicted.setdefault(c.code, [])
            spans += [(e.begin, e.end) for e in c.evidence]
    return [(predicted[code], gold[code]) for code in sorted(predicted)]


def span_scores(pairs: Sequence[tuple[Sequence[Span], Sequence[Span]]]) -> SpanScores:
    """The scores of a run, from the pairs of all its documents (`correct_code_spans`)."""
    covered = [(p, g) for p, g in pairs if p]
    ious = [best_iou(p, g) for p, g in covered]
    n = len(covered)

    def share(values: Iterable[float | bool]) -> float:
        return 100 * sum(values) / n if n else 0.0

    return SpanScores(
        correct=len(pairs),
        covered=n,
        coverage=100 * n / len(pairs) if pairs else 0.0,
        hit_any=share(x > 0 for x in ious),
        hit_half=share(x > 0.5 for x in ious),
        char_f1=share(char_f1(p, g) for p, g in covered),
        mean_iou=share(ious),
    )
