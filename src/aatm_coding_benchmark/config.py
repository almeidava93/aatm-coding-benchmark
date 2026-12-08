"""Run configs: one YAML file per system × dataset × document set (README §5).

Example, ``configs/runs/s0_aci_tuning.yaml``::

    system: s0
    dataset: aci-bench
    documents: tuning
    model: openai/gpt-5.4-2026-03-05
    runs: 1

The config's name is its file name, and names the directory its results go to.
"""

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

DocumentSet = Literal["tuning", "train", "valid", "test", "all"]


class Price(BaseModel):
    """USD per million tokens."""

    model_config = ConfigDict(extra="forbid")

    input: float = Field(ge=0)
    output: float = Field(ge=0)


class RunConfig(BaseModel):
    """Everything that defines a run.

    Attributes:
        name: The config's name; defaults to the file name without extension.
        system: A registered system, e.g. ``"s0"``.
        dataset: The dataset to code.
        documents: Which documents: the tuning sample, a split, or ``"all"`` (the
            whole dataset, for the final runs: README §5.1).
        model: The `aatm.llm` model id, e.g. ``"openai/gpt-5.4-2026-03-05"``.
            ``None`` for systems without a model.
        settings: Generation settings passed to the model, e.g. ``{"temperature": 0}``.
        retriever: The embedding index for semantic search (S1, S2).
        options: System-specific options, e.g. the entity definitions file.
        runs: How many times to run (5 for final runs).
        concurrency: Documents coded at the same time.
        timeout_seconds: Time allowed per document before it is recorded as failed.
        prices: USD per million tokens per model id, to estimate costs. Prices don't
            change the results, so they are left out of `identity`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    system: str
    dataset: Literal["aci-bench", "mdace"]
    documents: DocumentSet
    model: str | None = None
    settings: dict[str, Any] = {}
    retriever: str | None = None
    options: dict[str, Any] = {}
    runs: int = Field(default=1, ge=1)
    concurrency: int = Field(default=8, ge=1)
    timeout_seconds: float = Field(default=600, gt=0)
    prices: dict[str, Price] = {}

    @classmethod
    def from_yaml(cls, path: Path) -> "RunConfig":
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise TypeError(f"{path}: expected a mapping")
        data.setdefault("name", path.stem)
        return cls.model_validate(data)

    def identity(self) -> dict[str, Any]:
        """The fields that change the results.

        A run can only be resumed under the same identity. Concurrency, the timeout,
        the number of runs and prices are left out: changing them changes how a run
        is carried out, not what it computes.
        """
        return self.model_dump(
            mode="json", exclude={"concurrency", "timeout_seconds", "runs", "prices"}
        )

    def identity_hash(self) -> str:
        canonical = json.dumps(self.identity(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
