"""Évaluation déterministe et non destructive du Plan canonique."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import fsum

from pydantic import ValidationError
from shapely import box
from shapely.ops import unary_union

from common.geometry_validation import _open_seam, validate_geometry
from common.schema import Plan, Room

from .catalogue import load_catalogue
from .models import Context, Finding, Measurement, Reference, Report, SpaceEvidence, Status


# Marge de calcul, indépendante des tolérances du relevé et des seuils légaux.
EPSILON = 1e-9
ROOM_USES = {
    "living": "habitable", "bedroom": "habitable", "dining": "habitable", "study": "habitable",
    "kitchen": "kitchen", "bathroom": "bathroom", "wc": "wc", "toilet": "wc",
    "corridor": "circulation", "laundry": "service", "pantry": "service",
    "garage": "excluded", "terrace": "excluded", "closet": "excluded",
}


def room_use(room_type: str) -> str | None:
    return ROOM_USES.get(room_type.strip().lower())


@dataclass(frozen=True)
class Space:
    id: str
    members: frozenset[str]
    use: str | None
    area: float | None
    rectangular_width: float | None
    evidence: SpaceEvidence | None


def _verified(measurement: Measurement | None) -> float | None:
    return measurement.value if measurement and measurement.status == "verified" else None


def _physical_spaces(plan: Plan, context: Context) -> list[Space]:
    rooms = {room.id: room for room in plan.rooms}
    groups = plan.import_metadata.spaces if plan.import_metadata else []
    members = [(group.id, [rooms[key] for key in group.room_ids]) for group in groups]
    if not groups:
        members = [(room.id, [room]) for room in plan.rooms]
    return [_physical_space(identifier, parts, context) for identifier, parts in members]


def _physical_space(identifier: str, parts: list[Room], context: Context) -> Space:
    evidence = context.spaces.get(identifier)
    uses = {room_use(room.type) for room in parts}
    # Les sous-zones non étiquetées héritent du seul usage connu du groupe.
    known = uses - {None}
    use = next(iter(known)) if len(known) == 1 else None
    if evidence and evidence.use:
        use = evidence.use
    area = width = None
    if context.dimension_basis == "clear_internal":
        floor = unary_union([box(room.x, room.y, room.x + room.w, room.y + room.h) for room in parts])
        if floor.geom_type == "Polygon" and not floor.is_empty:
            area = floor.area
            left, bottom, right, top = floor.bounds
            if floor.envelope.area - area <= EPSILON * floor.length:
                width = min(right - left, top - bottom)
    return Space(identifier, frozenset(room.id for room in parts), use, area, width, evidence)


def _finding(rule: dict, reference: Reference, element: tuple, status: Status,
             reason: str, correction: str, measured=None, required=None) -> Finding:
    return Finding(
        rule_id=rule["id"], status=status, element_kind=element[0], element_id=element[1],
        measured_value=measured, required_value=required, unit=rule["units"],
        comparison=rule["comparison"], reference=reference,
        explanation=f"{rule['description']}. {reason}", recommended_correction=correction,
    )


def _compare(rule: dict, reference: Reference, element: tuple, measured, required,
             missing: str, correction: str) -> Finding:
    if measured is None or required is None:
        return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                        "Les données du dossier ne permettent pas de trancher.", missing, measured, required)
    unit = rule["units"]
    maximum = rule["comparison"] == "max"
    meets = measured <= required + EPSILON if maximum else measured >= required - EPSILON
    qualifier = "maximum" if maximum else "minimum"
    detail = f"Mesure de {measured:.12g} {unit} pour un {qualifier} de {required:.12g} {unit}."
    return _finding(rule, reference, element, Status.COMPLIANT if meets else Status.NON_COMPLIANT,
                    detail, "Aucune correction pour ce contrôle." if meets else correction, measured, required)


def _minimum_possible(value: float | None, *minima: float) -> float | None:
    """Choisit un seuil probant lorsque l'exception ou le rôle est inconnu."""
    if len(set(minima)) == 1:
        return minima[0]
    if value is not None and value >= max(minima) - EPSILON:
        return max(minima)
    if value is not None and value < min(minima) - EPSILON:
        return min(minima)
    return None


def coastal_threshold(threshold: dict, distance: Measurement | None) -> float | None:
    km = _verified(distance)
    if km is None:
        return None
    limit = threshold["coast_boundary_km"]
    coastal = km < limit or (threshold["coast_inclusive"] and km == limit)
    return threshold["coastal" if coastal else "inland"]


