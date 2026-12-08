"""S1: extraction, one ICD-10-CM search per mention, and one choice (README §4).

1. The aatm extractor finds the mentions to code (``options.definitions``).
2. Each mention is searched once in the embedding index, among ICD-10-CM codes
   (`aatm.concept_search.ConceptSearchTools.semantic_search` with ``standard=False``),
   for the ``options.top_k`` nearest codes.
3. The model chooses one of those codes, or none, in a single call
   (``options.prompt``).

Unlike S2 there is no agent: the model can't search again, browse the hierarchy or
look a code up. It only chooses among what one search returned.

Which mentions are coded:

- ``encounter_diagnosis`` mentions whose ``certainty`` is ``confirmed``. Their
  ``diagnosis_detail`` children are added to the search query and shown to the model.
- ``cause_of_injury`` mentions, each coded on its own, with its injury as context.
- ``health_status`` mentions.
- ``procedure`` mentions (MDACE), with their ``procedure_detail`` children, searched
  among ICD-10-PCS codes instead, with a user message and answer of their own.

The document's prediction is the set of distinct chosen codes; each keeps the spans of
the mentions it was chosen for.
"""

import asyncio
import hashlib
import threading
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

from aatm.llm import create_llm
from pydantic import BaseModel, Field

from aatm_coding_benchmark.codes import normalize_code
from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import CodeSystem, Document
from aatm_coding_benchmark.paths import REPO_ROOT, VOCABULARY_DB
from aatm_coding_benchmark.systems.base import (
    Evidence,
    PredictedCode,
    SystemOutput,
    register_system,
)
from aatm_coding_benchmark.vocabulary import CodeIndex, load_code_index

DIAGNOSIS = "encounter_diagnosis"
DETAIL = "diagnosis_detail"
CAUSE = "cause_of_injury"
STATUS = "health_status"
# A condition ICD-10-CM codes together with its parent diagnosis (diagnoses_v4).
CODED_WITH = "coded_with"
# Causes split by kind (diagnoses_v3): each is coded on its own.
INJURY_MECHANISM = "injury_mechanism"
INJURY_PLACE = "injury_place"
INJURY_ACTIVITY = "injury_activity"
# Procedures, MDACE only (mdace_inpatient_v1): coded to ICD-10-PCS.
PROCEDURE = "procedure"
PROCEDURE_DETAIL = "procedure_detail"

DEFAULT_TOP_K = 30

USER_TEMPLATE = """\
Kind of mention: {kind}
Mention: {text}
{context}
Line of the note: {line}

Candidate ICD-10-CM codes:
{candidates}"""

CAUSE_LABELS = {
    CAUSE: "cause of an injury (external cause)",
    INJURY_MECHANISM: "how an injury happened (external cause)",
    INJURY_PLACE: "place where an injury happened (external cause, place of occurrence)",
    INJURY_ACTIVITY: "activity during which an injury happened (external cause, activity)",
}

KIND_LABELS = {
    DIAGNOSIS: "diagnosis addressed at this encounter",
    STATUS: "health status or history",
    **CAUSE_LABELS,
}

PROCEDURE_LABELS = {PROCEDURE: "procedure performed during this stay"}
"""Kept apart from `KIND_LABELS`, which the frozen ACI-BENCH descriptions record."""

ALL_KIND_LABELS = {**KIND_LABELS, **PROCEDURE_LABELS}

PROCEDURE_USER_TEMPLATE = USER_TEMPLATE.replace(
    "Candidate ICD-10-CM codes:", "Candidate ICD-10-PCS codes:"
)

VOCABULARY_OF: dict[CodeSystem, str] = {
    "ICD-10-CM": "ICD10CM",
    "ICD-10-PCS": "ICD10PCS",
}
"""The OMOP vocabulary of each code system."""


class Mention(BaseModel):
    """One thing to code, built from the extractor's records."""

    kind: str
    text: str
    begin: int
    end: int
    details: list[str] = Field(default_factory=list)
    injury: str | None = None
    coded_with: list[str] = Field(default_factory=list)
    """Conditions ICD-10-CM codes together with this one, in a combination code."""
    code_system: CodeSystem = "ICD-10-CM"

    @property
    def query(self) -> str:
        return " ".join([self.text, *self.details, *self.coded_with])


class Candidate(BaseModel):
    code: str
    name: str


