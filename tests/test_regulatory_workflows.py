import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import planner
from api import modules
from api.main import app
from architectural_compliance.workflow import GenerationContext
from common.geometry_validation import validate_geometry
from common.requirements_schema import Requirements
from common.schema import Plan
from plan_import import worker
from planner import regulatory
from tests.test_plan_import import analysis  # noqa: F401 - sortie du détecteur avant reconstruction


CLIENT = TestClient(app)
ECONOMIC = "MA_HABITAT_ECONOMIQUE"
CONTEXT = {"applicability_reference": "Désignation de zone du dossier de test",
           "coast_distance_km": {"value": 40, "provenance": "Carte de test"}}


def request_program():
    return Requirements(target_total_area=64, max_building_width=9.991, max_building_depth=8.991,
                        ceiling_height=3, rooms=[
        {"id": "living", "type": "living", "target_area": 22, "min_area": 21},
        {"id": "bed", "type": "bedroom", "target_area": 12},
        {"id": "kitchen", "type": "kitchen", "target_area": 8},
        {"id": "bath", "type": "bathroom", "target_area": 4},
        {"id": "wc", "type": "wc", "target_area": 2},
    ])


def generate(monkeypatch, requirements, context=None):
    monkeypatch.setattr(planner, "extract_with_notes", lambda text, *, regulatory: (requirements, []))
    response = CLIENT.post("/api/plan/generate", json={
        "text": "Maison de plain-pied", "regulatory_profile": ECONOMIC,
        "regulatory_context": CONTEXT if context is None else context,
    })
    return response.status_code, response.json()


def finding(regulation, rule, room):
    return next(result for result in regulation["compliance"]["findings"]
                if (result["rule_id"], result["element_id"]) == (rule, room))


