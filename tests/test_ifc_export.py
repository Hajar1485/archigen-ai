"""Export IFC : objets paramétriques relus avec ifcopenshell, dimensions comparées au plan."""
import json
import math
from pathlib import Path

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.element  # noqa: E402
import ifcopenshell.util.shape  # noqa: E402
import ifcopenshell.util.unit  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402
from bim import plan_to_ifc  # noqa: E402

EXAMPLES = Path(__file__).parent.parent / "data" / "examples"
PLANS = ["simple_floorplan.json", "residential_floorplan.json", "residential_v2.json"]


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def read(data: bytes):
    return ifcopenshell.file.from_string(data.decode("utf-8"))


@pytest.mark.parametrize("name", PLANS)
def test_counts_and_relations(name):
    plan = load(name)
    model = read(plan_to_ifc(plan))
    assert model.schema == "IFC4"
    kinds = [o["kind"] for o in plan["openings"]]
    assert len(model.by_type("IfcWall")) == len(plan["walls"])
    assert len(model.by_type("IfcDoor")) == kinds.count("door")
    assert len(model.by_type("IfcWindow")) == kinds.count("window")
    assert len(model.by_type("IfcSpace")) == len(model.by_type("IfcSlab")) == len(plan["rooms"])
    # Chaque baie perce son mur ; portes et fenêtres remplissent leur vide.
    voids = model.by_type("IfcRelVoidsElement")
    assert len(voids) == len(plan["openings"])
    hosts = {rel.RelatedOpeningElement.Name: rel.RelatingBuildingElement.Name for rel in voids}
    for opening in plan["openings"]:
        assert hosts[opening["id"] + "-vide"] == opening["wall_id"]
    assert len(model.by_type("IfcRelFillsElement")) == kinds.count("door") + kinds.count("window")
    # Structure spatiale et unités.
    storey, = model.by_type("IfcBuildingStorey")
    assert ifcopenshell.util.element.get_container(model.by_type("IfcWall")[0]) == storey
    assert ifcopenshell.util.unit.calculate_unit_scale(model) == 1.0, "longueurs en mètres"


def test_geometry_matches_plan():
    plan = load("residential_v2.json")
    model = read(plan_to_ifc(plan))
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)

    def bounds(entity):
        shape = ifcopenshell.geom.create_shape(settings, entity)
        verts = ifcopenshell.util.shape.get_vertices(shape.geometry)
        return verts.min(axis=0), verts.max(axis=0), ifcopenshell.util.shape.get_volume(shape.geometry)

    by_name = {e.Name: e for e in model.by_type("IfcProduct")}
    openings = {}
    for o in plan["openings"]:
        openings.setdefault(o["wall_id"], []).append(o)
    for wall in plan["walls"]:
        low, high, volume = bounds(by_name[wall["id"]])
        run = math.hypot(wall["x2"] - wall["x1"], wall["y2"] - wall["y1"])
        extra = wall["thickness"] if wall["exterior"] else 0.0
        t = wall["thickness"]
        assert low[2] == pytest.approx(0, abs=1e-6) and high[2] == pytest.approx(plan["wall_height"], abs=1e-6)
        spans = sorted(high[:2] - low[:2])
        assert spans == pytest.approx(sorted([run + extra, t]), abs=1e-6), wall["id"]
        # Volume plein moins les baies : la soustraction est réellement appliquée.
        holes = sum(o["width"] * min(o["height"], plan["wall_height"] - o["sill"]) * t for o in openings.get(wall["id"], []))
        assert volume == pytest.approx((run + extra) * t * plan["wall_height"] - holes, rel=1e-6), wall["id"]
    walls = {w["id"]: w for w in plan["walls"]}
    for o in plan["openings"]:
        if o["kind"] == "opening":
            continue
        entity = by_name[o["id"]]
        assert entity.OverallWidth == pytest.approx(o["width"]) and entity.OverallHeight == pytest.approx(o["height"])
        low, high, _ = bounds(entity)
        assert low[2] == pytest.approx(o["sill"], abs=1e-6) and high[2] == pytest.approx(o["sill"] + o["height"], abs=1e-6)
        w = walls[o["wall_id"]]
        run = math.hypot(w["x2"] - w["x1"], w["y2"] - w["y1"])
        ux, uy = (w["x2"] - w["x1"]) / run, (w["y2"] - w["y1"]) / run
        mid = (w["x1"] + ux * (o["offset"] + o["width"] / 2), w["y1"] + uy * (o["offset"] + o["width"] / 2))
        assert ((low + high) / 2)[:2] == pytest.approx(mid, abs=1e-6), o["id"]
    for room in plan["rooms"]:
        space = by_name[room["id"]]
        low, high, volume = bounds(space)
        assert low[:2] == pytest.approx((room["x"], room["y"]), abs=1e-6)
        assert volume == pytest.approx(room["w"] * room["h"] * plan["wall_height"], rel=1e-6)
        qto = ifcopenshell.util.element.get_psets(space)["Qto_SpaceBaseQuantities"]
        assert qto["NetFloorArea"] == pytest.approx(room["w"] * room["h"], abs=1e-3)
    exterior = {w["id"]: w["exterior"] for w in plan["walls"]}
    for wall in model.by_type("IfcWall"):
        assert ifcopenshell.util.element.get_psets(wall)["Pset_WallCommon"]["IsExternal"] is exterior[wall.Name]


def test_true_north_follows_the_plan():
    plan = load("simple_floorplan.json")
    context = next(c for c in read(plan_to_ifc(plan)).by_type("IfcGeometricRepresentationContext", include_subtypes=False))
    assert context.TrueNorth.DirectionRatios == pytest.approx((0.0, 1.0))
    plan["north_angle_deg"], plan["orientation_status"] = 90, "known"     # +y pointe à l'est : le nord est vers -x
    context = next(c for c in read(plan_to_ifc(plan)).by_type("IfcGeometricRepresentationContext", include_subtypes=False))
    assert context.TrueNorth.DirectionRatios == pytest.approx((-1.0, 0.0), abs=1e-9)


def test_api_download_and_rejection():
    client = TestClient(app)
    plan = load("residential_v2.json")
    response = client.post("/api/plan/export/ifc", json=plan)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == f'attachment; filename="{plan["plan_id"]}.ifc"'
    assert response.content.startswith(b"ISO-10303-21;")
    assert len(read(response.content).by_type("IfcWall")) == len(plan["walls"])
    broken = dict(plan, rooms=[])
    assert client.post("/api/plan/export/ifc", json=broken).status_code == 422
