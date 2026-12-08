"""The run manifest: what is needed to know exactly what a run computed (README §5.4)."""

import hashlib
import importlib.metadata
import json
import platform
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aatm_coding_benchmark.paths import REPO_ROOT

VOCABULARY_DB = REPO_ROOT / ".aatm" / "omop.db"
VOCABULARIES = ("ICD10CM", "ICD10PCS", "SNOMED")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_strings(values: list[str]) -> str:
    return hashlib.sha256("\n".join(values).encode("utf-8")).hexdigest()


def git_state(repo: Path = REPO_ROOT) -> dict[str, Any]:
    """This repository's commit, and whether the working tree has changes.

    A run from a dirty tree can't be tied to a commit; the manifest says so, and the
    final runs must be made from a clean, tagged commit (README §5.1).
    """

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    try:
        return {
            "commit": git("rev-parse", "HEAD"),
            # Untracked files count: new, uncommitted modules change what runs.
            "dirty": bool(git("status", "--porcelain")),
            "tags": git("tag", "--points-at", "HEAD").split(),
        }
    except (OSError, subprocess.CalledProcessError) as e:
        return {"commit": None, "dirty": None, "tags": [], "error": str(e)}


def aatm_state() -> dict[str, Any]:
    """The installed aatm version and, for a git install, its commit."""
    distribution = importlib.metadata.distribution("aatm")
    commit = None
    direct_url = distribution.read_text("direct_url.json")
    if direct_url:
        commit = json.loads(direct_url).get("vcs_info", {}).get("commit_id")
    return {"version": distribution.version, "commit": commit}


def vocabulary_versions(path: Path = VOCABULARY_DB) -> dict[str, str | None]:
    """The release of each vocabulary in the OMOP database, or ``None`` if absent."""
    if not path.exists():
        return {vocabulary: None for vocabulary in VOCABULARIES}
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
        rows = dict(
            connection.execute(
                "SELECT vocabulary_id, vocabulary_version FROM vocabulary "
                f"WHERE vocabulary_id IN ({','.join('?' * len(VOCABULARIES))})",
                VOCABULARIES,
            ).fetchall()
        )
    return {vocabulary: rows.get(vocabulary) for vocabulary in VOCABULARIES}


def build_manifest(
    *,
    config: dict[str, Any],
    config_hash: str,
    run: int,
    system: dict[str, Any],
    doc_ids: list[str],
    data_files: list[Path],
) -> dict[str, Any]:
    """The manifest of one run, written when the run starts."""
    return {
        "config": config,
        "config_hash": config_hash,
        "run": run,
        "system": system,
        "documents": {"count": len(doc_ids), "ids_sha256": sha256_strings(doc_ids)},
        "data_files": {
            _relative(path).as_posix(): sha256_file(path) if path.exists() else None
            for path in data_files
        },
        "repository": git_state(),
        "aatm": aatm_state(),
        "vocabularies": vocabulary_versions(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "sessions": [],
    }


def _relative(path: Path) -> Path:
    try:
        return path.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return path
