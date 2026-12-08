"""The interface every system implements, and the registry the harness builds them from.

A system takes one document and returns the codes it predicts for it. The harness
(`aatm_coding_benchmark.runner`) handles everything around that: concurrency,
timeouts, failures, token counting (every LLM call made through `aatm.llm` inside
`code` is counted), resuming and the manifest.

Systems must not reuse results across runs: no `aatm.omop.CachedCoder`, so repeated
runs are independent (README §5.2).
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from aatm_coding_benchmark.codes import normalize_code
from aatm_coding_benchmark.data.models import CodeSystem, Document

if TYPE_CHECKING:
    from aatm_coding_benchmark.config import RunConfig


class Evidence(BaseModel):
    """Where in the document a predicted code comes from: ``text[begin:end]``."""

    model_config = ConfigDict(frozen=True)

    begin: int = Field(ge=0)
    end: int = Field(gt=0)


class PredictedCode(BaseModel):
    """One code a system predicts for a document.

    Attributes:
        code: The code, normalised on creation.
        code_system: ``ICD-10-CM`` (a diagnosis) or ``ICD-10-PCS`` (a procedure,
            MDACE only). Scored against the gold of the same code system.
        evidence: Spans of the document that support it, when the system gives them.
        confidence: The system's confidence, from 0 to 1, when it gives one.
        rationale: Why the system chose it, when it says.
    """

    model_config = ConfigDict(frozen=True)

    code: str
    code_system: CodeSystem = "ICD-10-CM"
    evidence: tuple[Evidence, ...] = ()
    confidence: float | None = None
    rationale: str | None = None

    @field_validator("code")
    @classmethod
    def _normalize(cls, value: str) -> str:
        return normalize_code(value)


class SystemOutput(BaseModel):
    """A system's answer for one document.

    Attributes:
        codes: The predicted codes. Duplicates are merged when scored.
        details: Anything else worth keeping for error analysis: the extracted
            mentions, the agent's trace, tool calls, codes rejected as invalid.
            Must be JSON-serialisable.
    """

    codes: list[PredictedCode] = []
    details: dict[str, Any] = {}


class System(Protocol):
    """A coding system under test (README §4)."""

    async def code(self, document: Document) -> SystemOutput:
        """Predict the codes of one document. Raise on failure; never return partial
        results silently."""
        ...

    def describe(self) -> dict[str, Any]:
        """JSON-compatible description of everything that changes the results
        (prompts, definitions, settings), recorded in the run manifest."""
        ...


SystemFactory = Callable[["RunConfig"], System]

SYSTEMS: dict[str, SystemFactory] = {}
"""The systems the harness can run, by the name used in run configs."""


def register_system(name: str) -> Callable[[SystemFactory], SystemFactory]:
    """Register a system factory under `name`, for the ``system`` field of configs."""

    def decorator(factory: SystemFactory) -> SystemFactory:
        if name in SYSTEMS:
            raise ValueError(f"A system named {name!r} is already registered")
        SYSTEMS[name] = factory
        return factory

    return decorator


def build_system(config: "RunConfig") -> System:
    """Build the system a run config names.

    Raises:
        KeyError: if no system is registered under that name.
        CachingError: if the system holds a result cache (README §5.2).
    """
    import aatm_coding_benchmark.systems  # noqa: F401  (registers the built-in systems)

    try:
        factory = SYSTEMS[config.system]
    except KeyError:
        raise KeyError(
            f"Unknown system {config.system!r}; registered: {sorted(SYSTEMS)}"
        ) from None
    system = factory(config)
    check_no_cache(system)
    return system


class CachingError(RuntimeError):
    """A system reuses coding results, which would make repeated runs identical."""


def check_no_cache(system: object, max_depth: int = 6) -> None:
    """Raise `CachingError` if `system` or any of its components is an aatm cache.

    Walks attributes, and the items of lists, tuples, sets and dicts, down to
    `max_depth` levels. The source code is also checked by a test
    (``tests/test_no_cache.py``); this check catches caches that are built
    indirectly, e.g. by a factory in another library.
    """
    from aatm.omop.cache import CachedCoder, CodingCache

    seen: set[int] = set()

    def walk(obj: object, path: str, depth: int) -> None:
        if id(obj) in seen or depth > max_depth:
            return
        seen.add(id(obj))
        if isinstance(obj, (CachedCoder, CodingCache)):
            raise CachingError(
                f"{path} is a {type(obj).__name__}: repeated runs must not reuse "
                "results (README §5.2)"
            )
        if isinstance(obj, (str, bytes, int, float, bool, type(None))):
            return
        if isinstance(obj, dict):
            for key, value in obj.items():
                walk(value, f"{path}[{key!r}]", depth + 1)
        elif isinstance(obj, (list, tuple, set, frozenset)):
            for i, item in enumerate(obj):
                walk(item, f"{path}[{i}]", depth + 1)
        elif hasattr(obj, "__dict__"):
            for name, value in vars(obj).items():
                walk(value, f"{path}.{name}", depth + 1)

    walk(system, type(system).__name__, 0)
