"""Run a config: ``uv run python -m aatm_coding_benchmark.run configs/runs/<name>.yaml``.

Runs 1 to ``runs`` of the config, one after the other, each resuming where it
stopped. Options:

- ``--runs 2 3``: only these run numbers;
- ``--limit N``: code at most N pending documents per run (a smoke test);
- ``--concurrency N``: override the config's concurrency.

API keys are read from the repository's ``.env``.
"""

import argparse
import asyncio
from pathlib import Path

import dotenv

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.paths import REPO_ROOT
from aatm_coding_benchmark.runner import run
from aatm_coding_benchmark.systems.base import build_system


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--runs", type=int, nargs="+")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--concurrency", type=int)
    args = parser.parse_args()

    dotenv.load_dotenv(REPO_ROOT / ".env")
    config = RunConfig.from_yaml(args.config)
    if args.concurrency:
        config = config.model_copy(update={"concurrency": args.concurrency})
    run_numbers = args.runs or list(range(1, config.runs + 1))
    if any(n < 1 for n in run_numbers):
        parser.error("Run numbers start at 1")

    system = build_system(config)
    for number in run_numbers:
        summary = asyncio.run(run(config, number, system=system, limit=args.limit))
        print(summary.describe())


if __name__ == "__main__":
    main()
