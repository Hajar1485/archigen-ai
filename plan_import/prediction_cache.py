"""Local cache of model tensors, keyed by image and inference configuration."""
import hashlib
import json
import os
from tempfile import NamedTemporaryFile

import numpy as np

from .analysis import RasterTransform
from .inference import Prediction, REVISION, SPLIT, fixed_resolution, predict


def cached_predict(folder, image, checkpoint, device, resolution=None):
    import torch

    config = {
        "format": 1,
        "image_sha256": hashlib.sha256(image).hexdigest(),
        "checkpoint_sha256": checkpoint,
        "revision": REVISION,
        "device": device,
        "torch": str(torch.__version__),
        "resolution": resolution if resolution is not None else fixed_resolution(),
    }
    key = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{key}.npz"
    if path.is_file():
        with np.load(path, allow_pickle=False) as cache:
            metadata = json.loads(cache["metadata"].item())
            if metadata["config"] != config:
                raise ValueError("Prediction cache provenance mismatch")
            transform = RasterTransform.model_validate(metadata["transform"])
            tensors = tuple(cache[name] for name in ("heatmaps", "regions", "icons"))
            for tensor, channels in zip(tensors, SPLIT, strict=True):
                if tensor.shape != (channels, transform.input_height, transform.input_width):
                    raise ValueError("Prediction cache tensor dimensions mismatch")
            return Prediction(transform, checkpoint, *tensors, metadata["seconds"]), True

    prediction = predict(image, config["resolution"])
    metadata = json.dumps({"config": config, "transform": prediction.transform.model_dump(),
                           "seconds": prediction.seconds})
    with NamedTemporaryFile(dir=folder, suffix=".npz", delete=False) as f:
        temporary = f.name
        np.savez_compressed(f, metadata=metadata, heatmaps=prediction.heatmaps,
                            regions=prediction.regions, icons=prediction.icons)
    os.replace(temporary, path)
    return prediction, False
