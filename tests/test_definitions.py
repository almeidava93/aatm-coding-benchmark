"""The entity definitions used by S1 and S2 load in aatm."""

from pathlib import Path

import pytest
from aatm.data_models.extractors import EntityDefinitions

from aatm_coding_benchmark.paths import CONFIGS_DIR

DEFINITION_FILES = sorted((CONFIGS_DIR / "definitions").glob("*.yaml"))


def test_definitions_exist() -> None:
    assert DEFINITION_FILES


@pytest.mark.parametrize("path", DEFINITION_FILES, ids=lambda p: p.name)
def test_definitions_load(path: Path) -> None:
    definitions = EntityDefinitions.from_yaml(path)
    assert definitions.entities
    # The prompt text renders without error.
    assert definitions.to_prompt_str()


def test_diagnoses_v1() -> None:
    definitions = EntityDefinitions.from_yaml(
        CONFIGS_DIR / "definitions" / "diagnoses_v1.yaml"
    )
    assert definitions.keys == {
        "encounter_diagnosis",
        "diagnosis_detail",
        "health_status",
        "cause_of_injury",
    }
    assert definitions.parent_keys == {
        "diagnosis_detail": "encounter_diagnosis",
        "cause_of_injury": "encounter_diagnosis",
    }
    diagnosis = definitions.get("encounter_diagnosis")
    assert diagnosis is not None
    certainty = diagnosis.get_attribute("certainty")
    assert certainty is not None
    assert certainty.required
    assert [label.value for label in certainty.labels] == ["confirmed", "uncertain"]
