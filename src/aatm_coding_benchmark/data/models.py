"""The document model every dataset loader returns."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from aatm_coding_benchmark.codes import normalize_code

CodeSystem = Literal["ICD-10-CM", "ICD-10-PCS"]


class EvidenceSpan(BaseModel):
    """A character span of the document that supports a gold code (MDACE)."""

    model_config = ConfigDict(frozen=True)

    code: str
    code_system: CodeSystem
    begin: int
    end: int

    @field_validator("code")
    @classmethod
    def _normalize(cls, value: str) -> str:
        return normalize_code(value)

    @model_validator(mode="after")
    def _check_offsets(self) -> "EvidenceSpan":
        if not 0 <= self.begin < self.end:
            raise ValueError(f"Invalid span [{self.begin}, {self.end})")
        return self


class Document(BaseModel):
    """One document to code, with its gold codes.

    Attributes:
        doc_id: The dataset's identifier, e.g. ACI-BENCH's ``encounter_id``.
        dataset: ``"aci-bench"`` or ``"mdace"``.
        split: The split the document belongs to, e.g. ``"train"``.
        text: The text the systems code.
        dx_codes: Gold ICD-10-CM codes, normalised.
        px_codes: Gold ICD-10-PCS codes, normalised. Empty for ACI-BENCH.
        evidence: Gold evidence spans, offsets into ``text``. Empty for ACI-BENCH.
    """

    model_config = ConfigDict(frozen=True)

    doc_id: str
    dataset: str
    split: str
    text: str
    dx_codes: frozenset[str]
    px_codes: frozenset[str] = frozenset()
    evidence: tuple[EvidenceSpan, ...] = ()

    @field_validator("dx_codes", "px_codes", mode="before")
    @classmethod
    def _normalize_codes(cls, value: object) -> frozenset[str]:
        if isinstance(value, str) or not hasattr(value, "__iter__"):
            # ValueError, not TypeError: pydantic turns it into a ValidationError.
            raise ValueError("Codes must be an iterable of strings, not a string")
        return frozenset(normalize_code(code) for code in value)

    @model_validator(mode="after")
    def _check_evidence(self) -> "Document":
        for span in self.evidence:
            if span.end > len(self.text):
                raise ValueError(
                    f"{self.doc_id}: span [{span.begin}, {span.end}) is past the end "
                    f"of the text ({len(self.text)} characters)"
                )
        return self
