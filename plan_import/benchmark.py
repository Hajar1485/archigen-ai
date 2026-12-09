"""Run the two-stage CubiCasa5K benchmark without training or invented calibration."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
from statistics import mean, median
import subprocess
from time import perf_counter
from xml.dom import minidom

import numpy as np
from scipy.optimize import linear_sum_assignment
from shapely.geometry import Polygon, box

from common.schema import Plan

from .analysis import Detection, ImageAnalysis, OFFICIAL_SHA256, Record, WALL_JUNCTION_ARMS
from .calibration import Reference
from .conversion import Preview, convert
from .evaluate import CLASSES, Truth, match, metric_errors, ratio, score
from .inference import REVISION, ROOMS, _peak_memory, decode, find_junctions, fixed_resolution, load_model, predict, upstream_source
from .prediction_cache import cached_predict
from .selection import RESOLUTIONS, select_analysis
from .topology import polygon, reconstruct

SPLITS = {"train": 4200, "val": 400, "test": 400}
ICONS = ("empty", "window", "door", "closet", "electrical_appliance", "toilet", "sink",
         "sauna_bench", "fireplace", "bathtub", "chimney")
THRESHOLD = .5
JUNCTION_RADIUS = 5.0  # pixels at the comparison raster's actual size


class Review(Record):
    compatible: bool | None = None
    reason: str = ""
    calibration: Reference | None = None
    metric_truth: Path | None = None
    viewer_ready: bool | None = None


@dataclass
class Annotation:
    truth: Truth
    regions: np.ndarray
    icons: np.ndarray
    junctions: dict
    opening_parents: dict[int, int]
    scope_candidate: bool | None


def read_splits(root):
    splits = {}
    assigned = set()
    for split, size in SPLITS.items():
        entries = []
        for line in (root / f"{split}.txt").read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            relative = PurePosixPath(line.strip().strip("/"))
            if not relative.parts or ".." in relative.parts or "\\" in str(relative) or ":" in str(relative):
                raise ValueError(f"Invalid official split entry: {line!r}")
            name = relative.as_posix()
            if name in assigned:
                raise ValueError(f"Duplicate split membership: {name}")
            assigned.add(name)
            entries.append(name)
        if len(entries) != size:
            raise ValueError(f"Expected {size} entries in official {split}.txt, found {len(entries)}")
        splits[split] = entries
    return splits


def read_annotation(folder, transform, fingerprint):
    # Uses the upstream rasterization and junction labels on F1_scaled.png.
    # Loading the model first verifies the source revision and exposes floortrans.
    from floortrans.loaders.house import House, rooms_selected
    from floortrans.loaders.svg_utils import get_points

    xml = folder / "model.svg"
    if transform.exif_orientation != 1:
        raise ValueError("The official annotations expect an unrotated F1_scaled.png")
    house = House(str(xml), transform.height, transform.width)
    detections, wall_index, parent_nodes = [], {}, {}
    groups = minidom.parse(str(xml)).getElementsByTagName("g")
    usable_domain = box(0, 0, transform.width, transform.height)
    ignored_geometry = False
    for group in groups:
        tag = group.getAttribute("id")
        classes = group.getAttribute("class").split()
        if tag in ("Wall", "Door", "Window"):
            label = kind = tag.lower()
        elif "Railing" in classes and any(child.nodeName == "polygon" for child in group.childNodes):
            label = kind = "railing"
        elif "Space" in classes:
            index = classes.index("Space") + 1
            class_id = rooms_selected.get(classes[index], 11) if index < len(classes) else 11
            label = ROOMS[class_id]
            kind = "outside" if label == "outdoor" else "room"
        else:
            continue
        # Upstream rasterization treats SVG vertices as pixel indices.
        x, y = get_points(group)
        shape = Polygon(zip(x + .5, y + .5))
        if not shape.is_valid:
            shape = shape.buffer(0)
        shape = shape.intersection(usable_domain)
        if shape.geom_type != "Polygon" or shape.is_empty or shape.area <= 0:
            ignored_geometry = True
            continue
        index = len(detections)
        detections.append(Detection(kind=kind, label=label, score=1., points=list(shape.exterior.coords)[:-1],
                                    holes=[list(r.coords)[:-1] for r in shape.interiors]))
        if kind == "wall":
            wall_index[id(group)] = index
        if kind in ("door", "window"):
            ancestor = group.parentNode
            while ancestor is not None and ancestor.nodeType == ancestor.ELEMENT_NODE:
                if ancestor.getAttribute("id") == "Wall":
                    parent_nodes[index] = id(ancestor)
                    break
                ancestor = ancestor.parentNode
    parents = {i: wall_index[parent] for i, parent in parent_nodes.items() if parent in wall_index}
    rooms = [polygon(d) for d in detections if d.kind == "room"]
    walls = [polygon(d) for d in detections if d.kind == "wall"]
    # Candidate for review only. Bounding boxes do not establish a single apartment or storey.
    proxy = None if ignored_geometry else bool(
        rooms and walls and not (folder / "F2_scaled.png").exists()
        and all(p.area / box(*p.bounds).area >= .92 for p in rooms)
        and all(p.area / box(*p.bounds).area >= .90 for p in walls)
    )
    junctions = {int(channel): [(x+.5, y+.5) for x, y in points]
                 for channel, points in house.get_heatmap_dict().items()}
    return Annotation(Truth(image_sha256=fingerprint, detections=detections), house.walls, house.icons,
                      junctions, parents, proxy)


def labels_in_raster(scores, t):
    from PIL import Image

    content = scores[:, t.pad_top:t.pad_top+t.resized_height, t.pad_left:t.pad_left+t.resized_width]
    labels = content.argmax(axis=0).astype(np.uint8)
    return np.asarray(Image.fromarray(labels).resize((t.width, t.height), Image.Resampling.NEAREST))


def confusion(actual, expected, classes):
    if actual.shape != expected.shape or expected.max() >= classes or expected.min() < 0:
        raise ValueError("Annotation raster or classes differ from the model convention")
    encoded = expected.astype(np.int64) * classes + actual
    return np.bincount(encoded.ravel(), minlength=classes**2).reshape(classes, classes)


def junction_counts(predicted, truth, radius=JUNCTION_RADIUS):
    rows = []
    for channel in range(21):
        actual = np.array([j.point for j in predicted if j.channel == channel]).reshape(-1, 2)
        expected = np.array(truth.get(channel, [])).reshape(-1, 2)
        true_positives = 0
        if len(actual) and len(expected):
            distances = np.linalg.norm(actual[:, None, :] - expected[None, :, :], axis=-1)
            r, c = linear_sum_assignment(distances <= radius, maximize=True)
            true_positives = int((distances[r, c] <= radius).sum())
        rows.append([true_positives, len(actual), len(expected)])
    return rows


def detection_rates(matched, predicted, reference):
    return {"matched": matched, "predicted": predicted, "reference": reference,
            "precision": ratio(matched, predicted), "recall": ratio(matched, reference),
            "f1": ratio(2*matched, predicted+reference)}


def segmentation_rates(matrix, labels):
    result = {}
    for index, label in enumerate(labels):
        tp = int(matrix[index, index])
        predicted, reference = int(matrix[:, index].sum()), int(matrix[index, :].sum())
        result[label] = {**detection_rates(tp, predicted, reference),
                         "iou": ratio(tp, predicted+reference-tp),
                         "dice": ratio(2*tp, predicted+reference)}
    ious = [row["iou"] for row in result.values() if row["iou"] is not None]
    return {"classes": result, "miou": ratio(sum(ious), len(ious))}


def interior_region_macros(classes):
    represented = [name for name in ROOMS
                   if name not in {"background", "outdoor", "wall", "railing"}
                   and classes[name]["reference"] > 0]
    return {"classes": represented,
            "iou": mean(classes[name]["iou"] for name in represented) if represented else None,
            "f1": mean(classes[name]["f1"] for name in represented) if represented else None}


def axis_shape(wall, lo, hi):
    x1, y1 = wall.point(lo)
    x2, y2 = wall.point(hi)
    dx, dy = (0, wall.thickness / 2) if wall.horizontal else (wall.thickness / 2, 0)
    return box(x1-dx, y1-dy, x2+dx, y2+dy)


def wall_junction_support(walls, junctions):
    """Count actual orthogonal joins backed by a directional junction peak."""
    nodes = {}
    horizontal = [wall for wall in walls if wall.horizontal]
    vertical = [wall for wall in walls if not wall.horizontal]
    for h in horizontal:
        for v in vertical:
            if not (h.lo <= v.line <= h.hi and v.lo <= h.line <= v.hi):
                continue
            direction, width = nodes.setdefault((v.line, h.line), (set(), min(h.thickness, v.thickness)))
            for arm, length in enumerate((h.line-v.lo, h.hi-v.line, v.hi-h.line, v.line-h.lo)):
                if length >= width/2:
                    direction.add(arm)
    marks = [(mark.point, WALL_JUNCTION_ARMS[mark.channel]) for mark in junctions
             if mark.channel < len(WALL_JUNCTION_ARMS) and mark.score >= .35]
    eligible = [(x, y, arms, width) for (x, y), (arms, width) in nodes.items()
                if (arms & {0, 2}) and (arms & {1, 3})]
    supported = sum(any(arms.issubset(observed) and max(abs(x-px), abs(y-py)) <= width
                        for (px, py), observed in marks) for x, y, arms, width in eligible)
    return {"supported": supported, "joins": len(eligible)}


def topology_score(analysis, annotation, review, *, plan_path=None, resolver=reconstruct):
    start = perf_counter()
    topology = resolver(analysis)
    walls = [axis_shape(w, w.lo, w.hi) for w in topology.walls]
    rooms = [box(*r.bounds) for r in topology.rooms]
    openings = [(b.kind, b.wall, axis_shape(topology.walls[b.wall],
                 topology.walls[b.wall].lo+b.offset, topology.walls[b.wall].lo+b.offset+b.width))
                for b in topology.bays]
    actual = {"wall": walls, "room": rooms}
    actual.update({kind: [shape for k, _, shape in openings if k == kind] for kind in ("door", "window")})
    result = {"diagnostics": [d.model_dump() for d in topology.diagnostics],
              "seconds": perf_counter() - start,
              "consistent": not any(d.severity == "error" for d in topology.diagnostics),
              "canonical_valid": None, "viewer_ready": review.viewer_ready}
    result["wall_junctions"] = wall_junction_support(topology.walls, analysis.junctions)
    matches = {}
    for kind, shapes in actual.items():
        expected = [(i, polygon(d)) for i, d in enumerate(annotation.truth.detections) if d.kind == kind]
        pairs = match(shapes, [shape for _, shape in expected], THRESHOLD)
        matches[kind] = [(i, expected[j][0]) for i, j in pairs]
        result[kind] = detection_rates(len(pairs), len(shapes), len(expected))
        if kind == "room":
            result["room_iou"] = [shapes[i].intersection(expected[j][1]).area /
                                  shapes[i].union(expected[j][1]).area for i, j in pairs]
    ref_walls = dict(matches["wall"])
    correct = comparable = 0
    for kind in ("door", "window"):
        actual_parents = [wall for k, wall, _ in openings if k == kind]
        for index, reference in matches[kind]:
            if reference in annotation.opening_parents:
                comparable += 1
                correct += ref_walls.get(actual_parents[index]) == annotation.opening_parents[reference]
    result["attachment"] = {"correct": correct, "reference_parent_known": comparable,
                            "accuracy": ratio(correct, comparable)}
    if review.calibration:
        try:
            plan, warnings = convert(analysis, review.calibration, topology=topology)
        except Preview as exc:
            result.update(canonical_valid=False, failure_stage=(
                "calibration" if exc.status == "invalid_calibration" else
                "topology" if not result["consistent"] else "contract"))
            result["diagnostics"] = [d.model_dump() for d in exc.analysis.diagnostics]
        else:
            result.update(canonical_valid=True, warnings=warnings)
            if plan_path is not None:
                plan_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
                result["canonical_artifact"] = plan_path.name
            if review.metric_truth:
                truth = Plan.model_validate_json(review.metric_truth.read_bytes())
                result["metric_errors"] = metric_errors(plan, truth)
    return result


def summarize(rows):
    network = [row["network"] for row in rows if "network" in row]
    polygons = [row["polygons"]["counts"] for row in rows if "polygons" in row]
    architecture = [row["architecture"] for row in rows if "architecture" in row]
    calibrated_attempts = [row for row in rows if row["calibration_supplied"]]
    canonical = [row.get("architecture", {}).get("canonical_valid") is True for row in calibrated_attempts]
    viewer = [row["viewer_ready"] for row in architecture if row["viewer_ready"] is not None]
    counts = np.array([n["junctions"] for n in network], dtype=int).sum(axis=0) if network else None
    attached = sum(x["attachment"]["correct"] for x in architecture)
    comparable = sum(x["attachment"]["reference_parent_known"] for x in architecture)
    graph = {key: sum(row.get("wall_junctions", {}).get(key, 0) for row in architecture)
             for key in ("supported", "joins")}
    isolated = sum(item["code"] == "unconnected_wall" and item["severity"] == "error"
                   for row in architecture for item in row.get("diagnostics", []))
    regions = segmentation_rates(np.sum([n["regions"] for n in network], axis=0), ROOMS) if network else None

    def median_or_none(values):
        values = [value for value in values if value is not None]
        return median(values) if values else None

    def aggregate(samples, kind):
        fields = ("matched", "predicted", "reference")
        return detection_rates(*(sum(record[kind][field] for record in samples) for field in fields))

    return {"sample_n": len(rows), "network_n": len(network), "polygon_n": len(polygons),
            "architecture_n": len(architecture),
            "network": {"regions": regions, "interior_regions": interior_region_macros(regions["classes"]),
                        "icons": segmentation_rates(np.sum([n["icons"] for n in network], axis=0), ICONS),
                        "junctions": detection_rates(*map(int, counts.sum(axis=0))),
                        "junctions_by_channel": [detection_rates(*map(int, channel)) for channel in counts]}
                       if network else None,
            "polygon_detection": {kind: aggregate(polygons, kind) for kind in CLASSES},
            "architecture": {kind: aggregate(architecture, kind) for kind in ("wall", "room", "door", "window")},
            "room_fit_mean_iou": ratio(sum(sum(x["room_iou"]) for x in architecture),
                                      sum(len(x["room_iou"]) for x in architecture)),
            "attachment_accuracy": ratio(attached, comparable),
            "attachment": {"correct": attached, "reference_parent_known": comparable},
            "wall_graph": {"isolated_fragments": isolated, "directional_junctions": graph},
            "runtime_seconds_median": {
                "network": median_or_none([n["seconds"] for n in network]),
                "inference_attempts": median_or_none([row.get("inference_seconds") for row in rows]),
                "polygons": median_or_none([row.get("polygon_seconds") for row in rows]),
                "topology": median_or_none([row.get("seconds") for row in architecture]),
            },
            "resolution_choices": dict(Counter(str(row["selected_resolution"]) for row in rows
                                               if row.get("selected_resolution") is not None)),
            "consistent_rate": ratio(sum(row["consistent"] for row in architecture), len(rows))
                               if architecture else None,
            "canonical_n": len(canonical), "canonical_rate": ratio(sum(canonical), len(canonical)),
            "viewer_n": len(viewer), "viewer_ready_rate": ratio(sum(viewer), len(viewer)),
            "failures": dict(Counter(row["failure_stage"] for row in rows if row.get("failure_stage")))}


def save_overlay(path, image_path, analysis):
    from PIL import Image, ImageDraw, ImageOps

    with Image.open(image_path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.thumbnail((1000, 1000))
    sx, sy = image.width / analysis.transform.width, image.height / analysis.transform.height
    draw = ImageDraw.Draw(image, "RGBA")
    colors = {"wall": (39, 71, 150, 115), "room": (21, 171, 119, 75),
              "door": (237, 113, 10, 125), "window": (19, 176, 226, 125)}
    for candidate in analysis.detections:
        draw.polygon([(x*sx, y*sy) for x, y in candidate.points],
                     fill=colors.get(candidate.kind, (160, 160, 160, 55)))
    image.save(path)


def save_topology_overlay(path, image_path, analysis, topology):
    from PIL import Image, ImageDraw, ImageOps

    with Image.open(image_path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.thumbnail((1200, 1200))
    sx, sy = image.width / analysis.transform.width, image.height / analysis.transform.height
    draw = ImageDraw.Draw(image, "RGBA")

    def at(point):
        return point[0] * sx, point[1] * sy

    for room in topology.rooms:
        x0, y0, x1, y1 = room.bounds
        draw.rectangle([at((x0, y0)), at((x1, y1))], fill=(20, 171, 119, 48), outline=(20, 135, 103, 220))
        draw.text(at((x0 + 2, y0 + 2)), room.id, fill=(0, 89, 63, 255))
    for wall in topology.walls:
        color = (30, 48, 128, 230) if wall.exterior or wall.rooms else (218, 34, 56, 230)
        draw.line([at(wall.point(wall.lo)), at(wall.point(wall.hi))], fill=color, width=3)
    for bay in topology.bays:
        wall = topology.walls[bay.wall]
        start = wall.lo + bay.offset
        color = (231, 105, 10, 245) if bay.kind == "door" else (12, 144, 228, 245)
        draw.line([at(wall.point(start)), at(wall.point(start + bay.width))], fill=color, width=6)
    image.save(path)


def load_replay(path, digest):
    analysis = ImageAnalysis.model_validate_json(path.read_bytes())
    expected = os.environ.get("ARCHIGEN_CV_SHA256", OFFICIAL_SHA256).lower()
    if (analysis.image_sha256 != digest or analysis.model_revision != REVISION
            or analysis.checkpoint_sha256 != expected):
        raise ValueError("Saved analysis provenance does not match the raster/model")
    return analysis


def run(folder, names, reviews, output, artifact_limit, evaluation, *, replay=None, adaptive_replay=None,
        cache=None, recover_wall_strips=False):
    rows = []
    artifacts = 0
    for index, name in enumerate(names, 1):
        image_path = folder / name / "F1_scaled.png"
        review = reviews.get(name, Review())
        record = {"sample": name, "compatible": review.compatible, "scope_reason": review.reason,
                  "calibration_supplied": review.calibration is not None and evaluation != "network"}
        stage = "inference"
        analysis = None
        try:
            data = image_path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if adaptive_replay is not None:
                analysis = select_analysis((size, load_replay(cases[name], digest))
                                           for size, cases in adaptive_replay.items())
                transform = analysis.transform
                record.update(selected_resolution=analysis.selected_resolution,
                              attempted_resolutions=analysis.attempted_resolutions,
                              inference_seconds=analysis.inference_seconds)
            elif replay is None:
                if cache is None:
                    prediction = predict(data)
                else:
                    _, _, checkpoint, device = load_model()
                    prediction, record["cache_hit"] = cached_predict(cache, data, checkpoint, device)
                junctions = find_junctions(prediction)
                transform = prediction.transform
            else:
                analysis = load_replay(replay[name], digest)
                transform = analysis.transform
            stage = "annotations"
            annotation = read_annotation(image_path.parent, transform, digest)
            record["scope_candidate"] = annotation.scope_candidate
            record["annotated_rooms"] = sum(d.kind == "room" for d in annotation.truth.detections)
            if evaluation != "architecture":
                try:
                    record["network"] = {
                        "regions": confusion(labels_in_raster(prediction.regions, prediction.transform),
                                             annotation.regions, len(ROOMS)).tolist(),
                        "icons": confusion(labels_in_raster(prediction.icons, prediction.transform),
                                           annotation.icons, len(ICONS)).tolist(),
                        "junctions": junction_counts(junctions, annotation.junctions),
                        "seconds": prediction.seconds, "checkpoint_sha256": prediction.checkpoint_sha256,
                    }
                except ValueError as exc:
                    record.update(failure_stage="network_metrics", error=str(exc))
            if evaluation != "network":
                stage = "polygon_extraction"
                if analysis is None:
                    analysis = decode(data, prediction, junctions, recover_wall_strips=recover_wall_strips)
                record["polygon_seconds"] = analysis.postprocess_seconds
                record["inference_seconds"] = analysis.inference_seconds
                record["peak_working_set_mib"] = analysis.peak_working_set_mib
                record["polygons"] = score(analysis, annotation.truth, THRESHOLD)
                stage = "topology"
                architecture = topology_score(analysis, annotation, review,
                                              plan_path=output / f"plan-{index:04d}.json")
                record["architecture"] = architecture
                if architecture.get("failure_stage") or not architecture["consistent"]:
                    record["failure_stage"] = architecture.get("failure_stage", "topology")
                    if not any(d.kind in ("wall", "room") for d in analysis.detections):
                        record["failure_stage"] = "polygon_extraction"
        except (OSError, RuntimeError, ValueError, IndexError, StopIteration, KeyError) as exc:
            record.update(failure_stage=stage, error=f"{type(exc).__name__}: {exc}")
        rows.append(record)
        if analysis and artifacts < artifact_limit:
            prefix = output / f"case-{index:04d}"
            prefix.with_suffix(".json").write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
            save_overlay(prefix.with_suffix(".png"), image_path, analysis)
            save_topology_overlay(output / f"{prefix.name}-topology.png", image_path, analysis, reconstruct(analysis))
            record["artifact"] = prefix.name
            artifacts += 1
        print(f"{index}/{len(names)} {name} {record.get('failure_stage', 'ok')}", flush=True)
    return rows


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def replay_cases(path, split, names):
    exported = json.loads((path / "report.json").read_bytes())
    cases = {r["sample"]: r.get("artifact") for r in exported["records"]}
    if exported["split"] != split or tuple(cases) != tuple(names):
        raise ValueError("Replay expects the exact original split and ordered cohort")
    if any(not case or Path(case).name != case for case in cases.values()):
        raise ValueError("Replay needs one exported analysis JSON per sample")
    return exported, {name: path / f"{case}.json" for name, case in cases.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--split", choices=tuple(SPLITS), default="val")
    parser.add_argument("--stage", choices=("network", "architecture", "both"), default="both")
    parser.add_argument("--limit", type=int, help="Evaluate this many official split entries in file order")
    parser.add_argument("--selection", type=Path, help="JSON specifying explicit sample IDs in an official split")
    parser.add_argument("--reviews", type=Path, help="Independent scope, calibration and viewer observations")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--artifacts", type=int, default=12)
    parser.add_argument("--replay", type=Path, help="Reuse decoded case JSON from an existing report")
    parser.add_argument("--adaptive-replay", type=Path, nargs=3, metavar=("PX512", "PX640", "PX768"),
                        help="Apply production selection to three fixed-resolution benchmark reports")
    parser.add_argument("--prediction-cache", type=Path, help="Local cache of raw model tensors")
    parser.add_argument("--recover-wall-strips", action="store_true", help="Test dense wall-mask recovery")
    args = parser.parse_args()
    if (args.limit is not None and args.limit < 1) or args.artifacts < 0 or (args.limit and args.selection):
        parser.error("Invalid limit or artifact count")
    if ((args.replay and args.adaptive_replay) or
            ((args.replay or args.adaptive_replay) and
             (args.stage != "architecture" or args.prediction_cache or args.recover_wall_strips))):
        parser.error("Choose one replay mode with --stage architecture and fixed decoded polygons")

    try:
        splits = read_splits(args.dataset)
        names = splits[args.split][:args.limit]
        if args.selection:
            selection = json.loads(args.selection.read_bytes())
            names = selection["samples"]
            if (selection["split"] != args.split or not names or len(names) != len(set(names))
                    or not set(names) <= set(splits[args.split])):
                raise ValueError("Explicit selection must contain unique IDs from the requested official split")
        replay = adaptive_replay = None
        if args.replay:
            exported, replay = replay_cases(args.replay, args.split, names)
        if args.adaptive_replay:
            adaptive_replay = {}
            for size, path in zip(RESOLUTIONS, args.adaptive_replay, strict=True):
                exported, cases = replay_cases(path, args.split, names)
                if exported["input_resolution"] != size or exported["prediction_source"] != "model":
                    raise ValueError(f"Expected model predictions at {size} px")
                adaptive_replay[size] = cases
        reviews = {}
        if args.reviews:
            entries = json.loads(args.reviews.read_bytes())
            if not entries.keys() <= set(names):
                raise ValueError("Review IDs must belong to this evaluated sample")
            for name, item in entries.items():
                review = Review.model_validate(item)
                if review.metric_truth and not review.metric_truth.is_absolute():
                    review.metric_truth = args.reviews.parent / review.metric_truth
                reviews[name] = review
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "sample.json", {"split": args.split, "samples": names})
    import torch
    if replay is None and adaptive_replay is None:
        _, _, digest, device = load_model()
    else:
        upstream_source()
        digest, device = exported["checkpoint_sha256"], "replay"
    rows = run(args.dataset, names, reviews, args.output, args.artifacts, args.stage,
               replay=replay, adaptive_replay=adaptive_replay, cache=args.prediction_cache,
               recover_wall_strips=args.recover_wall_strips)
    revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    changes = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
    report = {"split": args.split, "stage": args.stage, "official_split_size": len(splits[args.split]),
              "model_revision": REVISION, "checkpoint_sha256": digest, "device": device,
              "archigen_revision": revision or None,
              "archigen_worktree_dirty": bool(changes.stdout.strip()) if changes.returncode == 0 else None,
              "prediction_source": ([str(path) for path in args.adaptive_replay] if args.adaptive_replay else
                                    str(args.replay) if args.replay else "model"),
              "wall_mask_recovery": args.recover_wall_strips,
              "input_resolution": fixed_resolution() if not (replay or adaptive_replay) else None,
              "torch": str(torch.__version__), "python": platform.python_version(),
              "process_peak_working_set_mib": _peak_memory(),
              "cuda_peak_allocated_mib": (torch.cuda.max_memory_allocated(device) / 2**20
                                          if device.startswith("cuda") else None),
              "iou_threshold": THRESHOLD, "junction_radius_px": JUNCTION_RADIUS,
              "all": summarize(rows),
              "compatible_reviewed": summarize([r for r in rows if r["compatible"] is True]),
              "scope_candidates_unreviewed": summarize([r for r in rows if r["compatible"] is None
                                                        and r.get("scope_candidate") is True]),
              "records": rows}
    styles = sorted({row["sample"].split("/")[0] for row in rows})
    report["by_style"] = {style: summarize([r for r in rows if r["sample"].startswith(style + "/")])
                          for style in styles}
    bands = {"up_to_6": (0, 6), "7_to_15": (7, 15), "16_or_more": (16, float("inf"))}
    report["by_annotated_room_count"] = {
        name: summarize([r for r in rows if low <= r.get("annotated_rooms", -1) <= high])
        for name, (low, high) in bands.items()
    }
    write_json(args.output / "report.json", report)
    write_json(args.output / "failures.json", [r for r in rows if r.get("failure_stage")])
    if replay is not None:
        reference = exported["all"]["architecture"]
        write_json(args.output / "comparison.json", {
            kind: {"before": reference[kind], "after": report["all"]["architecture"][kind]}
            for kind in ("wall", "room", "door", "window")
        })
    write_json(args.output / "scope-review-template.json", {
        r["sample"]: {"compatible": r["compatible"], "reason": r["scope_reason"]} for r in rows
    })


if __name__ == "__main__":
    main()
