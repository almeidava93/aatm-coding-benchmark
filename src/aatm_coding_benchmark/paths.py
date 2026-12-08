"""Locations of the local data (git-ignored, README §2.4)."""

import os
from pathlib import Path

# The repository root, from src/aatm_coding_benchmark/paths.py. The environment
# variable overrides it, e.g. to keep the data on another disk.
DATA_DIR = Path(
    os.environ.get(
        "AATM_BENCHMARK_DATA_DIR", Path(__file__).resolve().parents[2] / "data"
    )
)
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
