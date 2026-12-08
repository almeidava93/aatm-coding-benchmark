import sqlite3
from pathlib import Path

import pytest

from aatm_coding_benchmark.paths import VOCABULARY_DB
from aatm_coding_benchmark.vocabulary import CodeIndex, CodeStatus, load_code_index

INDEX = CodeIndex.from_codes(
    "ICD10CM",
    valid={"E11", "E11.6", "E11.65", "E11.9", "I10"},
    deprecated={"E11.8X", "I10"},
)


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("E11.65", CodeStatus.BILLABLE),
        ("e1165", CodeStatus.BILLABLE),
        ("I10", CodeStatus.BILLABLE),  # valid wins over an old deprecated entry
        ("E11", CodeStatus.NON_BILLABLE),
        ("E11.6", CodeStatus.NON_BILLABLE),
        ("E11.8X", CodeStatus.DEPRECATED),
        ("Z99.999", CodeStatus.UNKNOWN),
    ],
)
def test_status(code: str, status: CodeStatus) -> None:
    assert INDEX.status(code) == status


def test_load_code_index_from_a_database(tmp_path: Path) -> None:
    path = tmp_path / "omop.db"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE concept (concept_code TEXT, vocabulary_id TEXT, "
            "invalid_reason TEXT)"
        )
        connection.executemany(
            "INSERT INTO concept VALUES (?, ?, ?)",
            [
                ("E11", "ICD10CM", None),
                ("E11.9", "ICD10CM", None),
                ("E11.8X", "ICD10CM", "D"),
                ("44054006", "SNOMED", None),
            ],
        )
    index = load_code_index("ICD10CM", path)
    assert index.valid == frozenset({"E11", "E119"})
    assert index.status("E11") == CodeStatus.NON_BILLABLE
    assert index.status("E11.8X") == CodeStatus.DEPRECATED
    assert index.status("44054006") == CodeStatus.UNKNOWN


def test_load_code_index_reports_a_missing_database(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="aatm init"):
        load_code_index("ICD10CM", tmp_path / "missing.db")


@pytest.mark.skipif(not VOCABULARY_DB.exists(), reason="no local vocabulary database")
def test_local_icd10cm_release() -> None:
    index = load_code_index("ICD10CM")
    assert index.status("E11.9") == CodeStatus.BILLABLE
    assert index.status("E11") == CodeStatus.NON_BILLABLE
