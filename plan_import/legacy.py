"""Import d'un plan : image PNG/JPEG -> Plan JSON commun, par traitement d'image classique.

Première version, sans réseau de neurones (la segmentation CubiCasa5K reste une évolution
possible, voir README). Elle convient à un plan propre : traits sombres sur fond clair,
pièces rectangulaires, vue de dessus alignée sur l'image, portes dessinées par une
interruption du trait de mur.

Étapes : seuillage (Otsu) -> murs = pixels sombres -> fermeture morphologique qui comble les
portes -> pièces = zones claires fermées, remplacées par leur rectangle -> murs extérieurs et
cloisons déduits des écarts entre pièces -> ouvertures = interruptions comblées.

Échelle : `known_dimension_m` est la largeur extérieure du bâtiment (bord extérieur des murs,
gauche à droite). Cette convention donne l'association entre une longueur réelle et deux
points de l'image que la signature seule ne fournit pas ; elle est consignée dans
`import_metadata.scale_provenance`. Le haut de l'image est supposé être le nord.
"""
from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image, UnidentifiedImageError
from scipy import ndimage as ndi

from api.modules import PlanImportError

MAX_SIDE = 1600            # px : l'image est réduite au-delà
MAX_GAP_M = 2.5            # plus large interruption de mur comblée (porte, baie vitrée)
MIN_ROOM_SIDE_M = 0.9
MIN_ROOM_AREA_M2 = 1.5
FILL_MIN = 0.9             # rapport surface / rectangle englobant pour une pièce « rectangulaire »
WALL_MIN, WALL_MAX = 0.08, 0.5   # épaisseur plausible d'un mur, m
WINDOW_SILL, WINDOW_HEIGHT = 0.9, 1.2
WALL_HEIGHT = 2.7
MARGIN = 1.0               # m, entre le terrain et l'enveloppe


def _otsu(gray: np.ndarray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(float)
    total, sum_all = hist.sum(), (hist * np.arange(256)).sum()
    best, thr, w0, s0 = -1.0, 128, 0.0, 0.0
    for t in range(256):
        w0 += hist[t]
        s0 += t * hist[t]
        if w0 == 0 or w0 == total:
            continue
        m0, m1 = s0 / w0, (sum_all - s0) / (total - w0)
        between = w0 * (total - w0) * (m0 - m1) ** 2
        if between > best:
            best, thr = between, t
    return thr


def _seal(wall: np.ndarray, s: float) -> np.ndarray:
    """Comble les interruptions des murs (portes, baies) sans toucher à l'intérieur des pièces.

    On isole les tronçons droits de mur (horizontaux, puis verticaux) d'au moins 30 cm, puis on
    les prolonge à travers les vides jusqu'à MAX_GAP_M. Une fermeture par un carré remplirait
    aussi les petites pièces ; ici seuls les vides situés dans l'alignement d'un mur sont comblés.
    """
    run = max(3, round(0.3 / s))
    size = max(5, round(MAX_GAP_M / s)) | 1
    pad = size                       # marge : sans elle, les filtres prolongent les murs jusqu'au bord de l'image
    padded = np.pad(wall, pad)
    out = padded.copy()
    for axis in (0, 1):
        pieces = ndi.maximum_filter1d(ndi.minimum_filter1d(padded, run, axis=axis, mode="constant", cval=0),
                                      run, axis=axis, mode="constant", cval=0)
        grown = ndi.maximum_filter1d(pieces, size, axis=axis, mode="constant", cval=0)
        out |= ndi.minimum_filter1d(grown, size, axis=axis, mode="constant", cval=0)
    return out[pad:-pad, pad:-pad]


def _load(image: bytes) -> np.ndarray:
    try:
        img = Image.open(io.BytesIO(image))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError) as e:
        raise PlanImportError("Image illisible : fournissez un PNG ou un JPEG valide.") from e
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        background = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(background, img)
    return np.asarray(img.convert("L"))


def _walls_mask(gray: np.ndarray) -> np.ndarray:
    walls = gray <= _otsu(gray)
    if walls.mean() > 0.5:           # fond sombre : on inverse
        walls = ~walls
    labels, n = ndi.label(walls, structure=np.ones((3, 3)))
    if n == 0:
        raise PlanImportError("Aucun mur détecté : le plan doit être dessiné en traits sombres sur fond clair.")
    sizes = np.bincount(labels.ravel())[1:]
    keep = np.flatnonzero(sizes >= max(sizes.max() * 0.05, 20)) + 1     # écarte texte et petites marques
    return np.isin(labels, keep)


