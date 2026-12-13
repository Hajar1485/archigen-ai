"""Isolated adapter for the official CubiCasa5K checkpoint and polygon decoder."""
from __future__ import annotations

import argparse
import base64
from contextlib import redirect_stdout
from dataclasses import dataclass
from functools import lru_cache, partial
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from types import SimpleNamespace
from typing import TYPE_CHECKING

from .analysis import OFFICIAL_SHA256, Detection, Diagnostic, ImageAnalysis, Junction, RasterTransform
from .preprocess import InvalidImage, UnsupportedResolution, prepare

if TYPE_CHECKING:
    import numpy as np

REVISION = "c34440266665a11f4484eb06cd2e4b7d72ad76c1"
ROOT = Path(__file__).resolve().parents[1]
ROOMS = ("background", "outdoor", "wall", "kitchen", "living", "bedroom",
         "bathroom", "entry", "railing", "storage", "garage", "other")
SPLIT = (21, 12, 11)


def file_digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


@lru_cache(maxsize=1)
def upstream_source():
    source = Path(os.environ.get("ARCHIGEN_CV_SOURCE", ROOT / ".local-review/cubicasa5k")).resolve()
    if not source.is_dir():
        raise RuntimeError("Configurez les sources CubiCasa5K.")
    for arguments, expected in [(["rev-parse", "HEAD"], REVISION), (["status", "--porcelain", "--untracked-files=no"], "")]:
        result = subprocess.run(["git", "-C", str(source), *arguments], check=True, capture_output=True, text=True)
        if result.stdout.strip() != expected:
            raise RuntimeError("Les sources CubiCasa5K doivent correspondre à la révision épinglée sans modifications.")
    sys.path.insert(0, str(source))
    return source


@lru_cache(maxsize=1)
def load_model():
    import torch
    from scipy import stats

    source = upstream_source()
    checkpoint = Path(os.environ.get("ARCHIGEN_CV_WEIGHTS", ROOT / ".local-review/model_best_val_loss_var.pkl"))
    if not checkpoint.is_file():
        raise RuntimeError("Configurez le checkpoint officiel.")
    digest = file_digest(checkpoint)
    expected = os.environ.get("ARCHIGEN_CV_SHA256", OFFICIAL_SHA256).lower()
    if digest != expected:
        raise RuntimeError("Le SHA-256 du checkpoint ne correspond pas à ARCHIGEN_CV_SHA256.")

    device = os.environ.get("ARCHIGEN_CV_DEVICE", "cpu")
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    # The unused pose-initialization model allocates a second network on import.
    # Reuse the pinned class without importing that training-only dependency.
    path = source / "floortrans/models/hg_furukawa_original.py"
    original = path.read_text(encoding="utf-8")
    pose_import = "from floortrans.models import model_1427"
    if original.count(pose_import) != 1:
        raise RuntimeError("Architecture CubiCasa5K inattendue.")
    scope = {"__name__": "archigen_cubicasa_hourglass"}
    exec(compile(original.replace(pose_import, ""), str(path), "exec"), scope)
    model = scope["hg_furukawa_original"](sum(SPLIT))
    payload = torch.load(checkpoint, map_location="cpu", weights_only=True)
    model.load_state_dict(payload["model_state"], strict=True)
    del payload

    from floortrans import post_prosessing as decoder
    # SciPy 1.11 changed the default mode output from an array to a scalar.
    decoder.stats = SimpleNamespace(mode=partial(stats.mode, keepdims=True))
    return model.eval().to(device), decoder, digest, device


def _ring(points, transform):
    return [transform.restore(x + .5, y + .5) for x, y in points]


def _peak_memory():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class ProcessMemory(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in ("peak", "working", "pp", "p", "np_peak", "np", "page", "page_peak")
            ]

        memory = ProcessMemory()
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
        get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
        if get_memory(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(memory), ctypes.sizeof(memory)):
            return memory.peak / (1024 * 1024)
    elif sys.platform.startswith("linux"):
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    return None


@dataclass
class Prediction:
    transform: RasterTransform
    checkpoint_sha256: str
    heatmaps: np.ndarray
    regions: np.ndarray
    icons: np.ndarray
    seconds: float


def fixed_resolution():
    value = os.environ.get("ARCHIGEN_CV_RESOLUTION", "512")
    return 512 if value == "auto" else int(value)


def predict(image: bytes, resolution: int | None = None) -> Prediction:
    """Run the same preprocessing and model as the importer, before polygon extraction."""
    import torch

    longest = resolution if resolution is not None else fixed_resolution()
    pixels, transform = prepare(image, longest)
    model, decoder, digest, device = load_model()
    start = perf_counter()
    with torch.inference_mode():
        output = model(torch.from_numpy(pixels).to(device)).cpu()
        if tuple(output.shape[:2]) != (1, sum(SPLIT)) or not torch.isfinite(output).all():
            raise RuntimeError("Sortie du réseau CubiCasa5K invalide.")
        heatmaps, regions, icons = decoder.split_prediction(
            output, (transform.input_height, transform.input_width), list(SPLIT))
    return Prediction(transform, digest, heatmaps, regions, icons, perf_counter() - start)


