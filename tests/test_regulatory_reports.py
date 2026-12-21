from copy import deepcopy

from fastapi.testclient import TestClient

from api.main import app
from plan_import.conversion import convert
from tests.test_plan_import import analysis, reference  # noqa: F401 - fixtures du parcours d'import


CLIENT = TestClient(app)
PROFILE = "MA_HABITAT_ECONOMIQUE"


def test_reevaluate_preserves_import_and_uses_verified_evidence(analysis, reference):
    plan, _ = convert(analysis, reference)
    original = plan.model_dump(mode="json")
    primary = next(room.id for room in plan.rooms if room.type == "living")
    request = {"plan": deepcopy(original), "regulatory_profile": PROFILE, "regulatory_context": {
        "applicability_reference": "Dossier de test <A>",
        "principal_space_id": primary,
        "coast_distance_km": {"value": 40, "provenance": "Carte test"},
    }}
    first = CLIENT.post("/api/plan/compliance", json=request)
    assert first.status_code == 200, first.text
    assert set(first.json()) == {"regulation"}
    assert any(f["rule_id"] == "ECO-HEIGHT" and f["element_id"] == primary
               for f in first.json()["regulation"]["missing_information"])
    request["regulatory_context"]["spaces"] = {primary: {
        "provenance": "Relevé", "ceiling": "flat", "ceiling_height": {"value": 2.5, "provenance": "Coupe"},
    }}
    second = CLIENT.post("/api/plan/compliance", json=request)
    assert second.status_code == 200, second.text
    report = second.json()["regulation"]
    finding = next(f for f in report["recommended_corrections"]
                   if f["rule_id"] == "ECO-HEIGHT" and f["element_id"] == primary)
    assert (finding["measured_value"], finding["required_value"]) == (2.5, 2.8)
    assert request["plan"] == original
    pdf = CLIENT.post("/api/plan/compliance/report", json={
        "regulation": report, "source": "imported", "plan": original, "description": "Relevé & vérification",
    })
    assert pdf.status_code == 200, pdf.text[:400]
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("attachment;")
    assert pdf.content.startswith(b"%PDF-")


def test_no_pdf_for_unregulated_workflow():
    result = CLIENT.post("/api/plan/compliance/report", json={
        "regulation": {"profile": "NONE"}, "source": "generated",
    })
    assert result.status_code == 422
    assert result.json()["error"]["code"] == "regulatory_report_required"
