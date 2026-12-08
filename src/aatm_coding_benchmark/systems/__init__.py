"""Coding systems under test (README §4). Importing this package registers them."""

from aatm_coding_benchmark.systems import oracle, s0, s1, s2  # noqa: F401
from aatm_coding_benchmark.systems.base import (
    SYSTEMS,
    Evidence,
    PredictedCode,
    System,
    SystemOutput,
    build_system,
    register_system,
)

__all__ = [
    "SYSTEMS",
    "Evidence",
    "PredictedCode",
    "System",
    "SystemOutput",
    "build_system",
    "register_system",
]
