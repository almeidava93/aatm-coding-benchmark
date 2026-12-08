"""Draw the error sample of README §7 and write a labelling sheet (#17).

``uv run python -m aatm_coding_benchmark.error_sample configs/runs/s2_aci_final.yaml``

One run of the config is picked with a fixed seed, and 50 of its errors on the test
split are drawn with the same seed. An error is a false positive (a predicted code not
in the gold) or a false negative (a gold code not predicted) of one note.

For each error the sheet shows what a labeller needs, from the run's own records:

- the code and its Tabular List description, the note's gold and predicted codes;
- the mentions the system extracted from the note, with the code each got, and for a
  false positive the mention that produced it;
- whether the gold code was ever among the agent's search results (its trace), and
  for which mention, which separates a retrieval miss from a selection error;
- the line of the note around each mention.

The sheet quotes the notes, so it is written under ``data/analysis/`` (git-ignored,
README §2.4). Only the label counts go in ``results/``: once the sheet is labelled,

``uv run python -m aatm_coding_benchmark.error_sample configs/runs/s2_aci_final.yaml --summarise --out results/aci-bench_error_sample.md``

counts the causes per error kind, splitting "questionable gold" into external-cause
codes and the rest, and lists the codes of each cause without quoting the notes. The
patterns section of that file is written by hand below the generated part.
"""

import argparse
import json
import random
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aatm_coding_benchmark.analysis import is_external_cause
from aatm_coding_benchmark.codes import normalize_code
from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.selection import select_documents
from aatm_coding_benchmark.paths import DATA_DIR, VOCABULARY_DB
from aatm_coding_benchmark.runner import RUNS_DIR
from aatm_coding_benchmark.tabular import Tabular

SAMPLE_SIZE = 50
SAMPLE_SEED = 20261208
SHEETS_DIR = DATA_DIR / "analysis"

CAUSES = (
    "extraction",
    "retrieval miss",
    "selection error",
    "specificity error",
    "questionable gold",
    "vocabulary gap",
)


@dataclass(frozen=True)
class Error:
    doc_id: str
    kind: str
    """``FP`` or ``FN``."""
    code: str


def errors_of(gold: dict[str, frozenset[str]], records: dict[str, Any]) -> list[Error]:
    out = []
    for doc_id in sorted(gold):
        predicted = {normalize_code(c["code"]) for c in records[doc_id]["codes"]}
        out += [Error(doc_id, "FP", c) for c in sorted(predicted - gold[doc_id])]
        out += [Error(doc_id, "FN", c) for c in sorted(gold[doc_id] - predicted)]
    return out


def draw(errors: list[Error], size: int, seed: int) -> list[Error]:
    """`size` errors drawn without replacement, in a fixed order."""
    return sorted(
        random.Random(seed).sample(errors, min(size, len(errors))),
        key=lambda e: (e.doc_id, e.kind, e.code),
    )


def concept_ids(codes: set[str], db: Path = VOCABULARY_DB) -> dict[str, int]:
    """ICD10CM concept IDs of normalised codes."""
    if not codes:
        return {}
    with sqlite3.connect(db) as conn:
        rows = conn.execute(
            "SELECT concept_code, concept_id FROM concept WHERE vocabulary_id = 'ICD10CM'"
        ).fetchall()
    by_code = {normalize_code(code): cid for code, cid in rows}
    return {c: by_code[c] for c in codes if c in by_code}


def seen_in(mention: dict[str, Any], concept_id: int) -> bool:
    """Whether a concept was among the results of any action of the mention's trace."""
    prefix = f"{concept_id} "
    return any(
        str(result).startswith(prefix)
        for step in mention.get("trace") or []
        for result in step.get("results") or []
    )


def line_of(text: str, begin: int, end: int) -> str:
    start = text.rfind("\n", 0, begin) + 1
    stop = text.find("\n", end)
    return " ".join(text[start : stop if stop >= 0 else len(text)].split())


def sheet(config: RunConfig, run: int, sample: list[Error], total: int) -> str:
    docs = {d.doc_id: d for d in select_documents(config.dataset, "test")}
    records = {}
    for line in (RUNS_DIR / config.name / f"run{run}" / "results.jsonl").open(
        encoding="utf-8"
    ):
        record = json.loads(line)
        records[record["doc_id"]] = record
    tabular = Tabular()
    ids = concept_ids({e.code for e in sample})

    def describe(code: str) -> str:
        description = tabular.describe(code)
        return f"{code} ({description})" if description else code

    out = [
        f"# Error sample: {config.name}, run {run}, test split",
        "",
        (
            f"{len(sample)} of the run's {total} errors, drawn with seed {SAMPLE_SEED}. "
            f"Causes (README §7): {', '.join(CAUSES)}. 'Extraction' covers a condition "
            "never extracted (a false negative) and one extracted that the gold doesn't "
            "code (a false positive)."
        ),
    ]
    for i, error in enumerate(sample, 1):
        doc = docs[error.doc_id]
        record = records[error.doc_id]
        mentions = record["details"]["mentions"]
        gold = sorted(doc.dx_codes)
        predicted = sorted(normalize_code(c["code"]) for c in record["codes"])
        out += [
            "",
            f"## {i}. {error.doc_id}, {error.kind} {describe(error.code)}",
            "",
            f"- Gold: {', '.join(gold)}",
            f"- Predicted: {', '.join(predicted)}",
        ]
        if error.kind == "FN":
            cid = ids.get(error.code)
            seen = [m["text"] for m in mentions if cid and seen_in(m, cid)]
            out.append(
                "- Gold code among the search results: "
                + (f"yes, for {', '.join(repr(s) for s in seen)}" if seen else "no")
            )
        out.append("- Mentions:")
        for m in mentions:
            chosen = normalize_code(m["chosen"]) if m.get("chosen") else None
            mark = " ← this code" if chosen == error.code else ""
            extra = []
            if m.get("details"):
                extra.append(f"details: {m['details']}")
            if m.get("coded_with"):
                extra.append(f"coded with: {m['coded_with']}")
            if m.get("injury"):
                extra.append(f"injury: {m['injury']!r}")
            out.append(
                f"  - [{m['kind']}] {m['text']!r} → {m.get('chosen')} "
                f"({m.get('confidence')}){mark}"
                + (f"; {'; '.join(extra)}" if extra else "")
            )
            if mark:
                out.append(f"    - rationale: {m.get('rationale')}")
                out.append(f"    - line: {line_of(doc.text, m['begin'], m['end'])}")
        dropped = record["details"].get("dropped") or []
        if dropped:
            out.append(f"- Dropped as uncertain: {[d.get('text') for d in dropped]}")
        out += ["- **Cause:** ", "- **Reason:** "]
    return "\n".join(out) + "\n"