def _room_area_threshold(space: Space, spaces: list[Space], threshold: dict, context: Context) -> float | None:
    habitable_ids = {item.id for item in spaces if item.use == "habitable"}
    if context.principal_space_id not in habitable_ids:
        return _minimum_possible(space.area, *threshold.values())
    if space.id == context.principal_space_id:
        return threshold["principal"]
    if "first_secondary" not in threshold:
        return threshold["secondary"]
    if context.first_secondary_space_id not in habitable_ids - {context.principal_space_id}:
        return _minimum_possible(space.area, threshold["first_secondary"], threshold["secondary"])
    return threshold["first_secondary" if space.id == context.first_secondary_space_id else "secondary"]


def _kitchen_threshold(area: float | None, evidence: SpaceEvidence | None, threshold: dict) -> float | None:
    if evidence is None or evidence.kitchen_annex is None:
        return _minimum_possible(area, threshold["minimum"], threshold["reduced"])
    if evidence.kitchen_annex == "none":
        return threshold["minimum"]
    required_area = threshold.get(evidence.kitchen_annex + "_min")
    if required_area is None:
        return threshold["reduced"]
    annex_area = _verified(evidence.kitchen_annex_area)
    if annex_area is None:
        return _minimum_possible(area, threshold["minimum"], threshold["reduced"])
    return threshold["reduced"] if annex_area >= required_area - EPSILON else threshold["minimum"]


def _daylight_area(plan: Plan, space: Space, context: Context, threshold: dict) -> float | None:
    if not context.openings_inventory_reference or context.dimension_basis != "clear_internal":
        return None
    facades = {wall.id for wall in plan.walls if wall.exterior}
    areas = []
    for window in plan.openings:
        if window.kind != "window" or window.wall_id not in facades:
            continue
        if not window.connected_room_ids:
            return None
        if space.members.isdisjoint(window.connected_room_ids):
            continue
        proof = context.windows.get(window.id)
        if proof is not None and proof.status == "verified":
            width, height = proof.width, proof.height
        elif (proof is None and plan.source == "generated" and context.generated_window_dimensions_reference
              and {"width", "height"} <= window.model_fields_set):
            width, height = window.width, window.height
        else:
            return None
        if min(width, height) >= threshold.get("window_min_side", 0) - EPSILON:
            areas.append(width * height)
    return fsum(areas)


def _wc_links(plan: Plan, space: Space, spaces: list[Space], context: Context) -> float | None:
    uses = {member: candidate.use for candidate in spaces for member in candidate.members}
    facades = {wall.id for wall in plan.walls if wall.exterior}
    linked = set()
    uncertain = not context.openings_inventory_reference
    for opening in plan.openings:
        if opening.wall_id in facades:
            continue
        refs = set(opening.connected_room_ids)
        if not refs:
            uncertain = True
        elif refs & space.members:
            linked.update(refs - space.members)
    rooms = {room.id: room for room in plan.rooms}
    if context.dimension_basis == "clear_internal":
        for neighbor in rooms.keys() - space.members:
            if any(_open_seam(rooms[member], rooms[neighbor], plan.walls) for member in space.members):
                linked.add(neighbor)
    else:
        uncertain = True
    violated = any(uses[neighbor] in {"habitable", "kitchen"} for neighbor in linked)
    uncertain |= any(uses[neighbor] is None for neighbor in linked)
    return None if uncertain and not violated else int(violated)


def _ceiling_values(rule: dict, reference: Reference, space: Space, context: Context) -> Finding:
    threshold = rule["threshold"]
    element = ("space", space.id)
    evidence = space.evidence
    mode = evidence.ceiling if evidence else None
    metric = rule["metric"]
    low = metric == "height_low"
    required = threshold.get("minimum") if "minimum" in threshold else coastal_threshold(threshold, context.coast_distance_km)
    minimum_area = threshold.get("min_applicable_area")
    if (low and mode == "flat") or (minimum_area is not None and space.area is not None
                                    and space.area < minimum_area - EPSILON):
        return _finding(rule, reference, element, Status.NOT_APPLICABLE,
                        "Condition d’application absente.", "Aucune correction pour ce contrôle.")
    measured = None
    if mode == "flat" or (mode == "sloped" and space.use == "habitable"):
        measured = _verified(evidence.ceiling_low if low else evidence.ceiling_height)
    if minimum_area is not None and space.area is None:
        return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                        "Surface utile nécessaire pour établir l’applicabilité.",
                        "Établir la surface utile.", measured, required)
    if metric == "height_vent" and evidence:
        if evidence.flush_ceiling_vent is True:
            required = threshold["flush_vent"]
        elif evidence.flush_ceiling_vent is None and required is not None:
            required = _minimum_possible(measured, required, threshold["flush_vent"])
    return _compare(rule, reference, element, measured, required,
                    "Confirmer la hauteur libre, le type de plafond et les conditions locales ou de ventilation pertinentes.",
                    "Rehausser la hauteur libre jusqu’au seuil applicable.")


