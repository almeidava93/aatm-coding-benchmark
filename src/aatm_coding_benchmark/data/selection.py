"""The documents a run codes, from its dataset and document set (README §5.1)."""

from pathlib import Path

from aatm_coding_benchmark.config import DocumentSet
from aatm_coding_benchmark.data.aci import ACI_DIR, SPLITS, load_aci
from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.sampling import load_tuning_sample, sample_path


def select_documents(dataset: str, documents: DocumentSet) -> list[Document]:
    """The documents of a run, sorted by ID.

    - ``tuning``: the committed tuning sample, drawn from the train split.
    - ``valid`` / ``test``: that split.
    - ``all``: the whole dataset (every split).

    Raises:
        ValueError: on an unknown dataset, or a tuning sample ID missing from train.
    """
    if dataset != "aci-bench":
        raise ValueError(f"Unknown dataset {dataset!r}")
    if documents == "all":
        selected = [doc for split in SPLITS for doc in load_aci(split)]
    elif documents == "tuning":
        by_id = {doc.doc_id: doc for doc in load_aci("train")}
        sample = load_tuning_sample(dataset)
        missing = [doc_id for doc_id in sample if doc_id not in by_id]
        if missing:
            raise ValueError(f"Tuning sample IDs not in the train split: {missing}")
        selected = [by_id[doc_id] for doc_id in sample]
    else:
        selected = load_aci(documents)
    return sorted(selected, key=lambda doc: doc.doc_id)


def source_files(dataset: str, documents: DocumentSet) -> list[Path]:
    """The files `select_documents` reads, to fingerprint in the run manifest."""
    if dataset != "aci-bench":
        raise ValueError(f"Unknown dataset {dataset!r}")
    if documents == "all":
        return [ACI_DIR / f"{split}.jsonl" for split in SPLITS]
    if documents == "tuning":
        return [ACI_DIR / "train.jsonl", sample_path(dataset)]
    return [ACI_DIR / f"{documents}.jsonl"]
