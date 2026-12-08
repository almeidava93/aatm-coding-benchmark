"""The documents a run codes, from its dataset and document set (README §5.1)."""

from collections.abc import Callable
from pathlib import Path

from aatm_coding_benchmark.config import DocumentSet
from aatm_coding_benchmark.data import aci, mdace
from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.sampling import load_tuning_sample, sample_path

# Each dataset: its loader, its prepared-data directory, and the name of each of our
# document sets in its own splits (MDACE calls the validation split "val").
_DATASETS: dict[str, tuple[Callable[..., list[Document]], Path, dict[str, str]]] = {
    "aci-bench": (
        aci.load_aci,
        aci.ACI_DIR,
        {"train": "train", "valid": "valid", "test": "test"},
    ),
    "mdace": (
        mdace.load_mdace,
        mdace.MDACE_DIR,
        {"train": "train", "valid": "val", "test": "test"},
    ),
}


def _dataset(
    dataset: str,
) -> tuple[Callable[..., list[Document]], Path, dict[str, str]]:
    if dataset not in _DATASETS:
        raise ValueError(f"Unknown dataset {dataset!r}")
    return _DATASETS[dataset]


def select_documents(dataset: str, documents: DocumentSet) -> list[Document]:
    """The documents of a run, sorted by ID.

    - ``tuning``: the committed tuning sample, drawn from the train split.
    - ``train`` / ``valid`` / ``test``: that split (``train`` only for ablations that
      complete a whole-dataset score: tuning uses the tuning sample).
    - ``all``: the whole dataset (every split).

    Raises:
        ValueError: on an unknown dataset, or a tuning sample ID missing from train.
    """
    load, _, splits = _dataset(dataset)
    if documents == "all":
        selected = [doc for split in splits.values() for doc in load(split)]
    elif documents == "tuning":
        by_id = {doc.doc_id: doc for doc in load(splits["train"])}
        sample = load_tuning_sample(dataset)
        missing = [doc_id for doc_id in sample if doc_id not in by_id]
        if missing:
            raise ValueError(f"Tuning sample IDs not in the train split: {missing}")
        selected = [by_id[doc_id] for doc_id in sample]
    else:
        selected = load(splits[documents])
    return sorted(selected, key=lambda doc: doc.doc_id)


def source_files(dataset: str, documents: DocumentSet) -> list[Path]:
    """The files `select_documents` reads, to fingerprint in the run manifest."""
    _, directory, splits = _dataset(dataset)
    if documents == "all":
        return [directory / f"{split}.jsonl" for split in splits.values()]
    if documents == "tuning":
        return [directory / f"{splits['train']}.jsonl", sample_path(dataset)]
    return [directory / f"{splits[documents]}.jsonl"]
