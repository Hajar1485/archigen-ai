import json
from copy import deepcopy
from pathlib import Path

import pytest

from architectural_compliance import evaluate, load_catalogue, rules_for, Status
from api.main import module_result
from common.requirements_schema import Requirements
from plan_import.conversion import convert
from planner.builder import build_plan
from planner.solver import solve
from tests.test_plan_import import analysis, reference  # noqa: F401 - fixtures du parcours image


ROOT = Path(__file__).resolve().parents[1]
METRIC_IMPORT = {"image_width_px": 1000, "image_height_px": 800, "scale_status": "calibrated",
                 "meters_per_pixel": .01, "scale_provenance": "Cote contrôlée sur le raster"}
PROFILE = {"profile": "individual", "applicability_reference": "Régime confirmé pour le cas étudié"}
ECONOMIC = {**PROFILE, "profile": "economic", "principal_space_id": "living"}
SOCIAL = {**ECONOMIC, "profile": "social"}


def measurement(value, status="verified"):
    return {"value": value, "status": status, "provenance": "Relevé du dossier"}


def space(**values):
    return {"provenance": "Plan et coupe vérifiés", **values}


def room(identifier, kind, width, depth, x=0, y=0):
    return dict(id=identifier, type=kind, x=x, y=y, w=width, h=depth)


def living(width=3, depth=4, **plan):
    return {"source": "generated", "rooms": [room("living", "living", width, depth)], **plan}


def finding(plan, context, rule_id, identifier="living"):
    return next(item for item in evaluate(plan, context).findings
                if item.rule_id == rule_id and item.element_id == identifier)


@pytest.mark.parametrize(("profile", "rule", "width", "depth", "limit", "expected"), [
    (PROFILE, "IND-AREA", 3, 3, 9, Status.COMPLIANT),
    (PROFILE, "IND-AREA", 2.999, 3, 9, Status.NON_COMPLIANT),
    (ECONOMIC, "ECO-AREA", 3, 4, 12, Status.COMPLIANT),
    (ECONOMIC, "ECO-AREA", 3, 3.999, 12, Status.NON_COMPLIANT),
    (ECONOMIC, "ECO-WIDTH", 2.35, 6, 2.35, Status.COMPLIANT),
    (ECONOMIC, "ECO-WIDTH", 2.349, 6, 2.35, Status.NON_COMPLIANT),
    (SOCIAL, "SOC-WIDTH", 2.30, 6, 2.30, Status.COMPLIANT),
])
def test_area_and_clear_dimensions(profile, rule, width, depth, limit, expected):
    result = finding(living(width, depth), profile, rule)
    assert result.status == expected
    assert result.required_value == limit
    assert result.reference.url.startswith("https://")
    assert result.explanation and result.recommended_correction


@pytest.mark.parametrize("basis", ["unknown", "wall_centerline"])
def test_floor_dimension_basis(basis):
    context = {**ECONOMIC, "dimension_basis": basis}
    for rule in ["ECO-AREA", "ECO-WIDTH"]:
        result = finding(living(), context, rule)
        assert result.status == Status.NOT_VERIFIABLE and result.measured_value is None


@pytest.mark.parametrize(("profile", "rule", "distance", "height", "status"), [
    (PROFILE, "IND-HEIGHT", 24.999, 2.8, Status.COMPLIANT),
    (PROFILE, "IND-HEIGHT", 25, 2.999, Status.NON_COMPLIANT),
    (PROFILE, "IND-HEIGHT", 25, 3, Status.COMPLIANT),
    (ECONOMIC, "ECO-HEIGHT", 25, 2.6, Status.COMPLIANT),
    (ECONOMIC, "ECO-HEIGHT", 25.001, 2.6, Status.NON_COMPLIANT),
])
def test_coast_and_ceiling_boundaries(profile, rule, distance, height, status):
    context = {**profile, "coast_distance_km": measurement(distance),
               "spaces": {"living": space(ceiling="flat", ceiling_height=measurement(height))}}
    assert finding(living(), context, rule).status == status


