from types import SimpleNamespace

import numpy as np
import pytest

from plan_import.analysis import Detection, ImageAnalysis, Junction, RasterTransform
from plan_import import inference
from plan_import.inference import Prediction
from plan_import import selection
from plan_import.topology import (
    Axis, Bay, RoomFit, align_open_zone_seams, append_bay, attached_opening,
    clear_cells, join_axes, merge_axes, opening_candidates, polygon, redundant_room_fragment,
    room_fit, separate_rooms, wall_parts,
)
from plan_import.wall_recovery import align_wall_step_faces, bridge_wall_bands, recover_walls, trim_wall_projections
from shapely.geometry import box


def test_dense_opening_requires_both_directional_ends_wall_evidence_and_no_duplicate():
    from plan_import.opening_recovery import recover_opening_proposals

    transform = RasterTransform(width=120, height=100, resized_width=120, resized_height=100,
                                pad_left=4, pad_top=6, input_width=128, input_height=112)
    wall = Detection(kind="wall", label="wall", score=.9,
                     points=[(5,45), (110,45), (110,55), (5,55)])
    ends = [Junction(point=(40.5,50.5), channel=13, score=.9),
            Junction(point=(79.5,50.5), channel=14, score=.9)]
    analysis = ImageAnalysis(image_sha256="a"*64, checkpoint_sha256="b"*64, model_revision="test",
                             transform=transform, detections=[wall], junctions=ends,
                             inference_seconds=0, postprocess_seconds=0)
    icons = np.zeros((11,112,128))
    icons[2,52:60,44:84] = .88
    prediction = Prediction(transform, analysis.checkpoint_sha256, np.empty(0), np.empty(0), icons, 0)
    recovered = recover_opening_proposals(prediction, analysis)
    assert recovered.opening_proposals == {1: True}
    assert polygon(recovered.detections[1]).bounds == (40.5,46,79.5,54)
    weak = ends[1].model_copy(update={"score": .4})
    assert recover_opening_proposals(prediction, analysis.model_copy(
        update={"junctions": [ends[0], weak]})).opening_proposals == {1: False}
    for update in ({"junctions": ends[:1]}, {"detections": []},
                   {"detections": recovered.detections}):
        assert not recover_opening_proposals(prediction, analysis.model_copy(update=update)).opening_proposals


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


def test_weak_aperture_without_dense_span_support_is_reported_not_exported(monkeypatch):
    pytest.importorskip("skimage.draw")
    transform = RasterTransform(width=80, height=60, resized_width=80, resized_height=60,
                                pad_left=0, pad_top=0, input_width=80, input_height=60)
    point_set = np.array([(10, 20), (70, 20), (70, 28), (10, 28)])
    line = np.array([(7, 6), (10, 6), (10, 6), (7, 6)])
    decoder = SimpleNamespace(get_polygons=lambda *args: ([point_set, line],
        [{"class": 1, "type": "icon"}, {"class": 2, "type": "wall"}], [], []))
    monkeypatch.setattr(inference, "load_model", lambda: (None, decoder, None, None))
    icons = np.zeros((11, 60, 80))
    icons[0] = .9
    icons[1, 20:29, 10:16] = .99
    prediction = Prediction(transform, "0" * 64, np.empty(0), np.zeros((12, 60, 80)), icons, 0.)
    result = inference.decode(b"floor plan", prediction, [])
    assert not result.detections
    assert {d.code for d in result.diagnostics if d.severity == "warning"} == {
        "degenerate_wall", "unsupported_aperture",
    }


def test_shared_open_zone_can_move_off_a_facade_door_without_changing_the_union():
    facade = Axis(True, 0, 0, 200, 10, exterior=True)
    west = RoomFit("west", "kitchen", (0, 5, 85, 100), 1, 0, 0)
    east = RoomFit("east", "living", (85, 5, 200, 100), 1, 0, 0)
    rooms = [west, east]
    bounds = {r.id: box(*r.bounds) for r in rooms}
    opening = [(0., 0, 70, 105)]
    align_open_zone_seams(rooms, bounds, [facade], [opening])
    assert attached_opening(opening, [facade], rooms) == (0, 70, 105, ["east"])
    assert box(*rooms[0].bounds).union(box(*rooms[1].bounds)).equals(box(0, 5, 200, 100))
    rooms = [west, east]
    align_open_zone_seams(rooms, bounds, [facade, Axis(False, 85, 0, 100, 5)], [opening])
    assert rooms == [west, east]


