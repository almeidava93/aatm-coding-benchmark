"""ACI-BENCH notes with the ICD-10-CM labels of Yuan et al. (README §2.1).

Reads the JSONL files written by ``merge_aci_annotations.py`` from
amazon-science/toward-clinical-coding-verification-adaptation: one record per
encounter, with ``encounter_id``, ``dataset``, ``dialogue``, ``note`` and
``icd10_codes`` (a list of ``{"code", "description"}``).
"""

import json
from pathlib import Path
from typing import Literal, get_args

from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.paths import PROCESSED_DIR

AciSplit = Literal["train", "valid", "test"]
SPLITS: tuple[AciSplit, ...] = get_args(AciSplit)

ACI_DIR = PROCESSED_DIR / "aci-bench"


def load_aci(split: AciSplit, data_dir: Path = ACI_DIR) -> list[Document]:
    """Load one split of ACI-BENCH, in file order.

    The text to code is the clinical note; the dialogue is not used (README §2.1).

    Raises:
        ValueError: on an unknown split, or a document ID repeated in the file.
        FileNotFoundError: if the split has not been prepared (README §2.1).
    """
    if split not in SPLITS:
        raise ValueError(f"Unknown ACI-BENCH split {split!r}; expected one of {SPLITS}")
    path = data_dir / f"{split}.jsonl"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Prepare ACI-BENCH as described in README §2.1."
        )

    documents: list[Document] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as f:
        for line_number, line in enumerate(f, 1):
            if not line.strip():
                continue
            record = json.loads(line)
            doc_id = record["encounter_id"]
            if doc_id in seen:
                raise ValueError(f"{path}:{line_number}: duplicate document {doc_id}")
            seen.add(doc_id)
            documents.append(
                Document(
                    doc_id=doc_id,
                    dataset="aci-bench",
                    split=split,
                    text=record["note"],
                    dx_codes=frozenset(c["code"] for c in record["icd10_codes"]),
                )
            )
    return documents
