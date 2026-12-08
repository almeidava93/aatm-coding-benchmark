"""S0: the model reads the document and answers with ICD-10-CM codes (README §4).

No retrieval and no tools, as in the "no tools" baselines of the Symphony paper. The
system prompt is a file named in the run config (``options.prompt``). Its full text
goes in the run manifest, so a run can't be resumed after the prompt changes.

Every code the model gives is scored, including codes that don't exist in the
vocabulary release: they count as false positives (README §4). The vocabulary status
of each code is kept in ``details`` for the analysis.

On MDACE the model also answers with ICD-10-PCS procedure codes (README §1), in a
second list of its answer; on ACI-BENCH the answer has diagnoses only, as frozen.
"""

import hashlib
from typing import Any

from aatm.llm import create_llm
from pydantic import BaseModel, Field

from aatm_coding_benchmark.config import RunConfig
from aatm_coding_benchmark.data.models import CodeSystem, Document
from aatm_coding_benchmark.paths import REPO_ROOT
from aatm_coding_benchmark.systems.base import (
    PredictedCode,
    SystemOutput,
    register_system,
)
from aatm_coding_benchmark.systems.evidence import find_span
from aatm_coding_benchmark.vocabulary import CodeIndex, load_code_index

USER_TEMPLATE = "Clinical note of the encounter:\n\n{text}"
INPATIENT_USER_TEMPLATE = "Notes of the hospital stay:\n\n{text}"


class CodedDiagnosis(BaseModel):
    code: str = Field(description='The ICD-10-CM code, with its dot, e.g. "E11.9".')
    description: str = Field(description="The code's official description.")
    evidence: str = Field(
        description="Words copied exactly from the note that support the code."
    )


class CodingAnswer(BaseModel):
    diagnoses: list[CodedDiagnosis] = Field(
        description="The ICD-10-CM codes to report for this encounter."
    )


class CodedProcedure(BaseModel):
    code: str = Field(
        description='The ICD-10-PCS code, its 7 characters, e.g. "0FT44ZZ".'
    )
    description: str = Field(description="The code's official description.")
    evidence: str = Field(
        description="Words copied exactly from the notes that support the code."
    )


class InpatientCodingAnswer(CodingAnswer):
    procedures: list[CodedProcedure] = Field(
        description="The ICD-10-PCS codes to report for this stay."
    )


class S0System:
    """The model alone. `llm` is any object with aatm's ``generate`` method."""

    def __init__(
        self,
        llm: Any,
        system_prompt: str,
        code_index: CodeIndex,
        description: dict[str, Any],
        procedure_index: CodeIndex | None = None,
        user_template: str = USER_TEMPLATE,
    ) -> None:
        """`procedure_index` set: the model also answers with ICD-10-PCS codes."""
        self.llm = llm
        self.system_prompt = system_prompt
        self.code_index = code_index
        self.procedure_index = procedure_index
        self.user_template = user_template
        self.description = description

    async def code(self, document: Document) -> SystemOutput:
        answer_type = InpatientCodingAnswer if self.procedure_index else CodingAnswer
        answer = await self.llm.generate(
            system=self.system_prompt,
            user=self.user_template.format(text=document.text),
            output_type=answer_type,
        )
        codes: list[PredictedCode] = []
        answered: list[dict[str, Any]] = []
        coded: list[tuple[CodedDiagnosis | CodedProcedure, CodeSystem, CodeIndex]] = [
            (d, "ICD-10-CM", self.code_index) for d in answer.diagnoses
        ]
        if self.procedure_index is not None:
            coded += [
                (p, "ICD-10-PCS", self.procedure_index) for p in answer.procedures
            ]
        for diagnosis, code_system, index in coded:
            entry: dict[str, Any] = diagnosis.model_dump()
            entry["code_system"] = code_system
            try:
                status = index.status(diagnosis.code)
            except ValueError:  # nothing left after normalisation
                entry["status"] = "unparseable"
                answered.append(entry)
                continue
            span = find_span(document.text, diagnosis.evidence)
            entry["status"] = status.value
            entry["evidence_found"] = span is not None
            answered.append(entry)
            codes.append(
                PredictedCode(
                    code=diagnosis.code,
                    code_system=code_system,
                    evidence=(span,) if span else (),
                    rationale=diagnosis.description,
                )
            )
        return SystemOutput(codes=codes, details={"answer": answered})

    def describe(self) -> dict[str, Any]:
        return self.description


@register_system("s0")
def build_s0(config: RunConfig) -> S0System:
    if config.model is None:
        raise ValueError("S0 needs a model")
    prompt_option = config.options.get("prompt")
    if not prompt_option:
        raise ValueError("S0 needs options.prompt: the system prompt file")
    prompt_path = REPO_ROOT / str(prompt_option)
    system_prompt = prompt_path.read_text(encoding="utf-8")
    inpatient = config.dataset == "mdace"
    answer_type = InpatientCodingAnswer if inpatient else CodingAnswer
    user_template = INPATIENT_USER_TEMPLATE if inpatient else USER_TEMPLATE
    description = {
        "system": "s0",
        "model": config.model,
        "settings": config.settings,
        "prompt_file": str(prompt_option),
        "prompt_sha256": hashlib.sha256(system_prompt.encode("utf-8")).hexdigest(),
        "prompt": system_prompt,
        "user_template": user_template,
        "output_schema": answer_type.model_json_schema(),
    }
    return S0System(
        llm=create_llm(config.model, settings=config.settings or None),
        system_prompt=system_prompt,
        code_index=load_code_index("ICD10CM"),
        description=description,
        procedure_index=load_code_index("ICD10PCS") if inpatient else None,
        user_template=user_template,
    )
