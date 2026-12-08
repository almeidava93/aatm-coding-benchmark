"""The ICD-10-CM Tabular List and an audit of code sets against it (#17).

``uv run python -m aatm_coding_benchmark.tabular configs/runs/<a>.yaml [...]``

The Tabular List XML (CDC/NCHS, FY2027, ``icd10cm-tabular_-2027.xml`` from
``icd10cm-table-and-index-2027.zip``) is read from ``data/raw/icd10cm-2027/``. Its
instructional notes apply to the code they are written under and to every code below
it, so each code inherits the notes of its ancestors.

The audit checks the gold and each run's predictions, note by note, without any LLM:

- **Invalid codes:** not in the Tabular List, a category or subcategory with codes
  below it, or a 7th character that is missing or not allowed.
- **Excludes1 pairs:** two codes coded together while one's Excludes1 note names the
  other ("not coded here": never both).
- **"Use additional code" and "Code first" notes:** how many such notes the codes of a
  set carry, and how many are satisfied by another code of the same set. Most of these
  notes list optional codes ("if applicable"), so an unsatisfied note is not an
  error. They are compared between a system and the gold: a note the gold satisfies
  for the same code but the system doesn't is a missing companion code, such as I50.x
  with I11.0.

Only aggregate counts and code pairs are written, never note text.
"""

import argparse
import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from aatm_coding_benchmark.codes import normalize_code
from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.metrics import Codes
from aatm_coding_benchmark.paths import RAW_DIR
from aatm_coding_benchmark.report import SCOPE_LABELS, ScopeReport, report_config

TABULAR_XML = RAW_DIR / "icd10cm-2027" / "icd10cm-tabular_-2027.xml"
TABULAR_SOURCE = (
    "https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2027/"
    "icd10cm-table-and-index-2027.zip"
)

NOTE_KINDS = ("excludes1", "useAdditionalCode", "codeFirst")
PLACEHOLDER = "X"
FULL_LENGTH = 7
"""Characters of a code with its 7th character, dots removed."""

_CODE = r"[A-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?"
_REFERENCE = re.compile(
    rf"({_CODE})(?:\.?-(?!\s*{_CODE}))?(?:\s*-\s*({_CODE})(?:\.?-)?)?"
)


@dataclass(frozen=True)
class Reference:
    """A code or a range of codes named in a note, as normalised prefixes."""

    low: str
    high: str

    def matches(self, code: str) -> bool:
        return self.low <= code[: len(self.low)] and code[: len(self.high)] <= self.high


def references(text: str) -> list[Reference]:
    """The codes and ranges a note names: "(I50.-)", "(N18.1-N18.4, N18.9)"."""
    found = []
    for low, high in _REFERENCE.findall(text):
        low = normalize_code(low)
        found.append(Reference(low, normalize_code(high) if high else low))
    return found


@dataclass
class Diag:
    """One code, category or subcategory of the Tabular List."""

    code: str
    parent: "Diag | None"
    description: str = ""
    notes: dict[str, list[str]] = field(default_factory=dict)
    seventh: dict[str, str] | None = None
    has_children: bool = False

    def lineage(self) -> Iterable["Diag"]:
        node: Diag | None = self
        while node is not None:
            yield node
            node = node.parent

    def inherited(self, kind: str) -> list[str]:
        return [note for node in self.lineage() for note in node.notes.get(kind, [])]

    @cached_property
    def seventh_characters(self) -> dict[str, str] | None:
        """The 7th characters allowed here, from the nearest definition above."""
        return next((n.seventh for n in self.lineage() if n.seventh), None)


