"""Normalisation of ICD-10 codes (README §3).

Gold and predicted codes both go through `normalize_code` before scoring, so they are
always compared in the same form.
"""

import re

_WHITESPACE = re.compile(r"\s+")


def normalize_code(code: str) -> str:
    """Return the canonical form of an ICD-10-CM or ICD-10-PCS code.

    Uppercases the code and removes dots and whitespace, so ``" e11.65 "``,
    ``"E11.65"`` and ``"E1165"`` all become ``"E1165"``.

    Raises:
        ValueError: if nothing is left of the code.
    """
    normalized = _WHITESPACE.sub("", code).replace(".", "").upper()
    if not normalized:
        raise ValueError(f"Empty code: {code!r}")
    return normalized
