"""Bounded fallback for failed pixel topology, in the application process."""
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import combinations, product
from time import monotonic

from shapely.geometry import LineString, box
from shapely.ops import polygonize, unary_union

from .analysis import Diagnostic
from .topology import (RoomFit, Topology, attach_opening_proposals, clear_cells, contact_axes,
                       opening_candidates, opening_diagnostics, place_openings, polygon, reconstruct)


def _room_pieces(detections, cells, solid):
    """Split a semantic mask only across real wall cycles, including partial open zones."""
    groups = []
    for item in detections:
        free = polygon(item).difference(solid)
        if free.is_empty:
            return None
        parts = [free.intersection(cell) for cell in cells]
        substantial = [part for part in parts if part.area >= .06 * free.area]
        if (len(substantial) > 1 and sum(part.area for part in substantial) >= .97 * free.area
                and all(part.geom_type == "Polygon" for part in substantial)):
            groups.extend((item, part) for part in substantial)
        else:
            groups.append((item, free))
    return groups


def _rectangles(source, group, index, axes, shell, solid):
    # Candidate coordinates come from measured wall faces and visible floor edges.
    # Small decoder protrusions should not determine the only feasible rectangle.
    bounds = group.bounds
    parts = [group] if group.geom_type == "Polygon" else list(getattr(group, "geoms", ()))
    options = []
    for side in range(4):
        across, along = side % 2, 1 - side % 2
        lo, hi = bounds[along], bounds[along+2]
        edge = bounds[side]
        span = hi - lo
        edges = Counter()
        for part in parts:
            if part.geom_type != "Polygon":
                continue
            points = list(part.exterior.coords)
            for a, b in zip(points, points[1:]):
                if abs(a[across]-b[across]) < 1e-5:
                    edges[a[across]] += abs(a[along]-b[along])
        observed = [coord for coord, length in edges.most_common()
                    if length >= .20*span and abs(coord-edge) <= .22*(bounds[across+2]-bounds[across])]
        faces = []
        for wall in axes:
            if wall.horizontal != bool(across):
                continue
            face = wall.line + (1 if side < 2 else -1)*wall.thickness/2
            extent = min(hi, wall.hi) - max(lo, wall.lo)
            if extent >= .15*span and any(abs(face-x) <= 1.55*wall.thickness for x in [edge, *observed]):
                faces.append((abs(face-edge), -extent, face))
        options.append(list(dict.fromkeys([*(x[2] for x in sorted(faces)[:3]), *observed[:2], edge]))[:4])
    candidates = []
    for bounds in product(*options):
        x, y, right, bottom = bounds
        if right <= x or bottom <= y:
            continue
        rect = box(*bounds)
        # Cheap area bound precedes polygon intersections.
        if min(rect.area, group.area) < .72*max(rect.area, group.area) or not shell.covers(rect):
            continue
        overlap = rect.intersection(group).area
        lost, added = 1-overlap/group.area, 1-overlap/rect.area
        iou = overlap/(rect.area+group.area-overlap)
        if iou < .72 or max(lost, added) > .22 or rect.intersection(solid).area > .015*rect.area:
            continue
        room = RoomFit(f"room-{index}", source.label if source.score >= .40 else "other",
                       bounds, iou, lost, added)
        contacts = [w for w in axes if contact_axes(w, room)]
        if len({w.horizontal for w in contacts}) < 2:
            continue
        # Forbid traversing even a thin full partition.
        if any(x < w.line < right and min(bottom,w.hi)-max(y,w.lo) > .60*(bottom-y)
               for w in axes if not w.horizontal) or any(
               y < w.line < bottom and min(right,w.hi)-max(x,w.lo) > .60*(right-x)
               for w in axes if w.horizontal):
            continue
        support = sum(min(w.hi, w.span(bounds)[1])-max(w.lo, w.span(bounds)[0]) for w in contacts)
        value = iou*(.8+.2*source.score) + .08*min(1., support/rect.length) - .12*added
        candidates.append((value, room))
    return sorted(candidates, key=lambda pair: -pair[0])[:16]


