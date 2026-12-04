"""Recover a shared orthogonal wall graph from detected pixel geometry."""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product
from math import hypot
from statistics import median

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union

from .analysis import Detection, Diagnostic, ImageAnalysis


@dataclass
class Axis:
    horizontal: bool
    line: float
    lo: float
    hi: float
    thickness: float
    rooms: list[str] = field(default_factory=list)
    exterior: bool = False

    def point(self, along):
        return (along, self.line) if self.horizontal else (self.line, along)

    def span(self, bounds):
        x0, y0, x1, y1 = bounds
        return (x0, x1, y0, y1) if self.horizontal else (y0, y1, x0, x1)


@dataclass
class RoomFit:
    id: str
    label: str
    bounds: tuple[float, float, float, float]
    iou: float
    lost_fraction: float
    added_fraction: float


@dataclass
class Bay:
    kind: str
    wall: int
    offset: float
    width: float
    rooms: list[str]


@dataclass
class Topology:
    walls: list[Axis]
    rooms: list[RoomFit]
    bays: list[Bay]
    diagnostics: list[Diagnostic]


def polygon(detection: Detection):
    return Polygon(detection.points, detection.holes)


def get_axis(poly) -> Axis | None:
    x0, y0, x1, y1 = poly.bounds
    dx, dy = x1 - x0, y1 - y0
    if min(dx, dy) <= 0 or poly.area / (dx * dy) < .77:
        return None
    horizontal = dx >= dy
    lo, hi, low_face, high_face = (x0, x1, y0, y1) if horizontal else (y0, y1, x0, x1)
    cuts = []
    for ratio in (.2, .35, .5, .65, .8):
        at = lo + (hi - lo) * ratio
        endpoints = ((at, low_face), (at, high_face)) if horizontal else ((low_face, at), (high_face, at))
        cross_section = poly.intersection(LineString(endpoints))
        if cross_section.geom_type == "LineString" and cross_section.length > 0:
            _, _, nx, ny = cross_section.bounds
            near = cross_section.bounds[1 if horizontal else 0]
            far = ny if horizontal else nx
            cuts.append(((near + far) / 2, far - near))
    if len(cuts) < 3:
        return None
    return Axis(horizontal, median(c[0] for c in cuts), lo, hi, median(c[1] for c in cuts))


def merge_axes(axes, detections, marks):
    merged = []
    for axis in sorted(axes, key=lambda w: (w.horizontal, w.line, w.lo)):
        index = 0
        while index < len(merged):
            other = merged[index]
            width = min(other.thickness, axis.thickness)
            if (other.horizontal != axis.horizontal or abs(other.line - axis.line) > .40 * width
                    or abs(other.thickness - axis.thickness) > .45 * max(other.thickness, axis.thickness)):
                index += 1
                continue
            gap_start, gap_end = min(other.hi, axis.hi), max(other.lo, axis.lo)
            gap = gap_end - gap_start
            if gap > 0:
                middle = axis.point((gap_start + gap_end) / 2)
                opening = any(p.buffer(width / 2).covers(Point(middle)) for p in detections)
                junction = any(hypot(x - middle[0], y - middle[1]) <= width for x, y in marks)
                if not ((opening and gap <= 12 * width) or (junction and gap <= width)):
                    index += 1
                    continue
            representative = max((axis, other), key=lambda w: w.hi - w.lo)
            axis = Axis(axis.horizontal, representative.line, min(other.lo, axis.lo),
                        max(other.hi, axis.hi), representative.thickness)
            merged.pop(index)
            index = 0  # A supported fragment can bridge two previously separate groups.
        merged.append(axis)
    return merged


def join_axes(axes):
    # Use the original intervals for all decisions, so an earlier snap cannot
    # manufacture support for a subsequent junction.
    snaps = []
    for wall in axes:
        endpoints = []
        for endpoint in (wall.lo, wall.hi):
            candidates = [(abs(other.line - endpoint), other.line) for other in axes
                          if other.horizontal != wall.horizontal
                          and other.lo - .75*wall.thickness <= wall.line <= other.hi + .75*wall.thickness
                          and abs(other.line - endpoint) <= .75*other.thickness]
            endpoints.append(min(candidates)[1] if candidates else endpoint)
        snaps.append(endpoints)
    for wall, (lo, hi) in zip(axes, snaps, strict=True):
        if hi > lo:
            wall.lo, wall.hi = lo, hi


