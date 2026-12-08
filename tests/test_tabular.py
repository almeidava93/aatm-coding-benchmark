"""The Tabular List parser and audit on a small synthetic Tabular List."""

from pathlib import Path

import pytest

from aatm_coding_benchmark.tabular import (
    Reference,
    Tabular,
    audit,
    missing_companions,
    references,
)

XML = """<?xml version="1.0" encoding="utf-8"?>
<ICD10CM.tabular>
  <version>2027</version>
  <chapter><name>9</name><desc>Circulatory</desc>
    <section id="I10-I1A"><desc>Hypertensive diseases</desc>
      <diag><name>I10</name><desc>Essential (primary) hypertension</desc>
        <excludes1><note>hypertensive disease with heart involvement (I11.-)</note></excludes1>
      </diag>
      <diag><name>I11</name><desc>Hypertensive heart disease</desc>
        <diag><name>I11.0</name><desc>with heart failure</desc>
          <useAdditionalCode><note>code to identify type of heart failure (I50.-)</note></useAdditionalCode>
        </diag>
        <diag><name>I11.9</name><desc>without heart failure</desc></diag>
      </diag>
    </section>
    <section id="I50"><desc>Heart failure</desc>
      <diag><name>I50</name><desc>Heart failure</desc>
        <diag><name>I50.9</name><desc>Heart failure, unspecified</desc></diag>
      </diag>
    </section>
  </chapter>
  <chapter><name>19</name><desc>Injury</desc>
    <section id="S90-S99"><desc>Ankle</desc>
      <diag><name>S93</name><desc>Sprain of ankle</desc>
        <sevenChrDef>
          <extension char="A">initial encounter</extension>
          <extension char="D">subsequent encounter</extension>
          <extension char="S">sequela</extension>
        </sevenChrDef>
        <diag><name>S93.4</name><desc>Sprain of ankle ligament</desc>
          <diag><name>S93.40</name><desc>unspecified ligament</desc>
            <diag><name>S93.401</name><desc>right ankle</desc></diag>
          </diag>
        </diag>
      </diag>
      <diag><name>S16</name><desc>Neck strain</desc>
        <sevenChrDef><extension char="A">initial encounter</extension></sevenChrDef>
        <diag><name>S16.1</name><desc>Strain at neck level</desc></diag>
      </diag>
    </section>
  </chapter>
</ICD10CM.tabular>
"""


@pytest.fixture
def tabular(tmp_path: Path) -> Tabular:
    path = tmp_path / "tabular.xml"
    path.write_text(XML, encoding="utf-8")
    return Tabular(path)


def test_references_read_codes_and_ranges():
    assert references("type of heart failure (I50.-)") == [Reference("I50", "I50")]
    assert references("(N18.1-N18.4, N18.9)") == [
        Reference("N181", "N184"),
        Reference("N189", "N189"),
    ]
    assert Reference("N181", "N184").matches("N183")
    assert not Reference("N181", "N184").matches("N185")


def test_validity(tabular: Tabular):
    assert tabular.version == "2027"
    assert tabular.problem("I10") is None
    assert tabular.problem("I11") == "has more specific codes"
    assert tabular.problem("I110") is None
    assert tabular.problem("S93401A") is None
    assert tabular.problem("S93401") == "7th character missing"
    assert tabular.problem("S93401Z") == "7th character not allowed"
    assert tabular.problem("S161XXA") is None
    assert tabular.problem("S161A") == "7th character missing"
    assert tabular.problem("K219") == "not in the Tabular List"


def test_notes_are_inherited(tabular: Tabular):
    assert tabular.notes("I110", "useAdditionalCode") == [
        "code to identify type of heart failure (I50.-)"
    ]
    assert tabular.notes("I119", "useAdditionalCode") == []


def test_audit(tabular: Tabular):
    result = audit(
        tabular,
        [frozenset({"I110", "I509"}), frozenset({"I10", "I119", "S93401"})],
    )
    assert result.codes == 5
    assert result.invalid == {"7th character missing": 1}
    assert result.excludes1 == {("I10", "I119"): 1}
    assert result.notes["useAdditionalCode"] == 1
    assert result.satisfied["useAdditionalCode"] == 1


def test_missing_companions(tabular: Tabular):
    gold = [frozenset({"I110", "I509"})]
    assert missing_companions(tabular, gold, [frozenset({"I110"})]) == {
        ("I110", "I509"): 1
    }
    assert not missing_companions(tabular, gold, [frozenset({"I110", "I509"})])
    assert not missing_companions(tabular, gold, [frozenset({"I10"})])
