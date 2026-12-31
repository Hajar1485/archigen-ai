"""Maison en quartier populaire : les pièces et la cour couvrent exactement le terrain dessiné.

Aucune porte ni fenêtre sur une limite Voisinage. La lumière vient d'une limite Surface ou de la cour.
Unité du solveur : 0,5 m.
"""
from __future__ import annotations

from ortools.sat.python import cp_model

# type : (surface de référence m², côté minimal en unités, nom)
KINDS = {"living": (18, 6, "Séjour"), "kitchen": (9, 4, "Cuisine"), "bedroom": (11, 6, "Chambre"),
         "bathroom": (4.5, 3, "Salle de bain"), "corridor": (8, 3, "Couloir"), "cour": (10, 5, "Cour"),
         "balcon": (5, 2, "Balcon"), "wc": (2, 3, "WC"), "storage": (6, 3, "Débarras")}
ALIASES = {"balcony": "balcon", "toilet": "wc", "toilets": "wc"}
LIT = ("living", "bedroom", "kitchen")
BOUNDS = {"living": (14, 40), "kitchen": (7, 18), "bedroom": (9, 22), "bathroom": (3.5, 9),
          "wc": (1.5, 4), "storage": (3, 14), "corridor": (3, 30), "cour": (6, 90), "balcon": (2.5, 10)}


def plan_populaire(req, cells, edges, notes=None, patio=True, options=None):
    ox, oy = min(x for x, _ in cells), min(y for _, y in cells)
    tiles = {(2 * (x - ox) + i, 2 * (y - oy) + j) for x, y in cells for i in (0, 1) for j in (0, 1)}
    open_s, limit = set(), set()          # demi-arêtes (vertical, ligne, position)
    for (x, y, dx, dy), kind in edges.items():
        v = dx != 0
        line = 2 * ((x - ox + (dx > 0)) if v else (y - oy + (dy > 0)))
        start = 2 * ((y - oy) if v else (x - ox))
        for s in (start, start + 1):
            limit.add((v, line, s))
            if kind == "Surface":
                open_s.add((v, line, s))
    W = max(x for x, _ in tiles) + 1
    H = max(y for _, y in tiles) + 1

    prog, count = [], {}
    for r in req.rooms:
        t = ALIASES.get(r.type.lower(), r.type.lower())
        t = t if t in KINDS else "bedroom"
        count[t] = count.get(t, 0) + 1
        prog.append((r.id, t, r.target_area or KINDS[t][0]))
    if "corridor" not in count:
        prog.append(("hall", "corridor", 8))
    if patio:
        prog.append(("cour", "cour", max(9, len(cells) * .12)))
    entry = None
    if options is not None:
        direction = {"S": (0, -1), "E": (1, 0), "N": (0, 1), "O": (-1, 0)}.get(options.get("entry"))
        if not direction:
            raise ValueError("Appartement : indiquez le côté de la porte d’entrée (palier).")
        entry = set()
        for (x, y, dx, dy) in edges:
            if (dx, dy) == direction:
                v = dx != 0
                line = 2 * ((x - ox + (dx > 0)) if v else (y - oy + (dy > 0)))
                start = 2 * ((y - oy) if v else (x - ox))
                entry |= {(v, line, start), (v, line, start + 1)}
        for key, t, area in (("balcony", "balcon", 5), ("wc", "wc", 2)):
            if options.get(key) and t not in count:
                count[t] = 1
                prog.append((t, t, area))
    added = []
    ratio_area = len(cells) / sum(p[2] for p in prog)
    for limit_, key, t, area in ((1.6, "salon", "living", 20), (1.9, "wc", "wc", 2.5), (2.2, "debarras", "storage", 6)):
        if ratio_area > limit_ and t != "wc" or ratio_area > limit_ and "wc" not in count:
            prog.append((key, t, area))
            added.append(KINDS[t][2] if key != "salon" else "Salon")
    hall = next(p[0] for p in prog if p[1] == "corridor")
    living = next((p[0] for p in prog if p[1] == "living"), hall)

    result = None
    for cours in ((1, 2) if patio else (1,)):
        if cours > 1:
            prog.append((f"cour{cours}", "cour", 8))
        for ratio in (2, 3):              # pièces bien proportionnées d'abord
            result = _solve(prog, tiles, W, H, open_s, hall, living, entry, ratio)
            if result:
                break
        if result:
            break
    if not result:
        raise ValueError(f"Impossible de placer ce programme sur {len(cells)} m² sans ouvrir côté voisins : "
                         "réduisez le nombre de pièces, agrandissez le terrain ou ajoutez une limite Surface.")
    plan = _build(prog, result, open_s, hall, living, entry)
    plan["site"] = {"width": W / 2, "depth": H / 2}
    warnings = list(notes or []) + ["Esquisse à faire valider par un architecte (structure et urbanisme non vérifiés)."]
    if entry is not None:
        windowed = {i for o in plan["openings"] if o["kind"] == "window" for i in o["connected_room_ids"]}
        if any(r["type"] in ("bathroom", "wc") and r["id"] not in windowed for r in plan["rooms"]):
            warnings.append("Salle de bain / WC sans fenêtre : prévoir une ventilation mécanique (VMC).")
    if added:
        warnings.append("Pièces ajoutées pour ce grand terrain : " + ", ".join(added))
    plan["warnings"] = warnings
    return plan