def _f(v: float) -> float:
    return round(float(v), 4)


def import_plan(image: bytes, known_dimension_m: float | None) -> dict:
    if not known_dimension_m or known_dimension_m <= 0:
        raise PlanImportError("Indiquez la largeur extérieure du bâtiment en mètres : elle fixe l'échelle.")
    gray = _load(image)
    orig_h, orig_w = gray.shape
    factor = max(1.0, max(orig_h, orig_w) / MAX_SIDE)
    if factor > 1:
        img = Image.fromarray(gray).resize((round(orig_w / factor), round(orig_h / factor)), Image.LANCZOS)
        gray = np.asarray(img)
    pad = 12
    gray = np.pad(gray, pad, constant_values=255)
    wall = _walls_mask(gray)

    cols, rows = np.flatnonzero(wall.any(axis=0)), np.flatnonzero(wall.any(axis=1))
    u_left, u_right, v_top, v_bottom = cols[0], cols[-1] + 1, rows[0], rows[-1] + 1
    s = known_dimension_m / (u_right - u_left)             # m par pixel de travail
    warnings: list[str] = [
        f"Échelle : {known_dimension_m:g} m pris comme largeur extérieure du bâtiment ({s * 100:.1f} cm par pixel). "
        "Le haut de l'image est supposé être le nord."]

    sealed = _seal(wall, s)
    bridged = sealed & ~wall
    lab, n = ndi.label(~sealed)
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    areas = np.bincount(lab.ravel(), minlength=n + 1)
    slices = ndi.find_objects(lab)

    rooms_px: list[dict] = []
    dropped = 0
    for i, sl in enumerate(slices, start=1):
        if sl is None or i in border:
            continue
        v0, v1, u0, u1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        w_m, h_m = (u1 - u0) * s, (v1 - v0) * s
        if min(w_m, h_m) < MIN_ROOM_SIDE_M or areas[i] * s * s < MIN_ROOM_AREA_M2:
            dropped += 1
            continue
        rooms_px.append({"label": i, "u0": u0, "u1": u1, "v0": v0, "v1": v1,
                         "fill": areas[i] / ((u1 - u0) * (v1 - v0))})
    if not rooms_px:
        raise PlanImportError("Aucune pièce fermée détectée : vérifiez que les murs forment des pièces closes "
                              "(ouvertures de moins de 2,5 m) et que la largeur indiquée est correcte.")

    # pièces non rectangulaires : approximées par leur rectangle englobant, sans chevauchement
    rooms_px.sort(key=lambda r: -r["fill"])
    kept: list[dict] = []
    for r in rooms_px:
        clash = any(min(r["u1"], k["u1"]) - max(r["u0"], k["u0"]) > 0 and
                    min(r["v1"], k["v1"]) - max(r["v0"], k["v0"]) > 0 for k in kept)
        if clash:
            dropped += 1
            continue
        kept.append(r)
        if r["fill"] < FILL_MIN:
            warnings.append(f"Une pièce n'est pas rectangulaire (remplissage {r['fill']:.0%}) : "
                            "elle est approchée par son rectangle englobant.")
    rooms_px = sorted(kept, key=lambda r: (r["v0"] // max(1, round(1.5 / s)), r["u0"]))
    if dropped:
        warnings.append(f"{dropped} zone(s) ignorée(s) : trop petites, ou en chevauchement avec une autre pièce.")

    def x_of(u):
        return MARGIN + (u - u_left) * s

    def y_of(v):
        return MARGIN + (v_bottom - v) * s

    rooms = []
    for k, r in enumerate(rooms_px, start=1):
        # grille de 1 cm : les faces des pièces et les axes des murs restent exactement alignés
        x0, x1, y0, y1 = (round(v, 2) for v in (x_of(r["u0"]), x_of(r["u1"]), y_of(r["v1"]), y_of(r["v0"])))
        r["id"] = f"room{k}"
        r["rect"] = (x0, y0, x1 - x0, y1 - y0)
        rooms.append({"id": r["id"], "name": f"Pièce {k}", "type": "other",
                      "x": _f(x0), "y": _f(y0), "w": _f(x1 - x0), "h": _f(y1 - y0)})
    by_id = {r["id"]: r for r in rooms_px}

    # ---- enveloppe et murs extérieurs ----
    xe0, xe1 = MARGIN, MARGIN + (u_right - u_left) * s
    ye0, ye1 = MARGIN, MARGIN + (v_bottom - v_top) * s
    xmin = min(r["rect"][0] for r in rooms_px)
    xmax = max(r["rect"][0] + r["rect"][2] for r in rooms_px)
    ymin = min(r["rect"][1] for r in rooms_px)
    ymax = max(r["rect"][1] + r["rect"][3] for r in rooms_px)
    clamp = lambda t: min(max(t, WALL_MIN), WALL_MAX)  # noqa: E731
    t_w, t_e, t_s, t_n = (round(clamp(v), 2) for v in (xmin - xe0, xe1 - xmax, ymin - ye0, ye1 - ymax))
    ax_w, ax_e, ax_s, ax_n = xmin - t_w / 2, xmax + t_e / 2, ymin - t_s / 2, ymax + t_n / 2

    def adjacent(ids_pred) -> list[str]:
        return [r["id"] for r in rooms_px if ids_pred(r["rect"])]

    tol = 0.04
    walls = [
        {"id": "south", "x1": _f(ax_w), "y1": _f(ax_s), "x2": _f(ax_e), "y2": _f(ax_s), "thickness": _f(t_s),
         "exterior": True,
         "adjacent_room_ids": adjacent(lambda q: abs(q[1] - ymin) <= tol)},
        {"id": "east", "x1": _f(ax_e), "y1": _f(ax_s), "x2": _f(ax_e), "y2": _f(ax_n), "thickness": _f(t_e),
         "exterior": True,
         "adjacent_room_ids": adjacent(lambda q: abs(xmax - (q[0] + q[2])) <= tol)},
        {"id": "north", "x1": _f(ax_w), "y1": _f(ax_n), "x2": _f(ax_e), "y2": _f(ax_n), "thickness": _f(t_n),
         "exterior": True,
         "adjacent_room_ids": adjacent(lambda q: abs(ymax - (q[1] + q[3])) <= tol)},
        {"id": "west", "x1": _f(ax_w), "y1": _f(ax_s), "x2": _f(ax_w), "y2": _f(ax_n), "thickness": _f(t_w),
         "exterior": True,
         "adjacent_room_ids": adjacent(lambda q: abs(q[0] - xmin) <= tol)},
    ]
    if not (abs(xmin - xe0) < 0.6 and abs(xe1 - xmax) < 0.6 and abs(ymin - ye0) < 0.6 and abs(ye1 - ymax) < 0.6):
        warnings.append("Les pièces n'occupent pas tout le rectangle extérieur du dessin (forme en L, cour, "
                        "murs supplémentaires) : les murs extérieurs suivent le rectangle englobant.")

    # ---- cloisons entre pièces voisines ----
    partitions: dict[frozenset, dict] = {}
    for i, a in enumerate(rooms_px):
        for b in rooms_px[i + 1:]:
            ax0, ay0 = a["rect"][:2]
            bx0, by0 = b["rect"][:2]
            # voisines horizontalement (une à gauche de l'autre)
            left, right = (a, b) if ax0 < bx0 else (b, a)
            lx, ly, lw, lh = left["rect"]
            rx, ry, rw, rh = right["rect"]
            dx = rx - (lx + lw)
            span = min(ly + lh, ry + rh) - max(ly, ry)
            if 0.03 <= dx <= WALL_MAX and span >= 0.3:
                mid = lx + lw + dx / 2
                partitions[frozenset((a["id"], b["id"]))] = {
                    "x1": mid, "y1": max(ly, ry), "x2": mid, "y2": min(ly + lh, ry + rh), "thickness": round(dx, 2),
                    "vertical": True}
                continue
            below, above = (a, b) if ay0 < by0 else (b, a)
            lx, ly, lw, lh = below["rect"]
            rx, ry, rw, rh = above["rect"]
            dy = ry - (ly + lh)
            span = min(lx + lw, rx + rw) - max(lx, rx)
            if 0.03 <= dy <= WALL_MAX and span >= 0.3:
                mid = ly + lh + dy / 2
                partitions[frozenset((a["id"], b["id"]))] = {
                    "x1": max(lx, rx), "y1": mid, "x2": min(lx + lw, rx + rw), "y2": mid, "thickness": round(dy, 2),
                    "vertical": False}
    wall_of_pair: dict[frozenset, dict] = {}
    for k, (pair, p) in enumerate(partitions.items(), start=1):
        wall = {"id": f"part{k}", "x1": _f(p["x1"]), "y1": _f(p["y1"]), "x2": _f(p["x2"]), "y2": _f(p["y2"]),
                "thickness": _f(p["thickness"]), "exterior": False, "adjacent_room_ids": sorted(pair)}
        walls.append(wall)
        wall_of_pair[pair] = wall

    # ---- ouvertures : interruptions de mur comblées par la fermeture ----
    openings: list[dict] = []
    comp, n_comp = ndi.label(bridged, structure=np.ones((3, 3)))
    reach = max(2, round(0.35 / s))
    label_to_room = {r["label"]: r["id"] for r in rooms_px}
    ignored = 0
    for sl in ndi.find_objects(comp):
        v0, v1, u0, u1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        window = (slice(max(v0 - reach, 0), v1 + reach), slice(max(u0 - reach, 0), u1 + reach))
        seen = set(np.unique(lab[window])) - {0}
        room_ids = sorted({label_to_room[x] for x in seen if x in label_to_room})
        touches_outside = any(x in border for x in seen)
        cx, cy = x_of((u0 + u1) / 2), y_of((v0 + v1) / 2)
        wx, wy = (u1 - u0) * s, (v1 - v0) * s
        if max(wx, wy) < 0.3:        # bavure d'un pixel aux angles : pas une ouverture
            continue
        if len(room_ids) == 2 and not touches_outside:
            wall = wall_of_pair.get(frozenset(room_ids))
            if wall is None:
                ignored += 1
                continue
            vertical = wall["x1"] == wall["x2"]
            width, offset = (wy, y_of(v1) - wall["y1"]) if vertical else (wx, x_of(u0) - wall["x1"])
            kind = "door" if width <= 1.3 else "opening"
            rooms_ref = room_ids
        elif len(room_ids) == 1 and touches_outside:
            side = min(("south", "east", "north", "west"), key=lambda w_id: _dist_to_wall(next(
                w for w in walls if w["id"] == w_id), cx, cy))
            wall = next(w for w in walls if w["id"] == side)
            vertical = wall["x1"] == wall["x2"]
            width, offset = (wy, y_of(v1) - wall["y1"]) if vertical else (wx, x_of(u0) - wall["x1"])
            kind, rooms_ref = "window", room_ids
            if room_ids[0] not in wall["adjacent_room_ids"]:
                ignored += 1
                continue
        else:
            ignored += 1
            continue
        length = math.hypot(wall["x2"] - wall["x1"], wall["y2"] - wall["y1"])
        offset = max(offset, 0.0)
        if width < 0.4 or offset + width > length + 1e-6 or _overlaps(openings, wall["id"], offset, width):
            ignored += 1
            continue
        height, sill = (WINDOW_HEIGHT, WINDOW_SILL) if kind == "window" else (2.1, 0.0)
        openings.append({"id": f"{kind}{len(openings) + 1}", "kind": kind, "wall_id": wall["id"],
                         "offset": _f(offset), "width": _f(width), "height": height, "sill": sill,
                         "connected_room_ids": rooms_ref})
    doors = sum(o["kind"] != "window" for o in openings)
    windows = len(openings) - doors
    if not openings:
        warnings.append("Aucune porte ni fenêtre détectée : dessinez-les comme des interruptions du trait de mur.")
    else:
        warnings.append(f"{doors} porte(s) ou passage(s) et {windows} ouverture(s) sur façade détectés. "
                        "Toute ouverture en façade est prise pour une fenêtre : la porte d'entrée n'est pas distinguée.")
    if ignored:
        warnings.append(f"{ignored} interruption(s) de mur ignorée(s) (trop étroites ou ambiguës).")

    return {
        "schema_version": "1.0.0", "plan_id": "imported", "source": "imported", "unit": "m",
        "site": {"width": _f(xe1 + MARGIN), "depth": _f(ye1 + MARGIN)},
        "north_angle_deg": 0, "orientation_status": "assumed", "wall_height": WALL_HEIGHT,
        "rooms": rooms, "walls": walls, "openings": openings,
        "import_metadata": {
            "image_width_px": int(orig_w), "image_height_px": int(orig_h),
            "scale_status": "calibrated", "meters_per_pixel": _f(s / factor),
            "scale_provenance": "known_dimension_m = largeur extérieure du bâtiment détectée dans l'image"},
        "warnings": warnings,
    }


def _dist_to_wall(wall: dict, x: float, y: float) -> float:
    if wall["x1"] == wall["x2"]:
        return abs(x - wall["x1"])
    return abs(y - wall["y1"])


def _overlaps(openings: list[dict], wall_id: str, offset: float, width: float) -> bool:
    return any(o["wall_id"] == wall_id and min(o["offset"] + o["width"], offset + width) - max(o["offset"], offset) > 1e-6
               for o in openings)
