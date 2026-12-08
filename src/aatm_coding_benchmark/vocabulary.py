"""Which ICD-10-CM codes exist in the vocabulary release used (README §3)."""

import sqlite3
from dataclasses import dataclass
from enum import Enum
from functools import cache
from pathlib import Path

from aatm_coding_benchmark.codes import normalize_code
from aatm_coding_benchmark.paths import VOCABULARY_DB

MIN_CODE_LENGTH = 3  # the category, e.g. E11


class CodeStatus(str, Enum):
    """What the vocabulary says about a predicted code."""

    BILLABLE = "billable"
    """Valid, with no more specific code below it."""
    NON_BILLABLE = "non_billable"
    """Valid, but a header: a more specific code exists, e.g. E11 or E11.6."""
    DEPRECATED = "deprecated"
    """In the vocabulary, but invalid in this release."""
    UNKNOWN = "unknown"
    """Not in the vocabulary at all."""


@dataclass(frozen=True)
class CodeIndex:
    """The codes of one vocabulary, normalised (`normalize_code`)."""

    vocabulary_id: str
    valid: frozenset[str]
    deprecated: frozenset[str]
    headers: frozenset[str]

    def status(self, code: str) -> CodeStatus:
        normalized = normalize_code(code)
        if normalized in self.valid:
            if normalized in self.headers:
                return CodeStatus.NON_BILLABLE
            return CodeStatus.BILLABLE
        if normalized in self.deprecated:
            return CodeStatus.DEPRECATED
        return CodeStatus.UNKNOWN

    @classmethod
    def from_codes(
        cls,
        vocabulary_id: str,
        valid: set[str] | frozenset[str],
        deprecated: set[str] | frozenset[str] = frozenset(),
    ) -> "CodeIndex":
        """Build an index; a valid code is a header when a longer valid code starts
        with it."""
        valid = frozenset(normalize_code(c) for c in valid)
        prefixes = {
            code[:length]
            for code in valid
            for length in range(MIN_CODE_LENGTH, len(code))
        }
        return cls(
            vocabulary_id=vocabulary_id,
            valid=valid,
            deprecated=frozenset(normalize_code(c) for c in deprecated) - valid,
            headers=frozenset(prefixes & valid),
        )


@cache
def load_code_index(
    vocabulary_id: str = "ICD10CM", path: Path = VOCABULARY_DB
) -> CodeIndex:
    """The codes of a vocabulary in the OMOP database, loaded once per process.

    Raises:
        FileNotFoundError: if the database is missing.
        ValueError: if it holds no code of that vocabulary.
    """
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: build it with `aatm init`")
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
        rows = connection.execute(
            "SELECT concept_code, invalid_reason FROM concept WHERE vocabulary_id = ?",
            (vocabulary_id,),
        ).fetchall()
    if not rows:
        raise ValueError(f"{path} has no {vocabulary_id} concepts")
    valid = {code for code, invalid in rows if not invalid}
    deprecated = {code for code, invalid in rows if invalid}
    return CodeIndex.from_codes(vocabulary_id, valid, deprecated)
