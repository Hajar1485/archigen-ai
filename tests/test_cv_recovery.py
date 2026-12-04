from types import SimpleNamespace

import numpy as np
import pytest

from plan_import.analysis import Detection, Junction, RasterTransform
from plan_import import inference
from plan_import.inference import Prediction
from plan_import.topology import (
    Axis, RoomFit, attached_opening, clear_cells, merge_axes, opening_candidates,
    room_fit, separate_rooms, wall_parts,
)
from plan_import.wall_recovery import recover_walls
from shapely.geometry import box


def test_room_can_keep_an_observed_free_edge_without_creating_a_wall():
    walls = [Axis(False, 0, 0, 100, 10), Axis(True, 0, 0, 130, 10),
             Axis(True, 100, 0, 130, 10)]
    shape = box(5, 5, 65, 95)
    room = room_fit(shape, "living", .8, 1, walls, box(0, 0, 130, 100))
    assert room.bounds == (5, 5, 65, 95)
    assert len(walls) == 3
    assert room_fit(shape, "living", .2, 1, walls, box(0, 0, 130, 100)) is None


def test_bay_clipping_is_bounded_and_the_two_rooms_must_be_on_opposing_sides():
    wall = Axis(True, 10, 0, 100, 10)
    ranks = opening_candidates(box(20, 5, 45, 15), [wall])
    upper = RoomFit("up", "hall", (21, -20, 80, 5), 1, 0, 0)
    lower = RoomFit("down", "bedroom", (20, 15, 80, 40), 1, 0, 0)
    assert attached_opening(ranks, [wall], [upper, lower]) == (0, 21, 45, ["up", "down"])
    wrong_side = RoomFit("same", "other", (20, -20, 85, 5), 1, 0, 0)
    assert attached_opening(ranks, [wall], [upper, wrong_side]) is None


def test_single_polygon_cannot_force_a_long_unsupported_bridge():
    walls = [Axis(True, 10, 0, 30, 10), Axis(True, 10, 400, 430, 10)]
    merged = merge_axes(walls, [box(212, 5, 218, 15)], [])
    assert len(merged) == 2


def test_dense_wall_recovery_requires_geometric_corroboration():
    t = RasterTransform(width=100, height=100, resized_width=100, resized_height=100,
                        pad_left=0, pad_top=0, input_width=100, input_height=100)
    regions = np.zeros((12, 100, 100), dtype=np.float32)
    regions[0] = .95
    regions[0, 40:44, 10:80] = .05
    regions[2, 40:44, 10:80] = .95
    prediction = Prediction(t, "0"*64, np.empty(0), regions, np.empty(0), 0)
    assert recover_walls(prediction, [], []) == []
    marks = [Junction(point=(10, 42), channel=1, score=.8)]
    recovered, = recover_walls(prediction, [], marks)
    assert recovered.kind == "wall"
    assert min(x for x, _ in recovered.points) == 10
    assert recover_walls(prediction, [recovered], marks) == []


def test_merged_room_is_split_by_clear_wall_cells_without_overwriting_another_room():
    partition = Axis(False, 51, 0, 80, 6)
    cells, solid = clear_cells([box(0, 0, 51, 80), box(51, 0, 100, 80)], [partition])
    shape = box(0, 0, 100, 80)
    item = Detection(kind="room", label="other", score=.8, points=list(shape.exterior.coords)[:-1])
    assert [p.bounds for _, p in separate_rooms([(item, shape)], cells, solid)] == [
        (0, 0, 48, 80), (54, 0, 100, 80),
    ]
    other = (item.model_copy(update={"label": "bedroom"}), box(0, 0, 48, 80))
    assert [p.bounds for _, p in separate_rooms([(item, shape), other], cells, solid)] == [
        shape.bounds, other[1].bounds,
    ]


def test_room_fit_can_use_observed_transition_and_keep_the_entrance_wall_face():
    walls = [Axis(True, 100, 0, 130, 10), Axis(False, 130, 45, 100, 10),
             Axis(True, 45, 65, 130, 10), Axis(False, 65, 0, 45, 10)]
    main = box(65, 45, 130, 100)
    alcove = box(47, 74, 65, 100)
    shape = main.union(alcove)
    _, solid = clear_cells([], walls)
    room = room_fit(shape, "entry", .88, 1, walls, box(0, 0, 130, 100),
                    [box(0, 50, 64, 95)], solid, [(walls[0], 82, 108)])
    assert room.bounds == (65, 50, 125, 95)


def test_outdoor_wall_requires_positive_evidence_and_cannot_claim_an_indoor_opening():
    wall = Axis(False, 110, 12, 85, 6)
    shell = box(0, 0, 90, 90)
    outdoor = box(90, 10, 111, 88)
    assert wall_parts([wall], shell, outdoor, [], []) == ([], 1)
    assert len(wall_parts([wall], shell, None, [], [])[0]) == 1
    assert len(wall_parts([wall], shell, outdoor, [], [(None, box(108, 20, 112, 36))])[0]) == 1


def test_decoder_collapses_exact_aperture_duplicates_only(monkeypatch):
    pytest.importorskip("skimage.draw")
    transform = RasterTransform(width=60, height=60, resized_width=60, resized_height=60,
                                pad_left=0, pad_top=0, input_width=60, input_height=60)
    original = np.array([(10, 20), (24, 20), (24, 24), (10, 24)])
    nearby = original + (2, 0)
    metadata = [{"class": kind, "type": "icon"} for kind in (2, 2, 2, 1)]
    decoder = SimpleNamespace(get_polygons=lambda *args: ([original, original[::-1], nearby, original],
                                                         metadata, [], []))
    monkeypatch.setattr(inference, "load_model", lambda: (None, decoder, None, None))
    prediction = Prediction(transform, "0" * 64, np.empty(0), np.zeros((12, 60, 60)),
                            np.ones((11, 60, 60)), 0.)
    decoded = inference.decode(b"floor plan", prediction, [])
    assert [candidate.kind for candidate in decoded.detections] == ["door", "door", "window"]
