"""Adaptation et génération sous le règlement d’habitat économique."""

from dataclasses import dataclass
from math import floor

from pydantic import ValidationError

from architectural_compliance import Measurement, Profile, SpaceEvidence, Status, evaluate, rules_for
from architectural_compliance.engine import coastal_threshold, room_use
from architectural_compliance.models import Context, Reference
from architectural_compliance.workflow import (
    ECONOMIC_SCOPE, Adjustment, GenerationContext, Regulation, RegulatoryInfeasible,
)
from common.geometry_validation import validate_geometry
from common.requirements_schema import Requirements
from common.schema import Plan

from .builder import WALL_HEIGHT, build_plan
from .report import layout_warnings
from .solver import EXT_WALL, UNIT, Daylight, Layout, PlanningError, RoomLimits, solve_regulated


@dataclass
class RegulatedDraft:
    plan: dict
    regulation: Regulation


SOLVER_ALTERNATIVES = [
    "Revoir les surfaces souhaitées ou les plafonds de surface par pièce, en gardant les minima réglementaires.",
    "Réviser les relations demandées ou étudier une autre implantation avec les mêmes limites.",
    "Fournir une autre enveloppe uniquement si les dimensions réelles du terrain le permettent.",
]


def _adjustment(rule: dict, element: str, field: str, before, after, reason: str) -> Adjustment:
    return Adjustment(rule_id=rule["id"], element_id=element, field=field,
                      original_value=before, corrected_value=after,
                      reference=Reference(**rule["source"], article=rule["article"]), explanation=reason)


def _principal(uses: dict, req: Requirements, options: GenerationContext, output: Regulation) -> str:
    habitable = [key for key, value in uses.items() if value == "habitable"]
    living = [room.id for room in req.rooms if room.type.strip().lower() == "living"]
    if options.principal_space_id in habitable:
        return options.principal_space_id
    if options.principal_space_id is None:
        if len(living) == 1:
            return living[0]
        if len(habitable) == 1:
            return habitable[0]
    raise RegulatoryInfeasible(
        "La pièce principale du logement doit être identifiée avant de fixer les surfaces minimales.",
        output, ["Indiquer l’identifiant de la pièce principale habitable dans principal_space_id."],
        "regulatory_context_required",
    )


def _apply_minimum(data: dict, field: str, minimum: float, rule: dict, output: Regulation,
                   element: str) -> None:
    before = data[field]
    if before is not None and before < minimum:
        data[field] = minimum
        output.automatic_adjustments.append(_adjustment(
            rule, element, field, before, minimum,
            f"{rule['description']}. La valeur demandée est relevée à {minimum:g} {rule['units']}.",
        ))


def _room_limits(data: dict, uses: dict, rules: dict, light: Daylight,
                 output: Regulation) -> tuple[dict[str, RoomLimits], set[tuple[str, str]]]:
    limits = {}
    expected = set()
    area_by_use = {"habitable": "ECO-AREA", "kitchen": "ECO-KITCHEN-AREA",
                   "bathroom": "ECO-BATH-AREA", "wc": "ECO-WC-AREA"}
    width_by_use = {"habitable": "ECO-WIDTH", "kitchen": "ECO-KITCHEN-WIDTH"}
    for room in data["rooms"]:
        identifier = room["id"]
        use = uses[identifier]
        area = side = 0.0
        area_rule_id = area_by_use.get(use)
        width_rule_id = width_by_use.get(use)
        if area_rule_id:
            rule = rules[area_rule_id]
            role = "principal" if identifier == output.principal_space_id else "secondary"
            area = rule["threshold"][role if use == "habitable" else "minimum"]
            expected.add((area_rule_id, identifier))
            for field in ("min_area", "target_area"):
                _apply_minimum(room, field, area, rule, output, identifier)
        if width_rule_id:
            rule = rules[width_rule_id]
            side = rule["threshold"]["minimum"]
            expected.add((width_rule_id, identifier))
            for field in ("min_width", "min_depth"):
                _apply_minimum(room, field, side, rule, output, identifier)
        daylight = light if use in rules["ECO-LIGHT"]["uses"] else None
        if daylight:
            expected.add(("ECO-LIGHT", identifier))
        if use == "wc":
            expected.add(("ECO-WC-LINK", identifier))
        limits[identifier] = RoomLimits(area, side, daylight)
        cap = room["max_area"]
        minimum = max(area, room["min_area"] or 0,
                      max(room["min_width"] or 0, side) * max(room["min_depth"] or 0, side))
        if cap is not None and cap < minimum - 1e-9:
            raise RegulatoryInfeasible(
                f"{identifier} : le plafond de {cap:g} m² est incompatible avec les minima de "
                f"surface ou de dimensions ({minimum:g} m² au minimum).",
                output, SOLVER_ALTERNATIVES,
            )
    return limits, expected


