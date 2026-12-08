"""MDACE inpatient encounters with MIMIC-III notes (README §2.2).

Prepare once, after downloading MDACE and MIMIC-III ``NOTEEVENTS.csv.gz``::

    uv run python -m aatm_coding_benchmark.data.mdace

Preparation does what MDACE's ``inject-note-text.py`` does, without rewriting the
MDACE files in place: each annotated note gets its text from ``NOTEEVENTS`` by
``ROW_ID`` (MDACE's ``note_id``). Then, following the Symphony paper, all annotated
notes of an encounter are concatenated into one document:

- in chart order: by ``CHARTTIME``, or by ``CHARTDATE`` for notes with no time, which
  are put at the end of their day (a discharge summary is dated, not timed), then by
  ``ROW_ID``;
- each note under a header line giving its category and description;
- evidence offsets are moved into the concatenated text.

Only ``ICD-10-CM`` and ``ICD-10-PCS`` annotations are kept: the ICD-10 files also hold
2 ICD-9-CM codes. Splits are MDACE's official ``MDace-ev-{train,val,test}.csv``.

The prepared files hold MIMIC text and stay in ``data/processed/mdace/`` (git-ignored,
README §2.4). Nothing here prints note text.
"""

import csv
import gzip
import json
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

from aatm_coding_benchmark.data.models import Document, EvidenceSpan
from aatm_coding_benchmark.paths import PROCESSED_DIR, RAW_DIR

MdaceSplit = Literal["train", "val", "test"]
SPLITS: tuple[MdaceSplit, ...] = get_args(MdaceSplit)

MDACE_RAW = RAW_DIR / "mdace"
ANNOTATIONS_DIR = MDACE_RAW / "data" / "Inpatient" / "ICD-10" / "1.0"
SPLITS_DIR = MDACE_RAW / "splits" / "Inpatient"
NOTEEVENTS = RAW_DIR / "mimic-iii" / "NOTEEVENTS.csv.gz"
MDACE_DIR = PROCESSED_DIR / "mdace"

CODE_SYSTEMS = ("ICD-10-CM", "ICD-10-PCS")
END_OF_DAY = "23:59:59"
"""Time given to a note that has a date and no time, for ordering only."""


@dataclass(frozen=True)
class MimicNote:
    row_id: int
    chartdate: str
    charttime: str
    category: str
    description: str
    text: str

    @property
    def order(self) -> tuple[str, int]:
        when = self.charttime or f"{self.chartdate} {END_OF_DAY}"
        return when, self.row_id


def header(note: MimicNote) -> str:
    return f"=== {note.category.strip()} ({note.description.strip()}) ==="


def split_ids(split: MdaceSplit, splits_dir: Path = SPLITS_DIR) -> list[str]:
    path = splits_dir / f"MDace-ev-{split}.csv"
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]


def read_admissions(annotations_dir: Path = ANNOTATIONS_DIR) -> dict[str, Any]:
    """The MDACE annotation files, by ``hadm_id``."""
    admissions = {}
    for path in sorted(annotations_dir.glob("*-ICD-10.json")):
        admission = json.loads(path.read_text(encoding="utf-8"))
        admissions[str(admission["hadm_id"])] = admission
    return admissions


def read_noteevents(path: Path, row_ids: set[int]) -> dict[int, MimicNote]:
    """The rows of ``NOTEEVENTS`` (``.csv`` or ``.csv.gz``) whose ``ROW_ID`` is wanted."""
    csv.field_size_limit(2**31 - 1)
    opener = gzip.open if path.suffix == ".gz" else open
    notes = {}
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            row_id = int(row["ROW_ID"])
            if row_id in row_ids:
                notes[row_id] = MimicNote(
                    row_id,
                    row["CHARTDATE"],
                    row["CHARTTIME"],
                    row["CATEGORY"],
                    row["DESCRIPTION"],
                    row["TEXT"],
                )
    return notes