def find_junctions(prediction: Prediction) -> list[Junction]:
    import numpy as np
    from skimage.feature import peak_local_max

    transform = prediction.transform
    junctions = []
    for channel, values in enumerate(prediction.heatmaps):
        area = values[transform.pad_top:transform.pad_top + transform.resized_height,
                      transform.pad_left:transform.pad_left + transform.resized_width]
        for y, x in peak_local_max(area, min_distance=3, threshold_abs=.2, num_peaks=100):
            junctions.append(Junction(point=transform.restore(x + transform.pad_left + .5,
                                                               y + transform.pad_top + .5),
                                      channel=channel, score=float(np.clip(area[y, x], 0, 1))))
    return junctions


def analyze(image: bytes) -> ImageAnalysis:
    configuration = os.environ.get("ARCHIGEN_CV_RESOLUTION", "auto")
    if configuration != "auto":
        resolution = int(configuration)
        result = decode(image, predict(image, resolution))
        return result.model_copy(update={"selected_resolution": resolution, "attempted_resolutions": [resolution]})
    from .selection import RESOLUTIONS, select_analysis

    def candidates():
        available = False
        for resolution in RESOLUTIONS:
            try:
                result = decode(image, predict(image, resolution))
            except UnsupportedResolution:
                continue
            available = True
            yield resolution, result
        if not available:
            raise UnsupportedResolution("Proportions d'image incompatibles avec l'analyse du plan.")

    return select_analysis(candidates())


def decode(image: bytes, prediction: Prediction, junctions: list[Junction] | None = None,
           *, recover_wall_strips: bool = False) -> ImageAnalysis:
    import numpy as np
    from shapely import make_valid
    from shapely.geometry import Polygon, box
    from skimage.draw import polygon as rasterize

    transform = prediction.transform
    heatmaps, regions, icons = prediction.heatmaps, prediction.regions, prediction.icons
    _, decoder, _, _ = load_model()
    start = perf_counter()
    junctions = find_junctions(prediction) if junctions is None else junctions
    polygons, types, rooms, room_types = decoder.get_polygons(
        (heatmaps.copy(), regions.copy(), icons), 0.20, [1, 2])
    candidates = []
    seen_apertures = set()
    diagnostics = []
    domain = box(0, 0, transform.width, transform.height)

    def append(kind, label, points, holes, probabilities, icon_class=None):
        coords = np.asarray(points)
        rr, cc = rasterize(coords[:, 1], coords[:, 0], probabilities.shape)
        score = float(probabilities[rr, cc].mean()) if len(rr) else 0.0
        poly = Polygon(_ring(points, transform), [_ring(ring, transform) for ring in holes])
        if not poly.is_valid:
            if kind in ("wall", "door", "window") and make_valid(poly).geom_type in (
                "LineString", "MultiLineString", "Point", "MultiPoint"
            ):
                code = "degenerate_wall" if kind == "wall" else "degenerate_aperture"
                diagnostics.append(Diagnostic(code=code, severity="warning",
                                              message=f"Un tracé {kind} sans surface a été écarté."))
                return
            diagnostics.append(Diagnostic(code="invalid_polygon", message=f"Polygone {kind} invalide à vérifier."))
            return
        # A door swing often leaves floor pixels across the threshold. Use a
        # lower rejection ceiling for doors than for a continuous glazing strip.
        if icon_class is not None and score < (.05 if kind == "door" else .22):
            axis = cc if np.ptp(coords[:, 0]) >= np.ptp(coords[:, 1]) else rr
            winner = icons[:, rr, cc].argmax(axis=0) == icon_class
            coverage = len(np.unique(axis[winner])) / max(1, len(np.unique(axis)))
            if coverage < .50:
                diagnostics.append(Diagnostic(code="unsupported_aperture", severity="warning",
                                              message=f"Un tracé {kind} sans soutien continu a été écarté."))
                return
        if kind == "room" and len(rr) and min(np.ptp(coords[:, 0]), np.ptp(coords[:, 1])) <= 2:
            structural = np.isin(regions[:, rr, cc].argmax(axis=0), (2, 8))
            if score < .15 and structural.mean() >= .90:
                diagnostics.append(Diagnostic(code="room_wall_sliver", severity="warning",
                                              message="Une bande de segmentation située dans un mur a été écartée."))
                return
        clipped = poly.intersection(domain)
        if clipped.geom_type == "Polygon" and clipped.area > 0:
            if kind in ("door", "window"):
                # The upstream icon decoder may emit the exact same contour
                # twice for one heatmap peak pair. Keep one observation; all
                # non-identical overlapping observations still reach topology.
                identity = (kind, clipped.normalize().wkb)
                if identity in seen_apertures:
                    return
                seen_apertures.add(identity)
            candidates.append(Detection(kind=kind, label=label, score=score,
                                        points=list(clipped.exterior.coords)[:-1],
                                        holes=[list(ring.coords)[:-1] for ring in clipped.interiors]))

    for points, metadata in zip(polygons, types, strict=True):
        cls = int(metadata["class"])
        if metadata["type"] == "wall" and cls in (2, 8):
            kind = ROOMS[cls]
            append(kind, kind, points, [], regions[cls])
        elif metadata["type"] == "icon" and cls in (1, 2):
            kind = "window" if cls == 1 else "door"
            append(kind, kind, points, [], icons[cls], icon_class=cls)

    def polygon_parts(geometry):
        if geometry.geom_type == "Polygon" and not geometry.is_empty:
            yield geometry
        elif geometry.geom_type in ("GeometryCollection", "MultiPolygon"):
            for part in geometry.geoms:
                yield from polygon_parts(part)

    for polygon, metadata in zip(rooms, room_types, strict=True):
        cls = int(metadata["class"])
        if cls in (0, 2, 8):
            continue
        for part in polygon_parts(polygon):
            append("outside" if cls == 1 else "room", ROOMS[cls], list(part.exterior.coords),
                   [list(ring.coords) for ring in part.interiors], regions[cls])

    from .wall_recovery import refine_wall_geometry, trim_wall_projections

    candidates, trimmed = trim_wall_projections(prediction, candidates)
    if trimmed:
        diagnostics.append(Diagnostic(code="wall_band_projection", severity="warning",
                                      message=f"{trimmed} surépaisseur(s) de mur sans soutien dense écartée(s)."))
    if recover_wall_strips:
        from .wall_recovery import recover_walls

        candidates.extend(recover_walls(prediction, candidates, junctions))
    if not candidates:
        diagnostics.append(Diagnostic(code="no_detections", message="Aucun contour exploitable détecté."))
    if len(candidates) > 600:
        diagnostics.append(Diagnostic(code="too_many_detections", message="Plan trop complexe pour cet import."))
    analysis = ImageAnalysis(image_sha256=hashlib.sha256(image).hexdigest(), model_revision=REVISION,
                             checkpoint_sha256=prediction.checkpoint_sha256, transform=transform,
                             detections=candidates[:600], junctions=junctions, diagnostics=diagnostics,
                             inference_seconds=prediction.seconds, postprocess_seconds=perf_counter() - start)
    refined = refine_wall_geometry(prediction, analysis)
    from .opening_recovery import recover_opening_proposals

    with_openings = recover_opening_proposals(prediction, refined)
    return with_openings.model_copy(update={"peak_working_set_mib": _peak_memory()})


