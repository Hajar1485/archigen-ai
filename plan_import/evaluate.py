"""Score reviewed pixel annotations and optional independent metric references."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from pydantic import Field
from scipy.optimize import linear_sum_assignment
from shapely.ops import unary_union

from common.geometry_validation import validate_geometry
from common.schema import Plan

from .analysis import Detection, ImageAnalysis, Record
from .calibration import Reference
from .conversion import Preview, convert
from .topology import polygon

CLASSES = ("room", "wall", "door", "window", "outside")


class Example(Record):
    analysis: Path
    truth: Path
    calibration: Reference | None = None
    # Independent reference in the same metric coordinate frame, keyed by stable IDs.
    metric_truth: Path | None = None
    # Recorded by an independent browser run, when available.
    viewer_ready: bool | None = None


class Truth(Record):
    image_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    detections: list[Detection]


def ratio(a, b):
    return a / b if b else None


def match(actual, expected, threshold):
    if not actual or not expected:
        return []
    overlaps = [[ratio(p.intersection(t).area, p.union(t).area) or 0 for t in expected] for p in actual]
    # Cardinality first, summed IoU second, with one-to-one assignments.
    bonus = 1 + min(len(actual), len(expected))
    values = [[(bonus + value) if value >= threshold else 0 for value in row] for row in overlaps]
    rows, columns = linear_sum_assignment(values, maximize=True)
    return [(int(i), int(j)) for i, j in zip(rows, columns) if overlaps[i][j] >= threshold]


def score(analysis, truth, threshold):
    if analysis.image_sha256 != truth.image_sha256:
        raise ValueError("Les annotations ne correspondent pas à l'image analysée.")
    results = {}
    correct, confusion = 0, Counter()
    for kind in CLASSES:
        a = [d for d in analysis.detections if d.kind == kind]
        b = [d for d in truth.detections if d.kind == kind]
        pa, pb = [polygon(d) for d in a], [polygon(d) for d in b]
        ap, bp = unary_union(pa), unary_union(pb)
        intersection = ap.intersection(bp).area
        pairs = match(pa, pb, threshold)
        results[kind] = {
            "intersection_px2": intersection, "union_px2": ap.union(bp).area,
            "area_sum_px2": ap.area + bp.area, "matched": len(pairs),
            "predicted": len(a), "reference": len(b),
            "boundary_error_px": [pa[i].boundary.hausdorff_distance(pb[j].boundary) for i, j in pairs],
        }
        if kind == "room":
            for i, j in pairs:
                confusion[b[j].label, a[i].label] += 1
                correct += int(a[i].label == b[j].label)
    taxonomy = sorted({label for pair in confusion for label in pair})
    room_f1 = {}
    for label in taxonomy:
        actual = sum(count for (_, p), count in confusion.items() if p == label)
        expected = sum(count for (t, _), count in confusion.items() if t == label)
        room_f1[label] = ratio(2 * confusion[label, label], actual + expected)
    return {"counts": results, "room_type_accuracy": ratio(correct, sum(confusion.values())),
            "room_type_f1": room_f1,
            "room_confusion": [{"truth": t, "prediction": p, "count": n} for (t, p), n in confusion.items()]}


def metric_errors(plan, truth):
    """Paired errors only. A benchmark owner supplies reviewed ID correspondence."""
    from math import dist

    output = {}
    by_room = {r.id: r for r in truth.rooms}
    by_wall = {w.id: w for w in truth.walls}
    by_opening = {b.id: b for b in truth.openings}
    output["room_area_absolute_error_m2"] = {
        r.id: abs(r.w * r.h - by_room[r.id].w * by_room[r.id].h) for r in plan.rooms if r.id in by_room
    }
    output["wall_endpoint_mean_error_m"] = {}
    for w in plan.walls:
        other = by_wall.get(w.id)
        if other:
            p, q = (w.x1, w.y1), (w.x2, w.y2)
            a, b = (other.x1, other.y1), (other.x2, other.y2)
            output["wall_endpoint_mean_error_m"][w.id] = min(dist(p, a) + dist(q, b),
                                                              dist(p, b) + dist(q, a)) / 2
    output["opening_width_absolute_error_m"] = {
        b.id: abs(b.width - by_opening[b.id].width) for b in plan.openings if b.id in by_opening
    }
    return output


def evaluate(examples, root, threshold):
    records = []
    for data in examples:
        row = Example.model_validate(data)
        analysis = ImageAnalysis.model_validate_json((root / row.analysis).read_bytes())
        truth = Truth.model_validate_json((root / row.truth).read_bytes())
        result = score(analysis, truth, threshold)
        result.update(analysis=str(row.analysis), inference_seconds=analysis.inference_seconds,
                      postprocess_seconds=analysis.postprocess_seconds,
                      peak_working_set_mib=analysis.peak_working_set_mib, viewer_ready=row.viewer_ready)
        result["completed_valid"] = None
        if row.calibration:
            try:
                plan, warnings = convert(analysis, row.calibration)
                result["completed_valid"] = not validate_geometry(plan, completed=True).errors
                result["warnings"] = warnings
                if row.metric_truth:
                    reference = Plan.model_validate_json((root / row.metric_truth).read_bytes())
                    result["metric_errors"] = metric_errors(plan, reference)
            except Preview as exc:
                result["completed_valid"] = False
                result["diagnostics"] = [d.model_dump() for d in exc.analysis.diagnostics]
        records.append(result)

    summary = {}
    for kind in CLASSES:
        counts = [row["counts"][kind] for row in records]
        total = {field: sum(item[field] for item in counts)
                 for field in ("intersection_px2", "union_px2", "area_sum_px2", "matched", "predicted", "reference")}
        summary[kind] = {**total, "iou": ratio(total["intersection_px2"], total["union_px2"]),
                         "dice": ratio(2*total["intersection_px2"], total["area_sum_px2"]),
                         "precision": ratio(total["matched"], total["predicted"]),
                         "recall": ratio(total["matched"], total["reference"]),
                         "f1": ratio(2*total["matched"], total["predicted"]+total["reference"])}
    ious = [value["iou"] for value in summary.values() if value["iou"] is not None]
    valid = [row["completed_valid"] for row in records if row["completed_valid"] is not None]
    ready = [row["viewer_ready"] for row in records if row["viewer_ready"] is not None]
    return {"threshold": threshold, "per_class": summary, "miou": ratio(sum(ious), len(ious)),
            "completed_rate": ratio(sum(valid), len(valid)), "completed_n": len(valid),
            "viewer_ready_rate": ratio(sum(ready), len(ready)), "viewer_n": len(ready), "plans": records}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--iou", type=float, default=.5)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not 0 < args.iou <= 1:
        parser.error("--iou doit être dans ]0, 1]")
    examples = json.loads(args.manifest.read_bytes())
    result = evaluate(examples, args.manifest.parent, args.iou)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
