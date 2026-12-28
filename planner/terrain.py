"""Terrain dessiné (cases de 1 m) : place la maison du solveur CP-SAT existant dans la parcelle."""
from __future__ import annotations

from math import ceil, floor, hypot

from .builder import build_plan
from .solver import PlanningError, solve

TYPES = {"maison_quartier_populaire", "appartement", "villa"}
D = [(0, -1), (1, 0), (0, 1), (-1, 0)]          # S, E, N, O
IDS = ["south", "east", "north", "west"]
LIT = {"living", "bedroom", "kitchen"}


def read_site(site):
    kind = site.get("housing_type")
    if kind not in TYPES:
        raise ValueError("Type de logement invalide.")
    cells = {(int(x), int(y)) for x, y in site.get("cells", [])}
    if not 30 <= len(cells) <= 400:
        raise ValueError("Le terrain doit faire entre 30 et 400 m².")
    edges = {}
    for x, y in cells:
        for dx, dy in D:
            if (x + dx, y + dy) in cells:
                continue
            mx, my = x + .5 + dx / 2, y + .5 + dy / 2
            for b in site.get("boundaries", []):
                if (min(b["x1"], b["x2"]) <= mx <= max(b["x1"], b["x2"])
                        and min(b["y1"], b["y2"]) <= my <= max(b["y1"], b["y2"])):
                    if b["type"] not in ("Surface", "Voisinage"):
                        raise ValueError("Limite : Surface ou Voisinage uniquement.")
                    edges[x, y, dx, dy] = b["type"]
            if (x, y, dx, dy) not in edges:
                raise ValueError("Classez toutes les limites du terrain.")
    if "Surface" not in edges.values():
        raise ValueError("Au moins une limite Surface est nécessaire.")
    return kind, cells, edges


def is_open(rect, side, kind, cells, edges):
    x0, y0, x1, y1 = rect
    dx, dy = D[side]
    line = ([(x, y0 if side == 0 else y1 - 1) for x in range(x0, x1)] if dy else
            [(x1 - 1 if side == 1 else x0, y) for y in range(y0, y1)])
    for x, y in line:
        free = 0
        while (x + dx, y + dy) in cells:
            x, y, free = x + dx, y + dy, free + 1
        if edges[x, y, dx, dy] != "Surface":
            return False
    return True


def rectangles(cells):
    xs, ys = [x for x, _ in cells], [y for _, y in cells]
    found = []
    for x0 in range(min(xs), max(xs) + 1):
        for y0 in range(min(ys), max(ys) + 1):
            x1 = max(xs) + 1
            for y in range(y0, max(ys) + 1):
                x = x0
                while x < x1 and (x, y) in cells:
                    x += 1
                x1 = x
                if x1 - x0 >= 5 and y + 1 - y0 >= 5:
                    found.append((x0, y0, x1, y + 1))
    return [a for a in found if not any(
        b != a and b[0] <= a[0] and b[1] <= a[1] and b[2] >= a[2] and b[3] >= a[3] for b in found)]


def place(plan, k, rect, opened, origin):
    """Tourne le plan de k quarts de tour et le colle aux côtés ouverts du rectangle."""
    ws = plan["walls"]
    xs = [w[a] for w in ws for a in ("x1", "x2")]
    ys = [w[a] for w in ws for a in ("y1", "y2")]
    mx, my = min(xs) - .1, min(ys) - .1
    W, H = max(xs) + .1 - mx, max(ys) + .1 - my
    bw, bh = (H, W) if k % 2 else (W, H)
    px = rect[2] - bw if opened[1] and not opened[3] else rect[0]
    py = rect[3] - bh if opened[2] and not opened[0] else rect[1]

    def turn(x, y):
        u, v = x - mx, y - my
        u, v = [(u, v), (H - v, u), (W - u, H - v), (v, W - u)][k]
        return round(u + px - origin[0], 4), round(v + py - origin[1], 4)

    for w in ws:
        w["x1"], w["y1"] = turn(w["x1"], w["y1"])
        w["x2"], w["y2"] = turn(w["x2"], w["y2"])
    for r in plan["rooms"]:
        (ax, ay), (bx, by) = turn(r["x"], r["y"]), turn(r["x"] + r["w"], r["y"] + r["h"])
        r.update(x=min(ax, bx), y=min(ay, by), w=round(abs(bx - ax), 4), h=round(abs(by - ay), 4))
    return (floor(px + .01), floor(py + .01), ceil(px + bw - .01), ceil(py + bh - .01))


