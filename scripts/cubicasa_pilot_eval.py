"""Run paired CubiCasa5K benchmarks with an explicit independent-test gate."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from plan_import.analysis import OFFICIAL_SHA256
from plan_import.benchmark import summarize, write_json
from plan_import.inference import REVISION, file_digest


def pair(dataset, protocol, output, candidate, *, split="val", adaptive=False,
         decision=None, cache=None, reports_only=False, comparison=None):
    config = json.loads(protocol.read_bytes())
    candidate_digest = file_digest(candidate)
    if candidate_digest == OFFICIAL_SHA256:
        raise ValueError("The candidate is identical to the published baseline")
    if split == "test":
        if decision is None:
            raise ValueError("Freeze a development decision before evaluating the test cohort")
        selected = json.loads(decision.read_bytes())
        if (selected["candidate_sha256"] != candidate_digest or selected["adaptive"] != adaptive
                or selected["protocol_sha256"] != file_digest(protocol)
                or not selected["development_evidence"]):
            raise ValueError("Test settings differ from the frozen development decision")
    partition = "dev" if split == "val" else "test"
    selection, reviews = (protocol.parent / config[f"{partition}_{key}"]
                          for key in ("manifest", "reviews"))
    names = json.loads(selection.read_bytes())["samples"]
    reviewed = json.loads(reviews.read_bytes())
    expected_calibration = [bool(reviewed.get(name, {}).get("calibration")) for name in names]
    output.mkdir(parents=True, exist_ok=True)
    baseline = Path(os.environ.get("ARCHIGEN_CV_WEIGHTS", ".local-review/model_best_val_loss_var.pkl"))
    if file_digest(baseline) != OFFICIAL_SHA256:
        raise ValueError("The baseline must be the immutable published checkpoint")
    common = [sys.executable, "-m", "plan_import.benchmark", str(dataset), "--split", split,
              "--selection", str(selection), "--reviews", str(reviews), "--artifacts", str(len(names))]
    compare = {}
    environments = {}
    fixed = config["evaluation"]["fixed_resolution"]
    resolutions = config["evaluation"]["adaptive_resolutions"] if adaptive else [fixed]
    for tag, checkpoint, digest in (("baseline", baseline, OFFICIAL_SHA256),
                                    ("candidate", candidate, candidate_digest)):
        env = {**os.environ, "ARCHIGEN_CV_WEIGHTS": str(checkpoint),
               "ARCHIGEN_CV_SHA256": digest}
        reports = {}
        for size in resolutions:
            folder = output / f"{tag}-{size}"
            report = folder / "report.json"
            if not report.exists():
                if reports_only:
                    raise FileNotFoundError(report)
                subprocess.run([*common, "--output", str(folder), *(
                    ["--prediction-cache", str(cache)] if cache is not None else [])],
                    env={**env, "ARCHIGEN_CV_RESOLUTION": str(size)}, check=True)
            data = json.loads(report.read_bytes())
            runtime = {key: data[key] for key in ("device", "torch", "python")}
            if (data["checkpoint_sha256"] != digest or data["input_resolution"] != size
                    or data["split"] != split or [r["sample"] for r in data["records"]] != names
                    or [r["calibration_supplied"] for r in data["records"]] != expected_calibration
                    or data["model_revision"] != REVISION
                    or (not reports_only and data["device"] != env.get("ARCHIGEN_CV_DEVICE", "cpu"))
                    or runtime != environments.setdefault(size, runtime)
                    or data["wall_mask_recovery"] or data["stage"] != "both"):
                raise ValueError(f"Existing report does not match this experiment: {report}")
            rows = [r for r in data["records"] if r["compatible"] is True]
            reports[str(size)] = summarize(rows) | {
                "runtime_environment": runtime,
                "process_peak_working_set_mib": data["process_peak_working_set_mib"],
                "cuda_peak_allocated_mib": data.get("cuda_peak_allocated_mib"),
                "valid_topology_samples": [r["sample"] for r in rows
                                           if r.get("architecture", {}).get("consistent")],
            }
        if adaptive:
            folder = output / f"{tag}-adaptive"
            if not reports_only:
                subprocess.run([*common, "--output", str(folder), "--stage", "architecture",
                                "--adaptive-replay", *(str(output / f"{tag}-{size}") for size in resolutions)],
                               env=env, check=True)
            adaptive_report = json.loads((folder / "report.json").read_bytes())
            if (adaptive_report["checkpoint_sha256"] != digest or adaptive_report["split"] != split
                    or [r["sample"] for r in adaptive_report["records"]] != names
                    or not isinstance(adaptive_report["prediction_source"], list)):
                raise ValueError(f"Existing adaptive report does not match this experiment: {folder}")
            reports["adaptive"] = adaptive_report["compatible_reviewed"]
        compare[tag] = {"sha256": digest, "reports": reports}
    write_json(comparison or output / "comparison.json", compare)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "protocol", "output", "candidate"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--split", choices=("val", "test"), default="val")
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--decision", type=Path)
    parser.add_argument("--prediction-cache", type=Path)
    parser.add_argument("--reports-only", action="store_true", help="Read existing paired reports without inference")
    parser.add_argument("--comparison", type=Path, help="Write the summary separately from the input reports")
    args = parser.parse_args()
    pair(args.dataset, args.protocol, args.output, args.candidate, split=args.split,
         adaptive=args.adaptive, decision=args.decision, cache=args.prediction_cache,
         reports_only=args.reports_only, comparison=args.comparison)


if __name__ == "__main__":
    main()
