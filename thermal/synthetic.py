"""Jeu de données synthétique de maisons de plain-pied (solution au manque de données UCI).

Chaîne : programmes aléatoires -> solveur d'ArchiGen -> Plan -> 8 variables UCI
(`features_from_plan`) + charges de chauffage / refroidissement calculées par un bilan
thermique mensuel simplifié (méthode quasi-stationnaire de l'ISO 13790).

Important : les étiquettes viennent d'un MODÈLE PHYSIQUE SIMPLIFIÉ, pas de mesures ni d'un
simulateur dynamique (EnergyPlus). Les paramètres de construction et le climat (type
Kénitra) sont des hypothèses documentées ci-dessous, à remplacer par des valeurs réelles
(fichier météo EPW, composition réelle des parois) pour un usage autre qu'indicatif.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import numpy as np
import pandas as pd
from shapely.geometry import box
from shapely.ops import unary_union

from common.requirements_schema import Requirements
from common.schema import Plan

from .data import FEATURES
from .features import _cardinal, _normal, features_from_plan

# ------------------------------------------------------------------ hypothèses (modifiables)
HOURS = [744, 672, 744, 720, 744, 720, 744, 744, 720, 744, 720, 744]
T_EXT = [12.5, 13.3, 14.9, 16.0, 18.3, 20.8, 23.2, 23.8, 22.3, 19.5, 16.0, 13.3]   # °C, moyennes mensuelles
I_HOR = [80, 95, 140, 175, 215, 235, 245, 220, 170, 125, 85, 70]                    # kWh/m² par mois, plan horizontal
# rapport (irradiation verticale / horizontale) par mois, pour une façade S, E ou O, N
V_RATIO = {
    "S": [1.9, 1.5, 1.0, 0.65, 0.45, 0.40, 0.43, 0.55, 0.85, 1.4, 1.9, 2.1],
    "EW": [0.65, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.65, 0.65],
    "N": [0.30, 0.27, 0.25, 0.25, 0.28, 0.32, 0.30, 0.26, 0.25, 0.27, 0.30, 0.30],
}


@dataclass(frozen=True)
class Building:
    """Construction type supposée (maçonnerie courante, non isolée)."""
    u_wall: float = 1.2        # W/m²K
    u_roof: float = 1.0
    u_floor: float = 0.7
    u_window: float = 3.0      # simple vitrage, menuiserie alu
    shgc: float = 0.7          # facteur solaire du vitrage
    shading: float = 0.7       # masques, volets, store
    absorptance: float = 0.5   # parois opaques
    r_se: float = 0.04         # m²K/W
    ach: float = 0.6           # renouvellements d'air par heure
    internal_gain: float = 4.0 # W/m² de plancher
    heat_capacity: float = 165_000.0   # J/m²K (inertie moyenne, ISO 13790)
    t_heat: float = 20.0       # °C, consigne chauffage
    t_cool: float = 26.0       # °C, consigne refroidissement
    t_ground: float = 18.0     # °C, température du sol sous la dalle


DEFAULT_BUILDING = Building()


def _vertical_irradiation(bearing: float, month: int) -> float:
    """kWh/m² du mois sur une façade verticale d'azimut `bearing` (0 = nord, 90 = est)."""
    b = bearing % 360
    values = [V_RATIO["N"][month], V_RATIO["EW"][month], V_RATIO["S"][month], V_RATIO["EW"][month]]
    k = int(b // 90)
    f = (b - 90 * k) / 90
    ratio = values[k] * (1 - f) + values[(k + 1) % 4] * f
    return I_HOR[month] * ratio


def _utilisation(gamma: float, tau_h: float, cooling: bool) -> float:
    """Facteur d'utilisation des apports (heating) ou des déperditions (cooling), ISO 13790."""
    a = 1 + tau_h / 15
    if cooling:
        gamma = 1 / gamma if gamma > 0 else 1e9
    if abs(gamma - 1) < 1e-9:
        return a / (a + 1)
    return (1 - gamma ** a) / (1 - gamma ** (a + 1))


def thermal_loads(plan: Plan, b: Building = DEFAULT_BUILDING) -> dict[str, float]:
    """Charges annuelles de chauffage et de refroidissement, en kWh par m² de plancher."""
    footprint = unary_union([box(r.x, r.y, r.x + r.w, r.y + r.h) for r in plan.rooms])
    if footprint.geom_type != "Polygon":
        footprint = footprint.convex_hull
    floor = footprint.area
    H = plan.wall_height
    cx, cy = footprint.centroid.x, footprint.centroid.y
    walls = {w.id: w for w in plan.walls}

    wall_area, glazing = [], []         # (aire, azimut)
    coords = list(footprint.exterior.coords)
    for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
        nx, ny = _normal(x1, y1, x2, y2, (x1 + x2) / 2 - cx, (y1 + y2) / 2 - cy)
        bearing = (math.degrees(math.atan2(nx, ny)) + plan.north_angle_deg) % 360
        wall_area.append([math.hypot(x2 - x1, y2 - y1) * H, bearing])
    for o in plan.openings:
        if o.kind != "window":
            continue
        w = walls[o.wall_id]
        L = math.hypot(w.x2 - w.x1, w.y2 - w.y1) or 1.0
        t = (o.offset + o.width / 2) / L
        mx, my = w.x1 + t * (w.x2 - w.x1) - cx, w.y1 + t * (w.y2 - w.y1) - cy
        nx, ny = _normal(w.x1, w.y1, w.x2, w.y2, mx, my)
        bearing = (math.degrees(math.atan2(nx, ny)) + plan.north_angle_deg) % 360
        glazing.append((o.width * o.height, bearing))
    # le vitrage remplace une partie du mur de la façade correspondante
    for area, bearing in glazing:
        best = min(wall_area, key=lambda wa: abs(((wa[1] - bearing) + 180) % 360 - 180))
        best[0] = max(best[0] - area, 0.0)

    A_win = sum(a for a, _ in glazing)
    A_wall = sum(a for a, _ in wall_area)
    volume = floor * H
    # coefficients de transmission (W/K)
    h_tr = b.u_wall * A_wall + b.u_roof * floor + b.u_window * A_win
    h_ground = b.u_floor * floor
    h_ve = 0.34 * b.ach * volume
    capacity = b.heat_capacity * floor            # J/K
    heat = cool = 0.0
    for m in range(12):
        hours = HOURS[m]
        solar = sum(a * b.shgc * b.shading * _vertical_irradiation(az, m) for a, az in glazing)
        solar += sum(b.u_wall * a * b.absorptance * b.r_se * _vertical_irradiation(az, m)
                     for a, az in wall_area)
        solar += b.u_roof * floor * b.absorptance * b.r_se * I_HOR[m]
        gains = solar * 1000 + b.internal_gain * floor * hours           # Wh
        h_tot = h_tr + h_ve
        tau_h = capacity / (3600 * (h_tot + h_ground))
        for target, setpoint, is_cool in (("heat", b.t_heat, False), ("cool", b.t_cool, True)):
            loss = (h_tot * (setpoint - T_EXT[m]) + h_ground * (setpoint - b.t_ground)) * hours   # Wh
            if is_cool:
                if loss >= gains:
                    continue
                gamma = gains / loss if loss > 0 else 1e9
                if loss <= 0:
                    cool += gains - loss
                    continue
                q = gains - _utilisation(gamma, tau_h, True) * loss
                cool += max(q, 0.0)
            else:
                if loss <= 0:
                    continue
                q = loss - _utilisation(gains / loss, tau_h, False) * gains
                heat += max(q, 0.0)
    return {"Heating_Load": heat / 1000 / floor, "Cooling_Load": cool / 1000 / floor}


# ------------------------------------------------------------------ génération de maisons
DEFAULT_AREAS = {"living": 22, "kitchen": 13, "bedroom": 12, "bathroom": 6, "corridor": 10}


def random_requirements(rng: random.Random) -> Requirements:
    total = rng.uniform(50, 220)
    n_bed = rng.choice([1, 2, 2, 3, 3, 4])
    n_bath = 1 if n_bed <= 2 else rng.choice([1, 2])
    rooms = [("living", "living"), ("kitchen", "kitchen")]
    rooms += [(f"bed{i + 1}", "bedroom") for i in range(n_bed)]
    rooms += [(f"bath{i + 1}", "bathroom") for i in range(n_bath)]
    rooms.append(("hall", "corridor"))
    base = sum(DEFAULT_AREAS[t] for _, t in rooms)
    k = total * 0.88 / base           # ~12 % du brut part en murs
    specs = []
    for rid, t in rooms:
        spec = {"id": rid, "type": t, "target_area": round(DEFAULT_AREAS[t] * k * rng.uniform(0.85, 1.2), 1)}
        if rid == "living" and rng.random() < 0.6:
            spec["orientation_preference"] = rng.choice(["S", "E", "W", "N"])
        specs.append(spec)
    rels = [{"room_ids": ["living", "kitchen"], "kind": rng.choice(["adjacent", "open_space"]),
             "strength": "preferred"}]
    return Requirements(target_total_area=round(total, 1), max_building_width=round(rng.uniform(7, 18), 1),
                        rooms=specs, relationships=rels)


def vary_plan(plan: dict, rng: random.Random) -> dict:
    """Variations non fournies par le solveur : hauteur sous plafond, orientation, vitrages."""
    plan = dict(plan)
    plan.pop("warnings", None)
    plan["wall_height"] = round(rng.choice([2.5, 2.7, 2.7, 3.0, 3.2]), 2)
    plan["north_angle_deg"] = rng.choice([0, 0, 90, 180, 270, 45, 135, 225, 315, 20, 200])
    width = {r["id"]: r["w"] for r in plan["rooms"]}
    factor = rng.uniform(0.4, 3.0)            # taille globale des fenêtres
    out = []
    for o in plan["openings"]:
        o = dict(o)
        if o["kind"] == "window":
            ids = o.get("connected_room_ids") or [None]
            room_w = width.get(ids[0], o["width"] + 0.3)
            new_w = min(o["width"] * factor * rng.uniform(0.9, 1.1), room_w - 0.3)
            new_w = max(new_w, 0.3)
            o["offset"] = round(max(o["offset"] - (new_w - o["width"]) / 2, 0.0), 4)
            o["width"] = round(new_w, 4)
            o["height"] = round(min(o["height"] * rng.uniform(0.8, 1.25), plan["wall_height"] - o["sill"] - 0.1), 3)
        out.append(o)
    plan["openings"] = out
    return plan


def generate_dataset(n: int, seed: int = 0, solver_timeout: float = 5.0, log=None) -> pd.DataFrame:
    """Génère `n` maisons faisables ; renvoie un DataFrame FEATURES + cibles + méta."""
    from planner.builder import build_plan
    from planner.solver import PlanningError, solve

    rng = random.Random(seed)
    rows, tries = [], 0
    while len(rows) < n and tries < n * 5:
        tries += 1
        try:
            req = random_requirements(rng)
            plan = vary_plan(build_plan(solve(req, timeout=solver_timeout)), rng)
            plan = Plan.model_validate(plan)
        except (PlanningError, ValueError):
            continue
        feats, _ = features_from_plan(plan)
        rows.append({**feats, **thermal_loads(plan), "House_ID": len(rows), "Total_Area_Asked": req.target_total_area,
                     "Rooms": len(plan.rooms)})
        if log and len(rows) % 25 == 0:
            log(f"{len(rows)}/{n} maisons ({tries} essais)")
    return pd.DataFrame(rows)
