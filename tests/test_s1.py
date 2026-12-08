"""S1 with a fake extractor, search and model: no API call, no index."""

import asyncio
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from aatm.embedding_functions import Prompts

from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.systems.s1 import (
    Candidate,
    Choice,
    IndexNotUpToDateError,
    Mention,
    S1System,
    check_index,
    line_of,
    mentions_from_records,
    render_user,
)
from aatm_coding_benchmark.vocabulary import CodeIndex

NOTE = (
    "HPI: She slipped on ice yesterday.\n"
    "ASSESSMENT: Right ankle sprain. Possible gout. Status post kidney transplant."
)


def span(text: str) -> tuple[int, int]:
    begin = NOTE.index(text)
    return begin, begin + len(text)


@dataclass
class Record:
    key: str
    text: str
    attributes: dict[str, str] = field(default_factory=dict)
    children: dict[str, list["Record"]] = field(default_factory=dict)

    @property
    def start(self) -> int:
        return span(self.text)[0]

    @property
    def end(self) -> int:
        return span(self.text)[1]


RECORDS = [
    Record(
        "encounter_diagnosis",
        "Right ankle sprain",
        {"certainty": "confirmed"},
        {
            "cause_of_injury": [Record("cause_of_injury", "slipped on ice")],
            "diagnosis_detail": [Record("diagnosis_detail", "yesterday")],
        },
    ),
    Record("encounter_diagnosis", "Possible gout", {"certainty": "uncertain"}),
    Record("health_status", "Status post kidney transplant"),
]

DOCUMENT = Document(
    doc_id="D1",
    dataset="aci-bench",
    split="train",
    text=NOTE,
    dx_codes=frozenset({"S93.401A", "W00.0XXA", "Z94.0"}),
)

INDEX = CodeIndex.from_codes(
    "ICD10CM", valid={"S93.4", "S93.401", "S93.401A", "W00.0XXA", "Z94.0"}
)

CANDIDATES = {
    "Right ankle sprain yesterday": [
        Candidate(code="S93.401", name="Sprain of unspecified ligament of right ankle"),
        Candidate(code="S93.401A", name="..., initial encounter"),
    ],
    "slipped on ice": [
        Candidate(code="W00.0XXA", name="Fall on same level due to ice")
    ],
    "Status post kidney transplant": [],
}


async def fake_extractor(texts: list[str]) -> list[Any]:
    assert texts == [NOTE]
    return [SimpleNamespace(to_records=lambda: RECORDS, unmatched_entities=[])]


async def fake_search(query: str, vocabulary: str = "ICD10CM") -> list[Candidate]:
    return CANDIDATES[query]


