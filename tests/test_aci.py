"""ACI-BENCH loader, and the Table 1 sanity check of README §2.3."""

import json
from pathlib import Path

import pytest

from aatm_coding_benchmark.data import load_aci
from aatm_coding_benchmark.data.aci import ACI_DIR, SPLITS

# Documents and unique ICD-10-CM codes per split (README §2.3).
EXPECTED = {"train": (67, 112), "valid": (20, 31), "test": (120, 132)}
EXPECTED_ALL = (207, 225)  # Symphony paper, Table 1

requires_aci = pytest.mark.skipif(
    not all((ACI_DIR / f"{split}.jsonl").exists() for split in SPLITS),
    reason=f"ACI-BENCH is not prepared in {ACI_DIR} (README §2.1)",
)


# --- The loader, on a small file: runs everywhere, including CI. ---


def write_split(directory: Path, split: str, records: list[dict[str, object]]) -> None:
    with (directory / f"{split}.jsonl").open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record) + "\n")


def record(encounter_id: str, *codes: str) -> dict[str, object]:
    return {
        "encounter_id": encounter_id,
        "dataset": "virtassist",
        "dialogue": "[doctor] hello",
        "note": f"Note of {encounter_id}",
        "icd10_codes": [{"code": c, "description": ""} for c in codes],
    }


def test_load_aci_reads_note_and_normalized_codes(tmp_path: Path) -> None:
    write_split(tmp_path, "valid", [record("D2N001", "E11.9", "I10"), record("D2N002")])

    docs = load_aci("valid", data_dir=tmp_path)

    assert [d.doc_id for d in docs] == ["D2N001", "D2N002"]
    assert docs[0].text == "Note of D2N001"
    assert docs[0].dx_codes == frozenset({"E119", "I10"})
    assert docs[0].dataset == "aci-bench"
    assert docs[0].split == "valid"
    assert docs[1].dx_codes == frozenset()


def test_load_aci_rejects_duplicate_ids(tmp_path: Path) -> None:
    write_split(tmp_path, "test", [record("D2N001", "I10"), record("D2N001", "I10")])
    with pytest.raises(ValueError, match="duplicate"):
        load_aci("test", data_dir=tmp_path)


def test_load_aci_reports_missing_data(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="README"):
        load_aci("train", data_dir=tmp_path)


def test_load_aci_rejects_unknown_split(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="split"):
        load_aci("dev", data_dir=tmp_path)  # type: ignore[arg-type]


# --- Table 1 on the real data: skipped where the data is absent. ---


@requires_aci
@pytest.mark.parametrize("split", SPLITS)
def test_split_sizes_match_table_1(split: str) -> None:
    docs = load_aci(split)  # type: ignore[arg-type]
    n_docs, n_codes = EXPECTED[split]
    assert len(docs) == n_docs
    assert len(set().union(*(d.dx_codes for d in docs))) == n_codes


@requires_aci
def test_all_splits_match_table_1() -> None:
    docs = [doc for split in SPLITS for doc in load_aci(split)]
    ids = [d.doc_id for d in docs]
    assert len(ids) == len(set(ids)), "a document appears in more than one split"
    assert (len(docs), len(set().union(*(d.dx_codes for d in docs)))) == EXPECTED_ALL


@requires_aci
def test_every_note_has_text_and_codes() -> None:
    for split in SPLITS:
        for doc in load_aci(split):
            assert doc.text.strip(), f"{doc.doc_id} has an empty note"
            assert doc.dx_codes, f"{doc.doc_id} has no gold code"
