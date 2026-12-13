"""Run a bounded head-only pilot on the pinned CubiCasa5K model."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import random
import shutil
from time import perf_counter

import numpy as np
from PIL import Image
import torch
from torch.nn import functional as F

from .analysis import OFFICIAL_SHA256
from .benchmark import read_splits
from .inference import REVISION, SPLIT, file_digest, load_model
from .preprocess import prepare

IGNORE = 255
HEAD = ("conv4_", "upsample")
# Existing CubiCasa RotateNTurns convention, indexed by the source channel.
CLOCKWISE = (1, 2, 3, 0, 5, 6, 7, 4, 9, 10, 11, 8, 12, 15, 16, 14, 13, 18, 20, 17, 19)
CHECKPOINT_INTERVAL = 24


def rotate_labels(pixels, segmentation, heatmaps, turns):
    for _ in range(turns % 4):
        pixels = np.rot90(pixels, -1, axes=(-2, -1))
        segmentation = np.rot90(segmentation, -1, axes=(-2, -1))
        rotated = np.rot90(heatmaps, -1, axes=(-2, -1))
        heatmaps = np.empty_like(rotated)
        heatmaps[list(CLOCKWISE)] = rotated
    return pixels, segmentation, heatmaps


def load_example(folder, resolution, augmentation=None):
    import cv2
    from floortrans.loaders.house import House
    from floortrans.loaders.svg_utils import get_gaussian2D

    pixels, t = prepare((folder / "F1_scaled.png").read_bytes(), resolution)
    if t.exif_orientation != 1:
        raise ValueError(f"Unrotated official raster required: {folder}")
    house = House(str(folder / "model.svg"), t.height, t.width)
    height, width = t.resized_height, t.resized_width
    segmentation = np.full((2, t.input_height, t.input_width), IGNORE, dtype=np.uint8)
    for index, labels in enumerate(house.get_segmentation_tensor()):
        if np.any(labels >= SPLIT[index + 1]):
            raise ValueError(f"Unexpected class in {folder}")
        segmentation[index, :height, :width] = np.asarray(
            Image.fromarray(labels).resize((width, height), Image.Resampling.NEAREST))
    target = np.zeros((SPLIT[0], t.input_height, t.input_width), dtype=np.float32)
    # Match upstream's 30-pixel source Gaussian at the resized scale.
    kernel_size = max(3, round(30 * max(width, height) / max(t.width, t.height)) | 1)
    kernel = get_gaussian2D(kernel_size)
    for channel, points in house.get_heatmap_dict().items():
        for x, y in points:
            if 0 <= x < t.width and 0 <= y < t.height:
                target[channel, int((y + .5) * height / t.height),
                       int((x + .5) * width / t.width)] = 1
        target[channel, :height, :width] = cv2.filter2D(
            target[channel, :height, :width].copy(), -1, kernel, borderType=cv2.BORDER_CONSTANT
        ).clip(0, 1)
    if augmentation is not None:
        turns = augmentation.randrange(4)
        pixels, segmentation, target = rotate_labels(pixels, segmentation, target, turns)
        # Small contrast/brightness jitter leaves spatial labels unchanged.
        pixels = np.clip(pixels * augmentation.uniform(.90, 1.05)
                         + augmentation.uniform(-.04, .04), -1, 1)
        pixels = np.where((segmentation[0] != IGNORE)[None, None], pixels, 1)
    return tuple(torch.from_numpy(np.ascontiguousarray(array)) for array in
                 (pixels, segmentation.astype(np.int64)[None], target[None]))


def losses(output, labels, heatmaps):
    junctions, rooms, icons = output.float().split(SPLIT, dim=1)
    valid = labels[:, :1] != IGNORE
    wall_weights = rooms.new_ones(SPLIT[1])
    wall_weights[2] = 2
    icon_weights = icons.new_ones(SPLIT[2])
    icon_weights[1:3] = 2
    room = F.cross_entropy(rooms, labels[:, 0], weight=wall_weights, ignore_index=IGNORE)
    icon = F.cross_entropy(icons, labels[:, 1], weight=icon_weights, ignore_index=IGNORE)
    # Upstream regresses sigmoid heatmaps. Preserve sparse positives at the
    # reduced scale by giving their neighborhoods more weight.
    weights = (1 + 3 * (heatmaps >= .2)) * valid
    junction = ((junctions - heatmaps).square() * weights).sum() / weights.sum()
    return torch.stack((2 * room + icon + junction, room, icon, junction))


def save_atomic(value, destination):
    temporary = destination.with_suffix(".tmp")
    torch.save(value, temporary)
    temporary.replace(destination)


def load_manifest(path, split, official):
    value = json.loads(path.read_bytes())
    samples = value["samples"]
    if (value["split"] != split or not samples or len(samples) != len(set(samples))
            or not set(samples) <= set(official[split])):
        raise ValueError(f"{path} must contain distinct official {split} examples")
    return samples


def train(dataset, protocol, output, *, smoke=False, resume=False):
    config = json.loads(protocol.read_bytes())
    official = read_splits(dataset)
    train_names = load_manifest(protocol.parent / config["train_manifest"], "train", official)
    dev_manifest = load_manifest(protocol.parent / config["dev_manifest"], "val", official)
    load_manifest(protocol.parent / config["test_manifest"], "test", official)
    dev_names = config["screening_samples"]
    if not dev_names or not set(dev_names) <= set(dev_manifest):
        raise ValueError("Screening must use the frozen development cohort")
    if smoke:
        train_names = train_names[:2]
        dev_names = []
    for name in train_names + dev_names:
        for member in ("F1_scaled.png", "model.svg"):
            if not (dataset / name / member).is_file():
                raise FileNotFoundError(dataset / name / member)

    device = os.environ.get("ARCHIGEN_CV_DEVICE", "cpu")
    cuda = torch.device(device).type == "cuda"
    if not smoke and (not cuda or not torch.cuda.is_available()):
        raise RuntimeError("A CUDA device is required for the pilot. Use --smoke for CPU verification.")
    if cuda:
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.manual_seed(config["seed"])
    torch.backends.cudnn.benchmark = False
    torch.use_deterministic_algorithms(True, warn_only=True)
    model, _, weight_hash, _ = load_model()
    if weight_hash != OFFICIAL_SHA256:
        raise ValueError("The pilot must start from the pinned official checkpoint")
    model.requires_grad_(False)
    parameters = [parameter.requires_grad_(True) for name in HEAD
                  for parameter in getattr(model, name).parameters()]
    optimizer = torch.optim.AdamW(parameters, lr=config["learning_rate"], weight_decay=.0001)
    output.mkdir(parents=True, exist_ok=True)
    state_file = output / "resume.pt"
    candidate = output / "candidate.pkl"
    history_file = output / "history.json"
    run_spec = {"protocol_sha256": file_digest(protocol), "source": REVISION,
                "baseline_sha256": weight_hash, "smoke": smoke, "device": device,
                "precision": "float32", "deterministic_warn_only": True,
                "manifests": {key: file_digest(protocol.parent / config[key]) for key in
                              ("train_manifest", "dev_manifest", "test_manifest")}}
    state = {"run": run_spec, "epoch": 0, "offset": 0, "updates": 0, "stale": 0,
             "best": None, "candidate_epoch": None, "records": [], "batches": []}
    if resume:
        state = torch.load(state_file, map_location="cpu", weights_only=True)
        # The Colab FP32 pilot and earlier CPU smoke used a disabled scaler.
        # Active AMP state belongs to a different numerical configuration.
        if "precision" not in state["run"] and state.get("scaler") == {}:
            state["run"].update(precision="float32", deterministic_warn_only=True)
        if state["run"] != run_spec:
            raise ValueError("Resume file belongs to a different run")
        for name, weights in state["heads"].items():
            getattr(model, name).load_state_dict(weights)
        optimizer.load_state_dict(state["optimizer"])
        state.pop("scaler", None)
    elif any(path.exists() for path in (state_file, candidate, history_file)) or list(output.glob("candidate-*.pkl")):
        raise FileExistsError(f"Use --resume or choose a new output directory: {output}")

    def checkpoint():
        save_atomic({**state, "heads": {name: getattr(model, name).state_dict() for name in HEAD},
                     "optimizer": optimizer.state_dict()}, state_file)
        temporary = history_file.with_suffix(".tmp")
        temporary.write_text(json.dumps({key: state[key] for key in (
            "run", "epoch", "offset", "updates", "records", "batches")}, indent=2) + "\n")
        temporary.replace(history_file)

    def forward(name, augment=None):
        pixels, labels, heatmaps = (
            value.to(device) for value in load_example(dataset / name, config["resolution"], augment))
        predictions = model(pixels)
        if predictions.shape != (1, sum(SPLIT), *labels.shape[-2:]):
            raise RuntimeError(f"Unexpected model output dimensions: {tuple(predictions.shape)}")
        values = losses(predictions, labels, heatmaps)
        if not torch.isfinite(values).all():
            raise RuntimeError(f"Non-finite losses for {name}")
        return values

    def evaluate():
        with torch.inference_mode():
            return torch.stack([forward(name) for name in dev_names]).mean(0).tolist()

    if dev_names and not state["records"]:
        values = evaluate()
        state["best"] = values[0]
        state["records"].append({"epoch": 0, "development_losses": values})
        checkpoint()
        print(json.dumps(state["records"][-1]), flush=True)

    epochs = 1 if smoke else config["epochs"]
    while state["epoch"] < epochs and state["stale"] < config["patience"]:
        epoch = state["epoch"]
        names = random.Random(config["seed"] + epoch).sample(train_names, len(train_names))
        for index in range(state["offset"], len(names)):
            start = perf_counter()
            optimizer.zero_grad(set_to_none=True)
            values = forward(names[index], random.Random(config["seed"] + epoch * len(names) + index))
            values[0].backward()
            gradient = torch.nn.utils.clip_grad_norm_(parameters, 1, error_if_nonfinite=True)
            if gradient.item() <= 0:
                raise RuntimeError("The supervised loss produced no output-head gradient")
            before = parameters[0].detach().clone() if smoke else None
            optimizer.step()
            if smoke and torch.equal(before, parameters[0].detach()):
                raise RuntimeError("Smoke test did not update pretrained parameters")
            state["batches"].append({"step": state["updates"] + 1, "sample": names[index],
                                     "losses": values.detach().cpu().tolist(),
                                     "gradient_norm": gradient.item(), "seconds": perf_counter() - start})
            state["updates"] += 1
            state["offset"] = index + 1
            if state["updates"] % CHECKPOINT_INTERVAL == 0:
                checkpoint()
                print(json.dumps(state["batches"][-1]), flush=True)

        record = {"epoch": epoch + 1, "train_losses": np.mean(
            [row["losses"] for row in state["batches"][-len(names):]], axis=0).tolist()}
        if cuda:
            record["peak_gpu_allocated_mib"] = torch.cuda.max_memory_allocated(device) / 2**20
            record["peak_gpu_reserved_mib"] = torch.cuda.max_memory_reserved(device) / 2**20
        if dev_names:
            values = record["development_losses"] = evaluate()
            improved = values[0] < state["best"] - config["minimum_delta"]
            state["stale"] = 0 if improved else state["stale"] + 1
            if improved:
                state["best"] = values[0]
        if smoke or improved or state["candidate_epoch"] is None:
            state["candidate_epoch"] = epoch + 1
            retained = output / f"candidate-{epoch + 1}.pkl"
            save_atomic({"model_state": model.state_dict()}, retained)
            record["candidate_sha256"] = file_digest(retained)
        state["records"].append(record)
        state["epoch"] += 1
        state["offset"] = 0
        checkpoint()
        print(json.dumps(record), flush=True)

    selected = output / f"candidate-{state['candidate_epoch']}.pkl"
    payload = torch.load(selected, map_location="cpu", weights_only=True)
    model.load_state_dict(payload["model_state"], strict=True)
    if not candidate.exists() or file_digest(candidate) != file_digest(selected):
        temporary = candidate.with_suffix(".tmp")
        shutil.copyfile(selected, temporary)
        temporary.replace(candidate)
    print(f"{state['updates']} optimizer updates; compatible candidate SHA-256 {file_digest(candidate)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    train(args.dataset, args.protocol, args.output, smoke=args.smoke, resume=args.resume)


if __name__ == "__main__":
    main()
