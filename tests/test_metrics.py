"""The scorer (README §6), on small examples worked out by hand."""

import pytest

from aatm_coding_benchmark.metrics import (
    Codes,
    align,
    bootstrap_f1,
    category_prf,
    macro_f1,
    micro_prf,
    paired_bootstrap_f1,
    to_categories,
)


def codes(*values: str) -> Codes:
    return frozenset(values)


# Three documents:
#   gold {A, B}  predicted {A}     -> tp 1, fp 0, fn 1
#   gold {C}     predicted {C, E}  -> tp 1, fp 1, fn 0
#   gold {D}     predicted {}      -> tp 0, fp 0, fn 1
GOLD = [codes("A", "B"), codes("C"), codes("D")]
PREDICTED = [codes("A"), codes("C", "E"), codes()]


def test_micro_prf_by_hand() -> None:
    result = micro_prf(GOLD, PREDICTED)
    assert (result.tp, result.fp, result.fn) == (2, 1, 2)
    assert result.precision == pytest.approx(100 * 2 / 3)
    assert result.recall == pytest.approx(100 * 2 / 4)
    assert result.f1 == pytest.approx(100 * 4 / 7)  # 2·tp / (2·tp + fp + fn)


def test_micro_f1_is_the_harmonic_mean() -> None:
    result = micro_prf(GOLD, PREDICTED)
    p, r = result.precision, result.recall
    assert result.f1 == pytest.approx(2 * p * r / (p + r))


def test_perfect_and_empty_predictions() -> None:
    assert micro_prf(GOLD, GOLD).f1 == 100
    empty = micro_prf(GOLD, [codes()] * 3)
    assert (empty.precision, empty.recall, empty.f1) == (0, 0, 0)


def test_documents_without_gold_codes() -> None:
    # Nothing to find: recall is 0 by convention, and any prediction is a false positive.
    result = micro_prf([codes()], [codes("A")])
    assert (result.tp, result.fp, result.fn) == (0, 1, 0)
    assert result.f1 == 0


def test_macro_f1_by_hand() -> None:
    # Per gold code: A 100, B 0, C 100, D 0. E is never gold, so it has no F1.
    assert macro_f1(GOLD, PREDICTED) == pytest.approx(50)


def test_macro_f1_without_gold_codes() -> None:
    assert macro_f1([codes()], [codes("A")]) == 0


def test_categories() -> None:
    assert to_categories(codes("E1165", "E119", "I10")) == codes("E11", "I10")


def test_category_scores_forgive_the_wrong_subcode() -> None:
    gold, predicted = [codes("E1165")], [codes("E119")]
    assert micro_prf(gold, predicted).f1 == 0
    assert category_prf(gold, predicted).f1 == 100


def test_mismatched_lengths_are_rejected() -> None:
    with pytest.raises(ValueError, match="align"):
        micro_prf(GOLD, PREDICTED[:2])


# --- align ---


def test_align_normalizes_and_fills_missing_predictions() -> None:
    doc_ids, gold, predicted = align(
        {"d2": ["e11.9"], "d1": ["I10", "I10"]},
        {"d1": ["i10 "]},
    )
    assert doc_ids == ["d1", "d2"]
    assert gold == [codes("I10"), codes("E119")]
    assert predicted == [codes("I10"), codes()]  # d2 failed: an empty prediction


def test_align_rejects_predictions_for_unknown_documents() -> None:
    with pytest.raises(ValueError, match="unknown"):
        align({"d1": ["I10"]}, {"d9": ["I10"]})


def test_align_rejects_a_string_as_codes() -> None:
    with pytest.raises(TypeError):
        align({"d1": "I10"}, {})


# --- Bootstrap ---

# 40 documents with one gold code each; system A finds 36, system B finds 16.
MANY_GOLD = [codes(f"C{i}") for i in range(40)]
SYSTEM_A = [g if i % 10 else codes() for i, g in enumerate(MANY_GOLD)]
SYSTEM_B = [g if i % 5 in (0, 1) else codes("X") for i, g in enumerate(MANY_GOLD)]


def test_bootstrap_interval_contains_the_estimate() -> None:
    result = bootstrap_f1(MANY_GOLD, [SYSTEM_A], n_resamples=2000)
    assert result.estimate == pytest.approx(micro_prf(MANY_GOLD, SYSTEM_A).f1)
    assert result.low <= result.estimate <= result.high
    assert result.low < result.high


def test_bootstrap_of_a_perfect_system_is_a_point() -> None:
    result = bootstrap_f1(MANY_GOLD, [MANY_GOLD], n_resamples=500)
    assert (result.low, result.estimate, result.high) == (100, 100, 100)


def test_bootstrap_estimate_is_the_mean_over_runs() -> None:
    result = bootstrap_f1(MANY_GOLD, [SYSTEM_A, SYSTEM_B], n_resamples=500)
    expected = (
        micro_prf(MANY_GOLD, SYSTEM_A).f1 + micro_prf(MANY_GOLD, SYSTEM_B).f1
    ) / 2
    assert result.estimate == pytest.approx(expected)


def test_bootstrap_is_reproducible_with_a_seed() -> None:
    first = bootstrap_f1(MANY_GOLD, [SYSTEM_A], n_resamples=500, seed=1)
    second = bootstrap_f1(MANY_GOLD, [SYSTEM_A], n_resamples=500, seed=1)
    assert first == second


def test_paired_bootstrap_of_a_system_with_itself_is_zero() -> None:
    result = paired_bootstrap_f1(MANY_GOLD, [SYSTEM_A], [SYSTEM_A], n_resamples=500)
    assert (result.low, result.estimate, result.high) == (0, 0, 0)


def test_paired_bootstrap_detects_a_clear_difference() -> None:
    result = paired_bootstrap_f1(MANY_GOLD, [SYSTEM_A], [SYSTEM_B], n_resamples=2000)
    assert result.estimate > 0
    assert 0 not in result


def test_paired_bootstrap_is_antisymmetric() -> None:
    a_minus_b = paired_bootstrap_f1(MANY_GOLD, [SYSTEM_A], [SYSTEM_B], n_resamples=500)
    b_minus_a = paired_bootstrap_f1(MANY_GOLD, [SYSTEM_B], [SYSTEM_A], n_resamples=500)
    assert b_minus_a.estimate == pytest.approx(-a_minus_b.estimate)
    assert b_minus_a.low == pytest.approx(-a_minus_b.high)


@pytest.mark.parametrize("confidence", [0, 1, 1.5])
def test_invalid_confidence_is_rejected(confidence: float) -> None:
    with pytest.raises(ValueError):
        bootstrap_f1(MANY_GOLD, [SYSTEM_A], n_resamples=10, confidence=confidence)


def test_no_runs_is_rejected() -> None:
    with pytest.raises(ValueError):
        bootstrap_f1(MANY_GOLD, [], n_resamples=10)