def test_window_jamb_rounding_preserves_span_and_rejects_ambiguous_overlap():
    bays = [Bay("window", 0, 10, 25, ["room"])]
    assert append_bay(bays, Bay("window", 0, 34, 20, ["room"]), 10)
    assert bays[0].offset + bays[0].width == bays[1].offset == 34.5
    assert bays[1].offset + bays[1].width == 54
    assert not append_bay(bays, Bay("door", 0, 48, 10, ["room"]), 10)


def test_resolution_selector_rejects_better_looking_invalid_geometry_and_stops_early(monkeypatch):
    transform = RasterTransform(width=80, height=60, resized_width=80, resized_height=60,
                                pad_left=0, pad_top=0, input_width=80, input_height=60)
    frame = ImageAnalysis(image_sha256="0"*64, model_revision="fixture", checkpoint_sha256="0"*64,
                          transform=transform, detections=[], junctions=[], inference_seconds=2,
                          postprocess_seconds=.1)
    results = iter([selection.CandidateQuality(1, 1, 1, 1, 1),
                    selection.CandidateQuality(0, .95, .91, 1, .77)])
    monkeypatch.setattr(selection, "quality", lambda _: next(results))

    def candidates():
        yield 512, frame
        yield 640, frame
        pytest.fail("consumed the expensive candidate after a strong result")

    chosen = selection.select_analysis(candidates())
    assert chosen.selected_resolution == 640
    assert chosen.attempted_resolutions == [512, 640]
    assert chosen.inference_seconds == 4


def test_partition_reaches_both_sides_of_a_measured_wall_step():
    upper = Axis(False, 10, 0, 40, 10)
    lower = Axis(False, 15, 40, 100, 20)
    partition = Axis(True, 40, 15, 90, 7)
    join_axes([upper, lower, partition])
    assert partition.lo == 10
    assert upper.hi == lower.lo == 40


def test_open_ends_need_both_neighboring_contours():
    axes = [Axis(False, 0, 0, 100, 10), Axis(False, 50, 0, 100, 10)]
    shape = box(5, 25, 45, 75)
    north = box(5, 0, 45, 25)
    south = box(5, 75, 45, 100)
    assert room_fit(shape, "entry", .9, 1, axes, neighbors=(north,)) is None
    assert room_fit(shape, "entry", .9, 1, axes, neighbors=(north, south)).bounds == shape.bounds


def test_short_thick_projection_requires_dense_wall_and_two_matching_neighbors():
    t = RasterTransform(width=120, height=100, resized_width=120, resized_height=100,
                        pad_left=0, pad_top=0, input_width=120, input_height=100)
    candidates = [Detection(kind="wall", label="wall", score=.8, points=list(s.exterior.coords)[:-1])
                  for s in (box(0, 45, 42, 55), box(40, 38, 80, 62), box(78, 45, 120, 55))]
    regions = np.zeros((12, 100, 120))
    regions[2, 45:55, :] = .9
    prediction = Prediction(t, "0"*64, np.empty(0), regions, np.zeros((11, 100, 120)), 0.)
    refined, n = trim_wall_projections(prediction, candidates)
    assert n == 1 and polygon(refined[1]).bounds == (40, 45, 80, 55)
    assert trim_wall_projections(prediction, candidates[:2])[1] == 0
    regions[2, 38:62, 40:80] = .9
    assert trim_wall_projections(prediction, candidates)[1] == 0


