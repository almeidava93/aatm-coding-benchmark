"""ICD-10-PCS procedures on MDACE (#19): S0, S1 and S2 code them and the report
scores them apart from diagnoses. Fakes only: no API call, no index."""

import asyncio
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.report import score_run
from aatm_coding_benchmark.runner import RunRecord, predictions
from aatm_coding_benchmark.systems.base import PredictedCode
from aatm_coding_benchmark.systems.s0 import (
    CodedDiagnosis,
    CodedProcedure,
    InpatientCodingAnswer,
    S0System,
)
from aatm_coding_benchmark.systems.s1 import (
    Candidate,
    Choice,
    ProcedureChoice,
    S1System,
    mentions_from_records,
    render_user,
)
from aatm_coding_benchmark.systems.s2 import S2System, context_of
from aatm_coding_benchmark.vocabulary import CodeIndex

TEXT = (
    "=== Discharge summary (Report) ===\n"
    "Acute cholecystitis.\n"
    "Procedure: laparoscopic cholecystectomy on hospital day 2."
)
DOCUMENT = Document(
    doc_id="100",
    dataset="mdace",
    split="train",
    text=TEXT,
    dx_codes=frozenset({"K81.0"}),
    px_codes=frozenset({"0FT44ZZ"}),
)
CM = CodeIndex.from_codes("ICD10CM", valid={"K81", "K81.0"})
PCS = CodeIndex.from_codes("ICD10PCS", valid={"0FT44ZZ"})


def at(text: str) -> tuple[int, int]:
    begin = TEXT.index(text)
    return begin, begin + len(text)


@dataclass
class Record:
    key: str
    text: str
    attributes: dict[str, str] = field(default_factory=dict)
    children: dict[str, list["Record"]] = field(default_factory=dict)

    @property
    def start(self) -> int:
        return at(self.text)[0]

    @property
    def end(self) -> int:
        return at(self.text)[1]


RECORDS = [
    Record("encounter_diagnosis", "Acute cholecystitis", {"certainty": "confirmed"}),
    Record(
        "procedure",
        "laparoscopic cholecystectomy",
        children={"procedure_detail": [Record("procedure_detail", "hospital day 2")]},
    ),
]


async def fake_extractor(texts: list[str]) -> list[Any]:
    return [SimpleNamespace(to_records=lambda: RECORDS, unmatched_entities=[])]


class FakeLLM:
    def __init__(self, answers: dict[type, Any]) -> None:
        self.answers = answers
        self.calls: list[dict[str, Any]] = []

    async def generate(self, *, system: str, user: str, output_type: type) -> Any:
        self.calls.append({"user": user, "output_type": output_type})
        return self.answers[output_type]


def by_system(codes: list[PredictedCode]) -> set[tuple[str, str]]:
    return {(c.code_system, c.code) for c in codes}


# --- Mentions ---


def test_procedure_mentions_go_to_icd10pcs_with_their_details() -> None:
    mentions, _ = mentions_from_records(RECORDS)
    procedure = mentions[1]
    assert procedure.kind == "procedure"
    assert procedure.code_system == "ICD-10-PCS"
    assert procedure.details == ["hospital day 2"]
    assert mentions[0].code_system == "ICD-10-CM"
    user = render_user(procedure, "line", [Candidate(code="0FT44ZZ", name="...")])
    assert "Candidate ICD-10-PCS codes:" in user
    assert "procedure performed during this stay" in user


# --- S0 ---


def test_s0_answers_with_procedures_on_mdace() -> None:
    answer = InpatientCodingAnswer(
        diagnoses=[
            CodedDiagnosis(code="K81.0", description="...", evidence="cholecystitis")
        ],
        procedures=[
            CodedProcedure(
                code="0FT44ZZ", description="...", evidence="cholecystectomy"
            )
        ],
    )
    llm = FakeLLM({InpatientCodingAnswer: answer})
    system = S0System(llm, "prompt", CM, {}, procedure_index=PCS)
    output = asyncio.run(system.code(DOCUMENT))
    assert llm.calls[0]["output_type"] is InpatientCodingAnswer
    assert by_system(output.codes) == {
        ("ICD-10-CM", "K810"),
        ("ICD-10-PCS", "0FT44ZZ"),
    }
    statuses = [entry["status"] for entry in output.details["answer"]]
    assert statuses == ["billable", "billable"]