def test_sloped_ceiling_and_assumed_height():
    context = {**SOCIAL, "spaces": {"living": space(ceiling="sloped", ceiling_height=measurement(2.6),
                                                  ceiling_low=measurement(2.249))}}
    assert finding(living(), context, "SOC-HEIGHT").status == Status.COMPLIANT
    assert finding(living(), context, "SOC-HEIGHT-LOW").status == Status.NON_COMPLIANT
    context["spaces"]["living"]["ceiling_low"] = measurement(2.25, "assumed")
    assert finding(living(wall_height=4), context, "SOC-HEIGHT-LOW").status == Status.NOT_VERIFIABLE
    context["spaces"]["living"]["ceiling"] = "flat"
    assert finding(living(), context, "SOC-HEIGHT-LOW").status == Status.NOT_APPLICABLE


@pytest.mark.parametrize(("profile", "rule", "area", "kind", "annex_area", "status", "required"), [
    (ECONOMIC, "ECO-KITCHEN-AREA", 4, "courtyard", 2, Status.COMPLIANT, 4),
    (ECONOMIC, "ECO-KITCHEN-AREA", 4, "loggia", 1.999, Status.NON_COMPLIANT, 5),
    (ECONOMIC, "ECO-KITCHEN-AREA", 4, "courtyard", None, Status.NOT_VERIFIABLE, None),
    (SOCIAL, "SOC-KITCHEN-AREA", 3.5, "courtyard", None, Status.COMPLIANT, 3.5),
    (SOCIAL, "SOC-KITCHEN-AREA", 3.5, "loggia", 1.999, Status.NON_COMPLIANT, 4),
])
def test_kitchen_annex_exception(profile, rule, area, kind, annex_area, status, required):
    evidence = space(kitchen_annex=kind)
    if annex_area is not None:
        evidence["kitchen_annex_area"] = measurement(annex_area)
    context = {**profile, "spaces": {"k": evidence}}
    result = finding({"rooms": [room("k", "kitchen", 2, area / 2)]}, context, rule, "k")
    assert (result.status, result.required_value) == (status, required)


def test_service_height_exception_and_social_combined_wc():
    rooms = {"rooms": [room("bath", "bathroom", 1, 2)]}
    facts = {"bath": space(ceiling="flat", ceiling_height=measurement(2.25),
                           flush_ceiling_vent=True, bathroom_has_wc=True)}
    assert finding(rooms, {**PROFILE, "spaces": facts}, "IND-SERVICE-HEIGHT", "bath").status == Status.COMPLIANT
    result = finding(rooms, {**SOCIAL, "spaces": facts}, "SOC-BATH-AREA", "bath")
    assert (result.status, result.required_value) == (Status.NON_COMPLIANT, 2.15)


def window_plan(room_width=3, room_depth=4, width=1, **opening):
    return living(room_width, room_depth,
                  walls=[dict(id="front", x1=0, y1=-.1, x2=room_width, y2=-.1, exterior=True)],
                  openings=[dict(id="window", kind="window", wall_id="front", connected_room_ids=["living"],
                                 width=width, offset=.5, sill=1, **opening)])


@pytest.mark.parametrize(("width", "height", "measured", "status"), [
    (1, 1.199, 1.199, Status.NON_COMPLIANT),
    (1, 1.2, 1.2, Status.COMPLIANT),
    (2.49, .349, 0, Status.NON_COMPLIANT),
    (2.49, .35, .8715, Status.NON_COMPLIANT),
    (1, None, None, Status.NOT_VERIFIABLE),
])
def test_daylight_ratio_window_filter_and_no_default(width, height, measured, status):
    context = {**ECONOMIC, "openings_inventory_reference": "Inventaire exhaustif des baies",
               "generated_window_dimensions_reference": "Dimensions de baies du dossier de conception"}
    plan = window_plan(width=width, **({"height": height} if height is not None else {}))
    result = finding(plan, context, "ECO-LIGHT")
    if measured is None:
        assert result.measured_value is None
    else:
        assert result.measured_value == pytest.approx(measured)
    assert result.status == status
    assert result.required_value == pytest.approx(1.2)


