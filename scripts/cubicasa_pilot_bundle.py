"""Package the pilot source and optionally cached official training/development pairs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def bundle(destination, dataset=None):
    protocol = ROOT / "docs/cubicasa-pilot.json"
    config = json.loads(protocol.read_bytes())
    files = [protocol, *(protocol.parent / config[key] for key in (
        "train_manifest", "dev_manifest", "dev_reviews", "test_manifest", "test_reviews"))]
    for package in ("common", "plan_import"):
        files.extend((ROOT / package).glob("*.py"))
        files.extend((ROOT / package).glob("requirements*.txt"))
    files.extend(ROOT / "scripts" / f"{name}.py" for name in (
        "cubicasa_subset", "cubicasa_pilot_eval"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        for source in sorted(files):
            archive.write(source, (Path("project") / source.relative_to(ROOT)).as_posix())
        if dataset is not None:
            for split in ("train", "val", "test"):
                archive.write(dataset / f"{split}.txt", f"dataset/{split}.txt")
            train = json.loads((protocol.parent / config["train_manifest"]).read_bytes())
            dev = json.loads((protocol.parent / config["dev_manifest"]).read_bytes())
            for name in train["samples"] + dev["samples"]:
                pair = [Path(name) / member for member in ("F1_scaled.png", "model.svg")]
                if all((dataset / entry).is_file() for entry in pair):
                    for entry in pair:
                        archive.write(dataset / entry, (Path("dataset") / entry).as_posix())
    print(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--dataset", type=Path)
    args = parser.parse_args()
    bundle(args.destination, args.dataset)