def room_fit(shape, label, score, index, axes, shell=None, occupied=(), solid=None, apertures=()):
    x0, y0, x1, y1 = shape.bounds
    bounds = [x0, y0, x1, y1]
    choices, observed = [], []
    fill = shape.area / shape.envelope.area
    for side, (horizontal, near) in enumerate(((False, True), (True, True), (False, False), (True, False))):
        lo, hi = (y0, y1) if not horizontal else (x0, x1)
        faces = {}
        structural_edges = []
        for wall in axes:
            a, b = max(lo, wall.lo), min(hi, wall.hi)
            if wall.horizontal != horizontal or b <= a:
                continue
            face = wall.line + wall.thickness * (.5 if near else -.5)
            if b-a >= .30*(hi-lo):
                structural_edges.append(face)
            if abs(face - bounds[side]) <= max(2.5, 1.55 * wall.thickness):
                faces.setdefault(face, []).append((a, b))
        candidates = []
        for face, spans in faces.items():
            covered, end = 0.0, lo
            for a, b in sorted(spans):
                covered += max(0.0, b - max(a, end))
                end = max(end, b)
            if covered >= .40 * (hi - lo):
                candidates.append((abs(face - bounds[side]), -covered, face))
        choices.append([face for _, _, face in sorted(candidates)[:3]])
        # Open transitions and shallow alcoves can lie along a real contour
        # edge inside the bounding box, e.g. where a hall meets a living area.
        edges = {}
        if score >= .50 and fill >= .80:
            ring = list(shape.exterior.coords)
            for a, b in zip(ring, ring[1:]):
                along = 0 if horizontal else 1
                across = 1 - along
                if abs(a[across]-b[across]) <= 1e-5:
                    edges[a[across]] = edges.get(a[across], 0.) + abs(a[along]-b[along])
        observed.append([edge for edge, length in sorted(edges.items(), key=lambda e: -e[1])
                         if (fill >= .86 and length >= .38*(hi-lo))
                         or (length >= .30*(hi-lo)
                             and any(abs(edge-face) < 1e-5 for face in structural_edges))][:3])
    # An open-plan zone can have a segmentation boundary without a wall.
    # Retain that observed edge only with corroboration in both orientations.
    soft_edges = [i for i, candidates in enumerate(choices) if not candidates]
    can_use_observed = bool(choices[0] or choices[2]) and bool(choices[1] or choices[3]) and any(observed)
    if soft_edges and not can_use_observed:
        return None
    evidence = shape if solid is None else shape.difference(solid)
    if evidence.is_empty:
        return None
    supported = []
    for wall, lo, hi in apertures:
        for side in (-1, 1):
            # Sample just inside the wall face on both sides of the observed
            # aperture. A room across the corridor cannot claim the opening.
            near = wall.line + side * .55 * wall.thickness
            far = wall.line + side * 1.30 * wall.thickness
            probe = box(lo, min(near, far), hi, max(near, far)) if wall.horizontal else box(
                min(near, far), lo, max(near, far), hi)
            if shape.intersection(probe).area >= .64 * probe.area:
                supported.append((wall, lo, hi))
                break

    def fit(options):
        best = None
        best_value = 0.
        best_contacts = 0
        for candidate in product(*options):
            left, top, right, bottom = candidate
            if left >= right or top >= bottom:
                continue
            rectangle = box(*candidate)
            if shell is not None and not shell.covers(rectangle):
                continue
            if any(occupied_room.intersection(rectangle).area > 1e-5 for occupied_room in occupied):
                continue
            if any(
                (top+w.thickness/2 < w.line < bottom-w.thickness/2 and
                 min(right, w.hi)-max(left, w.lo) > .60*(right-left)) if w.horizontal
                else (left+w.thickness/2 < w.line < right-w.thickness/2 and
                      min(bottom, w.hi)-max(top, w.lo) > .60*(bottom-top)) for w in axes
            ):
                continue
            overlap = rectangle.intersection(evidence).area
            iou = overlap / (rectangle.area + evidence.area - overlap)
            lost = (evidence.area-overlap)/evidence.area
            added = (rectangle.area-overlap)/rectangle.area
            if iou >= .72 and max(lost, added) <= .22:
                room = RoomFit(f"room-{index}", label if score >= .40 else "other", candidate, iou, lost, added)
                contacts = 0
                for wall, lo, hi in supported:
                    span = contact_axes(wall, room)
                    if span is not None and min(hi, span[1]) - max(lo, span[0]) >= .9 * (hi - lo):
                        contacts += 1
                value = iou + .13 * contacts / max(1, len(supported))
                if value > best_value:
                    best, best_value, best_contacts = room, value, contacts
        return best, best_value, best_contacts

    best, value, contacts = fit([faces or [bounds[i]] for i, faces in enumerate(choices)])
    if (best is not None and not supported) or not can_use_observed:
        return best
    for side, faces in enumerate(choices):
        choices[side] = list(dict.fromkeys([*faces, *observed[side]]))
    alternate, alternate_value, alternate_contacts = fit(choices)
    if best is None or (alternate_contacts > contacts and alternate_value > value):
        return alternate
    return best


