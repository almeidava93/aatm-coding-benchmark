"""S2, the main system: entity extraction, then aatm's agentic coder per mention.

README §4. The same extractor and mentions as S1 (`aatm_coding_benchmark.systems.s1`),
but each mention is coded by `aatm.omop.AgenticCoder` with ``standard=False`` and
``vocabularies=["ICD10CM"]``: an agent that searches ICD-10-CM with tools (semantic
and lexical search, code lookup, hierarchy) until it finds the code or concludes
there is none.

Each mention goes to the agent as an `aatm.concept_search.CodingContext`:

- ``text``: the mention;
- ``related``: the diagnosis's details and the conditions coded together with it,
  or the injury a cause of injury led to;
- ``sentence``: the line of the note;
- ``target``: the kind of code wanted, as S1's user message states it.

The coding rules S1's prompt holds (``options.rules``) reach the agent as its
``instructions`` (precisiondata/aatm#127), so the two systems differ only in their
pipeline. Every code the agent finishes with is output, whatever its confidence;
the confidence is kept as the code's ``confidence`` and in the details.

On MDACE, procedure mentions are coded by the same agent searching ICD-10-PCS
(``vocabularies=["ICD10PCS"]``), in a batch of their own, with a target naming an
ICD-10-PCS code.
"""

from typing import Any

from aatm.llm import LLMSettings

from aatm_coding_benchmark.codes import normalize_code
from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import CodeSystem, Document
from aatm_coding_benchmark.paths import REPO_ROOT
from aatm_coding_benchmark.systems.base import (
    Evidence,
    PredictedCode,
    SystemOutput,
    register_system,
)
from aatm_coding_benchmark.systems.s1 import (
    ALL_KIND_LABELS,
    KIND_LABELS,
    PROCEDURE_LABELS,
    VOCABULARIES,
    VOCABULARY_OF,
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


def context_of(text: str, mention: Mention) -> Any:
    """The agent's `CodingContext` for a mention of the document `text`."""
    from aatm.concept_search import CodingContext

    related: dict[str, str] = {}
    if mention.details:
        related["details"] = "; ".join(mention.details)
    if mention.injury:
        related["injury it caused"] = mention.injury
    if mention.coded_with:
        related["coded together with"] = "; ".join(mention.coded_with)
    return CodingContext(
        text=mention.text,
        related=related,
        sentence=line_of(text, mention.begin, mention.end),
        target=f"{mention.code_system} code of a {ALL_KIND_LABELS[mention.kind]}",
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
        procedure_index: CodeIndex | None = None,
    ) -> None:
        """`procedure_index` is the ICD-10-PCS index, for procedure mentions."""
        self.extractor = extractor
        self.agent = agent
        self.code_indexes: dict[str, CodeIndex] = {"ICD-10-CM": code_index}
        if procedure_index is not None:
            self.code_indexes["ICD-10-PCS"] = procedure_index
        self.description = description
        self.max_concurrency = max_concurrency

    async def _search(self, text: str, mentions: list[Mention]) -> list[Any]:
        """The agent's results for `mentions`, in order: one batch per code system."""
        results: list[Any] = [None] * len(mentions)
        for system in dict.fromkeys(m.code_system for m in mentions):
            if system not in self.code_indexes:
                raise ValueError(f"S2 was built without {system} codes")
            positions = [i for i, m in enumerate(mentions) if m.code_system == system]
            found = await self.agent.search_many(
                [(context_of(text, mentions[i]), None) for i in positions],
                None,
                [VOCABULARY_OF[system]],
                max_concurrency=self.max_concurrency,
                standard=False,
            )
            for i, result in zip(positions, found, strict=True):
                results[i] = result
        return results

    async def code(self, document: Document) -> SystemOutput:
        (extraction,) = await self.extractor([document.text])
        mentions, dropped = mentions_from_records(extraction.to_records())
        results = await self._search(document.text, mentions)

        entries: list[dict[str, Any]] = []
        evidence: dict[tuple[CodeSystem, str], list[Evidence]] = {}
        best: dict[tuple[CodeSystem, str], tuple[float | None, str | None]] = {}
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
                index = self.code_indexes[mention.code_system]
                entry["status"] = index.status(normalize_code(code)).value
                key = (mention.code_system, code)
                evidence.setdefault(key, []).append(
                    Evidence(begin=mention.begin, end=mention.end)
                )
                # A code found for several mentions keeps its highest confidence.
                if key not in best or (result.score or 0) > (best[key][0] or 0):
                    best[key] = (result.score, result.rationale)
            entries.append(entry)

        codes = [
            PredictedCode(
                code=code,
                code_system=system,
                evidence=tuple(spans),
                confidence=best[system, code][0],
                rationale=best[system, code][1],
            )
            for (system, code), spans in evidence.items()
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

    return AgenticCoder(
        model,
        retriever=retriever,
        max_tool_calls=max_tool_calls,
        top_k=top_k,
        settings=settings,
        standard=False,
        instructions=rules,
    )


def describe_agent(agent: Any, vocabularies: list[str] | None = None) -> dict[str, Any]:
    """The agent's class, budget, tools and the exact system prompt of S2's searches.

    The system prompt is aatm's text for source vocabularies, with the coding rules
    appended as task instructions; recording it shows a change of either in the run's
    identity. The rest of the agent's behaviour is fixed by the pinned aatm commit,
    which the run manifest records.
    """
    cls = type(agent)
    system_prompt = agent.system_prompt(None, VOCABULARIES, standard=False)
    described = {
        "class": f"{cls.__module__}.{cls.__qualname__}",
        "max_tool_calls": agent.max_tool_calls,
        "top_k": agent.top_k,
        "actions": list(agent.tools.actions),
        "system_prompt_sha256": sha256(system_prompt),
        "system_prompt": system_prompt,
    }
    # One system prompt per vocabulary searched; ACI-BENCH's record is left as frozen.
    for vocabulary in vocabularies or []:
        if vocabulary not in VOCABULARIES:
            prompt = agent.system_prompt(None, [vocabulary], standard=False)
            described[f"system_prompt_{vocabulary}"] = prompt
    return described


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
    # MDACE also codes procedures to ICD-10-PCS. ACI-BENCH's description is left as
    # frozen: the procedure entries are added only on MDACE.
    inpatient = config.dataset == "mdace"
    vocabularies = [*VOCABULARIES, "ICD10PCS"] if inpatient else VOCABULARIES
    check_index(retriever, vocabularies)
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
        "agent": describe_agent(coder.agent, vocabularies),
    }
    if inpatient:
        description |= {
            "vocabularies": vocabularies,
            "procedure_kind_labels": PROCEDURE_LABELS,
        }
    return S2System(
        extractor=extractor,
        agent=coder.agent,
        code_index=load_code_index("ICD10CM"),
        description=description,
        max_concurrency=coder.max_concurrency,
        procedure_index=load_code_index("ICD10PCS") if inpatient else None,
    )