def _connected(lines):
    reached = {0}
    pending = [0]
    while pending:
        current = lines[pending.pop()]
        for i, other in enumerate(lines):
            if i not in reached and current.intersects(other):
                reached.add(i)
                pending.append(i)
    return len(reached) == len(lines)


def _preserves_fit(base, rooms, bays):
    """Match by floor footprint, never by IDs renumbered during cell splitting."""
    mapping = {}
    rectangles = {r.id: box(*r.bounds) for r in rooms}
    for old in base.rooms:
        floor = box(*old.bounds)
        matches = [r.id for r in rooms if r.label == old.label
                   and floor.intersection(rectangles[r.id]).area >= .78*max(floor.area, rectangles[r.id].area)]
        if len(matches) != 1 or matches[0] in mapping.values():
            return False
        mapping[old.id] = matches[0]
    placed = {(b.kind, b.wall, b.offset, b.width, tuple(b.rooms)) for b in bays}
    return all((b.kind, b.wall, b.offset, b.width, tuple(mapping[r] for r in b.rooms)) in placed
               for b in base.bays)


def _review_splits(analysis, groups, rooms, recovered, solid, base):
    """Offer complete wall-separated splits, never a subset of a source mask."""
    sources = {id(d): i for i, d in enumerate(analysis.detections)}
    by_source = defaultdict(list)
    for index, (item, _) in enumerate(groups, 1):
        by_source[sources[id(item)]].append(f"room-{index}")
    fitted = {r.id: r.bounds for r in rooms}
    # Replaying just a split cannot reproduce a simultaneous change to a
    # neighbouring room. Don't offer a one-click correction in that case.
    existing = {tuple(round(v, 5) for v in r.bounds) for r in base.rooms}
    if not existing <= {tuple(round(v, 5) for v in r.bounds) for r in rooms}:
        return {}
    adjacent = {room for bay in recovered for room in bay.rooms}
    splits = {}
    for source, ids in by_source.items():
        if len(ids) < 2 or not adjacent.intersection(ids) or not set(ids) <= fitted.keys():
            continue
        bounds = [fitted[key] for key in ids]
        if all(tuple(round(v, 5) for v in b) in existing for b in bounds):
            continue
        floor = unary_union([box(*b) for b in bounds])
        original = polygon(analysis.detections[source]).difference(solid)
        if floor.intersection(original).area >= .88*max(original.area, floor.area):
            splits[source] = bounds
    return splits