def _evaluate_space(rule: dict, reference: Reference, space: Space, spaces: list[Space],
                    plan: Plan, context: Context) -> Finding:
    element = ("space", space.id)
    threshold = rule["threshold"]
    required = threshold.get("minimum", threshold.get("maximum"))
    if space.id in context.special_spaces:
        return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                        "Configuration particulière ou dérogation signalée.",
                        "Consulter les prescriptions approuvées pour cet espace.")
    if space.use is None:
        return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                        "Fonction de l’espace indéterminée.", "Confirmer l’usage de l’espace.", required=required)
    if space.use not in rule["uses"]:
        return _finding(rule, reference, element, Status.NOT_APPLICABLE,
                        "Fonction hors du champ de cet article.", "Aucune correction pour ce contrôle.")
    metric = rule["metric"]
    if metric in {"height", "height_low", "height_vent"}:
        return _ceiling_values(rule, reference, space, context)

    evidence = space.evidence
    measured = space.area
    missing = "Confirmer les cotes utiles et les conditions d’application pour l’espace."
    correction = "Dimensionner l’espace jusqu’au seuil applicable."
    if metric == "area" and space.use == "bathroom" and evidence and evidence.bathroom_has_wc:
        return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                        "Salle d’eau et WC réunis dans le même espace.",
                        "Établir les surfaces et dispositions approuvées pour le local mixte.", required=required)
    if metric == "room_area":
        required = _room_area_threshold(space, spaces, threshold, context)
        missing = "Confirmer la surface utile et le rang des pièces d’habitation."
    elif metric == "kitchen_area":
        required = _kitchen_threshold(measured, evidence, threshold)
        missing = "Confirmer la surface utile et la liaison éventuelle avec une cour ou une loggia."
    elif metric == "bath_area":
        contains_wc = evidence.bathroom_has_wc if evidence else None
        if contains_wc is None:
            required = _minimum_possible(measured, threshold["minimum"], threshold["with_wc"])
        elif contains_wc:
            required = threshold["with_wc"]
        missing = "Confirmer la surface utile et la présence éventuelle d’un WC dans la salle d’eau."
    elif metric in {"width", "width_low", "minimum_width"}:
        measured = space.rectangular_width
        mean = _verified(evidence.mean_width) if evidence else None
        minimum = _verified(evidence.minimum_width) if evidence else None
        if metric == "width_low" and (measured is not None or (mean is None and minimum is not None)):
            return _finding(rule, reference, element, Status.NOT_APPLICABLE,
                            "Contrôle effectué sur la plus petite largeur.", "Aucune correction pour ce contrôle.")
        if measured is None:
            measured = mean if metric == "width" and mean is not None else minimum
        missing = "Fournir la largeur utile requise mesurée entre faces intérieures."
        correction = "Élargir l’espace jusqu’au seuil applicable."
    elif metric == "daylight":
        required = max(threshold["minimum"], space.area * threshold["area_ratio"]) if space.area is not None else None
        if evidence and evidence.borrowed_light:
            return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                            "Éclairement en second jour à instruire selon le dossier.",
                            "Documenter le chemin de lumière et le type de local.", required=required)
        measured = _daylight_area(plan, space, context, threshold)
        missing = "Vérifier la surface utile et l’inventaire des fenêtres avec leurs dimensions entre maçonneries."
        correction = "Augmenter la surface cumulée des fenêtres admissibles."
    elif metric == "wc_link":
        measured = _wc_links(plan, space, spaces, context)
        missing = "Vérifier les portes, passages et usages des espaces adjacents."
        correction = "Supprimer l’ouverture directe et desservir le WC par un dégagement."
    elif metric == "duct_area":
        measured = _verified(evidence.duct_area) if evidence else None
        missing = "Documenter le conduit de la cuisine et sa section utile."
        correction = "Prévoir un conduit dont la section utile atteint le seuil."
    elif metric == "ceiling_vent_gap":
        measured = _verified(evidence.ceiling_vent_gap) if evidence else None
        missing = "Mesurer la distance entre la ventilation et le plafond."
        correction = "Rehausser le dispositif de ventilation pour le rapprocher du plafond."
    return _compare(rule, reference, element, measured, required, missing, correction)


