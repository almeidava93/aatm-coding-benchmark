"""Evidence-span scores (README §6.3) on hand-made spans."""

from pathlib import Path

import pytest
from aatm.llm.usage import TokenUsage

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import Document, EvidenceSpan
from aatm_coding_benchmark.report import render, report_config
from aatm_coding_benchmark.runner import RunRecord
from aatm_coding_benchmark.spans import (
    best_iou,
    char_f1,
    correct_code_spans,
    iou,
    span_scores,
)
from aatm_coding_benchmark.systems.base import Evidence, PredictedCode


def test_iou_by_hand() -> None:
    assert iou((0, 10), (0, 10)) == 1.0
    assert iou((0, 10), (5, 15)) == pytest.approx(5 / 15)
    assert iou((0, 10), (10, 20)) == 0.0  # touching, no shared character
    assert iou((0, 10), (2, 4)) == pytest.approx(2 / 10)


def test_best_iou_takes_the_best_pair() -> None:
    # The gold code is annotated twice; the prediction matches the second place.
    assert best_iou([(50, 60)], [(0, 10), (50, 60)]) == 1.0
    assert best_iou([], [(0, 10)]) == 0.0


def test_char_f1_by_hand() -> None:
    # Predicted 0-10, gold 5-25: 5 shared; precision 5/10, recall 5/20.
    assert char_f1([(0, 10)], [(5, 25)]) == pytest.approx(2 * 0.5 * 0.25 / 0.75)
    assert char_f1([(0, 10)], [(20, 30)]) == 0.0
    # Overlapping predicted spans count each character once.
    assert char_f1([(0, 10), (5, 10)], [(0, 10)]) == 1.0


TEXT = "x" * 100
DOCUMENT = Document(
    doc_id="1",
    dataset="mdace",
    split="test",
    text=TEXT,
    dx_codes=frozenset({"A41.9", "R50.9", "I10"}),
    px_codes=frozenset({"0FT44ZZ"}),
    evidence=(
        EvidenceSpan(code="A41.9", code_system="ICD-10-CM", begin=0, end=10),
        EvidenceSpan(code="A41.9", code_system="ICD-10-CM", begin=50, end=60),
        EvidenceSpan(code="R50.9", code_system="ICD-10-CM", begin=20, end=30),
        EvidenceSpan(code="I10", code_system="ICD-10-CM", begin=70, end=80),
        EvidenceSpan(code="0FT44ZZ", code_system="ICD-10-PCS", begin=90, end=99),
    ),
)


def code(c: str, *spans: tuple[int, int], system: str = "ICD-10-CM") -> PredictedCode:
    return PredictedCode(
        code=c,
        code_system=system,  # type: ignore[arg-type]
        evidence=tuple(Evidence(begin=b, end=e) for b, e in spans),
    )


PREDICTED = [
    code("A41.9", (50, 60)),  # exact match with the second gold span: IoU 1
    code("R50.9", (25, 35)),  # 5 of 15 characters: IoU 1/3, char F1 0.5
    code("I10"),  # correct, no span
    code("E11.9", (0, 10)),  # wrong code: not scored
    code("0FT44ZZ", (90, 99), system="ICD-10-PCS"),  # other code system
]


def test_only_correct_codes_of_the_code_system_are_paired() -> None:
    pairs = correct_code_spans(DOCUMENT, PREDICTED)
    assert pairs == [
        ([(50, 60)], [(0, 10), (50, 60)]),
        ([], [(70, 80)]),
        ([(25, 35)], [(20, 30)]),
    ]
    assert correct_code_spans(DOCUMENT, PREDICTED, "ICD-10-PCS") == [
        ([(90, 99)], [(90, 99)])
    ]


def test_span_scores_by_hand() -> None:
    scores = span_scores(correct_code_spans(DOCUMENT, PREDICTED))
    assert (scores.correct, scores.covered) == (3, 2)
    assert scores.coverage == pytest.approx(200 / 3)
    # Covered codes: A41.9 (IoU 1) and R50.9 (IoU 1/3).
    assert scores.hit_any == 100.0
    assert scores.hit_half == 50.0
    assert scores.mean_iou == pytest.approx(100 * (1 + 1 / 3) / 2)
    # A41.9: predicted 50-60 against gold 0-10 and 50-60 (20 characters):
    # precision 1, recall 0.5, F1 2/3. R50.9: F1 0.5.
    assert scores.char_f1 == pytest.approx(100 * (2 / 3 + 0.5) / 2)


def test_no_correct_code_scores_zero() -> None:
    scores = span_scores([])
    assert (scores.correct, scores.coverage, scores.mean_iou) == (0, 0.0, 0.0)


# --- In the report, on a synthetic MDACE run ---


def test_the_report_shows_span_scores_for_mdace(tmp_path: Path) -> None:
    run_dir = tmp_path / "s2_mdace" / "run1"
    run_dir.mkdir(parents=True)
    usage = TokenUsage()
    usage.add(100, 10, "m", None)
    record = RunRecord(
        doc_id="1",
        codes=PREDICTED,
        seconds=1.0,
        usage=usage,
        finished_at="2026-12-08T00:00:00Z",
    )
    (run_dir / "results.jsonl").write_text(
        record.model_dump_json() + "\n", encoding="utf-8"
    )
    config = RunConfig.model_validate(
        {"name": "s2_mdace", "system": "s2", "dataset": "mdace", "documents": "test"}
    )
    reports = [
        r
        for system in ("ICD-10-CM", "ICD-10-PCS")
        for r in report_config(
            config,
            runs_dir=tmp_path,
            documents={"test": [DOCUMENT]},
            code_system=system,  # type: ignore[arg-type]
        )
    ]
    diagnoses, procedures = reports
    assert diagnoses.spans is not None and diagnoses.spans[0].correct == 3
    assert procedures.spans is not None and procedures.spans[0].mean_iou == 100.0
    text = render([config], reports)
    assert "Evidence spans of correctly predicted codes" in text
    assert "procedures (ICD-10-PCS)" in text
