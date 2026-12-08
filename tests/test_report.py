"""The report on synthetic runs: no dataset, no API call."""

from pathlib import Path

import pytest
from aatm.llm.usage import TokenUsage

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.report import (
    IncompleteRunError,
    mean_sd,
    render,
    report_config,
    scopes_of,
)
from aatm_coding_benchmark.runner import RunRecord
from aatm_coding_benchmark.systems.base import PredictedCode


def doc(doc_id: str, split: str, *codes: str) -> Document:
    return Document(
        doc_id=doc_id,
        dataset="aci-bench",
        split=split,
        text="note",
        dx_codes=frozenset(codes),
    )


TRAIN = [doc("A", "train", "I10"), doc("B", "train", "E119")]
TEST = [doc("C", "test", "K219"), doc("D", "test", "J029", "I10")]
DOCUMENTS = {"all": TRAIN + TEST, "test": TEST}


def config(name: str, documents: str = "all", **extra: object) -> RunConfig:
    return RunConfig.model_validate(
        {
            "name": name,
            "system": "s0",
            "dataset": "aci-bench",
            "documents": documents,
            **extra,
        }
    )


def write_run(
    runs_dir: Path,
    name: str,
    number: int,
    codes: dict[str, list[str]],
    cost: float | None = 0.01,
) -> None:
    run_dir = runs_dir / name / f"run{number}"
    run_dir.mkdir(parents=True)
    usage = TokenUsage()
    usage.add(100, 10, "m", None)
    lines = [
        RunRecord(
            doc_id=doc_id,
            codes=[PredictedCode(code=c) for c in doc_codes],
            seconds=2.0,
            usage=usage,
            cost_usd=cost,
            finished_at="2026-12-08T00:00:00Z",
        ).model_dump_json()
        for doc_id, doc_codes in codes.items()
    ]
    (run_dir / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


PERFECT = {"A": ["I10"], "B": ["E11.9"], "C": ["K21.9"], "D": ["J02.9", "I10"]}
HALF = {"A": ["I10"], "B": ["E11.8"], "C": ["K21.9"], "D": ["J02.9"]}


def test_mean_sd() -> None:
    assert mean_sd([50.0]) == "50.0"
    assert mean_sd([40.0, 60.0]) == "50.0 ± 14.1"


def test_the_whole_dataset_is_also_scored_on_the_test_split() -> None:
    assert scopes_of(config("x", "all")) == ["all", "test"]
    assert scopes_of(config("x", "tuning")) == ["tuning"]


def test_scores_every_run_on_each_scope(tmp_path: Path) -> None:
    write_run(tmp_path, "s", 1, PERFECT)
    write_run(tmp_path, "s", 2, HALF)
    whole, test = report_config(config("s"), tmp_path, DOCUMENTS)
    assert (whole.scope, test.scope) == ("all", "test")
    assert [r.f1 for r in whole.runs] == [100.0, pytest.approx(200 * 3 / (6 + 1 + 2))]
    assert [r.recall for r in test.runs] == [100.0, pytest.approx(200 / 3)]
    assert test.runs[0].documents == 2
    assert whole.runs[0].cost_usd == pytest.approx(0.01)
    assert whole.runs[0].llm_calls == 1.0
    assert whole.f1_interval.estimate == pytest.approx((100.0 + 200 / 3) / 2)


def test_refuses_an_incomplete_run(tmp_path: Path) -> None:
    write_run(tmp_path, "s", 1, {k: v for k, v in PERFECT.items() if k != "D"})
    with pytest.raises(IncompleteRunError, match="1 of 4"):
        report_config(config("s"), tmp_path, DOCUMENTS)
    (whole, _test) = report_config(
        config("s"), tmp_path, DOCUMENTS, allow_incomplete=True
    )
    assert whole.runs[0].recall == pytest.approx(300 / 5)


def test_cost_is_unknown_when_a_record_has_none(tmp_path: Path) -> None:
    write_run(tmp_path, "s", 1, PERFECT, cost=None)
    (whole, _test) = report_config(config("s"), tmp_path, DOCUMENTS)
    assert whole.runs[0].cost_usd is None


def test_prices_tokens_with_the_config_prices(tmp_path: Path) -> None:
    write_run(tmp_path, "s", 1, PERFECT, cost=None)
    priced = config("s", prices={"m": {"input": 2.0, "output": 10.0}})
    (whole, _test) = report_config(priced, tmp_path, DOCUMENTS)
    # 100 input and 10 output tokens per document: (200 + 100) / 1e6 USD.
    assert whole.runs[0].cost_usd == pytest.approx(300 / 1e6)


def test_render_compares_configs_and_quotes_the_paper(tmp_path: Path) -> None:
    write_run(tmp_path, "a", 1, PERFECT)
    write_run(tmp_path, "b", 1, HALF)
    configs = [config("a"), config("b")]
    reports = [r for c in configs for r in report_config(c, tmp_path, DOCUMENTS)]
    text = render(configs, reports)
    assert "## aci-bench, whole dataset (4 documents)" in text
    assert "## aci-bench, test split (2 documents)" in text
    assert "| a − b | +33.3 |" in text
    assert "| Symphony | 75.0 ± 1.2 | 56.0 ± 2.0 | 64.1 ± 1.7 |" in text
    assert text.count("Symphony") == 1  # only with the whole dataset
    assert "| a | 100.0 | 100.0 | +0.0 |" in text


def test_no_run_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        report_config(config("missing"), tmp_path, DOCUMENTS)
