from copy import deepcopy
import json


import pytest
from fastapi.testclient import TestClient

from api.main import app
from common.geometry_validation import validate_geometry
from plan_import import worker
from plan_import.analysis import Detection, ImageAnalysis, Junction, RasterTransform
from plan_import.calibration import Reference
from plan_import.conversion import Preview, convert
from plan_import.topology import Axis, get_axis, join_axes, merge_axes, opening_candidate, polygon, reconstruct
from plan_import.worker import WorkerError

client = TestClient(app)


def rectangle(kind, x0, y0, x1, y1, label=None):
    return Detection(kind=kind, label=label or kind, score=.9,
                     points=[(x0,y0), (x1,y0), (x1,y1), (x0,y1)])


@pytest.fixture
def analysis():
    transform = RasterTransform(width=400, height=300, resized_width=400, resized_height=300,
                                input_width=416, input_height=320, pad_left=0, pad_top=0)
    data = [
        rectangle("wall",45,45,355,55), rectangle("wall",45,245,355,255),
        rectangle("wall",45,55,55,245), rectangle("wall",345,55,355,245),
        rectangle("wall",195,55,205,245),
        rectangle("room",55,55,195,245,"living"), rectangle("room",205,55,345,245,"bedroom"),
        rectangle("door",80,245,120,255), rectangle("door",195,145,205,185),
        rectangle("window",260,45,310,55),
    ]
    return ImageAnalysis(image_sha256="a"*64, checkpoint_sha256="b"*64, model_revision="test",
                         transform=transform, detections=data,
                         junctions=[Junction(point=(50,50), channel=0, score=.8)],
                         inference_seconds=0, postprocess_seconds=0)


@pytest.fixture
def reference():
    return Reference(start=(50,50), end=(350,50), distance_m=6)


def test_metric_geometry_and_completed_profile(analysis, reference):
    plan, warnings = convert(analysis, reference)
    assert plan.source == "imported" and plan.unit == "m"
    assert plan.site is None and plan.visualization is None
    assert plan.import_metadata.meters_per_pixel == .02
    assert plan.import_metadata.image_width_px == 400
    assert "50" in plan.import_metadata.scale_provenance
    assert len(plan.rooms) == 2 and len(plan.walls) == 5 and len(plan.openings) == 3
    assert sum(w.exterior for w in plan.walls) == 4
    assert plan.rooms[0].w == pytest.approx(2.8)
    assert plan.rooms[0].y == pytest.approx(1.1)
    partition = next(w for w in plan.walls if not w.exterior)
    bay = next(o for o in plan.openings if o.wall_id == partition.id)
    assert (bay.offset, bay.width) == pytest.approx((1.9, .8))
    assert len(bay.connected_room_ids) == 2
    assert partition.y1 > partition.y2  # vertical axes are oriented down the image
    reversed_offset = abs(partition.y2-partition.y1) - bay.offset - bay.width
    assert reversed_offset == pytest.approx(1.3)
    assert not validate_geometry(plan, completed=True).errors
    assert not validate_geometry(plan, completed=True).warnings
    assert len(warnings) == 2


def test_global_fallback_combines_enclosed_cells_and_open_room_boundaries(monkeypatch, analysis, reference):
    from plan_import import topology
    from plan_import.optimizer import resolve

    # One semantic floor crosses a real partition and occupies part of the adjacent cell.
    analysis.detections[5].points = [(55,55),(345,55),(345,125),(195,125),(195,245),(55,245)]
    analysis.detections[6] = rectangle("room",205,125,345,245,"bedroom")
    # Exercise CP-SAT separately from the earlier bounded attachment retry.
    monkeypatch.setattr(topology, "opening_room_regions", lambda *args: ([], {}))
    assert any(d.severity == "error" for d in reconstruct(analysis).diagnostics)
    topology = resolve(analysis)
    assert [d.code for d in topology.diagnostics] == ["global_fit"]
    plan, _ = convert(analysis, reference, topology=topology)
    assert len(plan.rooms) == 3 and len(plan.openings) == 3
    assert not validate_geometry(plan, completed=True).errors