class Choice(BaseModel):
    code: str | None = Field(
        description=(
            "The chosen ICD-10-CM code, with its dot, exactly as listed among the "
            "candidates; null if none of them fits."
        )
    )
    rationale: str = Field(description="One sentence on why.")


class ProcedureChoice(BaseModel):
    code: str | None = Field(
        description=(
            "The chosen ICD-10-PCS code, its 7 characters, exactly as listed among "
            "the candidates; null if none of them fits."
        )
    )
    rationale: str = Field(description="One sentence on why.")


def mentions_from_records(records: Sequence[Any]) -> tuple[list[Mention], list[dict]]:
    """The mentions to code, and the dropped ones (uncertain diagnoses) for details.

    `records` are aatm ``EntityRecord`` objects: ``key``, ``text``, ``start``, ``end``,
    ``attributes`` and ``children`` (child key → records).
    """
    mentions: list[Mention] = []
    dropped: list[dict] = []
    for record in records:
        if record.key == PROCEDURE:
            mentions.append(
                Mention(
                    kind=PROCEDURE,
                    text=record.text,
                    begin=record.start,
                    end=record.end,
                    details=[c.text for c in record.children.get(PROCEDURE_DETAIL, [])],
                    code_system="ICD-10-PCS",
                )
            )
        elif record.key == STATUS:
            mentions.append(
                Mention(
                    kind=STATUS, text=record.text, begin=record.start, end=record.end
                )
            )
        elif record.key == DIAGNOSIS:
            certainty = record.attributes.get("certainty")
            if certainty != "confirmed":
                dropped.append({"text": record.text, "certainty": certainty})
                continue
            details = [child.text for child in record.children.get(DETAIL, [])]
            coded_with = [c.text for c in record.children.get(CODED_WITH, [])]
            mentions.append(
                Mention(
                    kind=DIAGNOSIS,
                    text=record.text,
                    begin=record.start,
                    end=record.end,
                    details=details,
                    coded_with=coded_with,
                )
            )
            for cause_key in CAUSE_LABELS:
                for cause in record.children.get(cause_key, []):
                    mentions.append(
                        Mention(
                            kind=cause_key,
                            text=cause.text,
                            begin=cause.start,
                            end=cause.end,
                            injury=record.text,
                        )
                    )
    return mentions, dropped


def line_of(text: str, begin: int, end: int) -> str:
    """The line(s) of `text` holding the span, stripped."""
    start = text.rfind("\n", 0, begin) + 1
    stop = text.find("\n", end)
    return text[start : stop if stop != -1 else len(text)].strip()


def render_user(mention: Mention, line: str, candidates: Sequence[Candidate]) -> str:
    context = []
    if mention.details:
        context.append("Details stated elsewhere: " + "; ".join(mention.details))
    if mention.injury:
        context.append(f"Injury it caused: {mention.injury}")
    if mention.coded_with:
        context.append("Coded together with: " + "; ".join(mention.coded_with))
    template = (
        PROCEDURE_USER_TEMPLATE
        if mention.code_system == "ICD-10-PCS"
        else USER_TEMPLATE
    )
    return template.format(
        kind=ALL_KIND_LABELS[mention.kind],
        text=mention.text,
        context="\n".join(context),
        line=line,
        candidates="\n".join(f"{c.code} | {c.name}" for c in candidates),
    ).replace("\n\n\n", "\n\n")


Search = Callable[[str, str], Awaitable[list[Candidate]]]
"""(query, OMOP vocabulary) → candidates."""