def clear_cells(cells, axes):
    strips = []
    for w in axes:
        line = LineString([w.point(w.lo), w.point(w.hi)])
        # Square ends represent the bounded join of two observed wall bands.
        strips.append(line.buffer(w.thickness / 2, cap_style=3))
    solid = unary_union(strips)
    free = []
    for cell in cells:
        region = cell.difference(solid)
        if region.geom_type == "MultiPolygon":
            free.extend(region.geoms)
        elif region.geom_type == "Polygon" and not region.is_empty:
            free.append(region)
    return free, solid


def separate_rooms(detections, cells, solid):
    overlaps = [[cell.intersection(shape).area for cell in cells] for _, shape in detections]
    claims = [sum(row[i] >= .65 * cell.area for row in overlaps) for i, cell in enumerate(cells)]
    for (item, shape), area_by_cell in zip(detections, overlaps, strict=True):
        free = shape.difference(solid)
        if free.is_empty:
            yield item, shape
            continue
        pieces = []
        for cell, overlap, claimants in zip(cells, area_by_cell, claims, strict=True):
            if overlap < .76 * cell.area or overlap < .08 * free.area:
                continue
            if claimants > 1:
                continue
            pieces.append((cell, overlap))
        if len(pieces) > 1 and sum(overlap for _, overlap in pieces) >= .87 * free.area:
            clipped = [cell.intersection(shape) for cell, _ in pieces]
            if all(part.geom_type == "Polygon" for part in clipped):
                yield from ((item, part) for part in clipped)
                continue
        yield item, shape


def wall_parts(axes, shell, outside, rooms, bays):
    if shell.is_empty or shell.geom_type != "Polygon":
        return axes, 0
    exterior_ring = list(shell.exterior.coords)
    parts, accessory_n = [], 0
    for wall in axes:
        outdoor_support = outside.buffer(wall.thickness) if outside is not None else None
        along, across = (0, 1) if wall.horizontal else (1, 0)
        cuts = {p[along] for p in exterior_ring if p[across] == wall.line and wall.lo < p[along] < wall.hi}
        spans = []
        points = [wall.lo, *sorted(cuts), wall.hi]
        for lo, hi in zip(points, points[1:]):
            center = list(wall.point((lo + hi) / 2))
            probes = []
            for sign in (-1, 1):
                center[across] = wall.line + sign * wall.thickness * .55
                probes.append(shell.covers(Point(center)))
            inside = tuple(probes)
            if spans and spans[-1][2] == inside:
                spans[-1] = (spans[-1][0], hi, inside)
            else:
                spans.append((lo, hi, inside))
        # Keep an outdoor-only fragment out of the dwelling model only when
        # outdoor segmentation corroborates it and no indoor object claims it.
        for lo, hi, inside in spans:
            segment = LineString([wall.point(lo), wall.point(hi)])
            band = segment.buffer(wall.thickness / 2, cap_style=2)
            outdoor = (outdoor_support is not None and not segment.intersection(shell).length
                       and segment.intersection(outdoor_support).length >= .85 * segment.length
                       and not any(band.intersects(shape) for _, shape in bays)
                       and not any(band.intersection(shape).area > .10 * band.area for _, shape in rooms))
            if outdoor:
                accessory_n += 1
            elif (not any(inside) and hi-lo <= 2.0*wall.thickness
                  and (lo == wall.lo or hi == wall.hi)
                  and any(any(other_inside) and (start == hi or stop == lo)
                          for start, stop, other_inside in spans)
                  and not any(band.intersects(shape) for _, shape in bays)):
                # Trim wall-band projections just beyond a supported junction.
                continue
            else:
                parts.append(Axis(wall.horizontal, wall.line, lo, hi, wall.thickness,
                                  exterior=inside.count(True) == 1))
    return parts, accessory_n