def test_openings_recover_faces_in_measured_cells(analysis, reference):
    analysis.detections[5].points = [(55,55),(345,55),(345,125),(195,125),(195,245),(55,245)]
    analysis.detections[6] = rectangle("room",205,125,345,245,"bedroom")
    fitted = reconstruct(analysis)
    assert len(fitted.rooms) == 3 and len(fitted.bays) == 3
    assert fitted.room_fragments == {5: [(55,55,195,245)]}
    assert not fitted.unresolved_openings
    plan, _ = convert(analysis, reference, topology=fitted)
    assert not validate_geometry(plan, completed=True).errors


def test_optimizer_cannot_discard_an_unattached_aperture_or_invent_a_wall(analysis):
    from plan_import.optimizer import resolve

    original = reconstruct(analysis)
    assert resolve(analysis) == original
    analysis.detections.append(rectangle("door", 140, 110, 160, 120))
    failed = resolve(analysis)
    assert any(d.code == "ambiguous_opening" for d in failed.diagnostics)
    assert failed.walls == original.walls


def test_wall_first_draft_keeps_unhosted_bay_and_rechecks_split(monkeypatch, analysis):
    from plan_import import topology

    # A shared zone in the second cell, an entrance in the first, and one
    # orphan window. The orphan must block export, not every other attachment.
    analysis.detections[5].points = [(55,55),(345,55),(345,125),(195,125),(195,245),(55,245)]
    analysis.detections[6] = rectangle("room",205,125,345,245,"bedroom")
    analysis.detections.append(rectangle("window",75,80,105,90))
    monkeypatch.setattr(topology, "opening_room_regions", lambda *args: ([], {}))
    monkeypatch.setattr(worker, "ask", lambda _: analysis)
    scale = dict(x1=50, y1=50, x2=350, y2=50, known_dimension_m=6)
    draft = upload(scale).json()
    review = draft["review"]
    assert "plan" not in draft and review["state"] == "correction_required"
    assert review["targets"] == [5, 10]
    assert len(review["geometry"]["openings"]) == 3
    assert review["room_splits"] == {"5": [[55,55,195,245],[205,55,345,125]]}
    changes = dict(evidence_key=review["evidence_key"], edits=[
        dict(action="replace", target=5, kind="room", corners=[[55,55],[195,245]]),
        dict(action="add", kind="room", corners=[[205,55],[345,125]])])
    checked = upload(dict(scale, corrections=json.dumps(changes))).json()
    assert "plan" not in checked and 10 in checked["review"]["targets"]
    changes["edits"].append(dict(action="remove", target=10, kind="window"))
    result = upload(dict(scale, corrections=json.dumps(changes))).json()
    assert result["review"]["state"] == "assisted"
    assert len(result["plan"]["rooms"]) == 3 and len(result["plan"]["openings"]) == 3


def test_assisted_import_uses_original_evidence_and_preserves_metric_validation(monkeypatch, analysis):
    displaced = deepcopy(analysis.detections[-1])
    analysis.detections[-1] = rectangle("window",260,90,310,100)
    monkeypatch.setattr(worker, "ask", lambda _: analysis)
    preview = upload().json()
    review = preview["review"]
    assert review["state"] == "correction_required" and 9 in review["targets"]
    edits = dict(evidence_key=review["evidence_key"], edits=[
        dict(action="replace", kind="window", target=9, corners=[displaced.points[0], displaced.points[2]])])
    form = dict(x1=50, y1=50, x2=350, y2=50, known_dimension_m=6, corrections=json.dumps(edits))
    corrected = upload(form).json()
    assert corrected["review"]["state"] == "assisted"
    assert corrected["plan"]["plan_id"].startswith("import-assisted-")
    assert corrected["plan"]["import_metadata"]["meters_per_pixel"] == .02
    assert len(corrected["plan"]["openings"]) == 3
    assert "plan" not in upload({k:v for k,v in form.items() if k != "corrections"}).json()
    edits["edits"][0]["corners"] = [[260,90],[310,100]]
    assert "plan" not in upload(dict(form, corrections=json.dumps(edits))).json()
    edits["edits"][0]["corners"] = [[-1,0],[310,55]]
    assert upload(dict(form, corrections=json.dumps(edits))).status_code == 422
    edits["evidence_key"] = "0"*64
    assert upload(dict(form, corrections=json.dumps(edits))).json()["error"]["code"] == "invalid_correction"