def _solve_graph(analysis, base, deadline, *, draft=False):
    # Only the coupled room/attachment stages can be replaced by this solver.
    replaceable = {"irregular_room", "overlapping_rooms", "opening_adjacency",
                   "ambiguous_opening", "no_entrance", "overlapping_openings"}
    if draft:
        replaceable.add("unconnected_wall")
    if any(d.severity == "error" and d.code not in replaceable for d in base.diagnostics):
        return None
    axes = base.walls
    if not axes or len(axes) > 80:
        return None
    lines = [LineString([w.point(w.lo), w.point(w.hi)]) for w in axes]
    connected = _connected(lines)
    if not connected and not draft:
        return None
    cells = list(polygonize(unary_union(lines)))
    shell = unary_union(cells)
    if shell.geom_type != "Polygon" or shell.interiors:
        return None
    clear, solid = clear_cells(cells, axes)
    groups = _room_pieces([d for d in analysis.detections if d.kind == "room"], clear, solid)
    openings = [(i, d, polygon(d)) for i, d in enumerate(analysis.detections)
                if i not in analysis.opening_proposals and d.kind in ("door", "window")]
    if not groups or len(groups) > 24 or not openings or len(openings) > 48:
        return None
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    choices, terms, missing = [], [], []
    for index, (source, group) in enumerate(groups, 1):
        if monotonic() >= deadline:
            return None
        fits = _rectangles(source, group, index, axes, shell, solid)
        if not fits:
            if draft:
                missing.append(Diagnostic(code="irregular_room",
                    message=f"Zone {index} : contour à corriger sur le réseau de murs."))
                continue
            return None
        options = []
        for score, room in fits:
            var = model.new_bool_var("")
            terms.append(round(1000*score)*var)
            options.append((var, room))
        model.add_exactly_one(v for v, _ in options)
        choices.append(options)
    for first, second in combinations(choices, 2):
        if monotonic() >= deadline:
            return None
        for (a, r), (b, s) in product(first, second):
            x, y, xx, yy = r.bounds
            X, Y, XX, YY = s.bounds
            if min(xx, XX) > max(x, X)+1e-7 and min(yy, YY) > max(y, Y)+1e-7:
                model.add_at_most_one(a, b)
    ranks = [opening_candidates(shape, axes) for _, _, shape in openings]
    entrances = []
    on_wall = defaultdict(list)
    for (source, opening, _), ranked in zip(openings, ranks, strict=True):
        if monotonic() >= deadline:
            return None
        parents = []
        for cost, i, lo, hi in ranked:
            if cost-ranked[0][0] >= .23:
                break
            wall = axes[i]
            sides = [[], []]
            for var, room in (option for group in choices for option in group):
                span = contact_axes(wall, room)
                if span and hi-lo-(min(hi, span[1])-max(lo, span[0])) <= min(.10*(hi-lo), .35*wall.thickness):
                    sides[int(wall.span(room.bounds)[2] > wall.line)].append(var)
            parent = model.new_bool_var("")
            for side in ([sides[0]+sides[1]] if wall.exterior else sides):
                model.add(sum(side) >= parent)
            # Intervals may be clipped at a supported jamb by the existing attachment
            # routine. Even maximal allowed clipping cannot separate overlapping cores.
            clip = min(.10*(hi-lo), .35*wall.thickness)
            for other_start, other_end, other in on_wall[i]:
                if min(hi-clip, other_end) > max(lo+clip, other_start)+1e-5:
                    model.add_at_most_one(parent, other)
            on_wall[i].append((lo+clip, hi-clip, parent))
            parents.append(parent)
            if wall.exterior and opening.kind == "door":
                entrances.append(parent)
            terms.append(-round(100*cost*opening.score)*parent)
        if draft and source in base.unresolved_openings:
            # One unsupported bay must not suppress an entire connected set of
            # room faces. A deferred observation remains an explicit error.
            deferred = model.new_bool_var("")
            parents.append(deferred)
            terms.append(-round(1000*opening.score)*deferred)
        if not parents:
            return None
        model.add_exactly_one(parents)
    if not draft:
        if not entrances:
            return None
        model.add(sum(entrances) >= 1)
    model.maximize(sum(terms))
    remaining = deadline-monotonic()
    if remaining <= 0:
        return None
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = min(1., remaining)
    if solver.solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    rooms = [room for options in choices for var, room in options if solver.value(var)]
    floor = unary_union([box(*room.bounds) for room in rooms])
    interior = shell.difference(solid)
    observed = unary_union([part for _, part in groups])
    covered = (floor.intersection(interior).area >= .86*interior.area
               and floor.intersection(observed).area >= .88*observed.area)
    bays, pending = place_openings(openings, axes, rooms, ranks)
    errors = list(opening_diagnostics(analysis, axes, bays, pending))
    walls = [replace(w, rooms=[r.id for r in rooms if contact_axes(w, r)]) for w in axes]
    warnings = [d for d in base.diagnostics if d.severity == "warning"]
    if draft:
        if (not pending.keys() < base.unresolved_openings.keys()
                or not _preserves_fit(base, rooms, bays)):
            return None
        errors.extend(missing)
        errors.extend(d for d in base.diagnostics if d.code == "unconnected_wall" and d.severity == "error")
        if not connected:
            errors.append(Diagnostic(code="unconnected_wall",
                message="Une cloison reste isolée. Vérifiez ses extrémités avant de valider."))
        if not covered and not missing:
            errors.append(Diagnostic(code="irregular_room", message="Surface intérieure à vérifier."))
        # Partial optimization is for repair only. Never promote its result to
        # an automatic plan, even if an optional proposal later adds an entrance.
        if not any(d.code != "no_entrance" for d in errors):
            return None
        warnings.append(Diagnostic(code="partial_wall_fit", severity="warning",
            message="Ajustement partiel sur les murs détectés. Vérifiez les zones restantes."))
        previous = {(b.kind, b.wall, b.offset, b.width) for b in base.bays}
        recovered = [b for b in bays if (b.kind, b.wall, b.offset, b.width) not in previous]
        splits = _review_splits(analysis, groups, rooms, recovered, solid, base)
        fragments = {i: bounds for i, bounds in base.room_fragments.items() if i not in splits
                     and all(any(box(*b).equals_exact(box(*r.bounds), 1e-5) for r in rooms) for b in bounds)}
        return Topology(walls, rooms, bays, warnings + errors, pending, fragments, room_splits=splits)
    if errors or not covered:
        return None
    warnings.append(Diagnostic(code="global_fit", severity="warning",
                               message="Pièces et baies ajustées ensemble sur les murs détectés."))
    return Topology(walls, rooms, bays, warnings)


