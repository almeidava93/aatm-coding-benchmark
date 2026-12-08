"""The run harness (README §5.2–5.4).

`run` codes every document of a config once with its system and writes, under
``data/runs/<config name>/run<N>/``:

- ``results.jsonl``: one `RunRecord` per document, appended as each finishes;
- ``manifest.json``: the config, the system's description, the documents, the data
  files' hashes, this repository's and aatm's commits, the vocabulary versions, and
  one entry per session that worked on the run.

Runs resume: documents already coded are skipped and failed ones are retried. A run
can only be resumed with the same config identity, system description, documents
and data; anything else raises `RunMismatchError` instead of mixing two set-ups in
one result file.

A document whose system raises or times out is recorded with its error and no codes,
and is scored as an empty prediction (README §5.3).

Raw results stay under ``data/`` (git-ignored): they hold evidence spans of the
documents. Only aggregates are committed (README §2.4).
"""

import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aatm.llm.usage import TokenUsage, track_usage
from pydantic import BaseModel

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import CodeSystem, Document
from aatm_coding_benchmark.data.selection import select_documents, source_files
from aatm_coding_benchmark.manifest import aatm_state, build_manifest, git_state, now
from aatm_coding_benchmark.paths import DATA_DIR
from aatm_coding_benchmark.systems.base import (
    PredictedCode,
    System,
    SystemOutput,
    build_system,
)

RUNS_DIR = DATA_DIR / "runs"

# Manifest fields that must match for a run to be resumed.
_RESUME_KEYS = ("config_hash", "system", "documents", "data_files")


class RunMismatchError(RuntimeError):
    """A run directory holds results of a different set-up."""


class RunRecord(BaseModel):
    """The outcome of coding one document in one run."""

    doc_id: str
    codes: list[PredictedCode] = []
    details: dict[str, Any] = {}
    error: str | None = None
    seconds: float
    usage: TokenUsage
    cost_usd: float | None = None
    finished_at: str

    @property
    def failed(self) -> bool:
        return self.error is not None


@dataclass(frozen=True)
class RunSummary:
    run_dir: Path
    documents: int
    coded: int
    failed: int
    remaining: int
    llm_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float | None

    def describe(self) -> str:
        cost = "n/a" if self.cost_usd is None else f"${self.cost_usd:.2f}"
        return (
            f"{self.run_dir}: {self.coded}/{self.documents} coded, "
            f"{self.failed} failed, {self.remaining} remaining; "
            f"{self.llm_calls} LLM calls, {self.input_tokens:,} input and "
            f"{self.output_tokens:,} output tokens, cost {cost}"
        )


def run_dir(config_name: str, run: int, runs_dir: Path = RUNS_DIR) -> Path:
    return runs_dir / config_name / f"run{run}"


def load_records(results: Path) -> dict[str, RunRecord]:
    """The records of a results file, by document. A later record replaces an
    earlier one for the same document (a retried failure)."""
    records: dict[str, RunRecord] = {}
    if results.exists():
        with results.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    record = RunRecord.model_validate_json(line)
                    records[record.doc_id] = record
    return records


def predictions(
    records: dict[str, RunRecord], code_system: CodeSystem = "ICD-10-CM"
) -> dict[str, list[str]]:
    """Predicted codes of one code system by document, for
    `aatm_coding_benchmark.metrics.align`.

    Failed documents are left out, so `align` scores them as empty predictions.
    """
    return {
        doc_id: [c.code for c in record.codes if c.code_system == code_system]
        for doc_id, record in records.items()
        if not record.failed
    }


