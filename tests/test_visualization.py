import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from api import modules
from api.main import app
from common.export_schemas import SCHEMAS
from common.geometry_validation import validate_geometry
from common.schema import Plan
from thermal.features import features_from_plan

EXAMPLES = Path(__file__).resolve().parents[1] / "data/examples"
client = TestClient(app)


@pytest.fixture
def enriched():
    return json.loads((EXAMPLES / "residential_v2.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("roof_kind", ["gable", "hip"])
def test_enriched_contract_and_thermal_equivalence(enriched, roof_kind):
    enriched["visualization"]["roof"]["kind"] = roof_kind
    schema = json.loads((SCHEMAS / "floorplan.schema.json").read_bytes())
    Draft202012Validator(schema).validate(enriched)
    plan = Plan.model_validate(enriched)
    assert not validate_geometry(plan, completed=True).errors
    response = client.post("/api/plan/validate?completed=true&normalized=true", json=enriched)
    assert response.status_code == 200, response.text
    assert response.json()["plan"]["visualization"] == plan.visualization.model_dump(mode="json")
    # L'exemple paysagé est translaté pour ménager une allée à l'ouest.
    # Comparer les mêmes coordonnées, jusque dans les égalités entre façades.
    core = {k: v for k, v in enriched.items() if k != "visualization"}
    original = Plan.model_validate(dict(core, schema_version="1.0.0"))
    assert features_from_plan(plan) == features_from_plan(original)
    assert Plan.model_validate(response.json()["plan"]) == plan


def test_producer_warnings_outside_normalized_plan(enriched, monkeypatch):
    payload = dict(enriched, source="generated", warnings=["Orientation supposée"])
    monkeypatch.setattr(modules, "load", lambda name: lambda text: payload)
    response = client.post("/api/plan/generate", json={"text": "Maison de démonstration"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["warnings"] == payload["warnings"]
    assert "warnings" not in result["plan"]
    assert result["plan"]["visualization"]["roof"]["pitch_deg"] == 23


@pytest.mark.parametrize("path,value", [
    ("schema_version", "1.0.0"),
    ("visualisation", {}),
    ("site.typo", 42),
    ("thermal", {"glazing": {"value": "simple", "provenance": "devis", "status": "known", "typo": 42}}),
    ("visualization.site.sead", 6),
    ("visualization.site.boundary.w", 999),
    ("visualization.site.elevation", 4),
    ("visualization.roof.pitch_deg", 90),
    ("visualization.doors.entrance.leaf_material", "missing"),
    ("visualization.doors.entrance.frame_depth", 2),
    ("visualization.doors.entrance.provenance", "certain"),
    ("visualization.floor_finishes.unlisted", {"material": "oak"}),
    ("visualization.materials.oak.color", "red"),
    ("visualization.materials.oak.texture", "https://example.org/map.jpg"),
])
def test_invalid_v2_rejected(enriched, path, value):
    node = enriched
    *parents, field = path.split(".")
    for parent in parents:
        node = node[parent]
    node[field] = value
    assert client.post("/api/plan/validate", json=enriched).status_code == 422


def test_version_required_for_nonempty_extension(enriched):
    data = copy.deepcopy(enriched)
    del data["schema_version"]
    schema = json.loads((SCHEMAS / "floorplan.schema.json").read_bytes())
    assert not Draft202012Validator(schema).is_valid(data)
    assert client.post("/api/plan/validate", json=data).status_code == 422
