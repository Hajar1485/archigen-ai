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


def room_fit(shape, label, score, index, axes, shell=None):
    x0, y0, x1, y1 = shape.bounds
    bounds = [x0, y0, x1, y1]
    choices = []
    for side, (horizontal, near) in enumerate(((False, True), (True, True), (False, False), (True, False))):
        lo, hi = (y0, y1) if not horizontal else (x0, x1)
        faces = {}
        for wall in axes:
            a, b = max(lo, wall.lo), min(hi, wall.hi)
            if wall.horizontal != horizontal or b <= a:
                continue
            face = wall.line + wall.thickness * (.5 if near else -.5)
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
    # An open-plan zone can have a segmentation boundary without a wall.
    # Retain that observed edge only with corroboration in both orientations.
    soft_edges = [i for i, candidates in enumerate(choices) if not candidates]
    if soft_edges:
        anchored_x = bool(choices[0] or choices[2])
        anchored_y = bool(choices[1] or choices[3])
        if not (anchored_x and anchored_y and score >= .50 and shape.area >= .86*shape.envelope.area):
            return None
        for side in soft_edges:
            choices[side] = [bounds[side]]
    best = None
    for candidate in product(*choices):
        left, top, right, bottom = candidate
        if left >= right or top >= bottom:
            continue
        rectangle = box(*candidate)
        if shell is not None and not shell.covers(rectangle):
            continue
        # A segmentation-only edge must not enclose a wall that splits the zone.
        if soft_edges and any(
            (top+w.thickness/2 < w.line < bottom-w.thickness/2 and
             min(right, w.hi)-max(left, w.lo) > .60*(right-left)) if w.horizontal
            else (left+w.thickness/2 < w.line < right-w.thickness/2 and
                  min(bottom, w.hi)-max(top, w.lo) > .60*(bottom-top)) for w in axes
        ):
            continue
        overlap = rectangle.intersection(shape).area
        iou = overlap / (rectangle.area + shape.area - overlap)
        if best is None or iou > best.iou:
            best = RoomFit(f"room-{index}", label if score >= .40 else "other", candidate, iou,
                           (shape.area-overlap)/shape.area, (rectangle.area-overlap)/rectangle.area)
    return best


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

    detected_rooms, detected_bays, axes = [], [], []
    for item in analysis.detections:
        if item.kind in ("outside", "railing"):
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

    room_regions = []
    for item, shape in detected_rooms:
        # The official decoder can union two same-class rooms across a partition.
        # Split only when detected closed wall cells explain substantially all of that polygon.
        covered = [(cell, cell.intersection(shape)) for cell in cells]
        enclosed = [piece for cell, piece in covered if piece.area >= .88 * cell.area]
        coverage = sum(piece.area for piece in enclosed) / shape.area
        if len(enclosed) > 1 and coverage >= .9 and all(piece.geom_type == "Polygon" for piece in enclosed):
            room_regions.extend((item, piece) for piece in enclosed)
        else:
            room_regions.append((item, shape))

    rooms = []
    for index, (item, shape) in enumerate(room_regions, 1):
        fit = room_fit(shape, item.label, item.score, index, axes, shell)
        if fit is None or fit.iou < .72 or max(fit.added_fraction, fit.lost_fraction) > .22:
            issue("irregular_room", f"Pièce {index} : rectangle et contours détectés incompatibles.")
        elif any(box(*r.bounds).intersection(box(*fit.bounds)).area > 1e-5 for r in rooms):
            issue("overlapping_rooms", f"Pièce {index} en conflit avec une autre pièce.")
        else:
            rooms.append(fit)

    for wall in axes:
        wall.rooms = [room.id for room in rooms if contact_axes(wall, room) is not None]
        midpoint = (wall.lo + wall.hi) / 2
        x, y = wall.point(midpoint)
        sample = wall.thickness * .65
        sides = ((x, y - sample), (x, y + sample)) if wall.horizontal else ((x - sample, y), (x + sample, y))
        inside = [shell.covers(Point(p)) for p in sides]
        wall.exterior = inside.count(True) == 1
        if not any(inside):
            issue("unconnected_wall", "Un mur est isolé hors de l'enveloppe détectée.")

    bays = []
    for item, shape in detected_bays:
        ranked = opening_candidates(shape, axes)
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
