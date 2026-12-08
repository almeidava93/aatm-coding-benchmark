"""Pooling runs split across configs (#23), on synthetic records."""

import pytest
from aatm.llm.usage import TokenUsage

from aatm_coding_benchmark.pooled import score_pooled
from aatm_coding_benchmark.runner import RunRecord
from aatm_coding_benchmark.systems.base import PredictedCode


def record(doc_id: str, *codes: str) -> RunRecord:
    return RunRecord(
        doc_id=doc_id,
        codes=[PredictedCode(code=c) for c in codes],
        seconds=1.0,
        usage=TokenUsage(),
        finished_at="2026-12-08T00:00:00Z",
    )


GOLD = {"A": frozenset({"I10"}), "B": frozenset({"E119"})}


def test_pooled_runs_are_scored_on_every_document() -> None:
    pooled = [{"A": record("A", "I10"), "B": record("B", "E11.8")}]
    (scores,), _, _ = score_pooled(GOLD, pooled)
    assert (scores.precision, scores.recall) == (50.0, 50.0)


def test_a_missing_document_is_an_error() -> None:
    with pytest.raises(ValueError, match="misses 1"):
        score_pooled(GOLD, [{"A": record("A", "I10")}])
