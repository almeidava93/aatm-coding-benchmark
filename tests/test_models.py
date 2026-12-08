import pytest
from pydantic import ValidationError

from aatm_coding_benchmark.data import Document, EvidenceSpan


def make_document(**overrides: object) -> Document:
    fields: dict[str, object] = {
        "doc_id": "D1",
        "dataset": "aci-bench",
        "split": "train",
        "text": "Type 2 diabetes. Hypertension.",
        "dx_codes": frozenset({"e11.9", "I10"}),
    }
    fields.update(overrides)
    return Document.model_validate(fields)


def test_codes_are_normalized() -> None:
    assert make_document().dx_codes == frozenset({"E119", "I10"})


def test_duplicate_codes_collapse() -> None:
    doc = make_document(dx_codes=["E11.9", "e119", "E11.9 "])
    assert doc.dx_codes == frozenset({"E119"})


def test_procedure_codes_and_evidence_default_to_empty() -> None:
    doc = make_document()
    assert doc.px_codes == frozenset()
    assert doc.evidence == ()


def test_a_string_is_not_a_code_set() -> None:
    # A bare string would otherwise be split into one "code" per character.
    with pytest.raises(ValidationError):
        make_document(dx_codes="E11.9")


def test_document_is_immutable() -> None:
    doc = make_document()
    with pytest.raises(ValidationError):
        doc.text = "changed"  # type: ignore[misc]


def test_evidence_span_is_normalized_and_checked() -> None:
    span = EvidenceSpan(code="e11.9", code_system="ICD-10-CM", begin=0, end=15)
    doc = make_document(evidence=(span,))
    assert doc.evidence[0].code == "E119"


@pytest.mark.parametrize(("begin", "end"), [(-1, 3), (5, 5), (6, 2)])
def test_invalid_span_offsets_are_rejected(begin: int, end: int) -> None:
    with pytest.raises(ValidationError):
        EvidenceSpan(code="I10", code_system="ICD-10-CM", begin=begin, end=end)


def test_span_past_the_end_of_the_text_is_rejected() -> None:
    span = EvidenceSpan(code="I10", code_system="ICD-10-CM", begin=0, end=1000)
    with pytest.raises(ValidationError):
        make_document(evidence=(span,))