def contact_axes(wall, room):
    lo, hi, near, far = wall.span(room.bounds)
    left = abs(far - (wall.line - wall.thickness / 2)) < 1e-5
    right = abs(near - (wall.line + wall.thickness / 2)) < 1e-5
    if (left or right) and min(hi, wall.hi) > max(lo, wall.lo):
        return lo, hi
    return None


def opening_candidates(shape, walls):
    ranked = []
    for i, wall in enumerate(walls):
        lo, hi, near, far = wall.span(shape.bounds)
        width, depth = hi-lo, far-near
        if width <= 0 or depth > 1.2*width:
            continue
        distance = abs((near+far)/2 - wall.line)
        clipped_lo, clipped_hi = max(wall.lo, lo), min(wall.hi, hi)
        lost = width - (clipped_hi-clipped_lo)
        if clipped_lo >= clipped_hi or lost > min(.10*width, .35*wall.thickness):
            continue
        strip = LineString([wall.point(wall.lo), wall.point(wall.hi)]).buffer(wall.thickness/2, cap_style=2)
        overlap = shape.intersection(strip).area / shape.area
        if distance <= .8*wall.thickness and overlap >= .32:
            # Width versus depth still penalizes a cross-wall interpretation of almost square bays.
            rank = (distance + lost)/wall.thickness + .25*(1-overlap) + .15*depth/width
            ranked.append((rank, i, clipped_lo, clipped_hi))
    return sorted(ranked)


def opening_candidate(shape, walls):
    ranked = opening_candidates(shape, walls)
    if not ranked or (len(ranked) > 1 and ranked[1][0] - ranked[0][0] < .23):
        return None

    return ranked[0][1:]


def attached_opening(ranked, walls, rooms):
    if not ranked:
        return None
    matches = []
    for rank, index, lo, hi in ranked:
        if rank - ranked[0][0] >= .23:
            break
        wall = walls[index]
        sides = [[], []]
        for room in rooms:
            span = contact_axes(wall, room)
            if span is not None:
                _, _, near, _ = wall.span(room.bounds)
                sides[int(near > wall.line)].append((room.id, span))
        groups = [[candidate] for side in sides for candidate in side] if wall.exterior else product(*sides)
        for group in groups:
            start = max(lo, *(span[0] for _, span in group))
            end = min(hi, *(span[1] for _, span in group))
            lost = (hi-lo)-(end-start)
            if start < end and lost <= min(.10*(hi-lo), .35*wall.thickness):
                matches.append((index, start, end, [room for room, _ in group]))
    return matches[0] if len(matches) == 1 else None


