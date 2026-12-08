"""Sanity-check systems: no model, no cost. Not part of the study's results.

- ``oracle`` returns the gold codes: every score must be 100.
- ``empty`` predicts nothing: every score must be 0.

They check the harness, the result files and the scorer end to end.
"""

from typing import Any

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import Document
from aatm_coding_benchmark.systems.base import (
    PredictedCode,
    SystemOutput,
    register_system,
)


class OracleSystem:
    async def code(self, document: Document) -> SystemOutput:
        return SystemOutput(
            codes=[PredictedCode(code=c) for c in sorted(document.dx_codes)]
        )

    def describe(self) -> dict[str, Any]:
        return {"system": "oracle"}


class EmptySystem:
    async def code(self, document: Document) -> SystemOutput:
        return SystemOutput()

    def describe(self) -> dict[str, Any]:
        return {"system": "empty"}


@register_system("oracle")
def build_oracle(config: RunConfig) -> OracleSystem:
    return OracleSystem()


@register_system("empty")
def build_empty(config: RunConfig) -> EmptySystem:
    return EmptySystem()