def _adapt_connections(data: dict, uses: dict, rule: dict, output: Regulation) -> None:
    for relationship in data["relationships"]:
        a, b = relationship["room_ids"]
        pair = {uses[a], uses[b]}
        if relationship["kind"] == "open_space" and "wc" in pair and pair & {"habitable", "kitchen"}:
            relationship["kind"] = "adjacent"
            output.automatic_adjustments.append(_adjustment(
                rule, a if uses[a] == "wc" else b, "relationships.kind",
                {"room_ids": [a, b], "kind": "open_space"}, {"room_ids": [a, b], "kind": "adjacent"},
                "L’adjacence demandée est conservée avec une cloison et un accès au WC par le dégagement.",
            ))


def _height(data: dict, elevation: float | None, rules: dict, output: Regulation) -> float:
    rule_id = "ECO-SERVICE-HEIGHT"
    minimum = rules[rule_id]["threshold"]["minimum"]
    if elevation is not None and elevation >= minimum:
        rule_id, minimum = "ECO-HEIGHT", elevation
    original = data["ceiling_height"]
    if original is None and WALL_HEIGHT < minimum:
        data["ceiling_height"] = minimum
        output.automatic_adjustments.append(_adjustment(
            rules[rule_id], "generated", "ceiling_height", None, minimum,
            f"La hauteur libre de conception est fixée à {minimum:g} m pour atteindre le minimum applicable.",
        ))
    else:
        _apply_minimum(data, "ceiling_height", minimum, rules[rule_id], output, "generated")
    return data["ceiling_height"] or WALL_HEIGHT


def _record_windows(plan: dict, layout: Layout, rule: dict, output: Regulation, daylight: dict) -> None:
    def dimensions(opening):
        return {key: opening[key] for key in ("width", "height", "sill")} if opening else None

    previous = {opening["id"]: opening for opening in build_plan(layout)["openings"] if opening["kind"] == "window"}
    for window in plan["openings"]:
        if window["kind"] != "window" or window["connected_room_ids"][0] not in daylight:
            continue
        before, after = dimensions(previous.get(window["id"])), dimensions(window)
        if before != after:
            output.automatic_adjustments.append(_adjustment(
                rule, window["connected_room_ids"][0], f"openings.{window['id']}", before, after,
                "La baie entre maçonneries est dimensionnée selon la surface utile et le seuil d’éclairement.",
            ))


