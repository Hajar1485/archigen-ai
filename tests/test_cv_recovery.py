import numpy as np

from plan_import.analysis import Junction, RasterTransform
from plan_import.inference import Prediction
from plan_import.topology import Axis, RoomFit, attached_opening, merge_axes, opening_candidates, room_fit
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
