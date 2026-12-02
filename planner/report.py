"""Avertissements lisibles : ce que le solveur n'a pas pu respecter."""
from __future__ import annotations

from common.requirements_schema import Requirements

from .solver import EXT_WALL, UNIT, Layout

AREA_WARN = 0.15      # écart de surface d'une pièce signalé au-delà de 15 %
GROSS_WARN = 0.10     # écart de surface brute signalé au-delà de 10 %

KIND_LABELS = {"adjacent": "Adjacence", "open_space": "Ouverture"}


def layout_warnings(layout: Layout, req: Requirements, plan: dict) -> list[str]:
    names = {r["id"]: r["name"] for r in plan["rooms"]}
    out: list[str] = []

    stated = sum(r.target_area for r in req.rooms if r.target_area)
    if stated > req.target_total_area:
        out.append(f"La somme des surfaces demandées par pièce ({stated:g} m²) dépasse "
                   f"la surface totale demandée ({req.target_total_area:g} m²) : "
                   "les pièces sont réduites.")

    for kind, a, b, strength in layout.unmet:
        need = "exigée" if strength == "mandatory" else "souhaitée"
        out.append(f"{KIND_LABELS.get(kind, kind)} entre {names.get(a, a)} et "
                   f"{names.get(b, b)} non réalisée ({need}).")

    rooms = {r["id"]: r for r in plan["rooms"]}
    for spec in req.rooms:
        room = rooms.get(spec.id)
        if not spec.target_area or room is None:
            continue
        area = room["w"] * room["h"]
        if abs(area - spec.target_area) > AREA_WARN * spec.target_area:
            out.append(f"{room['name']} : {area:.1f} m² obtenus pour "
                       f"{spec.target_area:g} m² demandés.")

    gross = (layout.width + 2 * EXT_WALL) * (layout.depth + 2 * EXT_WALL) * UNIT ** 2
    if abs(gross - req.target_total_area) > GROSS_WARN * req.target_total_area:
        out.append(f"Surface brute obtenue : {gross:.0f} m² pour "
                   f"{req.target_total_area:g} m² demandés.")
    return out