def plan_economic(req: Requirements, options: GenerationContext, notes: list[str] | None = None) -> RegulatedDraft:
    """Produit une proposition validée, avec le programme d'origine et celui corrigé."""
    rules = {rule["id"]: rule for rule in rules_for(Profile.ECONOMIC) if rule["id"].startswith("ECO-")}
    output = Regulation(applicability_reference=options.applicability_reference, scope_limits=[
        ECONOMIC_SCOPE,
        "Points d’eau, composition complète, ventilation, structure et sécurité à instruire sur dossier technique.",
        "La position des baies, les dérogations, le zonage parcellaire et les autres régimes restent à vérifier.",
    ])
    original = req.model_copy(deep=True)
    if options.requested_ceiling_height is not None:
        original.ceiling_height = options.requested_ceiling_height
    output.original_requirements = original
    if not options.applicability_reference:
        raise RegulatoryInfeasible("La désignation officielle de la zone d’habitat économique doit être documentée.",
                                  output, ["Fournir la référence de l’acte applicable ou choisir NONE."],
                                  "regulatory_context_required")
    uses = {room.id: room_use(room.type) for room in original.rooms}
    for use, label in (("kitchen", "Cuisine"), ("bathroom", "Salle d’eau"), ("wc", "WC")):
        if use not in uses.values():
            output.scope_limits.append(f"{label} absent du programme identifié. Vérifier la composition du logement.")
    output.principal_space_id = _principal(uses, original, options, output)
    data = original.model_dump()
    elevation = coastal_threshold(rules["ECO-HEIGHT"]["threshold"], options.coast_distance_km)
    height = _height(data, elevation, rules, output)
    threshold = rules["ECO-LIGHT"]["threshold"]
    light = Daylight(threshold["minimum"], threshold["area_ratio"], threshold["window_min_side"],
                     floor((height - Daylight.sill) / UNIT + 1e-9) - Daylight.margin)
    limits, expected = _room_limits(data, uses, rules, light, output)
    _adapt_connections(data, uses, rules["ECO-WC-LINK"], output)
    corrected = Requirements.model_validate(data)
    output.corrected_requirements = corrected
    daylight = {key: limit.daylight for key, limit in limits.items() if limit.daylight}
    output.enforced_rule_ids = sorted({rule for rule, _ in expected} | {"ECO-SERVICE-HEIGHT"}
                                      | ({"ECO-HEIGHT"} if elevation is not None else set()))

    if req.max_building_width and req.max_building_depth:
        clear_w = max(0.0, req.max_building_width - 2 * EXT_WALL * UNIT)
        clear_d = max(0.0, req.max_building_depth - 2 * EXT_WALL * UNIT)
        if sum(limit.area for limit in limits.values()) > clear_w * clear_d + 1e-9:
            raise RegulatoryInfeasible(
                "La somme des surfaces réglementaires des pièces dépasse l’enveloppe intérieure maximale.",
                output, SOLVER_ALTERNATIVES,
            )

    accepted = {}
    rejections = []

    def accept(layout: Layout) -> bool:
        hall_passages = {identifier for relationship in corrected.relationships
                         if relationship.kind == "open_space" and layout.hall_id in relationship.room_ids
                         for identifier in relationship.room_ids if identifier != layout.hall_id}
        plan = build_plan(layout, wall_height=height, daylight=daylight, hall_passages=hall_passages)
        # Aucune parcelle n'est déduite des marges de dessin du générateur.
        plan.pop("site")
        plan["source"] = "generated"
        try:
            canonical = Plan.model_validate(plan)
        except ValidationError:
            return False
        if validate_geometry(canonical, completed=True).errors:
            return False
        context = Context(
            profile=Profile.ECONOMIC, applicability_reference=options.applicability_reference,
            coast_distance_km=options.coast_distance_km, principal_space_id=output.principal_space_id,
            openings_inventory_reference="Inventaire des baies de la proposition générée",
            generated_window_dimensions_reference="Cotes entre maçonneries de la proposition générée",
            spaces={room.id: SpaceEvidence(
                provenance="Coupe de conception à plafond horizontal", ceiling="flat",
                ceiling_height=Measurement(value=canonical.wall_height, provenance="Cote libre de conception"),
                kitchen_annex="none" if uses.get(room.id) == "kitchen" else None,
            ) for room in canonical.rooms},
        )
        report = evaluate(canonical, context)
        checks = expected | {("ECO-SERVICE-HEIGHT", room.id) for room in canonical.rooms
                             if room_use(room.type) in rules["ECO-SERVICE-HEIGHT"]["uses"]}
        if elevation is not None:
            checks |= {("ECO-HEIGHT", key) for key, use in uses.items() if use == "habitable"}
        compliant = {(item.rule_id, item.element_id) for item in report.findings if item.status == Status.COMPLIANT}
        if not checks <= compliant:
            rejections.append(report)
            return False
        accepted[id(layout)] = (plan, report)
        return True

    try:
        layout = solve_regulated(corrected, original, limits, accept)
    except PlanningError as exc:
        if rejections:
            output.record(rejections[-1])
        raise RegulatoryInfeasible(str(exc), output, SOLVER_ALTERNATIVES) from exc
    plan, report = accepted[id(layout)]
    output.record(report)
    _record_windows(plan, layout, rules["ECO-LIGHT"], output, daylight)
    width = round((layout.width + 2 * EXT_WALL) * UNIT, 4)
    depth = round((layout.depth + 2 * EXT_WALL) * UNIT, 4)
    output.envelope = {"width": width, "depth": depth, "gross_area": round(width * depth, 6),
                       "max_building_width": req.max_building_width, "max_building_depth": req.max_building_depth,
                       "target_total_area": req.target_total_area}
    warnings = [*(notes or []), *layout_warnings(layout, corrected, plan)]
    if warnings:
        plan["warnings"] = warnings
    return RegulatedDraft(plan, output)