def _evaluate_site(rule: dict, reference: Reference, identifier: str, context: Context) -> Finding:
    element = ("site", identifier)
    required = rule["threshold"].get("minimum", rule["threshold"].get("maximum"))
    metric = rule["metric"]
    if context.article_46_applies is False or (metric == "road_setback" and context.road_frontage is False):
        return _finding(rule, reference, element, Status.NOT_APPLICABLE,
                        "Condition d’application parcellaire absente.", "Aucune correction pour ce contrôle.")
    if context.article_46_applies is None:
        return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                        "Régime urbanistique de la parcelle non établi.",
                        "Vérifier le zonage et l’applicabilité de l’article 46.", required=required)
    if metric in {"parcel_area", "footprint", "building_height"}:
        if context.article_34_derogations is None:
            return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                            "Existence d’une dérogation parcellaire indéterminée.",
                            "Vérifier les décisions prises au titre des articles 35 et 36.", required=required)
        if metric in context.article_34_derogations:
            return _finding(rule, reference, element, Status.NOT_VERIFIABLE,
                            "Une dérogation au seuil standard est signalée.",
                            "Consulter les limites autorisées dans la décision de dérogation.")
    if metric == "footprint":
        parcel = _verified(context.parcel_area)
        required = min(parcel * rule["threshold"]["area_ratio"], required) if parcel is not None else None
    measured = _verified(getattr(context, metric))
    correction = {
        "parcel_area": "Revoir l’assiette foncière du projet.",
        "footprint": "Réduire l’emprise au sol à la valeur autorisée.",
        "building_height": "Réduire la hauteur totale, superstructures comprises.",
    }.get(metric, "Déplacer la construction pour respecter le recul minimal.")
    return _compare(rule, reference, element, measured, required,
                    "Fournir une mesure certifiée sur le plan topographique et le plan de masse.",
                    correction)


def _input_issue(issue: str, identifier: str, explanation: str, correction: str) -> Finding:
    return Finding(rule_id=issue, status=Status.NOT_VERIFIABLE, element_id=identifier,
                   element_kind="plan", explanation=explanation, recommended_correction=correction)


def evaluate(plan: Plan | Mapping, context: Context | Mapping | None = None) -> Report:
    """Évalue un plan généré, importé ou manuel selon les preuves du dossier."""
    context = context if isinstance(context, Context) else Context.model_validate(context or {})
    catalogue = load_catalogue()
    report = Report(database_version=catalogue["version"], profile=context.profile, findings=[])
    raw = plan.model_dump(exclude_unset=True) if isinstance(plan, Plan) else dict(plan)
    plan_id = raw.get("plan_id")
    identifier = plan_id if isinstance(plan_id, str) and plan_id.strip() else "plan"
    metadata = raw.get("import_metadata")
    awaiting_calibration = raw.get("status") == "calibration_required"
    imported_without_scale = raw.get("source") == "imported" and (
        metadata is None or isinstance(metadata, Mapping) and metadata.get("scale_status") != "calibrated"
    )
    if awaiting_calibration or imported_without_scale:
        report.findings.append(_input_issue("PLAN-SCALE", identifier, "Échelle de l’import inconnue.",
                                            "Calibrer le dessin avant toute mesure métrique."))
        return report
    try:
        plan = Plan.model_validate(raw)
    except ValidationError:
        report.findings.append(_input_issue("PLAN-INVALID", identifier, "Plan canonique invalide.",
                                            "Corriger la structure du Plan selon son schéma."))
        return report
    geometry = validate_geometry(plan)
    if geometry.errors:
        report.findings.append(_input_issue("PLAN-GEOMETRY", identifier, " ".join(geometry.errors),
                                            "Corriger les incohérences géométriques signalées."))
        return report
    spaces = _physical_spaces(plan, context)
    if context.profile is None:
        report.findings.append(_input_issue("PROFILE", identifier, "Profil réglementaire inconnu.",
                                            "Identifier le régime applicable au dossier."))
    for rule in catalogue["rules"]:
        source = catalogue["sources"][rule["source"]]
        reference = Reference(**source, article=rule["article"])
        if rule["metric"] in {"road_setback", "boundary_setback", "parcel_area", "footprint", "building_height"}:
            report.findings.append(_evaluate_site(rule, reference, identifier, context))
        elif context.profile in rule["profiles"]:
            if not context.applicability_reference:
                report.findings.append(_finding(
                    rule, reference, ("plan", identifier), Status.NOT_VERIFIABLE,
                    "Applicabilité de ce régime non confirmée.", "Documenter le régime applicable au projet.",
                ))
            elif rule["metric"] == "gross_area":
                report.findings.append(_compare(
                    rule, reference, ("dwelling", identifier), _verified(context.gross_dwelling_area),
                    rule["threshold"]["minimum"], "Renseigner la surface hors œuvre vérifiée du logement.",
                    "Augmenter la surface hors œuvre jusqu’au seuil.",
                ))
            else:
                report.findings.extend(_evaluate_space(rule, reference, space, spaces, plan, context)
                                       for space in spaces)
    return report
