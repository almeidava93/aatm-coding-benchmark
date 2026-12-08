"""S2, the main system: entity extraction, then aatm's agentic coder per mention.

README §4. The same extractor and mentions as S1 (`aatm_coding_benchmark.systems.s1`),
but each mention is coded by `aatm.omop.AgenticCoder` with ``standard=False`` and
``vocabularies=["ICD10CM"]``: an agent that searches ICD-10-CM with tools (semantic
and lexical search, code lookup, hierarchy) until it finds the code or concludes
there is none.

Each mention goes to the agent as an `aatm.concept_search.CodingContext`:

- ``text``: the mention;
- ``related``: the diagnosis's details, or the injury a cause of injury led to;
- ``sentence``: the line of the note;
- ``target``: the kind of code wanted, as S1's user message states it.

The coding rules S1's prompt holds (``options.rules``) reach the agent as its
``instructions`` (precisiondata/aatm#127), so the two systems differ only in their
pipeline. Every code the agent finishes with is output, whatever its confidence;
the confidence is kept as the code's ``confidence`` and in the details.
"""

import inspect
from typing import Any

from aatm.llm import LLMSettings

from aatm_coding_benchmark.codes import normalize_code
from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.paths import REPO_ROOT
from aatm_coding_benchmark.systems.base import (
    Evidence,
    PredictedCode,
    SystemOutput,
    register_system,
)
from aatm_coding_benchmark.systems.s1 import (
    KIND_LABELS,
    VOCABULARIES,
    Mention,
    check_index,
    line_of,
    mentions_from_records,
    read_option,
    read_rules,
    rules_description,
    sha256,
)
from aatm_coding_benchmark.vocabulary import CodeIndex, load_code_index

DEFAULT_MAX_TOOL_CALLS = 8
DEFAULT_TOP_K = 10


class RulesNotSupportedError(RuntimeError):
    """The pinned aatm cannot give the agent the coding rules."""


def context_of(text: str, mention: Mention) -> Any:
    """The agent's `CodingContext` for a mention of the document `text`."""
    from aatm.concept_search import CodingContext

    related: dict[str, str] = {}
    if mention.details:
        related["details"] = "; ".join(mention.details)
    if mention.injury:
        related["injury it caused"] = mention.injury
    return CodingContext(
        text=mention.text,
        related=related,
        sentence=line_of(text, mention.begin, mention.end),
        target=f"ICD-10-CM code of a {KIND_LABELS[mention.kind]}",
    )


class S2System:
    """`extractor` is an async callable: list of texts → aatm extraction results.
    `agent` has `aatm.concept_search.ConceptSearchAgent`'s ``search_many``."""

    def __init__(
        self,
        extractor: Any,
        agent: Any,
        code_index: CodeIndex,
        description: dict[str, Any],
        max_concurrency: int = 8,
    ) -> None:
        self.extractor = extractor
        self.agent = agent
        self.code_index = code_index
        self.description = description
        self.max_concurrency = max_concurrency

    async def code(self, document: Document) -> SystemOutput:
        (extraction,) = await self.extractor([document.text])
        mentions, dropped = mentions_from_records(extraction.to_records())
        contexts = [context_of(document.text, m) for m in mentions]
        results = await self.agent.search_many(
            [(c, None) for c in contexts],
            None,
            VOCABULARIES,
            max_concurrency=self.max_concurrency,
            standard=False,
        )

        entries: list[dict[str, Any]] = []
        evidence: dict[str, list[Evidence]] = {}
        best: dict[str, tuple[float | None, str | None]] = {}
        for mention, result in zip(mentions, results, strict=True):
            entry: dict[str, Any] = mention.model_dump()
            concept = result.concept
            code = concept.concept_code if concept is not None else None
            entry.update(
                chosen=code,
                confidence=result.confidence,
                rationale=result.rationale,
                error=result.error,
                usage=result.usage(),
                trace=result.trace,
            )
            if code is not None:
                entry["status"] = self.code_index.status(normalize_code(code)).value
                evidence.setdefault(code, []).append(
                    Evidence(begin=mention.begin, end=mention.end)
                )
                # A code found for several mentions keeps its highest confidence.
                if code not in best or (result.score or 0) > (best[code][0] or 0):
                    best[code] = (result.score, result.rationale)
            entries.append(entry)

        codes = [
            PredictedCode(
                code=code,
                evidence=tuple(spans),
                confidence=best[code][0],
                rationale=best[code][1],
            )
            for code, spans in evidence.items()
        ]
        details = {
            "mentions": entries,
            "dropped": dropped,
            "rejected_candidates": len(extraction.unmatched_entities),
        }
        return SystemOutput(codes=codes, details=details)

    def describe(self) -> dict[str, Any]:
        return self.description


