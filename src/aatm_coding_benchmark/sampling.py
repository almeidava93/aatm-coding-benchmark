"""The tuning sample: the train documents used to tune prompts and definitions (README §5.1).

The sample is drawn once and its document IDs are committed under ``configs/``. Code
that needs the sample reads the saved IDs (`load_tuning_sample`), never re-draws it,
so a change in the order of a data file cannot change the sample.

Draw it with::

    uv run python -m aatm_coding_benchmark.sampling aci-bench
    uv run python -m aatm_coding_benchmark.sampling mdace
"""

import argparse
import random
from collections.abc import Iterable
from pathlib import Path

from aatm_coding_benchmark.paths import CONFIGS_DIR

SEED = 20261207
"""Seed of every tuning sample, recorded in the saved file too."""

SAMPLE_SIZES = {"aci-bench": 20, "mdace": 30}
"""Documents in the tuning sample of each dataset (README §5.1)."""


def draw_sample(doc_ids: Iterable[str], n: int, seed: int = SEED) -> list[str]:
    """Draw `n` distinct IDs, sorted.

    The IDs are sorted before sampling, so the result depends only on the set of IDs,
    `n` and `seed`, not on the order they come in.

    Raises:
        ValueError: if there are duplicate IDs, or fewer than `n`.
    """
    ids = list(doc_ids)
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate document IDs")
    if not 0 < n <= len(ids):
        raise ValueError(f"Cannot draw {n} of {len(ids)} documents")
    return sorted(random.Random(seed).sample(sorted(ids), n))


def sample_path(dataset: str, configs_dir: Path = CONFIGS_DIR) -> Path:
    return configs_dir / f"tuning_sample_{dataset}.txt"


def save_sample(
    path: Path, doc_ids: list[str], *, dataset: str, split: str, seed: int, n_from: int
) -> None:
    """Write the IDs, one per line, after a commented header describing the draw."""
    header = [
        f"# Tuning sample of {dataset} (README §5.1).",
        f"# {len(doc_ids)} of the {n_from} documents of the {split} split, seed {seed}.",
        f"# Drawn with: python -m aatm_coding_benchmark.sampling {dataset}. Don't edit.",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(header + doc_ids) + "\n", encoding="utf-8")


def load_tuning_sample(dataset: str, configs_dir: Path = CONFIGS_DIR) -> list[str]:
    """The saved document IDs of a dataset's tuning sample, in file order.

    Raises:
        FileNotFoundError: if the sample has not been drawn.
    """
    lines = sample_path(dataset, configs_dir).read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dataset", choices=sorted(SAMPLE_SIZES))
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    path = sample_path(args.dataset)
    if path.exists() and not args.overwrite:
        parser.error(f"{path} exists. The sample is drawn once; see README §5.1.")

    from aatm_coding_benchmark.data import load_aci, load_mdace

    load = load_aci if args.dataset == "aci-bench" else load_mdace
    train_ids = [doc.doc_id for doc in load("train")]
    sample = draw_sample(train_ids, SAMPLE_SIZES[args.dataset])
    save_sample(
        path,
        sample,
        dataset=args.dataset,
        split="train",
        seed=SEED,
        n_from=len(train_ids),
    )
    print(f"Saved {len(sample)} of {len(train_ids)} train documents to {path}")


if __name__ == "__main__":
    main()