def _solve(prog, tiles, W, H, open_s, hall, living, entry=None, ratio=3):
    m = cp_model.CpModel()
    R, xs, ys, areas, devs = {}, [], [], {}, []
    total = len(tiles)
    base = sum(p[2] for p in prog)
    for rid, t, ref in prog:
        side = KINDS[t][1]
        x, y = m.new_int_var(0, W, ""), m.new_int_var(0, H, "")
        w, h = m.new_int_var(side, W, ""), m.new_int_var(side, H, "")
        X, Y = m.new_int_var(0, W, ""), m.new_int_var(0, H, "")
        xs.append(m.new_interval_var(x, w, X, ""))
        ys.append(m.new_interval_var(y, h, Y, ""))
        a = m.new_int_var(side * side, total, "")
        m.add_multiplication_equality(a, [w, h])
        lo, hi = BOUNDS[t]
        m.add(a >= int(lo * 4))
        m.add(a <= int(hi * 4))
        target = min(total, round(ref * total / base))
        dev = m.new_int_var(0, total, "")
        m.add_abs_equality(dev, a - target)
        devs.append(dev * (1 if t in ("cour", "corridor") else 3))
        if t in ("corridor", "balcon"):
            narrow = m.new_bool_var("")
            m.add(w <= 4).only_enforce_if(narrow)
            m.add(h <= 4).only_enforce_if(~narrow)
        else:
            limit_ratio = 3 if t in ("cour", "wc", "bathroom", "storage") else ratio
            m.add(w <= limit_ratio * h)
            m.add(h <= limit_ratio * w)
            skew = m.new_int_var(0, max(W, H), "")
            m.add_abs_equality(skew, w - h)
            devs.append(skew * 12)
        if t == "cour":
            m.add(a <= total * 22 // 100)
        R[rid], areas[rid] = (x, y, X, Y, t), a
    for y in range(H):                      # hors terrain = obstacle
        x = 0
        while x < W:
            start = x
            while x < W and (x, y) not in tiles:
                x += 1
            if x > start:
                xs.append(m.new_interval_var(start, x - start, x, ""))
                ys.append(m.new_interval_var(y, 1, y + 1, ""))
            x += 1
    m.add_no_overlap_2d(xs, ys)
    m.add(sum(areas.values()) >= total * 92 // 100)   # presque tout le terrain
    devs.append((total - sum(areas.values())) * 8)

    def touch(a, b, need=2):
        ax, ay, aX, aY, _ = R[a]
        bx, by, bX, bY, _ = R[b]
        bs = [m.new_bool_var("") for _ in range(4)]
        oy_ = [ay <= bY - need, by <= aY - need]
        ox_ = [ax <= bX - need, bx <= aX - need]
        for lit, cons in zip(bs, [[aX == bx] + oy_, [bX == ax] + oy_, [aY == by] + ox_, [bY == ay] + ox_]):
            for c in cons:
                m.add(c).only_enforce_if(lit)
        return bs

    def runs_of(half):
        runs = []
        for v, line, s in sorted(half):
            if runs and runs[-1][:2] == [v, line] and runs[-1][3] == s:
                runs[-1][3] = s + 1
            else:
                runs.append([v, line, s, s + 1])
        return runs

    def street(rid, need=3, half=open_s):
        x, y, X, Y, _ = R[rid]
        bs = []
        for v, line, s, e in runs_of(half):
            if e - s < need:
                continue
            lo, hi, p, q = (y, Y, x, X) if v else (x, X, y, Y)
            for side in (p, q):
                b = m.new_bool_var("")
                for c in (side == line, lo <= e - need, hi >= s + need):
                    m.add(c).only_enforce_if(b)
                bs.append(b)
        return bs

    cours = [p[0] for p in prog if p[1] == "cour"]
    for rid, t, _ in prog:
        if t == "balcon":                     # loggia sur la façade, ouverte sur le séjour
            m.add_bool_or(street(rid, 5))
            m.add_bool_or(touch(rid, living, 4))
            continue
        if t in LIT and not (rid == living and any(p[1] == "balcon" for p in prog)):
            m.add_bool_or(street(rid, 5) + [b for c in cours for b in touch(rid, c, 5)])
        if rid != hall:
            links = touch(rid, hall)
            if t in ("kitchen", "cour", "bathroom", "wc") and rid != living:
                links += touch(rid, living)
            m.add_bool_or(links)
    if entry is None:
        m.add_bool_or(street(hall) + street(living))    # entrée côté Surface
    else:
        m.add_bool_or(street(hall, 3, entry) + street(living, 3, entry))
    def prefer(literals, weight):
        z = m.new_bool_var("")
        m.add_bool_or(literals).only_enforce_if(z)
        devs.append((1 - z) * weight)

    of = lambda t: [p[0] for p in prog if p[1] == t]
    for k in of("kitchen"):                  # cuisine près du séjour
        prefer(touch(k, living), 250)
    for b in of("bathroom"):                 # salle de bain près des chambres
        prefer([x for c in of("bedroom") for x in touch(b, c)], 150)
    beds = of("bedroom")
    for i, b in enumerate(beds[1:], 1):      # chambres regroupées
        prefer([x for c in beds[:i] for x in touch(b, c)], 150)
    prefer(street(living), 200)              # séjour côté rue, près de l'entrée
    for c in cours[:1]:                      # cour au centre de la vie de la maison
        prefer(touch(c, living), 150)
    m.minimize(sum(devs))
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = 20
    s.parameters.num_workers = 8
    s.parameters.random_seed = 1
    if s.solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    return _fill(prog, {k: [s.value(v) for v in r[:4]] for k, r in R.items()}, tiles)


def _fill(prog, pos, tiles):
    """Aucun vide : agrandit les pièces voisines, puis transforme le reste en rangements."""
    typ = {p[0]: p[1] for p in prog}
    order = ["cour", "living", "bedroom", "kitchen", "corridor", "storage", "bathroom", "balcon", "wc"]
    free = tiles - {(i, j) for x, y, X, Y in pos.values() for i in range(x, X) for j in range(y, Y)}
    grown = True
    while free and grown:
        grown = False
        for rid in sorted(pos, key=lambda r: order.index(typ[r])):
            x, y, X, Y = pos[rid]
            for side, strip in ((0, [(x - 1, j) for j in range(y, Y)]), (2, [(X, j) for j in range(y, Y)]),
                                (1, [(i, y - 1) for i in range(x, X)]), (3, [(i, Y) for i in range(x, X)])):
                if free.issuperset(strip):
                    pos[rid][side] += -1 if side < 2 else 1
                    free -= set(strip)
                    grown = True
                    break
    n = 0
    while free:
        x, y = min(free, key=lambda c: (c[1], c[0]))
        X, Y = x + 1, y + 1
        while (X, y) in free:
            X += 1
        while all((i, Y) in free for i in range(x, X)):
            Y += 1
        free -= {(i, j) for i in range(x, X) for j in range(y, Y)}
        n += 1
        prog.append((f"rangement{n}", "storage", 2))
        pos[f"rangement{n}"] = [x, y, X, Y]
    return {k: tuple(v) for k, v in pos.items()}


def _build(prog, pos, open_s, hall, living, entry=None):
    typ = {p[0]: p[1] for p in prog}
    own = {(i, j): k for k, (x, y, X, Y) in pos.items() for i in range(x, X) for j in range(y, Y)}
    segs = {}
    for (i, j), k in own.items():
        for v, line, s, nb in ((True, i, j, (i-1, j)), (True, i+1, j, (i+1, j)),
                               (False, j, i, (i, j-1)), (False, j+1, i, (i, j+1))):
            other = own.get(nb)
            if other != k:
                ids = tuple(sorted(filter(None, (k, other))))
                key = (v, line, s)
                segs[key] = (ids, key in open_s, 0)
    rooms, number = [], {}
    for rid, t, _ in prog:
        x, y, X, Y = pos[rid]
        number[t] = number.get(t, 0) + 1

        same = [p[0] for p in prog if p[1] == t and p[0] != "salon"]
        name = "Salon" if rid == "salon" else KINDS[t][2] + (f" {number[t]}" if len(same) > 1 else "")
        rooms.append(dict(id=rid, name=name, type=t, x=round(x/2 + .1, 2), y=round(y/2 + .1, 2),
                          w=round((X-x)/2 - .2, 2), h=round((Y-y)/2 - .2, 2)))
    groups = []
    for key in sorted(segs):
        v, line, s = key
        info = (v, line, *segs[key])
        if groups and groups[-1][0] == info and groups[-1][2] == s:
            groups[-1][2] = s + 1
        else:
            groups.append([info, s, s + 1])
    walls, openings, done = [], [], set()

    def add(kind, wid, length, width, ids, tag):
        if tag in done or length < width + .4:
            return
        for pos_ in (.2, length - width - .2, (length - width) / 2):
            if all(pos_ + width <= o["offset"] or pos_ >= o["offset"] + o["width"]
                   for o in openings if o["wall_id"] == wid):
                done.add(tag)
                openings.append(dict(id=f"{kind}-{tag}", kind=kind, wall_id=wid, offset=round(pos_, 2),
                                     width=width, connected_room_ids=ids))
                return

    for n, ((v, line, ids, street, _), s, e) in enumerate(sorted(groups, key=lambda g: g[1] - g[2])):
        p, a, b, L, wid = line/2, s/2, e/2, (e-s)/2, f"w{n}"
        walls.append(dict(id=wid, x1=p if v else a, y1=a if v else p, x2=p if v else b, y2=b if v else p,
                          thickness=.2, exterior=len(ids) == 1, adjacent_room_ids=list(ids)))
        if len(ids) == 2:
            a_, b_ = ids
            for child, parent in ((a_, b_), (b_, a_)):
                if child != hall and typ[child] == "balcon" and parent == living:
                    add("door", wid, L, .9, list(ids), child)
                    add("window", wid, L, 1.2, list(ids), "f" + living)
                elif child != hall and typ[child] != "balcon" and (parent == hall or (parent == living and typ[child] != "bedroom")):
                    add("door", wid, L, .8 if L >= 1.2 else .6, list(ids), child)
            if "cour" in (typ[a_], typ[b_]) and typ[a_] != typ[b_]:
                room = b_ if typ[a_] == "cour" else a_
                if typ[room] != "corridor":
                    add("window", wid, L, .6 if typ[room] == "bathroom" else 1.0, list(ids), "f" + room)
        elif entry is not None and ids[0] in (hall, living) and any((v, line, q) in entry for q in range(s, e)) \
                and "entree" not in done and L >= 1.3:
            add("door", wid, L, .9, [ids[0]], "entree")
        elif street and typ[ids[0]] == "balcon":          # garde-corps : vide au-dessus de 1 m
            if L >= 1.4:
                openings.append(dict(id=f"garde-corps-{wid}", kind="window", wall_id=wid, offset=.2,
                                     width=round(L - .4, 2), height=1.7, sill=1.0, connected_room_ids=[ids[0]]))
        elif street:                      # jamais d'ouverture côté Voisinage
            r = ids[0]
            if entry is None and r in (hall, living):
                add("door", wid, L, .9, [r], "entree")
            if typ[r] not in ("corridor", "cour", "wc"):
                add("window", wid, L, .6 if typ[r] == "bathroom" else 1.2, [r], "f" + r)
    if "entree" not in done:
        raise ValueError("Aucune place pour la porte d’entrée sur le côté prévu.")
    return dict(schema_version="1.0.0", unit="m", source="generated", rooms=rooms, walls=walls, openings=openings)