def test_collinear_gap_requires_wall_probability_across_the_span():
    t = RasterTransform(width=120, height=120, resized_width=120, resized_height=120,
                        pad_left=0, pad_top=0, input_width=120, input_height=120)
    candidates = [Detection(kind="wall", label="wall", score=.8, points=list(s.exterior.coords)[:-1])
                  for s in (box(10, 30, 40, 38), box(50, 30, 80, 38))]
    regions = np.zeros((12, 120, 120))
    regions[2, 30:38, 40:50] = .9
    prediction = Prediction(t, "0"*64, np.empty(0), regions, np.zeros((11, 120, 120)), 0.)
    refined, count = bridge_wall_bands(prediction, candidates, [])
    assert count == 2
    assert polygon(refined[0]).bounds == (10, 30, 50, 38)
    assert polygon(refined[1]).bounds == (40, 30, 80, 38)
    regions[2, 30:38, 44:46] = 0
    assert bridge_wall_bands(prediction, candidates, [])[1] == 0


def test_perpendicular_gap_requires_an_orientation_compatible_junction():
    t = RasterTransform(width=120, height=120, resized_width=120, resized_height=120,
                        pad_left=0, pad_top=0, input_width=120, input_height=120)
    candidates = [Detection(kind="wall", label="wall", score=.8, points=list(s.exterior.coords)[:-1])
                  for s in (box(10, 40, 47, 50), box(53, 20, 63, 80))]
    regions = np.zeros((12, 120, 120))
    regions[2, 40:50, 47:58] = .9
    prediction = Prediction(t, "0"*64, np.empty(0), regions, np.zeros((11, 120, 120)), 0.)
    wrong = Junction(point=(58, 45), channel=11, score=.9)
    correct = Junction(point=(58, 45), channel=9, score=.9)
    assert bridge_wall_bands(prediction, candidates, [wrong])[1] == 0
    refined, count = bridge_wall_bands(prediction, candidates, [correct])
    assert count == 1
    assert polygon(refined[0]).bounds == (10, 40, 58, 50)


def test_stepped_wall_reconciles_only_a_shared_room_side_with_dense_support():
    t = RasterTransform(width=120, height=120, resized_width=120, resized_height=120,
                        pad_left=0, pad_top=0, input_width=120, input_height=120)
    regions = np.zeros((12, 120, 120))
    regions[2, 10:55, 40:56] = .9
    regions[2, 55:105, 47:56] = .9
    regions[4, 10:105, 56:90] = .9
    prediction = Prediction(t, "0"*64, np.empty(0), regions, np.zeros((11, 120, 120)), 0.)
    walls = [Detection(kind="wall", label="wall", score=.8, points=list(s.exterior.coords)[:-1])
             for s in (box(40, 10, 60, 55), box(47, 55, 53, 105))]
    refined, count = align_wall_step_faces(prediction, walls)
    assert count == 2
    assert [polygon(wall).bounds for wall in refined] == [(40, 10, 56, 55), (47, 55, 56, 105)]
    regions[2, 55:105, 54:56] = 0
    regions[4, 55:105, 54:56] = .9
    assert align_wall_step_faces(prediction, walls)[1] == 0


def test_short_corner_projections_need_a_connected_facade_and_no_opening():
    shell = box(30, 20, 100, 100)
    facade = Axis(True, 20, 30, 100, 12)
    neighbor = Axis(False, 30, 20, 100, 12)
    detail = Axis(True, 20, 14, 30, 4)
    walls, removed = wall_parts([facade, neighbor, detail], shell, None, [], [])
    assert removed == 1
    assert all(wall.lo != detail.lo for wall in walls)
    assert wall_parts([neighbor, detail], shell, None, [], [])[1] == 0
    opening = box(16, 18, 25, 22)
    assert wall_parts([facade, neighbor, detail], shell, None, [], [(None, opening)])[1] == 0


def test_room_fringe_must_be_narrow_and_explained_by_a_larger_fitted_room():
    fringe = box(18, 94, 82, 101)
    item = Detection(kind="room", label="living", score=.46, points=list(fringe.exterior.coords)[:-1])
    floor = box(0, 0, 100, 100)
    walls = [Axis(True, 0, 0, 100, 10)]
    solid = box(0, -5, 100, 5)
    assert redundant_room_fragment(item, fringe, [floor], walls, solid)
    assert not redundant_room_fragment(item.model_copy(update={"score": .8}), fringe, [floor], walls, solid)
    assert not redundant_room_fragment(item, box(18, 94, 82, 110), [floor], walls, solid)
    assert not redundant_room_fragment(item, fringe, [], walls, solid)