class FakeLLM:
    def __init__(self, answers: dict[str, Choice]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    async def generate(self, *, system: str, user: str, output_type: type) -> Any:
        assert output_type is Choice
        self.calls.append(user)
        mention = user.split("Mention: ", 1)[1].split("\n", 1)[0]
        return self.answers[mention]


def run_s1(answers: dict[str, Choice]) -> tuple[Any, FakeLLM]:
    llm = FakeLLM(answers)
    system = S1System(fake_extractor, fake_search, llm, "Choose.", INDEX, {})
    return asyncio.run(system.code(DOCUMENT)), llm


def test_mentions_from_records() -> None:
    mentions, dropped = mentions_from_records(RECORDS)
    assert [(m.kind, m.text) for m in mentions] == [
        ("encounter_diagnosis", "Right ankle sprain"),
        ("cause_of_injury", "slipped on ice"),
        ("health_status", "Status post kidney transplant"),
    ]
    assert mentions[0].details == ["yesterday"]
    assert mentions[0].query == "Right ankle sprain yesterday"
    assert mentions[1].injury == "Right ankle sprain"
    assert dropped == [{"text": "Possible gout", "certainty": "uncertain"}]


def test_split_causes_are_each_coded_with_their_kind() -> None:
    note_records = [
        Record(
            "encounter_diagnosis",
            "Right ankle sprain",
            {"certainty": "confirmed"},
            {
                "injury_mechanism": [Record("injury_mechanism", "slipped on ice")],
                "injury_activity": [Record("injury_activity", "yesterday")],
            },
        )
    ]
    mentions, _ = mentions_from_records(note_records)
    assert [(m.kind, m.text, m.injury) for m in mentions] == [
        ("encounter_diagnosis", "Right ankle sprain", None),
        ("injury_mechanism", "slipped on ice", "Right ankle sprain"),
        ("injury_activity", "yesterday", "Right ankle sprain"),
    ]
    user = render_user(mentions[2], "line", [])
    assert "Kind of mention: activity during which an injury happened" in user


def test_conditions_coded_together_reach_the_query_and_the_model() -> None:
    note_records = [
        Record(
            "encounter_diagnosis",
            "Right ankle sprain",
            {"certainty": "confirmed"},
            {"coded_with": [Record("coded_with", "Possible gout")]},
        )
    ]
    (mention,), _ = mentions_from_records(note_records)
    assert mention.coded_with == ["Possible gout"]
    assert mention.query == "Right ankle sprain Possible gout"
    user = render_user(mention, "line", [])
    assert "Coded together with: Possible gout" in user


def test_line_of() -> None:
    begin, end = span("Right ankle sprain")
    assert line_of(NOTE, begin, end).startswith("ASSESSMENT: Right ankle sprain.")


def test_render_user_lists_candidates_and_context() -> None:
    mention = Mention(
        kind="cause_of_injury", text="slipped on ice", begin=0, end=1, injury="sprain"
    )
    user = render_user(mention, "the line", [Candidate(code="W00.0XXA", name="Fall")])
    assert "Injury it caused: sprain" in user
    assert "W00.0XXA | Fall" in user
    assert "\n\n\n" not in user


def test_codes_chosen_candidates_with_evidence() -> None:
    output, llm = run_s1(
        {
            "Right ankle sprain": Choice(code="s93.401a", rationale="initial"),
            "slipped on ice": Choice(code="W00.0XXA", rationale="ice"),
        }
    )
    assert {c.code for c in output.codes} == {"S93401A", "W000XXA"}
    sprain = next(c for c in output.codes if c.code == "S93401A")
    assert [(e.begin, e.end) for e in sprain.evidence] == [span("Right ankle sprain")]
    # No candidates for the transplant: no model call for it.
    assert len(llm.calls) == 2
    statuses = {m["text"]: m.get("status") for m in output.details["mentions"]}
    assert statuses["Right ankle sprain"] == "billable"


def test_rejects_codes_that_were_not_offered() -> None:
    output, _ = run_s1(
        {
            "Right ankle sprain": Choice(code="S93.409A", rationale="made up"),
            "slipped on ice": Choice(code=None, rationale="none fits"),
        }
    )
    assert output.codes == []
    by_text = {m["text"]: m for m in output.details["mentions"]}
    assert by_text["Right ankle sprain"]["status"] == "not_a_candidate"
    assert by_text["slipped on ice"]["chosen"] is None


def test_one_code_from_several_mentions_keeps_every_span() -> None:
    records = [
        Record("health_status", "Status post kidney transplant"),
        Record("encounter_diagnosis", "Right ankle sprain", {"certainty": "confirmed"}),
    ]

    async def extractor(texts: list[str]) -> list[Any]:
        return [SimpleNamespace(to_records=lambda: records, unmatched_entities=[])]

    async def search(query: str, vocabulary: str = "ICD10CM") -> list[Candidate]:
        return [Candidate(code="Z94.0", name="Kidney transplant status")]

    llm = FakeLLM(
        {
            "Status post kidney transplant": Choice(code="Z94.0", rationale="a"),
            "Right ankle sprain": Choice(code="Z94.0", rationale="b"),
        }
    )
    system = S1System(extractor, search, llm, "Choose.", INDEX, {})
    output = asyncio.run(system.code(DOCUMENT))
    (code,) = output.codes
    assert len(code.evidence) == 2


GEMMA_PROMPTS = Prompts(document="document", query="query")


class FakeEmbeddingFunction:
    default_prompts = GEMMA_PROMPTS

    def __init__(self, prompts: Prompts) -> None:
        self.prompts = prompts


class FakeRetriever:
    def __init__(
        self,
        found: list[Any],
        prompts: Prompts = GEMMA_PROMPTS,
    ) -> None:
        self.found = found
        self.wheres: list[Any] = []
        self.embedding_function: Any = FakeEmbeddingFunction(prompts)

    def retrieve(self, queries: list[str], where: Any = None, top_k: int = 10) -> Any:
        self.wheres.append(where)
        return SimpleNamespace(results=[self.found])


def test_refuses_an_index_without_source_names() -> None:
    retriever = FakeRetriever([])
    with pytest.raises(IndexNotUpToDateError, match="aatm init"):
        check_index(retriever)
    assert retriever.wheres == [{"expression_vocabulary_id": {"$in": ["ICD10CM"]}}]


def test_refuses_an_index_built_without_prompts() -> None:
    retriever = FakeRetriever([object()], prompts=Prompts(document=None, query=None))
    with pytest.raises(IndexNotUpToDateError, match="Overwrite"):
        check_index(retriever)
    assert retriever.wheres == []


def test_accepts_an_up_to_date_index() -> None:
    check_index(FakeRetriever([object()]))


def test_accepts_a_retriever_without_prompts() -> None:
    retriever = FakeRetriever([object()])
    retriever.embedding_function = object()
    check_index(retriever)
