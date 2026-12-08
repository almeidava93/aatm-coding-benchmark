"""Locations of the repository's configs and the local data (git-ignored, README §2.4)."""

import os
from pathlib import Path

# src/aatm_coding_benchmark/paths.py -> the repository root.
REPO_ROOT = Path(__file__).resolve().parents[2]

CONFIGS_DIR = REPO_ROOT / "configs"
"""Versioned run configs and tuning samples."""

# The environment variable moves the data, e.g. to another disk.
DATA_DIR = Path(os.environ.get("AATM_BENCHMARK_DATA_DIR", REPO_ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

VOCABULARY_DB = REPO_ROOT / ".aatm" / "omop.db"
"""The OMOP vocabulary database built by ``aatm init``."""
