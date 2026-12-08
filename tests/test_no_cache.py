"""Repeated runs must be independent: no system may reuse coding results (README §5.2).

Two checks:
- the source code never refers to aatm's caches or turns caching on;
- `build_system` refuses a system that holds a cache, however it was built.
"""

import ast
from pathlib import Path
from typing import Any

import pytest
from aatm.omop.cache import CachedCoder, CodingCache

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.systems.base import (
    SYSTEMS,
    CachingError,
    build_system,
    check_no_cache,
    register_system,
)

PACKAGE = Path(__file__).parents[1] / "src" / "aatm_coding_benchmark"
FORBIDDEN_NAMES = {"CachedCoder", "CodingCache"}
FORBIDDEN_MODULES = ("aatm.omop.cache",)
EXEMPT_FUNCTIONS = {"check_no_cache"}
"""The runtime check itself has to name the caches it looks for."""


def cache_uses(source: str) -> list[str]:
    """What in `source` refers to an aatm cache or turns caching on, outside the
    exempt functions."""
    found: list[str] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.FunctionDef) and node.name in EXEMPT_FUNCTIONS:
            return
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            found.append(f"line {node.lineno}: {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_NAMES:
            found.append(f"line {node.lineno}: .{node.attr}")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names = {alias.name for alias in node.names}
            if module.startswith(FORBIDDEN_MODULES) or names & FORBIDDEN_NAMES:
                found.append(f"line {node.lineno}: from {module} import ...")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(FORBIDDEN_MODULES):
                    found.append(f"line {node.lineno}: import {alias.name}")
        elif isinstance(node, ast.Call):
            for keyword in node.keywords:
                value = keyword.value
                off = isinstance(value, ast.Constant) and value.value in (None, False)
                if keyword.arg == "cache" and not off:
                    found.append(f"line {node.lineno}: cache=...")
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(ast.parse(source))
    return found


@pytest.mark.parametrize(
    "path",
    sorted(PACKAGE.rglob("*.py")),
    ids=lambda p: p.relative_to(PACKAGE).as_posix(),
)
def test_source_does_not_cache_results(path: Path) -> None:
    uses = cache_uses(path.read_text(encoding="utf-8"))
    assert not uses, f"{path.name} uses a result cache: {uses}"


@pytest.mark.parametrize(
    "source",
    [
        "from aatm.omop import CachedCoder",
        "from aatm.omop.cache import CodingCache",
        "import aatm.omop.cache",
        "coder = aatm.omop.CachedCoder(inner)",
        "def check_other():\n    from aatm.omop.cache import CachedCoder",
        "pipeline = OmopExtractionPipeline(defs, coder=c, cache=True)",
        "pipeline = OmopExtractionPipeline(defs, coder=c, cache='cache.sqlite')",
    ],
)
def test_the_scan_catches_caching(source: str) -> None:
    assert cache_uses(source)


@pytest.mark.parametrize(
    "source",
    [
        "pipeline = OmopExtractionPipeline(defs, cache=None)",
        "x = f(cache=False)",
        "def check_no_cache(s):\n    from aatm.omop.cache import CachedCoder",
    ],
)
def test_the_scan_allows_caching_turned_off(source: str) -> None:
    assert not cache_uses(source)


# --- The runtime check ---


class Inner:
    def code(self, texts: Any, domain: Any = None, vocabularies: Any = None) -> list:
        return []

    def cache_identity(self) -> dict[str, Any]:
        return {"coder": "inner"}


class Wrapper:
    def __init__(self, component: Any) -> None:
        self.components: dict[str, list[Any]] = {"coder": [component]}


def cached_coder(tmp_path: Path) -> Any:
    return CachedCoder(Inner(), CodingCache(tmp_path / "cache.sqlite"))


def test_check_finds_a_nested_cache(tmp_path: Path) -> None:
    with pytest.raises(CachingError, match=r"Wrapper\.components\['coder'\]\[0\]"):
        check_no_cache(Wrapper(cached_coder(tmp_path)))


def test_check_accepts_a_system_without_cache() -> None:
    check_no_cache(Wrapper(Inner()))


def test_check_survives_cycles() -> None:
    wrapper = Wrapper(Inner())
    wrapper.components["self"] = [wrapper]
    check_no_cache(wrapper)


def test_build_system_refuses_a_cached_system(tmp_path: Path) -> None:
    @register_system("cached-test")
    def build(config: RunConfig) -> Any:
        return Wrapper(cached_coder(tmp_path))

    try:
        config = RunConfig(
            name="x", system="cached-test", dataset="aci-bench", documents="tuning"
        )
        with pytest.raises(CachingError):
            build_system(config)
    finally:
        del SYSTEMS["cached-test"]