# --- S1 ---


def test_s1_searches_icd10pcs_for_procedures() -> None:
    searched: list[tuple[str, str]] = []

    async def search(query: str, vocabulary: str) -> list[Candidate]:
        searched.append((query, vocabulary))
        code = "0FT44ZZ" if vocabulary == "ICD10PCS" else "K81.0"
        return [Candidate(code=code, name="...")]

    llm = FakeLLM(
        {
            Choice: Choice(code="K81.0", rationale="r"),
            ProcedureChoice: ProcedureChoice(code="0FT44ZZ", rationale="r"),
        }
    )
    system = S1System(fake_extractor, search, llm, "p", CM, {}, procedure_index=PCS)
    output = asyncio.run(system.code(DOCUMENT))
    assert searched == [
        ("Acute cholecystitis", "ICD10CM"),
        ("laparoscopic cholecystectomy hospital day 2", "ICD10PCS"),
    ]
    assert by_system(output.codes) == {
        ("ICD-10-CM", "K810"),
        ("ICD-10-PCS", "0FT44ZZ"),
    }


# --- S2 ---


class FakeAgent:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], Any]] = []

    async def search_many(
        self, items: Any, domain: Any, vocabularies: Any, **_: Any
    ) -> list[Any]:
        self.calls.append(([c.text for c, _ in items], vocabularies))
        code = "0FT44ZZ" if vocabularies == ["ICD10PCS"] else "K81.0"
        return [
            SimpleNamespace(
                concept=SimpleNamespace(concept_code=code),
                confidence="high",
                score=0.9,
                rationale="r",
                error=None,
                trace=[],
                usage=dict,
            )
            for _ in items
        ]


def test_s2_codes_procedures_in_an_icd10pcs_batch() -> None:
    agent = FakeAgent()
    system = S2System(fake_extractor, agent, CM, {}, procedure_index=PCS)
    output = asyncio.run(system.code(DOCUMENT))
    assert agent.calls == [
        (["Acute cholecystitis"], ["ICD10CM"]),
        (["laparoscopic cholecystectomy"], ["ICD10PCS"]),
    ]
    assert by_system(output.codes) == {
        ("ICD-10-CM", "K810"),
        ("ICD-10-PCS", "0FT44ZZ"),
    }
    mentions, _ = mentions_from_records(RECORDS)
    assert context_of(TEXT, mentions[1]).target == (
        "ICD-10-PCS code of a procedure performed during this stay"
    )


# --- Scoring ---


def record(*codes: PredictedCode) -> RunRecord:
    return RunRecord(
        doc_id="100",
        codes=list(codes),
        seconds=1.0,
        usage={"calls": 1, "input_tokens": 1, "output_tokens": 1},
        finished_at="2026-12-08T00:00:00",
    )


def test_diagnoses_and_procedures_are_scored_apart() -> None:
    records = {
        "100": record(
            PredictedCode(code="K81.0"),
            PredictedCode(code="0FT44ZZ", code_system="ICD-10-PCS"),
            PredictedCode(code="0FT40ZZ", code_system="ICD-10-PCS"),
        )
    }
    assert predictions(records) == {"100": ["K810"]}
    assert predictions(records, "ICD-10-PCS") == {"100": ["0FT44ZZ", "0FT40ZZ"]}
    dx, _, _ = score_run({"100": DOCUMENT.dx_codes}, records)
    px, _, _ = score_run({"100": DOCUMENT.px_codes}, records, code_system="ICD-10-PCS")
    assert (dx.precision, dx.recall) == (100.0, 100.0)
    assert (px.precision, px.recall) == (50.0, 100.0)


def test_old_records_without_a_code_system_are_diagnoses() -> None:
    old = RunRecord.model_validate(
        {
            "doc_id": "D1",
            "codes": [{"code": "I10"}],
            "seconds": 1.0,
            "usage": {"calls": 1, "input_tokens": 1, "output_tokens": 1},
            "finished_at": "2026-12-08T00:00:00",
        }
    )
    assert old.codes[0].code_system == "ICD-10-CM"
