"""Scoring checks use artificial labels and never need the official dataset."""
import numpy as np
import pytest

from plan_import.analysis import Junction, RasterTransform
from plan_import.benchmark import (confusion, interior_region_macros, junction_counts, labels_in_raster,
                                   read_splits, segmentation_rates, summarize)
from plan_import.inference import ROOMS


def test_padding_is_excluded_and_mask_scores_keep_the_truth_denominator():
    pytest.importorskip("PIL.Image")
    transform = RasterTransform(width=4, height=2, resized_width=2, resized_height=1,
                                pad_left=1, pad_top=1, input_width=4, input_height=3)
    raw = np.zeros((2, 3, 4))
    raw[1, 1, 2] = 1
    restored = labels_in_raster(raw, transform)
    np.testing.assert_array_equal(restored, [[0, 0, 1, 1], [0, 0, 1, 1]])
    expected = np.array([[0, 0, 1, 0], [0, 0, 1, 0]])
    scores = segmentation_rates(confusion(restored, expected, 2), ["background", "wall"])
    assert scores["classes"]["wall"]["iou"] == .5
    assert scores["classes"]["wall"]["dice"] == pytest.approx(2/3)


def test_junctions_match_once_and_require_the_correct_channel():
    predicted = [Junction(point=(10, 10), channel=1, score=.8),
                 Junction(point=(11, 10), channel=1, score=.7),
                 Junction(point=(20, 20), channel=2, score=.9)]
    counts = junction_counts(predicted, {1: [(10, 10), (20, 20)]})
    assert counts[1] == [1, 2, 2]
    assert counts[2] == [0, 1, 0]


def test_interior_region_macro_excludes_nonrooms_and_classes_absent_from_truth():
    matrix = np.zeros((len(ROOMS), len(ROOMS)), dtype=int)
    background, wall, kitchen, living, garage = (ROOMS.index(name) for name in
                                               ("background", "wall", "kitchen", "living", "garage"))
    matrix[background, background] = 100
    matrix[wall, wall] = 20
    matrix[kitchen, kitchen] = 8
    matrix[kitchen, garage] = 2
    matrix[living, background] = 2
    metrics = interior_region_macros(segmentation_rates(matrix, ROOMS)["classes"])
    assert metrics["classes"] == ["kitchen", "living"]
    assert metrics["iou"] == .4
    assert metrics["f1"] == pytest.approx(4/9)


def test_official_split_order_and_leakage_checks(tmp_path):
    for name, count in (("train", 4200), ("val", 400), ("test", 400)):
        (tmp_path / (name + ".txt")).write_text("".join(f"/{name}/{i}/\n" for i in range(count)))
    splits = read_splits(tmp_path)
    assert splits["val"][:2] == ["val/0", "val/1"]
    with (tmp_path / "test.txt").open("a") as f:
        f.write("/val/0/\n")
    with pytest.raises(ValueError, match="Duplicate"):
        read_splits(tmp_path)


def test_failed_processing_counts_as_a_failed_calibrated_attempt():
    detection = {"matched": 1, "predicted": 1, "reference": 1}
    architecture = {kind: detection for kind in ("wall", "room", "door", "window")}
    architecture.update(consistent=True, canonical_valid=True, viewer_ready=None, room_iou=[.8],
                        attachment={"correct": 1, "reference_parent_known": 1})
    result = summarize([{"architecture": architecture, "calibration_supplied": True},
                        {"failure_stage": "polygon_extraction", "calibration_supplied": True},
                        {"failure_stage": "annotations", "calibration_supplied": False}])
    assert result["canonical_rate"] == .5
    assert result["viewer_ready_rate"] is None
    assert result["consistent_rate"] == pytest.approx(1/3)
    assert result["attachment_accuracy"] == 1
