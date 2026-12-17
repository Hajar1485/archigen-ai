"""Données d'échange pour les parcours de génération et d'import."""

from enum import StrEnum
from typing import Any

from pydantic import ConfigDict, Field

from common.requirements_schema import Requirements
from common.schema import ContractModel, Identifier

from .catalogue import load_catalogue
from .models import Context, Finding, Measurement, Profile, Reference, Report, Status


class Selection(StrEnum):
    NONE = "NONE"
    ECONOMIC = "MA_HABITAT_ECONOMIQUE"

    @classmethod
    def _missing_(cls, value):
        return cls.ECONOMIC if value == Profile.ECONOMIC else None


class GenerationContext(ContractModel):
    model_config = ConfigDict(extra="forbid")

    applicability_reference: Identifier | None = None
    coast_distance_km: Measurement | None = None
    principal_space_id: Identifier | None = None
    requested_ceiling_height: float | None = Field(default=None, gt=0)


class Adjustment(ContractModel):
    rule_id: str
    element_id: str
    field: str
    original_value: Any
    corrected_value: Any
    reference: Reference
    explanation: str


class Regulation(ContractModel):
    profile: Selection = Selection.ECONOMIC
    catalogue_version: str = Field(default_factory=lambda: load_catalogue()["version"])
    applicability_reference: str | None = None
    principal_space_id: str | None = None
    original_requirements: Requirements | None = None
    corrected_requirements: Requirements | None = None
    automatic_adjustments: list[Adjustment] = Field(default_factory=list)
    enforced_rule_ids: list[str] = Field(default_factory=list)
    compliance: Report | None = None
    recommended_corrections: list[Finding] = Field(default_factory=list)
    missing_information: list[Finding] = Field(default_factory=list)
    scope_limits: list[str] = Field(default_factory=list)
    envelope: dict[str, float | None] | None = None

    def record(self, report: Report) -> None:
        self.compliance = report
        self.recommended_corrections = [item for item in report.findings if item.status == Status.NON_COMPLIANT]
        self.missing_information = [item for item in report.findings if item.status == Status.NOT_VERIFIABLE]


class RegulatoryInfeasible(ValueError):
    def __init__(self, message: str, regulation: Regulation, alternatives: list[str],
                 code: str = "regulatory_infeasible"):
        super().__init__(message)
        self.regulation = regulation
        self.alternatives = alternatives
        self.code = code


ECONOMIC_SCOPE = (
    "Le décret s’applique aux zones officiellement désignées comme zones d’habitat économique. "
    "La référence fournie identifie le régime du projet."
)


def economic_context(context: Context | None = None) -> Context:
    return (context or Context()).model_copy(update={"profile": Profile.ECONOMIC})