def make_coder(
    model: str,
    retriever: Any,
    settings: LLMSettings | dict[str, Any] | None,
    max_tool_calls: int,
    top_k: int,
    rules: str | None,
) -> Any:
    """aatm's `AgenticCoder` for ICD-10-CM, given the coding rules as instructions."""
    from aatm.omop import AgenticCoder

    kwargs: dict[str, Any] = {}
    if rules is not None:
        if "instructions" not in inspect.signature(AgenticCoder).parameters:
            raise RulesNotSupportedError(
                "The pinned aatm's AgenticCoder takes no instructions, so S2 cannot "
                "get the coding rules S1 gets (precisiondata/aatm#127). Pin an aatm "
                "with it, or leave options.rules out for a smoke test."
            )
        kwargs["instructions"] = rules
    return AgenticCoder(
        model,
        retriever=retriever,
        max_tool_calls=max_tool_calls,
        top_k=top_k,
        settings=settings,
        standard=False,
        **kwargs,
    )


def describe_agent(agent: Any) -> dict[str, Any]:
    """The agent's class, tools and the prompt it searches source vocabularies with.

    The prompt is aatm's, fixed by the pinned commit; it is recorded so that a change
    of pin that changes it shows in the run's identity.
    """
    from aatm.concept_search import agent as agent_module

    cls = type(agent)
    return {
        "class": f"{cls.__module__}.{cls.__qualname__}",
        "max_tool_calls": agent.max_tool_calls,
        "top_k": agent.top_k,
        "actions": list(agent.tools.actions),
        "instructions": getattr(agent, "instructions", None),
        "system_prompt_sha256": sha256(agent_module.SOURCE_SYSTEM_PROMPT),
        "action_help_sha256": sha256(repr(sorted(agent_module.ACTION_HELP.items()))),
    }


@register_system("s2")
def build_s2(config: RunConfig) -> S2System:
    from aatm.data_models.extractors import EntityDefinitions
    from aatm.extractors.llm_extractors import SimpleLLMExtractor
    from aatm.registries.retrievers import load_retriever

    if config.model is None:
        raise ValueError("S2 needs a model")
    if config.retriever is None:
        raise ValueError("S2 needs a retriever")
    definitions_file, definitions_text = read_option(config, "definitions")
    rules = read_rules(config)
    max_tool_calls = int(config.options.get("max_tool_calls", DEFAULT_MAX_TOOL_CALLS))
    top_k = int(config.options.get("top_k", DEFAULT_TOP_K))
    settings = config.settings or None

    definitions = EntityDefinitions.from_yaml(REPO_ROOT / definitions_file)
    extractor = SimpleLLMExtractor(
        model_id=config.model, entity_definitions=definitions, settings=settings
    )
    retriever = load_retriever(config.retriever)
    check_index(retriever)
    coder = make_coder(
        config.model,
        retriever,
        settings,
        max_tool_calls,
        top_k,
        rules[1] if rules is not None else None,
    )
    description = {
        "system": "s2",
        "model": config.model,
        "settings": config.settings,
        "retriever": config.retriever,
        "vocabularies": VOCABULARIES,
        "max_tool_calls": max_tool_calls,
        "top_k": top_k,
        "definitions_file": definitions_file,
        "definitions_sha256": sha256(definitions_text),
        "definitions": definitions_text,
        "extractor_instructions_sha256": sha256(extractor.instructions),
        **rules_description(rules),
        "target_template": "ICD-10-CM code of a {kind}",
        "kind_labels": KIND_LABELS,
        "agent": describe_agent(coder.agent),
    }
    return S2System(
        extractor=extractor,
        agent=coder.agent,
        code_index=load_code_index("ICD10CM"),
        description=description,
        max_concurrency=coder.max_concurrency,
    )
