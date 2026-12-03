"""Dessine un Plan en image (murs noirs, interruptions aux ouvertures) pour tester l'import."""
from __future__ import annotations

import io
import math

from PIL import Image, ImageDraw


def render_plan(plan: dict, px_per_m: float = 60, margin_m: float = 0.8, door_gap: bool = True) -> tuple[bytes, float]:
    """Renvoie (PNG, largeur extérieure réelle en m)."""
    walls = plan["walls"]
    ext = [w for w in walls if w["exterior"]]
    x_min = min(min(w["x1"], w["x2"]) - w["thickness"] / 2 for w in ext)
    x_max = max(max(w["x1"], w["x2"]) + w["thickness"] / 2 for w in ext)
    y_min = min(min(w["y1"], w["y2"]) - w["thickness"] / 2 for w in ext)
    y_max = max(max(w["y1"], w["y2"]) + w["thickness"] / 2 for w in ext)
    W = round((x_max - x_min + 2 * margin_m) * px_per_m)
    H = round((y_max - y_min + 2 * margin_m) * px_per_m)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    def px(x, y):
        return (x - x_min + margin_m) * px_per_m, (y_max - y + margin_m) * px_per_m

    def band(wall, a, b, color):
        """Bande de mur entre les abscisses curvilignes a et b (depuis (x1, y1), vers (x2, y2))."""
        length = math.hypot(wall["x2"] - wall["x1"], wall["y2"] - wall["y1"])
        ux, uy = (wall["x2"] - wall["x1"]) / length, (wall["y2"] - wall["y1"]) / length
        t = wall["thickness"] / 2
        xs = [wall["x1"] + ux * c + (-uy) * k for c in (a, b) for k in (-t, t)]
        ys = [wall["y1"] + uy * c + ux * k for c in (a, b) for k in (-t, t)]
        (u0, v0), (u1, v1) = px(min(xs), max(ys)), px(max(xs), min(ys))
        d.rectangle([u0, v0, u1 - 1, v1 - 1], fill=color)

    for w in walls:
        length = math.hypot(w["x2"] - w["x1"], w["y2"] - w["y1"])
        half = w["thickness"] / 2
        band(w, -half, length + half, "black")     # prolongé pour fermer les angles
    if door_gap:
        by_id = {w["id"]: w for w in walls}
        for o in plan["openings"]:
            wall = by_id[o["wall_id"]]
            band(wall, o["offset"], o["offset"] + o["width"], "white")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue(), x_max - x_min