class Tabular:
    """The Tabular List, keyed by normalised code."""

    def __init__(self, path: Path = TABULAR_XML):
        self.path = path
        self.sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        root = ET.parse(path).getroot()
        self.version = root.findtext("version") or "?"
        self.diags: dict[str, Diag] = {}
        for chapter in root.iter("chapter"):
            for section in chapter.iter("section"):
                for diag in section.findall("diag"):
                    self._add(diag, None)

    def _add(self, element: ET.Element, parent: Diag | None) -> None:
        node = Diag(
            code=normalize_code(element.findtext("name") or ""),
            parent=parent,
            description=element.findtext("desc") or "",
        )
        for kind in NOTE_KINDS:
            node.notes[kind] = [
                n.text or "" for k in element.findall(kind) for n in k.findall("note")
            ]
        seventh = element.find("sevenChrDef")
        if seventh is not None:
            node.seventh = {
                e.get("char", ""): e.text or "" for e in seventh.findall("extension")
            }
        children = element.findall("diag")
        node.has_children = bool(children)
        self.diags[node.code] = node
        for child in children:
            self._add(child, node)

    def find(self, code: str) -> Diag | None:
        """The entry a code belongs to, its 7th character and placeholders removed."""
        for end in range(len(code), 2, -1):
            node = self.diags.get(code[:end].rstrip(PLACEHOLDER))
            if node is not None:
                return node
        return None

    def problem(self, code: str) -> str | None:
        """Why a code is invalid, or ``None``."""
        node = self.find(code)
        if node is None:
            return "not in the Tabular List"
        if node.has_children:
            return "has more specific codes"
        allowed = node.seventh_characters
        if allowed is None:
            return None if code == node.code else "not in the Tabular List"
        expected = node.code.ljust(FULL_LENGTH - 1, PLACEHOLDER)
        if len(code) != FULL_LENGTH or code[:-1] != expected:
            return "7th character missing"
        if code[-1] not in allowed:
            return "7th character not allowed"
        return None

    def describe(self, code: str) -> str:
        """The code's description, with its 7th character's meaning if it has one."""
        node = self.find(code)
        if node is None:
            return ""
        allowed = node.seventh_characters
        if allowed and len(code) == FULL_LENGTH and code[-1] in allowed:
            return f"{node.description}, {allowed[code[-1]]}"
        return node.description

    def notes(self, code: str, kind: str) -> list[str]:
        node = self.find(code)
        return node.inherited(kind) if node else []


# --- The audit ---


@dataclass
class Audit:
    """Counts over the code sets of one run (or of the gold)."""

    codes: int = 0
    invalid: Counter[str] = field(default_factory=Counter)
    excludes1: Counter[tuple[str, str]] = field(default_factory=Counter)
    notes: Counter[str] = field(default_factory=Counter)
    satisfied: Counter[str] = field(default_factory=Counter)


def satisfied_notes(tabular: Tabular, codes: Codes, kind: str) -> set[tuple[str, str]]:
    """The (code, note) pairs of `kind` with references, satisfied in the set."""
    out = set()
    for code in codes:
        for note in tabular.notes(code, kind):
            refs = references(note)
            if any(r.matches(c) for r in refs for c in codes if c != code):
                out.add((code, note))
    return out


def audit(tabular: Tabular, code_sets: Sequence[Codes]) -> Audit:
    result = Audit()
    for codes in code_sets:
        result.codes += len(codes)
        for code in codes:
            problem = tabular.problem(code)
            if problem:
                result.invalid[problem] += 1
        for code in codes:
            for note in tabular.notes(code, "excludes1"):
                for other in codes - {code}:
                    if any(r.matches(other) for r in references(note)):
                        pair = (code, other)
                        result.excludes1[pair] += 1
        for kind in ("useAdditionalCode", "codeFirst"):
            for code in codes:
                with_refs = [n for n in tabular.notes(code, kind) if references(n)]
                result.notes[kind] += len(with_refs)
            result.satisfied[kind] += len(satisfied_notes(tabular, codes, kind))
    return result


def missing_companions(
    tabular: Tabular, gold: Sequence[Codes], predicted: Sequence[Codes]
) -> Counter[tuple[str, str]]:
    """Notes the gold satisfies for a code the system also predicts, but the system
    doesn't: (code, companion gold code) pairs, e.g. (I110, I509)."""
    out: Counter[tuple[str, str]] = Counter()
    for g, p in zip(gold, predicted, strict=True):
        for kind in ("useAdditionalCode", "codeFirst"):
            for code, note in satisfied_notes(tabular, g, kind):
                if code not in p:
                    continue
                refs = references(note)
                if any(r.matches(c) for r in refs for c in p if c != code):
                    continue
                for companion in g - {code}:
                    if any(r.matches(companion) for r in refs):
                        out[(code, companion)] += 1
    return out