_HEADING = re.compile(r"^## \d+\. (\S+), (FP|FN) (\S+)")
_RUN = re.compile(r"^# Error sample: \S+, run (\d+), test split")
_TOTAL = re.compile(r"of the run's (\d+) errors")


@dataclass(frozen=True)
class Label:
    error: Error
    cause: str


def read_labels(text: str) -> list[Label]:
    """The labelled errors of a sheet; raises if a cause is missing or unknown."""
    labels: list[Label] = []
    error: Error | None = None
    for line in text.splitlines():
        if m := _HEADING.match(line):
            error = Error(m.group(1), m.group(2), m.group(3))
        elif line.startswith("- **Cause:**") and error is not None:
            cause = line.removeprefix("- **Cause:**").strip()
            if cause not in CAUSES:
                raise ValueError(f"{error}: cause {cause!r} is not one of {CAUSES}")
            labels.append(Label(error, cause))
            error = None
    return labels


def cause_key(label: Label) -> str:
    """The cause, with questionable gold split by whether the code is an external cause."""
    if label.cause == "questionable gold":
        external = is_external_cause(label.error.code)
        return "questionable gold: " + ("external cause" if external else "other")
    return label.cause


def summary(name: str, text: str) -> str:
    labels = read_labels(text)
    run = _RUN.search(text)
    total = _TOTAL.search(text)
    keys = [
        "extraction",
        "retrieval miss",
        "selection error",
        "specificity error",
        "questionable gold: external cause",
        "questionable gold: other",
        "vocabulary gap",
    ]
    counts = Counter((cause_key(x), x.error.kind) for x in labels)
    n = len(labels)
    out = [
        f"# Error sample: {name}, test split",
        "",
        (
            f"README §7. {n} errors of run {run.group(1) if run else '?'} "
            f"(of {total.group(1) if total else '?'}), drawn with seed {SAMPLE_SEED}, "
            "labelled with one cause each: drafted by Claude, reviewed by the author. "
            "The labelling sheet quotes the notes and stays in `data/analysis/` "
            "(git-ignored); only counts and codes are here."
        ),
        "",
        "| Cause | FP | FN | Total | Share |",
        "|---|---:|---:|---:|---:|",
    ]
    for key in keys:
        fp, fn = counts[key, "FP"], counts[key, "FN"]
        out.append(f"| {key} | {fp} | {fn} | {fp + fn} | {100 * (fp + fn) / n:.0f}% |")
    fp = sum(x.error.kind == "FP" for x in labels)
    out += [f"| **all** | {fp} | {n - fp} | {n} | 100% |", "", "## Codes per cause", ""]
    for key in keys:
        group = [x.error for x in labels if cause_key(x) == key]
        if group:
            listed = ", ".join(f"{e.doc_id} {e.kind} {e.code}" for e in group)
            out.append(f"- **{key}** ({len(group)}): {listed}")
    return "\n".join(out) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--size", type=int, default=SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=SAMPLE_SEED)
    parser.add_argument(
        "--summarise", action="store_true", help="count the causes of a labelled sheet"
    )
    parser.add_argument("--out", type=Path, help="where --summarise writes")
    args = parser.parse_args()
    config = RunConfig.from_yaml(args.config)
    path = SHEETS_DIR / f"{config.name}_test_error_sample.md"
    if args.summarise:
        text = summary(config.name, path.read_text(encoding="utf-8"))
        if args.out:
            args.out.write_text(text, encoding="utf-8", newline="\n")
        print(text)
        return
    runs = sorted(
        int(p.name.removeprefix("run"))
        for p in (RUNS_DIR / config.name).glob("run*")
        if p.is_dir()
    )
    rng = random.Random(args.seed)
    run = rng.choice(runs)
    gold = {d.doc_id: d.dx_codes for d in select_documents(config.dataset, "test")}
    records = {}
    for line in (RUNS_DIR / config.name / f"run{run}" / "results.jsonl").open(
        encoding="utf-8"
    ):
        record = json.loads(line)
        records[record["doc_id"]] = record
    errors = errors_of(gold, records)
    sample = draw(errors, args.size, args.seed)
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(
        sheet(config, run, sample, len(errors)), encoding="utf-8", newline="\n"
    )
    fp = sum(e.kind == "FP" for e in sample)
    print(
        f"Run {run}: {len(errors)} errors on test; drew {len(sample)} "
        f"({fp} FP, {len(sample) - fp} FN) into {path}"
    )


if __name__ == "__main__":
    main()