def test_imported_default_heights_stay_unverified_after_serialization():
    plan = window_plan(height=1.2)
    plan.update(source="imported", import_metadata=METRIC_IMPORT, wall_height=2.7)
    context = {**ECONOMIC, "openings_inventory_reference": "Baies relues",
               "generated_window_dimensions_reference": "Valeurs de dessin",
               "coast_distance_km": measurement(10)}
    assert finding(plan, context, "ECO-HEIGHT").status == Status.NOT_VERIFIABLE
    assert finding(plan, context, "ECO-LIGHT").status == Status.NOT_VERIFIABLE
    context["windows"] = {"window": {**space(width=1, height=1.2), "status": "verified"}}
    context["spaces"] = {"living": space(ceiling="flat", ceiling_height=measurement(2.60))}
    assert finding(plan, context, "ECO-HEIGHT").status == Status.COMPLIANT
    assert finding(plan, context, "ECO-LIGHT").status == Status.COMPLIANT


def test_borrowed_light_requires_review():
    context = {**SOCIAL, "openings_inventory_reference": "Baies vérifiées",
               "spaces": {"living": space(borrowed_light=True)}}
    assert finding(living(), context, "SOC-LIGHT").status == Status.NOT_VERIFIABLE


def test_physical_space_groups_and_irregular_width():
    plan = {"source": "imported", "rooms": [
        room("part-a", "living", 3, 2), room("part-b", "other", 3, 1.5, y=2),
    ], "import_metadata": {**METRIC_IMPORT, "spaces": [
        {"id": "living", "room_ids": ["part-a", "part-b"]},
    ]}}
    out = finding(plan, PROFILE, "IND-AREA")
    assert (out.status, out.measured_value) == (Status.COMPLIANT, 10.5)
    assert not any(item.element_id.startswith("part-") for item in evaluate(plan, PROFILE).findings)
    assert finding(plan, ECONOMIC, "ECO-WIDTH").measured_value == 3
    plan["rooms"][1]["w"] = 2.25
    assert finding(plan, ECONOMIC, "ECO-WIDTH").status == Status.NOT_VERIFIABLE
    context = {**ECONOMIC, "spaces": {"living": space(mean_width=measurement(2.35), minimum_width=measurement(2.19))}}
    assert finding(plan, context, "ECO-WIDTH").status == Status.COMPLIANT
    assert finding(plan, context, "ECO-WIDTH-LOW").status == Status.NON_COMPLIANT


def test_unknown_functions_housing_profiles_and_missing_regime():
    plan = {"rooms": [room("x", "other", 3, 3)]}
    assert finding(plan, PROFILE, "IND-AREA", "x").status == Status.NOT_VERIFIABLE
    assert finding(plan, {"profile": "individual"}, "IND-AREA", "plan").status == Status.NOT_VERIFIABLE
    ids = {item.rule_id for item in evaluate(plan, PROFILE).findings}
    assert "IND-AREA" in ids and not any(key.startswith(("ECO-", "SOC-")) for key in ids)
    assert finding(plan, {}, "PROFILE", "plan").status == Status.NOT_VERIFIABLE
    result = finding(living(), SOCIAL, "SOC-AREA")
    assert result.reference.legal_status == "administrative_reference"


def test_social_gross_area_and_secondary_room_ranks():
    plan = {"rooms": [room("living", "living", 3, 4), room("a", "bedroom", 2, 4, x=3),
                      room("b", "bedroom", 2, 4, x=5)]}
    context = {**SOCIAL, "first_secondary_space_id": "a", "gross_dwelling_area": measurement(30)}
    assert finding(plan, context, "SOC-AREA", "a").status == Status.NON_COMPLIANT
    assert finding(plan, context, "SOC-AREA", "b").status == Status.COMPLIANT
    assert finding(plan, context, "SOC-DWELLING-AREA", "plan").status == Status.COMPLIANT
    assert finding(plan, SOCIAL, "SOC-DWELLING-AREA", "plan").status == Status.NOT_VERIFIABLE


@pytest.mark.parametrize("raw", [
    {"source": "imported", "rooms": [room("living", "living", 300, 300)]},
    {"source": "imported", "import_metadata": {"scale_status": "unknown"}},
    {"status": "calibration_required", "analysis": {}},
])
def test_uncalibrated_preview(raw):
    assert finding(raw, PROFILE, "PLAN-SCALE", "plan").status == Status.NOT_VERIFIABLE


