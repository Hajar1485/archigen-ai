import pytest

from common.geometry_validation import validate_geometry
from common.requirements_schema import Requirements
from common.schema import Plan
from planner.terrain import plan_on_site

REQ = Requirements(target_total_area=90, rooms=[dict(id=i, type=t) for i, t in (
    ("living", "living"), ("kitchen", "kitchen"), ("bed1", "bedroom"), ("bed2", "bedroom"), ("bath", "bathroom"))])


def site(points):
    """Polygone orthogonal ; chaque côté : (x1, y1, x2, y2, type)."""
    def inside(px, py):
        return sum(x1 == x2 and x1 > px and min(y1, y2) < py < max(y1, y2) for x1, y1, x2, y2, _ in points) % 2
    return {"housing_type": "maison_quartier_populaire",
            "cells": [(x, y) for x in range(20) for y in range(20) if inside(x + .5, y + .5)],
            "boundaries": [dict(x1=a, y1=b, x2=c, y2=d, type=t) for a, b, c, d, t in points]}


S, V = "Surface", "Voisinage"
FRONT_ONLY = [(0, 0, 8, 0, S), (8, 0, 8, 12, V), (0, 12, 8, 12, V), (0, 0, 0, 12, V)]
L_SHAPE = [(0, 0, 4, 0, S), (4, 0, 4, 8, S), (4, 8, 19, 8, S), (19, 8, 19, 19, V),
           (0, 19, 19, 19, V), (0, 0, 0, 19, V)]


@pytest.mark.parametrize("points", [FRONT_ONLY, L_SHAPE])
def test_shape_and_neighbors(points):
    s = site(points)
    plan = plan_on_site(REQ, s)
    assert not validate_geometry(Plan.model_validate(plan), completed=True).errors
    walls = {w["id"]: w for w in plan["walls"]}
    surface = [p for p in points if p[4] == S]
    for o in plan["openings"]:
        w = walls[o["wall_id"]]
        if not w["exterior"]:
            continue
        mx, my = (w["x1"] + w["x2"]) / 2, (w["y1"] + w["y2"]) / 2
        assert any(min(a, c) - .2 <= mx <= max(a, c) + .2 and min(b, d) - .2 <= my <= max(b, d) + .2
                   for a, b, c, d, _ in surface), o
    used = sum(r["w"] * r["h"] for r in plan["rooms"])
    assert used > .8 * len(s["cells"])
    for r in plan["rooms"]:
        if r["type"] in ("living", "bedroom", "kitchen"):
            assert any(o["kind"] == "window" and r["id"] in o["connected_room_ids"] for o in plan["openings"]), r


def test_apartment_fills_shape_without_cour():
    s = dict(site([(0, 3, 13, 3, S), (13, 0, 13, 3, S), (13, 0, 19, 0, S), (19, 0, 19, 17, V),
                   (0, 17, 19, 17, V), (0, 3, 0, 17, V)]), housing_type="appartement", entry="N")
    plan = plan_on_site(REQ, s)
    assert not validate_geometry(Plan.model_validate(plan), completed=True).errors
    assert not any(r["type"] == "cour" for r in plan["rooms"])
    assert sum(r["w"] * r["h"] for r in plan["rooms"]) > .8 * len(s["cells"])


def test_apartment_balcony_wc_and_landing_door():
    s = dict(site([(0, 0, 14, 0, S), (14, 0, 14, 10, V), (0, 10, 14, 10, V), (0, 0, 0, 10, V)]),
             housing_type="appartement", entry="N", balcony=True, wc=True)
    plan = plan_on_site(REQ, s)
    assert not validate_geometry(Plan.model_validate(plan), completed=True).errors
    assert {"balcon", "wc"} <= {r["type"] for r in plan["rooms"]}
    walls = {w["id"]: w for w in plan["walls"]}
    door = next(o for o in plan["openings"] if o["id"] == "door-entree")
    assert walls[door["wall_id"]]["y1"] == walls[door["wall_id"]]["y2"] == 10


def test_missing_boundary():
    bad = site(FRONT_ONLY)
    bad["boundaries"].pop()
    with pytest.raises(ValueError, match="Classez"):
        plan_on_site(REQ, bad)