def add_opening(plan, room, walls, kind, width):
    for w in walls:
        if room["id"] not in w["adjacent_room_ids"]:
            continue
        length = hypot(w["x2"] - w["x1"], w["y2"] - w["y1"])
        ux, uy = (w["x2"] - w["x1"]) / length, (w["y2"] - w["y1"]) / length
        ends = [(x - w["x1"]) * ux + (y - w["y1"]) * uy for x, y in
                ((room["x"], room["y"]), (room["x"] + room["w"], room["y"] + room["h"]))]
        pos = max(0, min(ends)) + .15
        while pos + width <= min(length, max(ends)) - .15:
            if all(pos + width <= o["offset"] or pos >= o["offset"] + o["width"]
                   for o in plan["openings"] if o["wall_id"] == w["id"]):
                door = kind == "door"
                plan["openings"].append(dict(
                    id=f"{kind}-{room['id']}-site", kind=kind, wall_id=w["id"], offset=round(pos, 2),
                    width=width, height=2.1 if door else 1.2, sill=0 if door else .9,
                    connected_room_ids=[room["id"]]))
                return True
            pos += .05
    return False


def adapt(plan, k, rect, kind, cells, edges, origin):
    opened = [is_open(rect, s, kind, cells, edges) for s in range(4)]
    foot = place(plan, k, rect, opened, origin)
    opened = [is_open(foot, s, kind, cells, edges) for s in range(4)]
    open_walls = [w for w in plan["walls"] if w["id"] in IDS and opened[(IDS.index(w["id"]) + k) % 4]]
    closed = {w["id"] for w in plan["walls"] if w["exterior"]} - {w["id"] for w in open_walls}
    plan["openings"] = [o for o in plan["openings"] if o["wall_id"] not in closed]
    rooms = sorted(plan["rooms"], key=lambda r: r["type"] != "living")
    if not any(o["id"] == "entrance" for o in plan["openings"]):
        if not any(add_opening(plan, r, open_walls, "door", .9) for r in
                   sorted(rooms, key=lambda r: r["type"] != "corridor") if r["type"] in ("corridor", "living")):
            return None
    dark = []
    for r in rooms:
        if r["type"] not in LIT | {"bathroom"}:
            continue
        has = any(o["kind"] == "window" and r["id"] in o["connected_room_ids"] for o in plan["openings"])
        if not has and not add_opening(plan, r, open_walls, "window", .6 if r["type"] == "bathroom" else 1.2):
            if r["type"] in LIT:
                dark.append(r)
    return dark


def plan_on_site(req, site, notes=None, wall_height=2.7):
    kind, cells, edges = read_site(site)
    if kind in ("maison_quartier_populaire", "appartement"):
        from .populaire import plan_populaire

        args = (req, cells, edges, notes)
        opts = dict(patio=kind != "appartement", options=site if kind == "appartement" else None)
        try:
            return plan_populaire(*args, **opts)
        except ValueError:                     # règles de confort impossibles : solveur de secours
            from .populaire_simple import plan_populaire as plan_secours

            plan = plan_secours(*args, **opts)
            plan["warnings"].append("Disposition simplifiée : les règles de confort ne tiennent pas sur ce terrain.")
            return plan
    origin = (min(x for x, _ in cells), min(y for _, y in cells))
    usable = cells
    if kind == "villa":  # hypothèse : jardin de 2 m le long des limites Surface
        usable = cells - {(x - dx * i, y - dy * i) for (x, y, dx, dy), t in edges.items()
                          if t == "Surface" for i in range(2)}
    options = []
    for rect in rectangles(usable):
        opened = [is_open(rect, s, kind, cells, edges) for s in range(4)]
        for k in range(4):
            front = [opened[(s + k) % 4] for s in range(4)]
            options.append(((front[0] + front[2], front[3] + front[1],
                             (rect[2] - rect[0]) * (rect[3] - rect[1])), k, rect))
    best = None
    for _, k, rect in sorted(options, key=lambda o: o[0], reverse=True)[:6]:
        w, h = rect[2] - rect[0], rect[3] - rect[1]
        w, h = (h, w) if k % 2 else (w, h)
        update = {"max_building_width": min(w, req.max_building_width or w),
                  "max_building_depth": min(h, req.max_building_depth or h)}
        if k:  # les préférences d'orientation sont exprimées dans le repère non tourné
            update["rooms"] = [r.model_copy(update={"orientation_preference": None}) for r in req.rooms]
        try:
            plan = build_plan(solve(req.model_copy(update=update), timeout=3))
        except PlanningError:
            continue
        dark = adapt(plan, k, rect, kind, cells, edges, origin)
        if dark is None or any(r["type"] == "living" for r in dark):
            continue
        if best is None or len(dark) < len(best[1]):
            best = plan, dark
        if not dark:
            break
    if best is None:
        raise ValueError("Aucun plan ne tient sur ce terrain : agrandissez-le, ajoutez une limite Surface "
                         "ou demandez moins de pièces.")
    plan, dark = best
    plan["site"] = {"width": max(x for x, _ in cells) + 1 - origin[0],
                    "depth": max(y for _, y in cells) + 1 - origin[1]}
    warnings = list(notes or [])
    if dark:
        warnings.append("Sans fenêtre sur une façade ouverte : " + ", ".join(r["name"] for r in dark))
    if warnings:
        plan["warnings"] = warnings
    return plan
