"""The error sampler's pure parts on synthetic data: no dataset, no API call."""

import pytest

from aatm_coding_benchmark.error_sample import (
    Error,
    cause_key,
    draw,
    errors_of,
    read_labels,
    summary,
)


def test_errors_are_false_positives_and_negatives():
    gold = {"A": frozenset({"I10", "E119"})}
    records = {"A": {"codes": [{"code": "I10"}, {"code": "R51.9"}]}}
    assert errors_of(gold, records) == [
        Error("A", "FP", "R519"),
        Error("A", "FN", "E119"),
    ]


def test_draw_is_fixed_by_the_seed():
    errors = [Error(f"D{i}", "FP", "I10") for i in range(20)]
    assert draw(errors, 5, 1) == draw(errors, 5, 1)
    assert len(draw(errors, 50, 1)) == 20


SHEET = """# Error sample: s2, run 5, test split

3 of the run's 9 errors, drawn with seed 1.

## 1. D1, FP W000XXA (Fall)

- **Cause:** questionable gold
- **Reason:** x

## 2. D1, FN I10 (Hypertension)

- **Cause:** selection error
- **Reason:** y

## 3. D2, FP Z98890 (Other)

- **Cause:** questionable gold
- **Reason:** z
"""


def test_labels_split_questionable_gold_by_external_cause():
    labels = read_labels(SHEET)
    assert [cause_key(x) for x in labels] == [
        "questionable gold: external cause",
        "selection error",
        "questionable gold: other",
    ]
    text = summary("s2", SHEET)
    assert "| selection error | 0 | 1 | 1 | 33% |" in text
    assert "| **all** | 2 | 1 | 3 | 100% |" in text
    assert "run 5 (of 9)" in text


def test_unlabelled_errors_are_refused():
    with pytest.raises(ValueError):
        read_labels(SHEET.replace("selection error", ""))