def build_record(
    admission: dict[str, Any], notes: dict[int, MimicNote], split: str
) -> dict[str, Any]:
    """One encounter as a prepared record: concatenated text, codes and evidence.

    Raises:
        KeyError: if a note of the encounter is missing from ``notes``.
    """
    ordered = sorted(admission["notes"], key=lambda n: notes[int(n["note_id"])].order)
    parts: list[str] = []
    offset = 0
    evidence = []
    for note_json in ordered:
        note = notes[int(note_json["note_id"])]
        if parts:
            parts.append("\n\n")
            offset += 2
        head = header(note) + "\n"
        parts += [head, note.text]
        start = offset + len(head)
        offset = start + len(note.text)
        for a in note_json.get("annotations") or []:
            if a["code_system"] not in CODE_SYSTEMS:
                continue
            if not 0 <= a["begin"] < a["end"] <= len(note.text):
                raise ValueError(
                    f"{admission['hadm_id']}/{note.row_id}: span "
                    f"[{a['begin']}, {a['end']}) outside the note"
                )
            evidence.append(
                {
                    "code": a["code"],
                    "code_system": a["code_system"],
                    "begin": start + a["begin"],
                    "end": start + a["end"],
                    "note_id": note.row_id,
                }
            )
    return {
        "hadm_id": str(admission["hadm_id"]),
        "split": split,
        "text": "".join(parts),
        "notes": [int(n["note_id"]) for n in ordered],
        "evidence": evidence,
    }


def prepare(
    noteevents: Path = NOTEEVENTS,
    annotations_dir: Path = ANNOTATIONS_DIR,
    splits_dir: Path = SPLITS_DIR,
    out_dir: Path = MDACE_DIR,
) -> dict[str, int]:
    """Write ``{split}.jsonl`` for every split; returns the encounters per split."""
    admissions = read_admissions(annotations_dir)
    wanted = {int(n["note_id"]) for a in admissions.values() for n in a["notes"]}
    notes = read_noteevents(noteevents, wanted)
    missing = wanted - notes.keys()
    if missing:
        raise ValueError(f"{len(missing)} MDACE notes not in {noteevents}")
    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    for split in SPLITS:
        ids = split_ids(split, splits_dir)
        with (out_dir / f"{split}.jsonl").open(
            "w", encoding="utf-8", newline="\n"
        ) as f:
            for hadm_id in ids:
                f.write(json.dumps(build_record(admissions[hadm_id], notes, split)))
                f.write("\n")
        counts[split] = len(ids)
    return counts


def documents(records: Iterable[dict[str, Any]]) -> Iterator[Document]:
    for r in records:
        spans = tuple(
            EvidenceSpan(
                code=e["code"],
                code_system=e["code_system"],
                begin=e["begin"],
                end=e["end"],
            )
            for e in r["evidence"]
        )
        yield Document(
            doc_id=r["hadm_id"],
            dataset="mdace",
            split=r["split"],
            text=r["text"],
            dx_codes=frozenset(s.code for s in spans if s.code_system == "ICD-10-CM"),
            px_codes=frozenset(s.code for s in spans if s.code_system == "ICD-10-PCS"),
            evidence=spans,
        )


def load_mdace(split: MdaceSplit, data_dir: Path = MDACE_DIR) -> list[Document]:
    """Load one prepared split of MDACE, in the official split's order.

    Raises:
        ValueError: on an unknown split, or a document ID repeated in the file.
        FileNotFoundError: if the split has not been prepared (module docstring).
    """
    if split not in SPLITS:
        raise ValueError(f"Unknown MDACE split {split!r}; expected one of {SPLITS}")
    path = data_dir / f"{split}.jsonl"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Run: python -m aatm_coding_benchmark.data.mdace"
        )
    with path.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    docs = list(documents(records))
    ids = [d.doc_id for d in docs]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{path}: duplicate documents")
    return docs


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    counts = prepare()
    print(f"Prepared MDACE in {MDACE_DIR}: {counts}")


if __name__ == "__main__":
    main()
