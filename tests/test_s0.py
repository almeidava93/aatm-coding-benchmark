"""S0 with a fake model: no API call."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.systems import build_system
from aatm_coding_benchmark.systems.evidence import find_span
from aatm_coding_benchmark.systems.s0 import CodedDiagnosis, CodingAnswer, S0System
from aatm_coding_benchmark.vocabulary import CodeIndex

NOTE = "ASSESSMENT AND PLAN:\n1. Type 2 diabetes,\nuncontrolled. 2. Hypertension."

DOCUMENT = Document(
    doc_id="D1",
    dataset="aci-bench",
    split="train",
    text=NOTE,
    dx_codes=frozenset({"E11.65", "I10"}),
)

INDEX = CodeIndex.from_codes("ICD10CM", valid={"E11", "E11.65", "I10"})


class FakeLLM:
    def __init__(self, answer: CodingAnswer) -> None:
        self.answer = answer
        self.calls: list[dict[str, Any]] = []

    async def generate(self, *, system: str, user: str, output_type: type) -> Any:
        self.calls.append({"system": system, "user": user, "output_type": output_type})
        return self.answer


def diagnosis(code: str, evidence: str = "Hypertension") -> CodedDiagnosis:
    return CodedDiagnosis(code=code, description="...", evidence=evidence)


def run_s0(*diagnoses: CodedDiagnosis) -> tuple[Any, FakeLLM]:
    llm = FakeLLM(CodingAnswer(diagnoses=list(diagnoses)))
    system = S0System(llm, "You are a coder.", INDEX, {"system": "s0"})
    return asyncio.run(system.code(DOCUMENT)), llm


def test_sends_the_prompt_and_the_note() -> None:
    _, llm = run_s0(diagnosis("I10"))
    (call,) = llm.calls
    assert call["system"] == "You are a coder."
    assert NOTE in call["user"]
    assert call["output_type"] is CodingAnswer


def test_returns_normalised_codes_with_evidence() -> None:
    output, _ = run_s0(
        diagnosis("E11.65", "Type 2 diabetes, uncontrolled"),  # reflowed line break
        diagnosis("i10", "Hypertension"),
    )
    assert [c.code for c in output.codes] == ["E1165", "I10"]
    span = output.codes[0].evidence[0]
    assert NOTE[span.begin : span.end] == "Type 2 diabetes,\nuncontrolled"


def test_keeps_codes_outside_the_vocabulary_and_labels_them() -> None:
    output, _ = run_s0(diagnosis("E11"), diagnosis("Q99.999"), diagnosis("I10"))
    # Scored as predicted: non-billable and unknown codes are false positives.
    assert [c.code for c in output.codes] == ["E11", "Q99999", "I10"]
    statuses = [entry["status"] for entry in output.details["answer"]]
    assert statuses == ["non_billable", "unknown", "billable"]


def test_skips_an_empty_code_but_records_it() -> None:
    output, _ = run_s0(diagnosis(" . "), diagnosis("I10"))
    assert [c.code for c in output.codes] == ["I10"]
    assert output.details["answer"][0]["status"] == "unparseable"


def test_evidence_not_in_the_note_gives_no_span() -> None:
    output, _ = run_s0(diagnosis("I10", "high blood pressure"))
    assert output.codes[0].evidence == ()
    assert output.details["answer"][0]["evidence_found"] is False


# --- find_span ---


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("Hypertension", "Hypertension"),
        ("hypertension", "Hypertension"),
        ("Type 2 diabetes, uncontrolled", "Type 2 diabetes,\nuncontrolled"),
        ("  Hypertension.  ", "Hypertension."),
    ],
)
def test_find_span(quote: str, expected: str) -> None:
    span = find_span(NOTE, quote)
    assert span is not None
    assert NOTE[span.begin : span.end] == expected


@pytest.mark.parametrize("quote", ["", "   ", "asthma", "diabetes (type 2"])
def test_find_span_without_a_match(quote: str) -> None:
    assert find_span(NOTE, quote) is None


# --- Building from a config ---


def config(**options: Any) -> RunConfig:
    return RunConfig(
        name="s0_test",
        system="s0",
        dataset="aci-bench",
        documents="tuning",
        model="openai/gpt-5.4-2026-03-05",
        options=options,
    )


def test_build_needs_a_prompt() -> None:
    with pytest.raises(ValueError, match="prompt"):
        build_system(config())


def test_build_describes_the_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "aatm_coding_benchmark.systems.s0.load_code_index", lambda vocabulary: INDEX
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    system = build_system(config(prompt="configs/prompts/s0_v1.md"))
    description = system.describe()
    prompt = Path("configs/prompts/s0_v1.md")
    assert description["prompt"] == (Path(__file__).parents[1] / prompt).read_text(
        encoding="utf-8"
    )
    assert description["model"] == "openai/gpt-5.4-2026-03-05"
    assert "diagnoses" in description["output_schema"]["properties"]
