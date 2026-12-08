import pytest

from aatm_coding_benchmark.codes import normalize_code


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("E11.65", "E1165"),  # dotted
        ("E1165", "E1165"),  # undotted
        ("e11.65", "E1165"),  # lowercase
        ("  E11.65\n", "E1165"),  # surrounding whitespace
        ("E11. 65", "E1165"),  # inner whitespace
        ("I10", "I10"),  # 3-character category
        ("F32.A", "F32A"),  # letter after the dot
        ("S83.241A", "S83241A"),  # 7th character
        ("0DTJ4ZZ", "0DTJ4ZZ"),  # ICD-10-PCS
    ],
)
def test_normalize_code(raw: str, expected: str) -> None:
    assert normalize_code(raw) == expected


def test_dotted_and_undotted_codes_match() -> None:
    assert normalize_code("E11.65") == normalize_code("e1165")


def test_normalize_code_is_idempotent() -> None:
    once = normalize_code(" s83.241a ")
    assert normalize_code(once) == once


@pytest.mark.parametrize("raw", ["", "   ", ".", " . "])
def test_empty_code_is_rejected(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_code(raw)