def test_none_and_omitted_use_the_same_legacy_entrypoint(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "data/examples/example_requirements.json"
    plan = planner.plan_from_requirements(Requirements.model_validate_json(path.read_bytes()))
    calls = []

    def producer(text):
        calls.append(text)
        return plan

    monkeypatch.setattr(modules, "load", lambda name: producer)
    body = {"text": "Maison de plain-pied"}
    legacy = CLIENT.post("/api/plan/generate", json=body).json()
    opt_out = CLIENT.post("/api/plan/generate", json={**body, "regulatory_profile": "NONE"}).json()
    assert calls == [body["text"], body["text"]]
    assert legacy["plan"] == opt_out["plan"]
    assert "regulation" not in legacy
    assert opt_out["regulation"]["profile"] == "NONE"
    assert opt_out["regulation"]["automatic_adjustments"] == []


def test_compliant_requirements_stay_unchanged_and_windows_are_enforced(monkeypatch):
    request = request_program()
    code, result = generate(monkeypatch, request)
    assert code == 200, result
    regulation = result["regulation"]
    original = request.model_dump(mode="json")
    assert regulation["original_requirements"] == regulation["corrected_requirements"] == original
    assert regulation["profile"] == ECONOMIC and regulation["catalogue_version"] == "1.0.0"
    light = finding(regulation, "ECO-LIGHT", "living")
    assert light["status"] == "COMPLIANT"
    adjustment = next(a for a in regulation["automatic_adjustments"] if a["rule_id"] == "ECO-LIGHT"
                      and a["element_id"] == "living")
    assert adjustment["original_value"]["width"] < adjustment["corrected_value"]["width"]
    assert regulation["envelope"]["width"] <= request.max_building_width
    assert regulation["envelope"]["depth"] <= request.max_building_depth
    plan = Plan.model_validate(result["plan"])
    assert plan.site is None and not validate_geometry(plan, completed=True).errors
    assert set(room.id for room in plan.rooms) >= {room.id for room in request.rooms}
    assert finding(regulation, "ECO-KITCHEN-VENT", "kitchen")["status"] == "NOT_VERIFIABLE"


def test_bedroom_kitchen_height_and_prohibited_connection_are_corrected(monkeypatch):
    raw = request_program().model_dump()
    raw["ceiling_height"] = 2.4
    raw["rooms"][1].update(target_area=6, min_width=1.8, min_depth=2.1)
    raw["rooms"][2].update(target_area=3, min_depth=1.4)
    raw["relationships"] = [{"room_ids": ["wc", "living"], "kind": "open_space"}]
    original = Requirements.model_validate(raw)
    snapshot = original.model_dump()
    code, result = generate(monkeypatch, original)
    assert code == 200, result
    regulation = result["regulation"]
    assert original.model_dump() == snapshot
    assert result["plan"]["wall_height"] == 2.8
    corrected = {room["id"]: room for room in regulation["corrected_requirements"]["rooms"]}
    assert (corrected["bed"]["target_area"], corrected["bed"]["min_width"]) == (9, 2.35)
    assert (corrected["kitchen"]["target_area"], corrected["kitchen"]["min_depth"]) == (5, 1.7)
    assert regulation["corrected_requirements"]["relationships"][0]["kind"] == "adjacent"
    for rule, element in (("ECO-AREA", "bed"), ("ECO-WIDTH", "bed"), ("ECO-HEIGHT", "bed"),
                          ("ECO-KITCHEN-AREA", "kitchen"), ("ECO-WC-LINK", "wc")):
        assert finding(regulation, rule, element)["status"] == "COMPLIANT"
    assert {a["rule_id"] for a in regulation["automatic_adjustments"]} >= {
        "ECO-AREA", "ECO-WIDTH", "ECO-KITCHEN-AREA", "ECO-KITCHEN-WIDTH", "ECO-HEIGHT", "ECO-WC-LINK",
    }


def test_assumed_coastal_distance_cannot_activate_a_height_threshold(monkeypatch):
    req = request_program()
    req.ceiling_height = 2.5
    context = {**CONTEXT, "coast_distance_km": {**CONTEXT["coast_distance_km"], "status": "assumed"}}
    code, result = generate(monkeypatch, req, context)
    assert code == 200, result
    assert result["plan"]["wall_height"] == 2.5
    assert "ECO-HEIGHT" not in result["regulation"]["enforced_rule_ids"]
    assert finding(result["regulation"], "ECO-HEIGHT", "living")["status"] == "NOT_VERIFIABLE"


def test_profile_selection_without_proof_does_not_start_generation(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("La preuve de désignation doit précéder l’extraction.")

    monkeypatch.setattr(planner, "extract_with_notes", unexpected)
    response = CLIENT.post("/api/plan/generate", json={"text": "Une maison", "regulatory_profile": ECONOMIC})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "regulatory_context_required"


@pytest.mark.parametrize("problem", ["property", "room_cap", "solver"])
def test_impossible_program_returns_explanation_and_alternatives(monkeypatch, problem):
    raw = request_program().model_dump()
    if problem == "property":
        raw.update(max_building_width=4, max_building_depth=4)
    elif problem == "room_cap":
        raw["rooms"][1].update(target_area=6, max_area=7)
    else:
        raw["rooms"][1].update(min_width=10)
    req = Requirements.model_validate(raw)
    code, result = generate(monkeypatch, req)
    assert code == 422 and "plan" not in result
    error = result["error"]
    assert error["code"] == "regulatory_infeasible" and error["alternatives"]
    regulation = error["regulation"]
    assert regulation["original_requirements"] == req.model_dump(mode="json")
    if problem != "room_cap":
        assert regulation["corrected_requirements"]["max_building_width"] == req.max_building_width


def test_post_generation_lighting_failure_rejects_the_plan(monkeypatch):
    build = regulatory.build_plan
    calls = []

    def missing_windows(layout, **kwargs):
        plan = build(layout, **kwargs)
        if kwargs.get("daylight"):
            calls.append(layout)
            plan["openings"] = [item for item in plan["openings"] if item["kind"] != "window"]
        return plan

    monkeypatch.setattr(regulatory, "build_plan", missing_windows)
    with pytest.raises(regulatory.RegulatoryInfeasible) as caught:
        regulatory.plan_economic(request_program(), GenerationContext.model_validate(CONTEXT))
    assert 1 <= len(calls) <= 3
    assert any(item.rule_id == "ECO-LIGHT" for item in caught.value.regulation.recommended_corrections)


def upload(form):
    return CLIENT.post("/api/plan/import", data=form, files={
        "image": ("plan.png", b"fixture", "image/png"),
    })


def test_calibrated_cv_import_reports_violations_without_changing_json(monkeypatch, analysis):
    monkeypatch.setattr(worker, "ask", lambda data: analysis)
    form = {"x1": "50", "y1": "50", "x2": "350", "y2": "50", "known_dimension_m": "6"}
    old_response = upload(form).json()
    raw = deepcopy(old_response["plan"])
    principal = next(room["id"] for room in raw["rooms"] if room["type"] == "living")
    context = {**CONTEXT, "principal_space_id": principal,
               "openings_inventory_reference": "Inventaire relu",
               "spaces": {principal: {"provenance": "Hypothèse", "ceiling": "flat", "ceiling_height": {
                   "value": 3.5, "provenance": "Hypothèse", "status": "assumed",
               }}}}
    response = upload({**form, "regulatory_profile": "economic", "regulatory_context": json.dumps(context)})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["plan"] == raw and result["warnings"] == old_response["warnings"]
    regulation = result["regulation"]
    assert regulation["automatic_adjustments"] == []
    deficit = finding(regulation, "ECO-AREA", principal)
    assert deficit["status"] == "NON_COMPLIANT"
    assert deficit["measured_value"] == pytest.approx(10.64)
    assert deficit["required_value"] == 12
    assert deficit["reference"]["url"] and deficit["recommended_correction"]
    assert finding(regulation, "ECO-HEIGHT", principal)["status"] == "NOT_VERIFIABLE"
    bedroom = next(room["id"] for room in raw["rooms"] if room["type"] == "bedroom")
    assert finding(regulation, "ECO-LIGHT", bedroom)["status"] == "NOT_VERIFIABLE"
    none = upload({**form, "regulatory_profile": "NONE"}).json()
    assert none["plan"] == raw and none["regulation"]["compliance"] is None


def test_calibration_preview_supplies_missing_information(monkeypatch, analysis):
    monkeypatch.setattr(worker, "ask", lambda data: analysis)
    response = upload({"regulatory_profile": ECONOMIC})
    assert response.status_code == 200
    preview = response.json()
    assert preview["status"] == "calibration_required" and "plan" not in preview
    assert preview["regulation"]["missing_information"][0]["rule_id"] == "PLAN-SCALE"