def test_parcel_applicability_setbacks_and_coverage():
    plan = living(site={"width": 100, "depth": 100})
    context = {"article_46_applies": True, "article_34_derogations": [], "road_setback": measurement(10),
               "boundary_setback": measurement(4.99), "parcel_area": measurement(10000),
               "footprint": measurement(200), "building_height": measurement(8.501)}
    statuses = {item.rule_id: item.status for item in evaluate(plan, {**PROFILE, **context}).findings}
    assert statuses["SITE-ROAD"] == Status.COMPLIANT
    assert statuses["SITE-BOUNDARY"] == Status.NON_COMPLIANT
    assert statuses["SITE-PARCEL"] == Status.COMPLIANT
    assert statuses["SITE-FOOTPRINT"] == Status.COMPLIANT
    assert statuses["SITE-BUILDING-HEIGHT"] == Status.NON_COMPLIANT
    context["parcel_area"] = measurement(50000)
    context["footprint"] = measurement(801)
    assert finding(plan, context, "SITE-FOOTPRINT", "plan").required_value == 800
    context["article_34_derogations"] = ["footprint"]
    assert finding(plan, context, "SITE-FOOTPRINT", "plan").status == Status.NOT_VERIFIABLE
    assert finding(plan, {"article_46_applies": False}, "SITE-ROAD", "plan").status == Status.NOT_APPLICABLE
    assert finding(plan, {}, "SITE-ROAD", "plan").status == Status.NOT_VERIFIABLE


def test_catalogue_and_profile_interfaces():
    catalogue = load_catalogue()
    rules = catalogue["rules"]
    assert len({rule["id"] for rule in rules}) == len(rules)
    assert all(rule["source"] in catalogue["sources"] for rule in rules)
    for profile in catalogue["profiles"]:
        assert all(rule["source"]["url"].startswith("https://") and rule["article"] and rule["threshold"]
                   for rule in rules_for(profile))
    rules.clear()
    assert rules_for("individual")


def test_wc_connection_and_kitchen_duct():
    plan = {"rooms": [room("wc", "wc", 1, 1), room("k", "kitchen", 3, 3, x=1.12)],
            "walls": [dict(id="partition", x1=1.06, y1=0, x2=1.06, y2=1, thickness=.12)],
            "openings": [dict(id="door", kind="door", wall_id="partition", offset=.1, width=.8,
                              connected_room_ids=["wc", "k"])]}
    result = finding(plan, ECONOMIC, "ECO-WC-LINK", "wc")
    assert (result.status, result.measured_value) == (Status.NON_COMPLIANT, 1)
    plan["openings"] = []
    assert finding(plan, ECONOMIC, "ECO-WC-LINK", "wc").status == Status.NOT_VERIFIABLE
    context = {**ECONOMIC, "openings_inventory_reference": "Connexions vérifiées",
               "spaces": {"k": space(duct_area=measurement(.02))}}
    assert finding(plan, context, "ECO-WC-LINK", "wc").status == Status.COMPLIANT
    assert finding(plan, context, "ECO-KITCHEN-VENT", "k").status == Status.COMPLIANT


def test_existing_canonical_and_generated_json():
    example = json.loads((ROOT / "data/examples/residential_v2.json").read_text(encoding="utf-8"))
    assert any(item.rule_id == "IND-AREA" for item in evaluate(example, PROFILE).findings)
    req = Requirements.model_validate_json((ROOT / "data/examples/example_requirements.json").read_bytes())
    response = module_result(lambda: build_plan(solve(req)), "generated")
    generated = json.loads(json.dumps(response["plan"]))
    copy = deepcopy(generated)
    result = evaluate(generated, ECONOMIC)
    assert generated["source"] == "generated"
    assert generated == copy
    assert any(item.rule_id == "ECO-AREA" and item.measured_value is not None for item in result.findings)
    assert result.model_dump_json() == evaluate(generated, ECONOMIC).model_dump_json()


def test_existing_image_import_round_trip(analysis, reference):
    imported, _ = convert(analysis, reference)
    raw = json.loads(imported.model_dump_json())
    copy = deepcopy(raw)
    result = evaluate(raw, {**ECONOMIC, "coast_distance_km": measurement(10),
                            "openings_inventory_reference": "Plan annoté"})
    assert raw == copy and raw["source"] == "imported"
    assert any(item.rule_id == "ECO-AREA" and item.measured_value is not None for item in result.findings)
    assert any(item.rule_id == "ECO-HEIGHT" and item.status == Status.NOT_VERIFIABLE for item in result.findings)
    assert any(item.rule_id == "ECO-LIGHT" and item.status == Status.NOT_VERIFIABLE for item in result.findings)
