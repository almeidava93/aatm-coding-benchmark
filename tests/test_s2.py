"""S2 with a fake extractor and agent: no API call, no index."""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from aatm.concept_search import CodingContext, ConceptSearchAgent
from test_s1 import DOCUMENT, INDEX, NOTE, RECORDS, fake_extractor

from aatm_coding_benchmark.systems.s1 import Mention, mentions_from_records
from aatm_coding_benchmark.systems.s2 import (
    S2System,
    context_of,
    describe_agent,
    make_coder,
)


def concept(code: str) -> Any:
    return SimpleNamespace(concept_code=code)


def result(
    code: str | None, confidence: str | None = "high", score: float = 0.9
) -> Any:
    return SimpleNamespace(
        concept=concept(code) if code else None,
        confidence=confidence if code else None,
        score=score if code else None,
        rationale=f"because {code}",
        error=None,
        trace=[{"action": "finish"}],
        usage=lambda: {"tool_calls": 1},
    )


class FakeAgent:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[Any] = []

    async def search_many(
        self,
        items: list[tuple[CodingContext, Any]],
        domain: Any,
        vocabularies: Any,
        max_concurrency: int = 8,
        standard: bool = True,
    ) -> list[Any]:
        self.calls.append((items, domain, vocabularies, standard))
        return [self.answers[context.text] for context, _ in items]


def run_s2(answers: dict[str, Any]) -> tuple[Any, FakeAgent]:
    agent = FakeAgent(answers)
    system = S2System(fake_extractor, agent, INDEX, {})
    return asyncio.run(system.code(DOCUMENT)), agent


def test_context_carries_the_conditions_coded_together() -> None:
    mention = Mention(
        kind="encounter_diagnosis",
        text="Right ankle sprain",
        begin=NOTE.index("Right ankle sprain"),
        end=NOTE.index("Right ankle sprain") + 18,
        coded_with=["gout", "kidney transplant"],
    )
    assert context_of(NOTE, mention).related == {
        "coded together with": "gout; kidney transplant"
    }


def test_context_of_a_diagnosis_and_a_cause() -> None:
    mentions, _ = mentions_from_records(RECORDS)
    diagnosis, cause, status = (context_of(NOTE, m) for m in mentions)
    assert diagnosis.text == "Right ankle sprain"
    assert diagnosis.related == {"details": "yesterday"}
    assert diagnosis.sentence == (
        "ASSESSMENT: Right ankle sprain. Possible gout. Status post kidney transplant."
    )
    assert diagnosis.target == (
        "ICD-10-CM code of a diagnosis addressed at this encounter"
    )
    assert cause.related == {"injury it caused": "Right ankle sprain"}
    assert cause.target == "ICD-10-CM code of a cause of an injury (external cause)"
    assert status.related == {}
    assert status.target == "ICD-10-CM code of a health status or history"


def test_codes_every_confirmed_mention_with_the_agent() -> None:
    output, agent = run_s2(
        {
            "Right ankle sprain": result("S93.401A"),
            "slipped on ice": result("W00.0XXA", "low", 0.3),
            "Status post kidney transplant": result("Z94.0", "medium", 0.6),
        }
    )
    ((items, domain, vocabularies, standard),) = agent.calls
    assert [c.text for c, _ in items] == [
        "Right ankle sprain",
        "slipped on ice",
        "Status post kidney transplant",
    ]
    assert (domain, vocabularies, standard) == (None, ["ICD10CM"], False)
    # Every code is output, a low-confidence one too.
    assert {c.code: c.confidence for c in output.codes} == {
        "S93401A": 0.9,
        "W000XXA": 0.3,
        "Z940": 0.6,
    }
    sprain = next(c for c in output.codes if c.code == "S93401A")
    assert [(e.begin, e.end) for e in sprain.evidence] == [
        (NOTE.index("Right ankle sprain"), NOTE.index("Right ankle sprain") + 18)
    ]
    assert output.details["dropped"] == [
        {"text": "Possible gout", "certainty": "uncertain"}
    ]
    statuses = [m["status"] for m in output.details["mentions"]]
    assert statuses == ["billable", "billable", "billable"]


def test_a_mention_without_a_code_is_dropped() -> None:
    output, _ = run_s2(
        {
            "Right ankle sprain": result("S93.401A"),
            "slipped on ice": result(None),
            "Status post kidney transplant": result(None),
        }
    )
    assert [c.code for c in output.codes] == ["S93401A"]
    assert output.details["mentions"][1]["chosen"] is None


def test_one_code_from_several_mentions_keeps_every_span_and_its_best_confidence() -> (
    None
):
    output, _ = run_s2(
        {
            "Right ankle sprain": result("S93.401A", "low", 0.3),
            "slipped on ice": result("S93.401A", "high", 0.9),
            "Status post kidney transplant": result(None),
        }
    )
    (code,) = output.codes
    assert len(code.evidence) == 2
    assert code.confidence == 0.9
    assert code.rationale == "because S93.401A"


def test_the_rules_reach_the_agent_as_instructions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import aatm.omop

    made: dict[str, Any] = {}

    class RecordingCoder:
        def __init__(self, model_id: Any, **kwargs: Any) -> None:
            made.update(kwargs, model_id=model_id)

    monkeypatch.setattr(aatm.omop, "AgenticCoder", RecordingCoder)
    make_coder("m", "retriever", None, 8, 10, "Use Z codes for history.")
    assert made["instructions"] == "Use Z codes for history."
    assert made["standard"] is False


def test_describes_the_agent_with_its_system_prompt_and_rules() -> None:
    tools = SimpleNamespace(actions=["semantic_search", "hierarchy"])
    agent = ConceptSearchAgent(
        SimpleNamespace(), tools, instructions="Use Z codes for history."
    )
    described = describe_agent(agent)
    assert described["system_prompt"].endswith(
        "Task instructions:\nUse Z codes for history.\n"
    )
    assert "from ICD10CM" in described["system_prompt"]
    assert described["actions"] == ["semantic_search", "hierarchy"]
    assert (described["max_tool_calls"], described["top_k"]) == (8, 10)
