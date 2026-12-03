import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageOps

from api.main import app
from api.modules import PlanImportError
from common.geometry_validation import validate_geometry
from common.schema import Plan
from plan_import import import_plan

from .plan_render import render_plan

EXAMPLES = Path(__file__).resolve().parents[1] / "data" / "examples"
client = TestClient(app)


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def areas(plan):
    return sorted(r["w"] * r["h"] for r in plan["rooms"])


@pytest.mark.parametrize("name", ["simple_floorplan.json", "residential_floorplan.json"])
def test_round_trip_recovers_rooms_and_valid_plan(name):
    original = load(name)
    png, width = render_plan(original)
    out = import_plan(png, width)
    assert len(out["rooms"]) == len(original["rooms"])
    for got, want in zip(areas(out), areas(original)):
        assert got == pytest.approx(want, rel=0.04)
    plan = Plan.model_validate(out)
    assert plan.source == "imported" and plan.import_metadata.scale_status == "calibrated"
    report = validate_geometry(plan, completed=True)
    assert not report.errors, report.errors


def test_interior_doors_are_found_between_the_right_rooms():
    original = load("residential_floorplan.json")
    out = import_plan(*render_plan(original))
    doors = [o for o in out["openings"] if o["kind"] != "window" and len(o["connected_room_ids"]) == 2]
    expected = [o for o in original["openings"] if len(o.get("connected_room_ids", [])) == 2 and o["kind"] != "window"]
    assert len(doors) == len(expected)


def test_scale_follows_known_dimension():
    png, width = render_plan(load("simple_floorplan.json"))
    big = import_plan(png, width)
    larger = import_plan(png, width * 1.3)       # même image, bâtiment supposé 30 % plus large
    assert areas(larger)[0] == pytest.approx(areas(big)[0] * 1.69, rel=0.01)


@pytest.mark.parametrize("px_per_m", [30, 150])
def test_resolution_does_not_matter(px_per_m):
    original = load("simple_floorplan.json")
    out = import_plan(*render_plan(original, px_per_m=px_per_m))
    for got, want in zip(areas(out), areas(original)):
        assert got == pytest.approx(want, rel=0.06)


def test_jpeg_and_inverted_colours_are_supported():
    original = load("simple_floorplan.json")
    png, width = render_plan(original)
    img = Image.open(io.BytesIO(png)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    assert len(import_plan(buf.getvalue(), width)["rooms"]) == 2
    inv = io.BytesIO()
    ImageOps.invert(img).save(inv, "PNG")
    assert len(import_plan(inv.getvalue(), width)["rooms"]) == 2


def test_text_marks_are_ignored():
    from PIL import ImageDraw
    png, width = render_plan(load("simple_floorplan.json"))
    img = Image.open(io.BytesIO(png)).convert("RGB")
    ImageDraw.Draw(img).text((200, 150), "Sejour 14 m2", fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    assert len(import_plan(buf.getvalue(), width)["rooms"]) == 2


def test_bad_inputs_raise_a_clear_error():
    png, width = render_plan(load("simple_floorplan.json"))
    with pytest.raises(PlanImportError, match="largeur"):
        import_plan(png, None)
    with pytest.raises(PlanImportError, match="illisible"):
        import_plan(b"pas une image", 8)
    blank = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(blank, "PNG")
    with pytest.raises(PlanImportError, match="mur"):
        import_plan(blank.getvalue(), 8)
    open_plan = io.BytesIO()                      # un trait seul : aucune pièce fermée
    img = Image.new("RGB", (300, 200), "white")
    img.paste("black", (20, 90, 280, 100))
    img.save(open_plan, "PNG")
    with pytest.raises(PlanImportError, match="pièce"):
        import_plan(open_plan.getvalue(), 8)


def post(png, dim=None, mime="image/png"):
    data = {"known_dimension_m": str(dim)} if dim else {}
    return client.post("/api/plan/import", files={"image": ("plan.png", png, mime)}, data=data)


def test_api_import_end_to_end_then_thermal():
    png, width = render_plan(load("residential_floorplan.json"))
    r = post(png, width)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["plan"]["source"] == "imported" and body["warnings"]
    thermal = client.post("/api/thermal/predict-plan?source=uci", json=body["plan"])
    assert thermal.status_code == 200 and thermal.json()["heating_load"] > 0


def test_api_import_errors_are_422_not_500():
    png, width = render_plan(load("simple_floorplan.json"))
    missing = post(png)
    assert missing.status_code == 422 and missing.json()["error"]["code"] == "invalid_image"
    garbage = post(b"\x89PNG not really", 8)
    assert garbage.status_code == 422 and garbage.json()["error"]["code"] == "invalid_image"