def reconstruct(analysis: ImageAnalysis) -> Topology:
    diagnostics = list(analysis.diagnostics)

    def issue(code, message):
        diagnostics.append(Diagnostic(code=code, message=message))

    detected_rooms, detected_bays, outdoor_shapes, axes = [], [], [], []
    for item in analysis.detections:
        if item.kind in ("outside", "railing"):
            outside = polygon(item)
            if outside.is_valid and item.score >= .50:
                outdoor_shapes.append(outside)
            continue
        shape = polygon(item)
        if not shape.is_valid or shape.area <= 0:
            issue("invalid_polygon", f"Contour {item.kind} invalide.")
        elif item.kind == "wall":
            axis = get_axis(shape)
            if axis is None:
                issue("unsupported_wall", "Un mur ne forme pas une bande orthogonale exploitable.")
            else:
                axes.append(axis)
        elif item.kind == "room":
            detected_rooms.append((item, shape))
        else:
            detected_bays.append((item, shape))

    junctions = [j.point for j in analysis.junctions if j.channel < 13]
    axes = merge_axes(axes, [p for _, p in detected_bays], junctions)
    join_axes(axes)
    axes = [w for w in axes if w.hi > w.lo]
    if not axes or not detected_rooms:
        issue("insufficient_evidence", "Il faut des murs et des pièces détectés pour créer un plan.")
        return Topology(axes, [], [], diagnostics)

    graph = unary_union([LineString([w.point(w.lo), w.point(w.hi)]) for w in axes])
    cells = list(polygonize(graph))
    shell = unary_union(cells)
    if shell.is_empty or shell.geom_type != "Polygon" or shell.interiors:
        issue("unsupported_envelope", "Enveloppe unique fermée non vérifiée. Vérifiez les murs ou isolez un seul niveau.")

    outside = unary_union(outdoor_shapes) if outdoor_shapes else None
    axes, accessory_n = wall_parts(axes, shell, outside, detected_rooms, detected_bays)
    if accessory_n:
        diagnostics.append(Diagnostic(code="outdoor_wall_fragment", severity="warning",
                                      message=f"{accessory_n} segment(s) extérieur(s) hors du bâtiment."))
    free_cells, solid = clear_cells(cells, axes)
    room_regions = separate_rooms(detected_rooms, free_cells, solid)
    aperture_ranks = [opening_candidates(shape, axes) for _, shape in detected_bays]
    apertures = [(axes[index], lo, hi) for ranked in aperture_ranks
                 if ranked and (len(ranked) == 1 or ranked[1][0] - ranked[0][0] >= .23)
                 for _, index, lo, hi in ranked[:1]]

    rooms, occupied = [], []
    for index, (item, shape) in enumerate(room_regions, 1):
        fit = room_fit(shape, item.label, item.score, index, axes, shell, occupied, solid, apertures)
        if fit is None:
            unconstrained = occupied and room_fit(shape, item.label, item.score, index, axes, shell, solid=solid)
            if unconstrained:
                issue("overlapping_rooms", f"Pièce {index} en conflit avec une autre pièce.")
            else:
                issue("irregular_room", f"Pièce {index} : rectangle et contours détectés incompatibles.")
        else:
            rooms.append(fit)
            occupied.append(box(*fit.bounds))

    for wall in axes:
        wall.rooms = [room.id for room in rooms if contact_axes(wall, room) is not None]
        midpoint = (wall.lo + wall.hi) / 2
        x, y = wall.point(midpoint)
        sample = wall.thickness * .65
        sides = ((x, y - sample), (x, y + sample)) if wall.horizontal else ((x - sample, y), (x + sample, y))
        if not any(shell.covers(Point(p)) for p in sides):
            issue("unconnected_wall", "Un mur est isolé hors de l'enveloppe détectée.")

    bays = []
    for (item, _), ranked in zip(detected_bays, aperture_ranks, strict=True):
        association = attached_opening(ranked, axes, rooms)
        if association is None:
            if not ranked:
                issue("ambiguous_opening", f"Baie {item.kind} : aucun mur compatible.")
            else:
                issue("opening_adjacency", f"Baie {item.kind} : mur ou pièces desservies incertains.")
            continue
        index, lo, hi, refs = association
        wall = axes[index]
        offset, width = lo - wall.lo, hi - lo
        if any(b.wall == index and min(b.offset+b.width, offset+width) > max(b.offset, offset) + 1e-5 for b in bays):
            issue("overlapping_openings", "Deux baies détectées se recouvrent sur un mur.")
            continue
        bays.append(Bay(item.kind, index, offset, width, refs))
    if not any(b.kind == "door" and axes[b.wall].exterior for b in bays):
        issue("no_entrance", "Aucune porte d'entrée identifiable sur les façades détectées.")
    return Topology(axes, rooms, bays, diagnostics)
