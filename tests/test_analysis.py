"""The error-analysis tables on synthetic code sets: no dataset, no API call."""

from aatm_coding_benchmark.analysis import (
    error_table,
    error_types,
    false_negative_type,
    false_positive_type,
    injury_counts,
    is_external_cause,
    pairs_table,
    sensitivity,
    without_external_causes,
)
from aatm_coding_benchmark.metrics import bootstrap_f1, micro_prf
from aatm_coding_benchmark.report import RunScores, ScopeReport


def codes(*c: str) -> frozenset[str]:
    return frozenset(c)


def test_external_causes_are_chapter_20():
    assert all(
        is_external_cause(c) for c in ["V892XXA", "W000XXA", "X500XXA", "Y92009"]
    )
    assert not any(is_external_cause(c) for c in ["S93401A", "T7801XA", "Z9849", "I10"])


def test_false_positive_types():
    gold = codes("S93401A", "I509")
    assert false_positive_type("W000XXA", gold) == "external cause"
    assert false_positive_type("I5022", gold) == "neighbour of a gold code"
    assert false_positive_type("Z96651", gold) == "status or history (Z)"
    assert false_positive_type("K2970", gold) == "other condition"


def test_false_negative_types():
    assert false_negative_type("I509", codes("I5022")) == "neighbour predicted"
    assert false_negative_type("I509", codes("E119")) == "nothing in its category"


def test_injury_counts():
    gold = [codes("S93401A", "W000XXA", "Y92009"), codes("S83521A"), codes("I10")]
    c = injury_counts(gold, "train")
    assert (c.injury_notes, c.with_external_cause, c.external_cause_codes) == (2, 1, 2)


def test_error_types_count_each_side():
    gold = [codes("S93401A"), codes("I110", "I509")]
    predicted = [codes("S93401A", "W000XXA"), codes("I5022", "Z96651")]
    fp, fn = error_types(gold, predicted)
    assert fp == {
        "external cause": 1,
        "neighbour of a gold code": 1,
        "status or history (Z)": 1,
    }
    assert fn == {"neighbour predicted": 1, "nothing in its category": 1}


def test_without_external_causes_drops_only_chapter_20():
    assert without_external_causes([codes("S93401A", "W000XXA", "Y93E9")]) == [
        codes("S93401A")
    ]


def report(name: str, gold, runs) -> ScopeReport:
    scores = [
        RunScores(
            precision=m.precision,
            recall=m.recall,
            f1=m.f1,
            category_f1=0.0,
            macro_f1=0.0,
            documents=len(gold),
            failed=0,
            llm_calls=0.0,
            input_tokens=0.0,
            output_tokens=0.0,
            cost_usd=None,
            seconds=0.0,
        )
        for m in (micro_prf(gold, p) for p in runs)
    ]
    return ScopeReport(
        config=name,
        scope="test",
        runs=scores,
        gold=gold,
        predicted=runs,
        f1_interval=bootstrap_f1(gold, runs),
    )


GOLD = [codes("S93401A"), codes("I10"), codes("E119")]
WITH_CAUSES = [[codes("S93401A", "W000XXA", "Y92009"), codes("I10"), codes("E119")]] * 2
PLAIN = [[codes("S93401A"), codes("I10"), codes("K219")]] * 2


def test_sensitivity_removes_the_penalty_of_external_causes():
    s = sensitivity(report("agent", GOLD, WITH_CAUSES))
    assert s.f1 == [75.0, 75.0]
    assert s.f1_without == [100.0, 100.0]
    assert s.change.estimate == 25.0


def test_tables_render():
    reports = [report("agent", GOLD, WITH_CAUSES), report("model", GOLD, PLAIN)]
    errors = "\n".join(error_table(reports))
    assert "| agent | 3.0 | 2.0 | 0.0 | 0.0 | 0.0 | 2.0 |" in errors
    pairs = "\n".join(pairs_table(reports))
    assert "agent − model" in pairs
