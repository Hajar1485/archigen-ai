"""Contrats publics du moteur de conformité."""

from enum import StrEnum
from typing import Literal

from pydantic import ConfigDict, Field

from common.schema import ContractModel, Identifier


class Profile(StrEnum):
    INDIVIDUAL = "individual"
    ECONOMIC = "economic"
    SOCIAL = "social"


class Status(StrEnum):
    COMPLIANT = "COMPLIANT"
    NON_COMPLIANT = "NON_COMPLIANT"
    NOT_VERIFIABLE = "NOT_VERIFIABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Evidence(ContractModel):
    model_config = ConfigDict(extra="forbid")
    provenance: Identifier


class Measurement(Evidence):
    value: float = Field(ge=0)
    status: Literal["verified", "assumed"] = "verified"


class WindowEvidence(Evidence):
    """Dimensions de la baie entre maçonneries, en mètres."""

    width: float = Field(gt=0)
    height: float = Field(gt=0)
    status: Literal["verified", "assumed"] = "verified"


class SpaceEvidence(Evidence):
    """Données vérifiées pour l'identifiant de l'espace physique."""

    use: Literal["habitable", "kitchen", "bathroom", "wc", "circulation", "service", "excluded"] | None = None
    ceiling: Literal["flat", "sloped"] | None = None
    ceiling_height: Measurement | None = None
    ceiling_low: Measurement | None = None
    flush_ceiling_vent: bool | None = None
    ceiling_vent_gap: Measurement | None = None
    minimum_width: Measurement | None = None
    mean_width: Measurement | None = None
    kitchen_annex: Literal["none", "courtyard", "loggia"] | None = None
    kitchen_annex_area: Measurement | None = None
    borrowed_light: bool | None = None
    bathroom_has_wc: bool | None = None
    duct_area: Measurement | None = None


class Context(ContractModel):
    """Informations propres au dossier, fournies hors du Plan canonique."""

    model_config = ConfigDict(extra="forbid")
    profile: Profile | None = None
    applicability_reference: Identifier | None = None
    coast_distance_km: Measurement | None = None
    principal_space_id: Identifier | None = None
    first_secondary_space_id: Identifier | None = None
    dimension_basis: Literal["clear_internal", "wall_centerline", "unknown"] = "clear_internal"
    openings_inventory_reference: Identifier | None = None
    generated_window_dimensions_reference: Identifier | None = None
    special_spaces: list[Identifier] = Field(default_factory=list)
    spaces: dict[str, SpaceEvidence] = Field(default_factory=dict)
    windows: dict[str, WindowEvidence] = Field(default_factory=dict)
    gross_dwelling_area: Measurement | None = None
    article_46_applies: bool | None = None
    article_34_derogations: list[Literal["parcel_area", "footprint", "building_height"]] | None = None
    parcel_area: Measurement | None = None
    footprint: Measurement | None = None
    building_height: Measurement | None = None
    road_setback: Measurement | None = None
    boundary_setback: Measurement | None = None
    road_frontage: bool | None = None


class Reference(ContractModel):
    title: str
    url: str
    publication: str
    article: str
    legal_status: str


class Finding(ContractModel):
    rule_id: str
    status: Status
    element_id: str
    element_kind: Literal["plan", "site", "dwelling", "space"]
    measured_value: float | None = None
    required_value: float | None = None
    unit: str | None = None
    comparison: Literal["min", "max"] | None = None
    reference: Reference | None = None
    explanation: str
    recommended_correction: str


class Report(ContractModel):
    database_version: str
    profile: Profile | None
    findings: list[Finding]