def test_wall_only_edit_reevaluates_existing_opening(monkeypatch, analysis):
    analysis.detections.pop(4)
    monkeypatch.setattr(worker, "ask", lambda _: analysis)
    before = upload().json()
    assert 7 in before["review"]["targets"]
    assert "plan" not in before
    edits = dict(evidence_key=before["review"]["evidence_key"], edits=[
        dict(action="add", kind="wall", corners=[[195,55],[205,245]])])
    draft = upload(dict(corrections=json.dumps(edits))).json()
    assert draft["review"]["state"] == "assisted" and "plan" not in draft
    assert len(draft["review"]["geometry"]["openings"]) == 3
    scale = dict(x1=50, y1=50, x2=350, y2=50, known_dimension_m=6)
    assert "plan" in upload(dict(scale, corrections=json.dumps(edits))).json()


def test_dense_opening_review_confirmation_and_opt_out(monkeypatch, analysis):
    analysis.detections.append(rectangle("window",260,245,310,255))
    analysis.opening_proposals[10] = False
    monkeypatch.setattr(worker, "ask", lambda _: analysis)
    scale = dict(x1=50, y1=50, x2=350, y2=50, known_dimension_m=6)
    before = upload(scale).json()
    assert len(before["plan"]["openings"]) == 3 and 10 in before["review"]["targets"]
    edit = dict(action="confirm", kind="window", target=10)
    draft = dict(evidence_key=before["review"]["evidence_key"], edits=[edit])
    accepted = upload(dict(scale, corrections=json.dumps(draft))).json()
    assert accepted["review"]["state"] == "assisted" and len(accepted["plan"]["openings"]) == 4
    analysis.opening_proposals[10] = True
    automatic = upload(scale).json()
    assert automatic["review"]["accepted_proposals"] == [10]
    assert len(automatic["plan"]["openings"]) == 4
    draft = dict(evidence_key=automatic["review"]["evidence_key"], edits=[dict(edit, action="remove")])
    assert len(upload(dict(scale, corrections=json.dumps(draft))).json()["plan"]["openings"]) == 3
    analysis.detections.append(analysis.detections[-1])
    analysis.opening_proposals[11] = True
    assert len(upload(scale).json()["plan"]["openings"]) == 4


def test_blank_analysis_is_unsupported_even_without_metric_scale(monkeypatch, analysis):
    monkeypatch.setattr(worker, "ask", lambda _: analysis.model_copy(update={"detections":[]}))
    payload = upload().json()
    assert payload["review"]["state"] == "unsupported" and "plan" not in payload
    draft = dict(evidence_key=payload["review"]["evidence_key"], edits=[
        dict(action="add", kind="room", corners=[[10,10],[80,80]])])
    assert upload(dict(corrections=json.dumps(draft))).status_code == 422