def extract_drawing(image, mode="auto"):
    from .classical import extract
    from .raster_geometry import from_bands

    if mode == "cnn":
        return analyze(image)
    if mode == "trace":
        return extract(image, trace=True)
    try:
        bands = extract(image)
    except ImportError:
        if mode == "auto":
            return analyze(image)
        raise
    fitted = from_bands(bands)
    if mode == "bands" or (not any(d.severity == "error" for d in fitted.diagnostics)
                           and any(b.kind == "window" for b in fitted.bays)):
        from .room_labels import read_labels

        labels = read_labels(image) if fitted.spaces else []
        return bands.model_copy(update={"room_labels": labels})
    try:
        prediction = analyze(image)
    except (RuntimeError, ImportError, OSError, UnsupportedResolution, subprocess.CalledProcessError) as exc:
        print(f"Repli indisponible : {exc}", file=sys.stderr)
        return bands
    if not any(item.kind == "room" for item in prediction.detections):
        return bands
    return prediction


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", nargs="?", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    if args.worker:
        for line in sys.stdin.buffer:
            try:
                with redirect_stdout(sys.stderr):
                    mode, _, payload = line.strip().rpartition(b" ")
                    analysis = extract_drawing(base64.b64decode(payload, validate=True),
                                               mode.decode("ascii") or "auto")
                result = {"analysis": analysis.model_dump(mode="json")}
            except InvalidImage as exc:
                result = {"error": str(exc), "code": "invalid_image"}
            except Exception as exc:
                print(f"Import de plan: {type(exc).__name__}: {exc}", file=sys.stderr)
                result = {"error": "L’analyse du dessin a échoué. Essayez le tracé manuel.",
                          "code": "inference_unavailable"}
            print(json.dumps(result, allow_nan=False), flush=True)
        return
    if args.image is None or args.output is None:
        parser.error("indiquer une image et --output")
    analysis = analyze(args.image.read_bytes())
    args.output.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
    print(f"{len(analysis.detections)} polygones, {len(analysis.junctions)} jonctions. "
          f"Inférence {analysis.inference_seconds:.2f} s, polygones {analysis.postprocess_seconds:.2f} s.")


if __name__ == "__main__":
    main()
