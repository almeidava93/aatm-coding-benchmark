"""MDACE preparation and loader, and the Table 1 sanity check of README §2.3."""

import csv
import gzip
import json
from pathlib import Path

import pytest

from aatm_coding_benchmark.data.mdace import (
    MDACE_DIR,
    SPLITS,
    load_mdace,
    prepare,
)
from aatm_coding_benchmark.data.selection import select_documents, source_files

# Encounters, unique ICD-10-CM and unique ICD-10-PCS codes per split (README §2.3).
EXPECTED = {"train": (181, 684, 87), "val": (60, 296, 31), "test": (61, 320, 43)}
EXPECTED_ALL = (302, 904, 118)  # Symphony paper, Table 1

requires_mdace = pytest.mark.skipif(
    not all((MDACE_DIR / f"{split}.jsonl").exists() for split in SPLITS),
    reason=f"MDACE is not prepared in {MDACE_DIR} (README §2.2)",
)


# --- Preparation and loading on synthetic files: runs everywhere, including CI. ---

NOTES = [
    # ROW_ID, CHARTDATE, CHARTTIME, CATEGORY, DESCRIPTION, TEXT
    (10, "2150-01-03", "", "Discharge summary", "Report", "Dx: sepsis. Px: line."),
    (11, "2150-01-03", "2150-01-03 08:00:00", "Nursing", "Note", "Fever noted."),
    (12, "2150-01-01", "2150-01-01 09:30:00", "Radiology", "CXR", "Clear lungs."),
    (99, "2150-01-01", "", "Other", "Unused", "Not in MDACE."),
]


def annotation(code: str, system: str, begin: int, end: int) -> dict[str, object]:
    return {
        "begin": begin,
        "end": end,
        "code": code,
        "code_system": system,
        "description": "",
        "type": "Diagnosis",
    }


def write_fixture(root: Path) -> dict[str, Path]:
    noteevents = root / "NOTEEVENTS.csv.gz"
    with gzip.open(noteevents, "wt", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["ROW_ID", "SUBJECT_ID", "HADM_ID", "CHARTDATE", "CHARTTIME",
             "STORETIME", "CATEGORY", "DESCRIPTION", "CGID", "ISERROR", "TEXT"]
        )  # fmt: skip
        for row_id, date, time, category, description, text in NOTES:
            writer.writerow(
                [row_id, 1, 100, date, time, "", category, description, "", "", text]
            )
    annotations = root / "annotations"
    annotations.mkdir()
    admission = {
        "hadm_id": 100,
        "comment": "",
        "notes": [
            {
                "note_id": 10,
                "category": "Discharge summary",
                "description": "Report",
                "annotations": [
                    annotation("A41.9", "ICD-10-CM", 4, 10),  # "sepsis"
                    annotation("02HV33Z", "ICD-10-PCS", 16, 20),  # "line"
                    annotation("E860", "ICD-9-CM", 0, 2),
                ],
            },
            {
                "note_id": 11,
                "category": "Nursing",
                "description": "Note",
                "annotations": [annotation("R50.9", "ICD-10-CM", 0, 5)],  # "Fever"
            },
            {
                "note_id": 12,
                "category": "Radiology",
                "description": "CXR",
                "annotations": [],
            },
        ],
    }
    (annotations / "100-ICD-10.json").write_text(
        json.dumps(admission), encoding="utf-8"
    )
    splits = root / "splits"
    splits.mkdir()
    for split in SPLITS:
        (splits / f"MDace-ev-{split}.csv").write_text(
            "100\n" if split == "train" else ""
        )
    return {
        "noteevents": noteevents,
        "annotations_dir": annotations,
        "splits_dir": splits,
        "out_dir": root / "prepared",
    }


@pytest.fixture
def prepared(tmp_path: Path) -> Path:
    paths = write_fixture(tmp_path)
    assert prepare(**paths) == {"train": 1, "val": 0, "test": 0}
    return paths["out_dir"]


def test_notes_are_concatenated_in_chart_order_with_headers(prepared: Path) -> None:
    (doc,) = load_mdace("train", data_dir=prepared)
    assert doc.doc_id == "100" and doc.dataset == "mdace" and doc.split == "train"
    # Radiology (Jan 1), Nursing (Jan 3, 08:00), discharge summary (Jan 3, no time).
    assert doc.text == (
        "=== Radiology (CXR) ===\nClear lungs.\n\n"
        "=== Nursing (Note) ===\nFever noted.\n\n"
        "=== Discharge summary (Report) ===\nDx: sepsis. Px: line."
    )
    assert "Not in MDACE" not in doc.text


def test_evidence_offsets_point_into_the_concatenated_text(prepared: Path) -> None:
    (doc,) = load_mdace("train", data_dir=prepared)
    covered = {s.code: doc.text[s.begin : s.end] for s in doc.evidence}
    assert covered == {"A419": "sepsis", "02HV33Z": "line", "R509": "Fever"}


def test_only_icd10_codes_are_kept(prepared: Path) -> None:
    (doc,) = load_mdace("train", data_dir=prepared)
    assert doc.dx_codes == {"A419", "R509"}
    assert doc.px_codes == {"02HV33Z"}


def test_a_missing_note_is_refused(tmp_path: Path) -> None:
    paths = write_fixture(tmp_path)
    with gzip.open(paths["noteevents"], "wt", encoding="utf-8") as f:
        f.write("ROW_ID,CHARTDATE,CHARTTIME,CATEGORY,DESCRIPTION,TEXT\n")
    with pytest.raises(ValueError, match="3 MDACE notes"):
        prepare(**paths)


def test_unprepared_and_unknown_splits_are_refused(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_mdace("train", data_dir=tmp_path)
    with pytest.raises(ValueError, match="split"):
        load_mdace("valid", data_dir=tmp_path)  # type: ignore[arg-type]


def test_the_valid_document_set_reads_mdace_val() -> None:
    assert source_files("mdace", "valid") == [MDACE_DIR / "val.jsonl"]


# --- Table 1 on the real data: skipped where the data is absent. ---


def unique(docs: list, attribute: str) -> int:
    return len(set().union(*(getattr(d, attribute) for d in docs)))


@requires_mdace
@pytest.mark.parametrize("split", SPLITS)
def test_split_sizes_match_table_1(split: str) -> None:
    docs = load_mdace(split)  # type: ignore[arg-type]
    assert (len(docs), unique(docs, "dx_codes"), unique(docs, "px_codes")) == EXPECTED[
        split
    ]


@requires_mdace
def test_all_splits_match_table_1() -> None:
    docs = select_documents("mdace", "all")
    assert len({d.doc_id for d in docs}) == len(docs)
    assert (
        len(docs),
        unique(docs, "dx_codes"),
        unique(docs, "px_codes"),
    ) == EXPECTED_ALL


@requires_mdace
def test_every_encounter_has_text_and_codes() -> None:
    for doc in select_documents("mdace", "all"):
        assert doc.text.strip(), f"{doc.doc_id} has no text"
        assert doc.dx_codes, f"{doc.doc_id} has no ICD-10-CM code"