def test_fragmented_draft_can_be_repaired_without_bypassing_export(monkeypatch, analysis):
    analysis.detections.extend(rectangle("door", 110, 100, 130, 110) for _ in range(35))
    monkeypatch.setattr(worker, "ask", lambda _: analysis)
    scale = dict(x1=50, y1=50, x2=350, y2=50, known_dimension_m=6)
    initial = upload(scale).json()
    review = initial["review"]
    assert review["state"] == "correction_required"
    assert len(review["targets"]) == 35 and len(review["geometry"]["openings"]) == 3
    assert "plan" not in initial
    changes = dict(evidence_key=review["evidence_key"], edits=[
        dict(action="remove", kind="door", target=i) for i in range(10, 45)])
    draft = deepcopy(changes)
    draft["edits"].extend(dict(action="remove", kind="room", target=i) for i in (5, 6))
    partial = upload(dict(scale, corrections=json.dumps(draft))).json()
    assert "plan" not in partial
    assert partial["review"]["state"] == "correction_required"
    assert partial["review"]["edits"] == draft["edits"]
    assert not partial["review"]["geometry"]["rooms"]
    assert partial["analysis"]["detections"] == initial["analysis"]["detections"]
    assert "plan" not in upload(dict(corrections=json.dumps(changes))).json()
    fixed = upload(dict(scale, corrections=json.dumps(changes))).json()
    assert fixed["review"]["state"] == "assisted"
    assert len(fixed["plan"]["openings"]) == 3


def test_usable_walls_allow_a_missing_room_to_be_drawn(monkeypatch, analysis):
    analysis.detections = [d for d in analysis.detections if d.kind != "room"]
    monkeypatch.setattr(worker, "ask", lambda _: analysis)
    preview = upload().json()
    assert preview["review"]["state"] == "correction_required"
    assert preview["review"]["geometry"]["walls"]
    assert "plan" not in preview


def test_non_orthogonal_source_is_rejected(monkeypatch, analysis):
    for item in analysis.detections:
        if item.kind == "wall":
            item.points = [(10,10), (20,10), (110,100), (100,100)]
    monkeypatch.setattr(worker, "ask", lambda _: analysis)
    assert upload().json()["review"]["state"] == "unsupported"


def test_room_fit_retains_observations_and_rejects_irregular_room(analysis, reference):
    analysis.detections[5].points = [(55,55),(195,55),(195,115),(115,115),(115,245),(55,245)]
    with pytest.raises(Preview) as info:
        convert(analysis, reference)
    assert info.value.status == "unsupported_geometry"
    assert any(d.code == "irregular_room" for d in info.value.analysis.diagnostics)
    assert info.value.analysis.detections[5].points == analysis.detections[5].points


def test_missing_reference_and_open_envelope(analysis, reference):
    with pytest.raises(Preview, match="calibration_required"):
        convert(analysis, None)
    analysis.detections.pop(0)
    with pytest.raises(Preview) as info:
        convert(analysis, reference)
    assert any(d.code == "unsupported_envelope" for d in info.value.analysis.diagnostics)


@pytest.mark.parametrize("start,end", [((10,10),(10,10)), ((-1,50),(25,20)), ((50,50),(401,250))])
def test_calibration_rejections(analysis, start, end):
    with pytest.raises(Preview, match="invalid_calibration"):
        convert(analysis, Reference(start=start, end=end, distance_m=1))


def test_band_thickness_merge_and_intersection():
    first = get_axis(polygon(rectangle("wall", 0,45,49,55)))
    duplicate = get_axis(polygon(rectangle("wall", 1,46,40,56)))
    next_axis = get_axis(polygon(rectangle("wall", 53,45,100,55)))
    assert first.thickness == 10
    merged = merge_axes([first, duplicate, next_axis], [], [(51,50)])
    assert [(w.lo,w.hi) for w in merged] == [(0,100)]
    stem = Axis(False, 50, 0, 46, 10)
    join_axes([*merged, stem])
    assert stem.hi == 50
    through = Axis(False, 55, 0, 90, 10)
    join_axes([*merged, through])
    assert through.hi == 90
    separate = merge_axes([Axis(True, 40, 0, 20, 10), Axis(True, 40, 30, 50, 10)], [], [])
    assert len(separate) == 2


def test_ambiguous_or_overlapping_openings_are_diagnostics(analysis):
    opening = polygon(rectangle("door", 70, 45, 120, 55))
    walls = [Axis(True, 50, 0, 150, 10), Axis(True, 51, 0, 150, 10)]
    assert opening_candidate(opening, walls) is None
    analysis.detections.append(deepcopy(analysis.detections[-1]))
    assert any(d.code == "overlapping_openings" for d in reconstruct(analysis).diagnostics)