def _wall_graphs(analysis):
    # Only replacements supplied by the dense CV stage are admissible. A wall
    # hypothesis is fixed during its subproblem so room and bay constraints
    # always see the same face positions and the same polygonized envelope.
    costs = []
    for i, candidate in analysis.wall_alternatives.items():
        if (not 0 <= i < len(analysis.detections) or candidate.kind != "wall"
                or analysis.detections[i].kind != "wall"):
            return
        original = polygon(analysis.detections[i])
        change = original.symmetric_difference(polygon(candidate))
        costs.append((change.area / max(original.area, 1.) / max(candidate.score, .05), i))
    if not costs:
        return
    ordered = [i for _, i in sorted(costs)]
    subsets = [(i,) for i in ordered[:2]] if len(ordered) > 1 else []
    subsets.append(tuple(ordered))
    for indices in subsets:
        walls = list(analysis.detections)
        for i in indices:
            walls[i] = analysis.wall_alternatives[i]
        yield analysis.model_copy(update={"detections": walls})


def resolve(analysis):
    """Resolve the primary architecture before considering dense opening proposals."""
    return attach_opening_proposals(analysis, _resolve_primary(analysis))


def _resolve_primary(analysis):
    """Preserve existing successes. Prefer the observed wall graph over any extension."""
    base = reconstruct(analysis)
    if (not any(d.severity == "error" for d in base.diagnostics)
            or len(analysis.detections)-len(analysis.opening_proposals) > 150):
        return base
    deadline = monotonic()+3.
    result = _solve_graph(analysis, base, deadline)
    if result is not None:
        return result
    for trial in _wall_graphs(analysis):
        if monotonic() >= deadline:
            break
        result = _solve_graph(trial, reconstruct(trial), deadline)
        if result is not None:
            result.diagnostics.append(Diagnostic(code="global_wall_fit", severity="warning",
                message="Raccords de murs retenus selon le masque dense et la géométrie des pièces."))
            return result
    if (base.unresolved_openings and monotonic() < deadline
            and any(d.code in {"irregular_room", "overlapping_rooms"} for d in base.diagnostics)):
        draft = _solve_graph(analysis, base, deadline, draft=True)
        if draft is not None:
            if analysis.opening_proposals:
                prior = attach_opening_proposals(analysis, base)
                trial = attach_opening_proposals(analysis, draft)
                if not _preserves_fit(prior, trial.rooms, trial.bays):
                    return base
            return draft
    return base