# --- Tables ---


def _rate(part: float, whole: float) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "—"


def _pairs(counter: Counter[tuple[str, str]], runs: int, limit: int = 8) -> str:
    if not counter:
        return "—"
    shown = [f"{a}+{b} ({n / runs:g})" for (a, b), n in counter.most_common(limit)]
    return ", ".join(shown)


def audit_tables(tabular: Tabular, reports: Sequence[ScopeReport]) -> list[str]:
    gold = reports[0].gold
    rows: list[tuple[str, Audit, int, Counter[tuple[str, str]]]] = [
        ("gold", audit(tabular, gold), 1, Counter())
    ]
    for report in reports:
        merged = Audit()
        companions: Counter[tuple[str, str]] = Counter()
        for predicted in report.predicted:
            run = audit(tabular, predicted)
            merged.codes += run.codes
            merged.invalid += run.invalid
            merged.excludes1 += run.excludes1
            merged.notes += run.notes
            merged.satisfied += run.satisfied
            companions += missing_companions(tabular, gold, predicted)
        rows.append((report.config, merged, len(report.predicted), companions))

    lines = [
        (
            "| Code sets | Codes | Invalid | Excludes1 pairs | Use additional code: "
            "satisfied | Code first: satisfied |"
        ),
        "|---|---|---|---|---|---|",
    ]
    for name, a, runs, _ in rows:
        invalid = sum(a.invalid.values())
        lines.append(
            f"| {name} | {a.codes / runs:.1f} | {invalid / runs:.1f} | "
            f"{sum(a.excludes1.values()) / runs:.1f} | "
            f"{a.satisfied['useAdditionalCode'] / runs:.1f} of "
            f"{a.notes['useAdditionalCode'] / runs:.1f} | "
            f"{a.satisfied['codeFirst'] / runs:.1f} of "
            f"{a.notes['codeFirst'] / runs:.1f} |"
        )
    lines += [
        "",
        (
            "Invalid codes, by reason, and Excludes1 pairs (code + the code its note "
            "excludes), mean per run:"
        ),
        "",
        "| Code sets | Invalid, by reason | Excludes1 pairs |",
        "|---|---|---|",
    ]
    for name, a, runs, _ in rows:
        reasons = ", ".join(f"{k} {v / runs:g}" for k, v in a.invalid.most_common())
        lines.append(f"| {name} | {reasons or '—'} | {_pairs(a.excludes1, runs)} |")
    lines += [
        "",
        (
            "Missing companion codes: a note the gold satisfies for a code the system "
            "also predicts, but the system doesn't (code + the gold's companion code), "
            "mean per run:"
        ),
        "",
        "| System | Missing companions | Pairs |",
        "|---|---|---|",
    ]
    for name, _, runs, companions in rows[1:]:
        total = sum(companions.values()) / runs
        lines.append(f"| {name} | {total:.1f} | {_pairs(companions, runs)} |")
    return lines


def render(tabular: Tabular, dataset: str, reports: Sequence[ScopeReport]) -> str:
    out = [
        "# Tabular List audit",
        "",
        (
            f"ICD-10-CM Tabular List FY{tabular.version} (`{tabular.path.name}`, sha256 "
            f"`{tabular.sha256}`), from {TABULAR_SOURCE}. Counts are means per run; "
            'the gold is counted once. Most "use additional code" and "code first" '
            "notes list optional codes, so an unsatisfied note is not an error by "
            "itself."
        ),
    ]
    for scope in dict.fromkeys(r.scope for r in reports):
        in_scope = [r for r in reports if r.scope == scope]
        out += ["", f"## {dataset}, {SCOPE_LABELS[scope]}", ""]
        out += audit_tables(tabular, in_scope)
    return "\n".join(out) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("configs", nargs="+", type=Path)
    parser.add_argument("--tabular", type=Path, default=TABULAR_XML)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    configs = [RunConfig.from_yaml(p) for p in args.configs]
    datasets = {c.dataset for c in configs}
    if len(datasets) != 1:
        parser.error(f"The configs mix datasets: {sorted(datasets)}")
    tabular = Tabular(args.tabular)
    reports = [r for c in configs for r in report_config(c)]
    text = render(tabular, datasets.pop(), reports)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