def test_window_does_not_make_room_reachable(analysis, reference):
    analysis.detections[-2].kind = "window"
    _, warnings = convert(analysis, reference)
    assert any("Accès" in warning and "room-2" in warning for warning in warnings)


def upload(form=None):
    return client.post("/api/plan/import", data=form,
                       files={"image": ("plan.png", b"fixture", "image/png")})


def test_api_preview_then_calibrated_plan(monkeypatch, analysis):
    monkeypatch.setattr(worker, "ask", lambda data: analysis)
    preview = upload().json()
    assert preview["status"] == "calibration_required"
    assert "plan" not in preview and len(preview["analysis"]["detections"]) == 10
    form = {"x1":"50", "y1":"50", "x2":"350", "y2":"50", "known_dimension_m":"6"}
    response = upload(form)
    assert response.status_code == 200
    assert response.json()["plan"]["import_metadata"]["scale_status"] == "calibrated"
    assert len(response.json()["warnings"]) == 2
    del form["y2"]
    assert upload(form).status_code == 422


def test_api_invalid_image_and_unavailable_worker(monkeypatch):
    for code, status in (("invalid_image", 422), ("inference_unavailable", 503)):
        def fail(_):
            raise WorkerError(code, "diagnostic")
        monkeypatch.setattr(worker, "ask", fail)
        response = upload()
        assert response.status_code == status
        assert response.json()["error"]["code"] == code


def test_trace_mode_builds_calibrated_plan_from_empty_draft(monkeypatch, analysis):
    from common.schema import Plan

    source = analysis.model_copy(update={"model_revision": "trace", "checkpoint_sha256": None,
                                         "detections": [], "junctions": []})
    monkeypatch.setattr(worker, "ask", lambda image, mode: source)
    preview = upload({"mode": "trace"}).json()
    assert preview["review"]["state"] == "correction_required"
    assert preview["review"]["geometry"]["walls"] == []
    form = {"mode": "trace", "x1": "50", "y1": "50", "x2": "350", "y2": "50", "known_dimension_m": "6"}
    edits = []
    for item in analysis.detections:
        if item.kind != "room":
            edits.append({"action": "add", "kind": item.kind, "corners": [item.points[0], item.points[2]]})
    def save_edits(items):
        return upload({**form, "corrections": json.dumps({
            "evidence_key": preview["review"]["evidence_key"], "edits": items})}).json()

    assert "plan" not in save_edits(edits[:4])
    response = save_edits(edits)
    assert response["review"]["state"] == "assisted"
    plan = Plan.model_validate(response["plan"])
    assert len(plan.rooms) == 2
    assert len(plan.openings) == 3
    assert plan.import_metadata.meters_per_pixel == pytest.approx(.02)
    assert validate_geometry(plan, completed=True).errors == []


def test_transform_with_padding():
    t = RasterTransform(width=200, height=100, resized_width=100, resized_height=50,
                        input_width=128, input_height=64, pad_left=8, pad_top=4)
    assert t.restore(58, 29) == (100, 50)


def test_merged_semantic_polygon_is_split_by_observed_partition(analysis, reference):
    analysis.detections[5:7] = [rectangle("room", 50, 50, 350, 250, "other")]
    plan, _ = convert(analysis, reference)
    assert len(plan.rooms) == 2
    assert len(plan.openings) == 3


def test_evaluation_reports_detection_and_room_confusion(analysis):
    from plan_import.evaluate import Truth, score

    truth = [item.model_copy() for item in analysis.detections]
    truth[5].label = "other"
    result = score(analysis, Truth(image_sha256=analysis.image_sha256, detections=truth), .5)
    assert result["counts"]["window"]["matched"] == 1
    assert result["counts"]["wall"]["boundary_error_px"] == [0] * 5
    assert result["room_type_accuracy"] == .5
    assert result["room_type_f1"]["bedroom"] == 1