class S1System:
    """`extractor` is an async callable: list of texts → aatm extraction results.
    `search` is an async callable: (query, vocabulary) → candidates. `llm` has aatm's
    ``generate``. `procedure_index` is the ICD-10-PCS index, for procedure mentions."""

    def __init__(
        self,
        extractor: Callable[[list[str]], Awaitable[list[Any]]],
        search: Search,
        llm: Any,
        system_prompt: str,
        code_index: CodeIndex,
        description: dict[str, Any],
        procedure_index: CodeIndex | None = None,
    ) -> None:
        self.extractor = extractor
        self.search = search
        self.llm = llm
        self.system_prompt = system_prompt
        self.code_indexes: dict[str, CodeIndex] = {"ICD-10-CM": code_index}
        if procedure_index is not None:
            self.code_indexes["ICD-10-PCS"] = procedure_index
        self.description = description

    async def code(self, document: Document) -> SystemOutput:
        (extraction,) = await self.extractor([document.text])
        mentions, dropped = mentions_from_records(extraction.to_records())
        coded = await asyncio.gather(
            *(self._code_mention(document.text, m) for m in mentions)
        )

        evidence: dict[tuple[CodeSystem, str], list[Evidence]] = {}
        rationales: dict[tuple[CodeSystem, str], str] = {}
        for mention, entry in zip(mentions, coded, strict=True):
            code = entry.get("chosen")
            if code is None:
                continue
            key = (mention.code_system, code)
            evidence.setdefault(key, []).append(
                Evidence(begin=mention.begin, end=mention.end)
            )
            rationales.setdefault(key, entry["rationale"])
        codes = [
            PredictedCode(
                code=code,
                code_system=system,
                evidence=tuple(spans),
                rationale=rationales[system, code],
            )
            for (system, code), spans in evidence.items()
        ]
        details = {
            "mentions": coded,
            "dropped": dropped,
            "rejected_candidates": len(extraction.unmatched_entities),
        }
        return SystemOutput(codes=codes, details=details)

    async def _code_mention(self, text: str, mention: Mention) -> dict[str, Any]:
        entry: dict[str, Any] = mention.model_dump()
        index = self.code_indexes.get(mention.code_system)
        if index is None:
            raise ValueError(f"S1 was built without {mention.code_system} codes")
        candidates = await self.search(
            mention.query, VOCABULARY_OF[mention.code_system]
        )
        entry["candidates"] = [c.code for c in candidates]
        entry["chosen"] = None
        if not candidates:
            entry["rationale"] = "no candidates"
            return entry
        output_type = ProcedureChoice if mention.kind == PROCEDURE else Choice
        choice = await self.llm.generate(
            system=self.system_prompt,
            user=render_user(
                mention, line_of(text, mention.begin, mention.end), candidates
            ),
            output_type=output_type,
        )
        entry["answer"] = choice.code
        entry["rationale"] = choice.rationale
        if choice.code is None:
            return entry
        offered = {normalize_code(c.code): c.code for c in candidates}
        try:
            normalized = normalize_code(choice.code)
        except ValueError:
            normalized = ""
        if normalized not in offered:
            # Only the offered candidates may be chosen (README §4).
            entry["status"] = "not_a_candidate"
            return entry
        entry["chosen"] = offered[normalized]
        entry["status"] = index.status(normalized).value
        return entry

    def describe(self) -> dict[str, Any]:
        return self.description


VOCABULARIES = ["ICD10CM"]


class IndexNotUpToDateError(RuntimeError):
    """The index has no rows for the source vocabulary's own names."""


PROBES = {"ICD10CM": "diabetes", "ICD10PCS": "appendectomy"}
"""A query that finds names of each vocabulary in an up-to-date index."""


def check_index(retriever: Any, vocabularies: Sequence[str] = ("ICD10CM",)) -> None:
    """Refuse an index that S1 would search differently from how it was designed.

    Two kinds of out-of-date index are refused:

    - one built without the model's current embedding prompts. aatm searches it with
      the prompts it was built with (none, for EmbeddingGemma), so results are worse
      (precisiondata/aatm#125). `load_retriever` gives the embedding function the
      prompts the index records, so they must equal the model's defaults;
    - one built before aatm recorded each name's own vocabulary. aatm searches such
      an index unfiltered instead (precisiondata/aatm#123).
    """
    from aatm.concept_search.tools import source_filter

    embedding_function = getattr(retriever, "embedding_function", None)
    built_with = getattr(embedding_function, "prompts", None)
    expected = getattr(embedding_function, "default_prompts", None)
    if built_with is not None and expected is not None and built_with != expected:
        raise IndexNotUpToDateError(
            "The search index was built with older embedding prompts (documents: "
            f"{built_with.document!r}, queries: {built_with.query!r}; the model's "
            f"are {expected.document!r} and {expected.query!r}). Rebuild it: run "
            "`aatm init`, choose Overwrite for the vector database."
        )

    for vocabulary in vocabularies:
        (found,) = retriever.retrieve(
            [PROBES[vocabulary]], where=source_filter(None, [vocabulary]), top_k=1
        ).results
        if not found:
            raise IndexNotUpToDateError(
                f"The search index has no {vocabulary} names "
                "(expression_vocabulary_id). Bring it up to date: run `aatm init`, "
                "choose Overwrite for the datasets and Repair for the vector database."
            )


