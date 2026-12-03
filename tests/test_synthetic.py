import copy
import json
import random
from pathlib import Path

from common.schema import Plan
from thermal.data import FEATURES
from thermal.features import features_from_plan
from thermal.synthetic import Building, random_requirements, thermal_loads, vary_plan

EXAMPLE = json.loads((Path(__file__).resolve().parents[1] / "data/example_plan.json").read_text(encoding="utf-8"))


def loads(plan_dict, **building):
    return thermal_loads(Plan.model_validate(plan_dict), Building(**building))


def test_loads_are_positive_and_plausible():
    r = loads(EXAMPLE)
    assert 5 < r["Heating_Load"] < 150 and 0 <= r["Cooling_Load"] < 150


def test_better_insulation_lowers_heating():
    assert loads(EXAMPLE, u_wall=0.3, u_roof=0.25)["Heating_Load"] < loads(EXAMPLE)["Heating_Load"]


def test_more_glazing_surface_raises_cooling():
    big = copy.deepcopy(EXAMPLE)
    for o in big["openings"]:
        if o["kind"] == "window":
            o["width"] *= 1.5
    assert loads(big)["Cooling_Load"] > loads(EXAMPLE)["Cooling_Load"]


def test_higher_infiltration_raises_heating():
    assert loads(EXAMPLE, ach=1.5)["Heating_Load"] > loads(EXAMPLE, ach=0.3)["Heating_Load"]


def test_random_programs_are_valid_and_varied():
    rng = random.Random(3)
    areas = {random_requirements(rng).target_total_area for _ in range(20)}
    assert len(areas) > 15 and min(areas) >= 50 and max(areas) <= 220


def test_vary_plan_keeps_plan_valid_and_features_defined():
    plan = Plan.model_validate(vary_plan(copy.deepcopy(EXAMPLE), random.Random(1)))
    feats, _ = features_from_plan(plan)
    assert list(feats) == FEATURES


# ---------- intégration : modèle « synthetic » dans predict / API ----------
import pytest
from fastapi.testclient import TestClient

from api.main import app
from thermal import predict, train_synthetic as ts
import pandas as pd


@pytest.fixture(scope="module")
def synthetic_model(tmp_path_factory):
    out = tmp_path_factory.mktemp("synthetic")
    csv = out / "houses.csv"
    pd.read_csv(ts.SYNTH_CSV).head(80).to_csv(csv, index=False)   # échantillon du jeu généré
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(predict, "SYNTH_MODEL_PATH", out / "model.joblib")
        patch.setattr(ts, "SYNTH_MODEL_PATH", out / "model.joblib")
        patch.setattr(ts, "SYNTH_METRICS_PATH", out / "metrics.json")
        patch.setattr(ts, "SYNTH_CSV", csv)
        patch.setattr(predict, "_synthetic_bundle", None)
        from api import main
        patch.setattr(main, "SYNTH_METRICS_PATH", out / "metrics.json")
        ts.train_synthetic(csv)
        yield out


def test_synthetic_bundle_and_prediction(synthetic_model):
    feats, _ = features_from_plan(Plan.model_validate(EXAMPLE))
    r = predict.predict(feats, "synthetic")
    assert r["source"] == "synthetic" and r["heating_load"] > 0 and r["cooling_load"] >= 0
    assert "synthétique" in r["source_label"]


def test_unknown_source_is_rejected():
    with pytest.raises(ValueError):
        predict.get_bundle(source="inconnue")


def test_api_source_parameter(synthetic_model):
    client = TestClient(app)
    ok = client.post("/api/thermal/predict-plan?source=synthetic", json=EXAMPLE)
    assert ok.status_code == 200 and ok.json()["source"] == "synthetic" and "computed_from_plan" in ok.json()
    default = client.post("/api/thermal/predict-plan", json=EXAMPLE).json()
    assert default["source"] == "uci"
    assert client.post("/api/thermal/predict-plan?source=nope", json=EXAMPLE).status_code == 422
    m = client.get("/api/thermal/metrics?source=synthetic").json()
    assert m["source"] == "synthetic" and set(m["targets"]) == {"Heating_Load", "Cooling_Load"}
    assert client.get("/api/health").json()["thermal_synthetic_model_trained"] is True