async def run(
    config: RunConfig,
    run_number: int,
    *,
    system: System | None = None,
    documents: list[Document] | None = None,
    runs_dir: Path = RUNS_DIR,
    limit: int | None = None,
    progress: bool = True,
) -> RunSummary:
    """Code the documents of `config` once, as run `run_number`, resuming if needed.

    Args:
        system: The system; built from the config by default.
        documents: The documents; selected from the config by default.
        limit: Code at most this many of the documents still to do, e.g. for a
            smoke test. The run stays incomplete and can be resumed.
    """
    if documents is None:
        documents = select_documents(config.dataset, config.documents)
    if system is None:
        system = build_system(config)
    directory = run_dir(config.name, run_number, runs_dir)
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / "manifest.json"
    results_path = directory / "results.jsonl"

    manifest = _open_manifest(manifest_path, config, run_number, system, documents)
    session: dict[str, Any] = {
        "started_at": now(),
        "repository": git_state(),
        "aatm": aatm_state(),
    }
    manifest["sessions"].append(session)
    _write_json(manifest_path, manifest)

    records = load_records(results_path)
    pending = [
        doc
        for doc in documents
        if doc.doc_id not in records or records[doc.doc_id].failed
    ]
    if limit is not None:
        pending = pending[:limit]

    semaphore = asyncio.Semaphore(config.concurrency)
    done = 0

    async def code_one(document: Document) -> None:
        nonlocal done
        async with semaphore:
            record = await _code(system, document, config)
        with results_path.open("a", encoding="utf-8") as f:
            f.write(record.model_dump_json() + "\n")
        done += 1
        if progress:
            status = f"FAILED ({record.error})" if record.failed else "ok"
            print(
                f"[run {run_number}] {done}/{len(pending)} {document.doc_id} {status}"
            )

    await asyncio.gather(*(code_one(doc) for doc in pending))

    summary = _summarize(directory, documents, load_records(results_path), config)
    session["finished_at"] = now()
    session["coded"] = done
    session["summary"] = {
        "coded": summary.coded,
        "failed": summary.failed,
        "remaining": summary.remaining,
    }
    _write_json(manifest_path, manifest)
    return summary


async def _code(system: System, document: Document, config: RunConfig) -> RunRecord:
    """Code one document, turning any failure into a recorded error."""
    with track_usage() as usage:
        start = time.perf_counter()
        try:
            output = await asyncio.wait_for(
                system.code(document), timeout=config.timeout_seconds
            )
            error = None
        except Exception as e:  # noqa: BLE001  (recorded, not raised: README §5.3)
            output = SystemOutput()
            error = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
        seconds = time.perf_counter() - start
    prices = {model: p.model_dump() for model, p in config.prices.items()}
    return RunRecord(
        doc_id=document.doc_id,
        codes=output.codes,
        details=output.details,
        error=error,
        seconds=round(seconds, 3),
        usage=usage,
        cost_usd=usage.cost(prices),
        finished_at=now(),
    )


def _open_manifest(
    path: Path,
    config: RunConfig,
    run_number: int,
    system: System,
    documents: list[Document],
) -> dict[str, Any]:
    fresh = build_manifest(
        config=config.identity(),
        config_hash=config.identity_hash(),
        run=run_number,
        system=system.describe(),
        doc_ids=[doc.doc_id for doc in documents],
        data_files=source_files(config.dataset, config.documents),
    )
    if not path.exists():
        return fresh
    existing: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    changed = [key for key in _RESUME_KEYS if existing.get(key) != fresh[key]]
    if changed:
        raise RunMismatchError(
            f"{path.parent} holds a run with a different {', '.join(changed)}. "
            "Use a new config name, or delete the directory to start over."
        )
    return existing


def _summarize(
    directory: Path,
    documents: list[Document],
    records: dict[str, RunRecord],
    config: RunConfig,
) -> RunSummary:
    wanted = {doc.doc_id for doc in documents}
    mine = [record for doc_id, record in records.items() if doc_id in wanted]
    costs = [r.cost_usd for r in mine if r.cost_usd is not None]
    return RunSummary(
        run_dir=directory,
        documents=len(wanted),
        coded=sum(not r.failed for r in mine),
        failed=sum(r.failed for r in mine),
        remaining=len(wanted) - len(mine),
        llm_calls=sum(r.usage.calls for r in mine),
        input_tokens=sum(r.usage.input_tokens for r in mine),
        output_tokens=sum(r.usage.output_tokens for r in mine),
        cost_usd=sum(costs) if costs else None,
    )


def _write_json(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    temporary.replace(path)