def make_search(
    retriever: Any,
    top_k: int,
    vocabulary_db: Path = VOCABULARY_DB,
    vocabularies: Sequence[str] = ("ICD10CM",),
) -> Search:
    """Semantic search of one vocabulary over the aatm index, run off the event loop.

    `aatm.concept_search.ConceptSearchTools.semantic_search` with ``standard=False``:
    the search is filtered on each name's own vocabulary and returns the `top_k`
    nearest valid codes of the vocabulary asked for, in rank order. The embedding
    model is shared, so searches run one at a time.
    """
    from aatm.concept_search.tools import ConceptSearchTools

    check_index(retriever, vocabularies)
    tools = ConceptSearchTools(retriever, vocabulary_db, top_k=top_k)
    lock = threading.Lock()

    def search(query: str, vocabulary: str) -> list[Candidate]:
        with lock:
            found = tools.semantic_search(
                query, vocabularies=[vocabulary], standard=False, top_k=top_k
            )
        return [Candidate(code=c.concept_code, name=c.concept_name) for c in found]

    async def search_async(query: str, vocabulary: str) -> list[Candidate]:
        return await asyncio.to_thread(search, query, vocabulary)

    return search_async


def read_option(config: RunConfig, key: str) -> tuple[str, str]:
    """The file named by ``options.<key>``, relative to the repository: (name, text)."""
    option = config.options.get(key)
    if not option:
        raise ValueError(f"{config.system} needs options.{key}")
    return str(option), (REPO_ROOT / str(option)).read_text(encoding="utf-8")


def read_rules(config: RunConfig) -> tuple[str, str] | None:
    """The coding rules shared by S1 and S2 (``options.rules``), if any (README §4)."""
    return read_option(config, "rules") if config.options.get("rules") else None


def rules_description(rules: tuple[str, str] | None) -> dict[str, Any]:
    if rules is None:
        return {"rules_file": None}
    rules_file, rules_text = rules
    return {
        "rules_file": rules_file,
        "rules_sha256": sha256(rules_text),
        "rules": rules_text,
    }


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@register_system("s1")
def build_s1(config: RunConfig) -> S1System:
    from aatm.data_models.extractors import EntityDefinitions
    from aatm.extractors.llm_extractors import SimpleLLMExtractor
    from aatm.registries.retrievers import load_retriever

    if config.model is None:
        raise ValueError("S1 needs a model")
    if config.retriever is None:
        raise ValueError("S1 needs a retriever")
    prompt_file, task_prompt = read_option(config, "prompt")
    rules = read_rules(config)
    # The task, then the coding rules S2's agent gets too (README §4).
    system_prompt = task_prompt if rules is None else f"{task_prompt}\n{rules[1]}"
    definitions_file, definitions_text = read_option(config, "definitions")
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
    description = {
        "system": "s1",
        "model": config.model,
        "settings": config.settings,
        "retriever": config.retriever,
        "top_k": top_k,
        "vocabularies": VOCABULARIES,
        "definitions_file": definitions_file,
        "definitions_sha256": sha256(definitions_text),
        "definitions": definitions_text,
        "extractor_instructions_sha256": sha256(extractor.instructions),
        "prompt_file": prompt_file,
        **rules_description(rules),
        "system_prompt_sha256": sha256(system_prompt),
        "system_prompt": system_prompt,
        "user_template": USER_TEMPLATE,
        "output_schema": Choice.model_json_schema(),
    }
    if inpatient:
        description |= {
            "vocabularies": vocabularies,
            "procedure_kind_labels": PROCEDURE_LABELS,
            "procedure_user_template": PROCEDURE_USER_TEMPLATE,
            "procedure_output_schema": ProcedureChoice.model_json_schema(),
        }
    return S1System(
        extractor=extractor,
        search=make_search(retriever, top_k, vocabularies=vocabularies),
        llm=create_llm(config.model, settings=settings),
        system_prompt=system_prompt,
        code_index=load_code_index("ICD10CM"),
        description=description,
        procedure_index=load_code_index("ICD10PCS") if inpatient else None,
    )
