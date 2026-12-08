"""The run harness, with fake systems: no model, no data files needed."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from aatm.llm.usage import record_usage

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.metrics import align, micro_prf
from aatm_coding_benchmark.runner import (
    RunMismatchError,
    RunSummary,
    load_records,
    predictions,
    run,
    run_dir,
)
from aatm_coding_benchmark.systems import PredictedCode, SystemOutput, build_system

MODEL = "openai/fake-model"

DOCUMENTS = [
    Document(
        doc_id=f"D{i}",
        dataset="aci-bench",
        split="train",
        text=f"note {i}",
        dx_codes=frozenset({f"A0{i}"}),
    )
    for i in range(6)
]


class FakeSystem:
    """Echoes the gold codes, reports 100 input and 10 output tokens per call, and
    fails on the documents in `fail`."""

    def __init__(self, fail: set[str] | None = None, delay: float = 0.0) -> None:
        self.fail = fail or set()
        self.delay = delay
        self.calls: list[str] = []
        self.active = 0
        self.max_active = 0

    async def code(self, document: Document) -> SystemOutput:
        self.calls.append(document.doc_id)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delay)
            record_usage(100, 10, MODEL)
            if document.doc_id in self.fail:
                raise RuntimeError("model refused")
            return SystemOutput(
                codes=[PredictedCode(code=c.lower()) for c in document.dx_codes],
                details={"note_length": len(document.text)},
            )
        finally:
            self.active -= 1

    def describe(self) -> dict[str, Any]:
        return {"system": "fake", "prompt": "v1"}


def make_config(**overrides: Any) -> RunConfig:
    fields: dict[str, Any] = {
        "name": "fake_run",
        "system": "fake",
        "dataset": "aci-bench",
        "documents": "valid",
        "model": MODEL,
        "prices": {MODEL: {"input": 1.0, "output": 10.0}},
    }
    fields.update(overrides)
    return RunConfig.model_validate(fields)


def go(
    tmp_path: Path,
    system: FakeSystem,
    config: RunConfig | None = None,
    documents: list[Document] = DOCUMENTS,
    **kwargs: Any,
) -> RunSummary:
    return asyncio.run(
        run(
            config or make_config(),
            1,
            system=system,
            documents=documents,
            runs_dir=tmp_path,
            progress=False,
            **kwargs,
        )
    )


def records_of(tmp_path: Path, name: str = "fake_run") -> dict[str, Any]:
    return load_records(run_dir(name, 1, tmp_path) / "results.jsonl")


def manifest_of(tmp_path: Path, name: str = "fake_run") -> dict[str, Any]:
    path = run_dir(name, 1, tmp_path) / "manifest.json"
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def test_codes_every_document_and_scores_them(tmp_path: Path) -> None:
    summary = go(tmp_path, FakeSystem())
    assert (summary.coded, summary.failed, summary.remaining) == (6, 0, 0)

    records = records_of(tmp_path)
    assert records["D3"].codes[0].code == "A03"  # normalised from "a03"
    assert records["D3"].details == {"note_length": 6}

    gold = {d.doc_id: d.dx_codes for d in DOCUMENTS}
    _, g, p = align(gold, predictions(records))
    assert micro_prf(g, p).f1 == 100


def test_counts_tokens_and_cost_per_document(tmp_path: Path) -> None:
    summary = go(tmp_path, FakeSystem())
    record = records_of(tmp_path)["D0"]
    assert (record.usage.calls, record.usage.input_tokens) == (1, 100)
    # 100 input tokens at $1/M + 10 output tokens at $10/M
    assert record.cost_usd == pytest.approx(100e-6 + 100e-6)
    assert summary.llm_calls == 6
    assert summary.cost_usd == pytest.approx(6 * 200e-6)


def test_cost_is_unknown_without_prices(tmp_path: Path) -> None:
    summary = go(tmp_path, FakeSystem(), config=make_config(prices={}))
    assert summary.cost_usd is None
    assert summary.input_tokens == 600


def test_a_failure_is_recorded_and_scored_as_empty(tmp_path: Path) -> None:
    summary = go(tmp_path, FakeSystem(fail={"D2"}))
    assert (summary.coded, summary.failed) == (5, 1)

    records = records_of(tmp_path)
    assert records["D2"].error == "RuntimeError: model refused"
    assert records["D2"].codes == []
    assert "D2" not in predictions(records)

    gold = {d.doc_id: d.dx_codes for d in DOCUMENTS}
    _, g, p = align(gold, predictions(records))
    assert micro_prf(g, p).recall == pytest.approx(100 * 5 / 6)


def test_resume_retries_only_failed_documents(tmp_path: Path) -> None:
    go(tmp_path, FakeSystem(fail={"D2"}))
    retry = FakeSystem()
    summary = go(tmp_path, retry)
    assert retry.calls == ["D2"]
    assert (summary.coded, summary.failed) == (6, 0)
    assert len(manifest_of(tmp_path)["sessions"]) == 2


def test_resume_of_a_complete_run_does_nothing(tmp_path: Path) -> None:
    go(tmp_path, FakeSystem())
    again = FakeSystem()
    go(tmp_path, again)
    assert again.calls == []


def test_limit_leaves_the_run_incomplete(tmp_path: Path) -> None:
    summary = go(tmp_path, FakeSystem(), limit=2)
    assert (summary.coded, summary.remaining) == (2, 4)
    summary = go(tmp_path, FakeSystem())
    assert (summary.coded, summary.remaining) == (6, 0)


def test_timeout_is_recorded_as_a_failure(tmp_path: Path) -> None:
    config = make_config(timeout_seconds=0.01)
    summary = go(tmp_path, FakeSystem(delay=1), config=config, documents=DOCUMENTS[:1])
    assert summary.failed == 1
    assert records_of(tmp_path)["D0"].error == "TimeoutError"


def test_concurrency_is_bounded(tmp_path: Path) -> None:
    system = FakeSystem(delay=0.02)
    go(tmp_path, system, config=make_config(concurrency=2))
    assert system.max_active == 2


@pytest.mark.parametrize(
    "change",
    [
        {"model": "openai/another-model"},
        {"settings": {"temperature": 0}},
        {"options": {"definitions": "v2.yaml"}},
    ],
)
def test_resume_with_a_different_config_is_refused(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    go(tmp_path, FakeSystem(), limit=1)
    with pytest.raises(RunMismatchError, match="config_hash"):
        go(tmp_path, FakeSystem(), config=make_config(**change))


def test_resume_with_a_different_system_is_refused(tmp_path: Path) -> None:
    go(tmp_path, FakeSystem(), limit=1)
    changed = FakeSystem()
    changed.describe = lambda: {"system": "fake", "prompt": "v2"}  # type: ignore[method-assign]
    with pytest.raises(RunMismatchError, match="system"):
        go(tmp_path, changed)


def test_resume_with_different_documents_is_refused(tmp_path: Path) -> None:
    go(tmp_path, FakeSystem(), limit=1)
    with pytest.raises(RunMismatchError, match="documents"):
        go(tmp_path, FakeSystem(), documents=DOCUMENTS[:3])


def test_execution_settings_may_change_on_resume(tmp_path: Path) -> None:
    go(tmp_path, FakeSystem(), limit=1)
    config = make_config(concurrency=1, timeout_seconds=5, runs=5, prices={})
    assert go(tmp_path, FakeSystem(), config=config).remaining == 0


def test_manifest_records_the_set_up(tmp_path: Path) -> None:
    go(tmp_path, FakeSystem())
    manifest = manifest_of(tmp_path)
    assert manifest["run"] == 1
    assert manifest["config"]["model"] == MODEL
    assert "prices" not in manifest["config"]
    assert manifest["system"] == {"system": "fake", "prompt": "v1"}
    assert manifest["documents"]["count"] == 6
    assert manifest["aatm"]["version"]
    assert set(manifest["vocabularies"]) == {"ICD10CM", "ICD10PCS", "SNOMED"}
    session = manifest["sessions"][0]
    assert session["summary"] == {"coded": 6, "failed": 0, "remaining": 0}
    assert "commit" in session["repository"]


# --- Configs and the system registry ---


def test_config_name_defaults_to_the_file_name(tmp_path: Path) -> None:
    path = tmp_path / "s0_aci_tuning.yaml"
    path.write_text("system: s0\ndataset: aci-bench\ndocuments: tuning\n")
    config = RunConfig.from_yaml(path)
    assert config.name == "s0_aci_tuning"
    assert config.runs == 1


def test_config_rejects_unknown_fields(tmp_path: Path) -> None:
    path = tmp_path / "typo.yaml"
    path.write_text("system: s0\ndataset: aci-bench\ndocuments: tuning\nmodle: x\n")
    with pytest.raises(ValueError, match="modle"):
        RunConfig.from_yaml(path)


def test_identity_ignores_execution_settings() -> None:
    base = make_config()
    assert (
        base.identity_hash()
        == make_config(
            runs=5, concurrency=1, timeout_seconds=1, prices={}
        ).identity_hash()
    )
    assert base.identity_hash() != make_config(model="openai/x").identity_hash()


def test_build_system_knows_the_sanity_systems() -> None:
    oracle = build_system(make_config(system="oracle"))
    output = asyncio.run(oracle.code(DOCUMENTS[0]))
    assert [c.code for c in output.codes] == ["A00"]

    empty = build_system(make_config(system="empty"))
    assert asyncio.run(empty.code(DOCUMENTS[0])).codes == []


def test_build_system_rejects_unknown_systems() -> None:
    with pytest.raises(KeyError, match="oracle"):
        build_system(make_config(system="nope"))
