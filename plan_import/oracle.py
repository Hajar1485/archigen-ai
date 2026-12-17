"""Replay official SVG evidence through topology, exclusively for diagnostics."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

from .analysis import ImageAnalysis, Junction, RasterTransform
from .benchmark import Review, read_annotation, read_splits, save_topology_overlay, summarize, topology_score, write_json
from .inference import upstream_source
from .topology import reconstruct


def run(dataset, samples, reviews, output):
    upstream_source()
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for index, name in enumerate(samples, 1):
        folder = dataset / name
        image_path = folder / "F1_scaled.png"
        review = reviews.get(name, Review())
        row = {"sample": name, "calibration_supplied": review.calibration is not None}
        try:
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            with Image.open(image_path) as image:
                width, height = image.size
            transform = RasterTransform(width=width, height=height, resized_width=width, resized_height=height,
                                        input_width=width, input_height=height, pad_left=0, pad_top=0)
            annotation = read_annotation(folder, transform, digest)
            analysis = ImageAnalysis(image_sha256=digest, model_revision="diagnostic-svg-oracle",
                                     checkpoint_sha256=hashlib.sha256((folder / "model.svg").read_bytes()).hexdigest(),
                                     transform=transform, detections=annotation.truth.detections,
                                     junctions=[Junction(channel=channel, point=point, score=1.)
                                                for channel, points in annotation.junctions.items() for point in points],
                                     inference_seconds=0, postprocess_seconds=0)
            row["architecture"] = architecture = topology_score(analysis, annotation, review)
            if architecture.get("failure_stage") or not architecture["consistent"]:
                row["failure_stage"] = architecture.get("failure_stage", "topology")
            overlay = output / f"oracle-{index:04d}.png"
            save_topology_overlay(overlay, image_path, analysis, reconstruct(analysis))
            row["overlay"] = overlay.name
        except (OSError, ValueError, IndexError, StopIteration, KeyError) as exc:
            row.update(failure_stage="oracle_input", error=f"{type(exc).__name__}: {exc}")
        rows.append(row)
        print(f"{index}/{len(samples)} {name} {row.get('failure_stage', 'ok')}", flush=True)
    write_json(output / "report.json", {"prediction_source": "diagnostic-svg-oracle",
                                       "split": "val", "all": summarize(rows), "records": rows})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    selection = json.loads(args.selection.read_bytes())
    names = selection["samples"]
    if (selection["split"] != "val" or not names or len(names) != len(set(names))
            or not set(names) <= set(read_splits(args.dataset)["val"])):
        parser.error("Select unique IDs from the official validation split")
    entries = json.loads(args.reviews.read_bytes()) if args.reviews else {}
    reviews = {name: Review.model_validate(entries[name]) for name in names if name in entries}
    run(args.dataset, names, reviews, args.output)


if __name__ == "__main__":
    main()
