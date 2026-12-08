"""The tuning sample (README §5.1)."""

from pathlib import Path

import pytest

from aatm_coding_benchmark.data.aci import ACI_DIR
from aatm_coding_benchmark.sampling import (
    SAMPLE_SIZES,
    SEED,
    draw_sample,
    load_tuning_sample,
    save_sample,
)

IDS = [f"D{i:03d}" for i in range(50)]


def test_draw_sample_is_sorted_distinct_and_from_the_ids() -> None:
    sample = draw_sample(IDS, 10)
    assert sample == sorted(sample)
    assert len(set(sample)) == 10
    assert set(sample) <= set(IDS)


def test_draw_sample_does_not_depend_on_input_order() -> None:
    assert draw_sample(IDS, 10) == draw_sample(list(reversed(IDS)), 10)


def test_draw_sample_depends_on_the_seed() -> None:
    assert draw_sample(IDS, 10, seed=1) != draw_sample(IDS, 10, seed=2)


@pytest.mark.parametrize("n", [0, 51])
def test_draw_sample_rejects_impossible_sizes(n: int) -> None:
    with pytest.raises(ValueError):
        draw_sample(IDS, n)


def test_draw_sample_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        draw_sample(["A", "A", "B"], 1)


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "tuning_sample_toy.txt"
    save_sample(path, ["A", "B"], dataset="toy", split="train", seed=1, n_from=5)
    assert load_tuning_sample("toy", configs_dir=tmp_path) == ["A", "B"]
    assert path.read_text(encoding="utf-8").startswith("# Tuning sample of toy")


# --- The committed ACI-BENCH sample. ---


def test_committed_aci_sample_has_the_planned_size() -> None:
    ids = load_tuning_sample("aci-bench")
    assert len(ids) == SAMPLE_SIZES["aci-bench"]
    assert len(set(ids)) == len(ids)


@pytest.mark.skipif(
    not (ACI_DIR / "train.jsonl").exists(),
    reason=f"ACI-BENCH is not prepared in {ACI_DIR} (README §2.1)",
)
def test_committed_aci_sample_is_the_draw_from_train() -> None:
    from aatm_coding_benchmark.data import load_aci

    train_ids = [doc.doc_id for doc in load_aci("train")]
    assert load_tuning_sample("aci-bench") == draw_sample(
        train_ids, SAMPLE_SIZES["aci-bench"], seed=SEED
    )
