"""Recover a shared orthogonal wall graph from detected pixel geometry."""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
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
        for other in merged:
            width = min(other.thickness, axis.thickness)
            if (other.horizontal != axis.horizontal or abs(other.line - axis.line) > .40 * width
                    or abs(other.thickness - axis.thickness) > .45 * max(other.thickness, axis.thickness)):
                continue
            gap_start, gap_end = min(other.hi, axis.hi), max(other.lo, axis.lo)
            gap = gap_end - gap_start
            if gap > 0:
                middle = axis.point((gap_start + gap_end) / 2)
                opening = any(p.buffer(width / 2).covers(Point(middle)) for p in detections)
                junction = any(hypot(x - middle[0], y - middle[1]) <= width for x, y in marks)
                if not ((opening and gap <= 12 * width) or (junction and gap <= width)):
                    continue
            # Keep the longer band's axis and thickness for nearly coincident fragments.
            if axis.hi - axis.lo > other.hi - other.lo:
                other.line, other.thickness = axis.line, axis.thickness
            other.lo, other.hi = min(other.lo, axis.lo), max(other.hi, axis.hi)
            break
        else:
            merged.append(axis)
    return merged


def join_axes(axes):
    for a, b in combinations(axes, 2):
        if a.horizontal == b.horizontal:
            continue
        # Half the receiving thickness connects bands ending at the other wall face.
        a_pad, b_pad = .75 * b.thickness, .75 * a.thickness
        if not (a.lo - a_pad <= b.line <= a.hi + a_pad and b.lo - b_pad <= a.line <= b.hi + b_pad):
            continue
        for wall, position, tolerance in ((a, b.line, a_pad), (b, a.line, b_pad)):
            if abs(position - wall.lo) <= tolerance:
                wall.lo = position
            elif abs(position - wall.hi) <= tolerance:
                wall.hi = position


def room_fit(shape, label, score, index, axes):
    x0, y0, x1, y1 = shape.bounds
    bounds = [x0, y0, x1, y1]
    for side, (horizontal, near) in enumerate(((False, True), (True, True), (False, False), (True, False))):
        lo, hi = (y0, y1) if not horizontal else (x0, x1)
        best = None
        for wall in axes:
            touch = min(hi, wall.hi) - max(lo, wall.lo)
            if wall.horizontal != horizontal or touch < .40 * (hi - lo):
                continue
            face = wall.line + wall.thickness * (.5 if near else -.5)
            distance = abs(face - bounds[side])
            if distance <= max(2.5, 1.55 * wall.thickness):
                item = (distance, -touch, face)
                if best is None or item < best:
                    best = item
        if best is None:
            return None
        bounds[side] = best[2]
    if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
        return None
    rectangle = box(*bounds)
    overlap = rectangle.intersection(shape).area
    iou = overlap / (rectangle.area + shape.area - overlap)
    lost = (shape.area - overlap) / shape.area
    added = (rectangle.area - overlap) / rectangle.area
    return RoomFit(f"room-{index}", label if score >= .40 else "other", tuple(bounds), iou, lost, added)


def contact_axes(wall, room):
    lo, hi, near, far = wall.span(room.bounds)
    left = abs(far - (wall.line - wall.thickness / 2)) < 1e-5
    right = abs(near - (wall.line + wall.thickness / 2)) < 1e-5
    if (left or right) and min(hi, wall.hi) > max(lo, wall.lo):
        return lo, hi
    return None


def opening_candidate(shape, walls):
    band = get_axis(shape)
    if band is None:
        return None
    ranked = []
    for i, wall in enumerate(walls):
        if wall.horizontal != band.horizontal:
            continue
        distance = abs(band.line - wall.line)
        beyond = max(wall.lo - band.lo, band.hi - wall.hi, 0)
        if distance <= .8 * wall.thickness and beyond <= .15 * wall.thickness:
            ranked.append(((distance + beyond) / wall.thickness, i))
    ranked.sort()
    if not ranked or (len(ranked) > 1 and ranked[1][0] - ranked[0][0] < .23):
        return None
    wall = walls[ranked[0][1]]
    lo, hi = max(wall.lo, band.lo), min(wall.hi, band.hi)
    if hi <= lo:
        return None
    return ranked[0][1], lo, hi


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
        fit = room_fit(shape, item.label, item.score, index, axes)
        if fit is None or fit.iou < .72 or max(fit.added_fraction, fit.lost_fraction) > .22:
            issue("irregular_room", f"Pièce {index} : rectangle et contours détectés incompatibles.")
        elif not shell.covers(box(*fit.bounds)):
            issue("room_outside_envelope", f"Pièce {index} hors de l'enveloppe détectée.")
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
        association = opening_candidate(shape, axes)
        if association is None:
            issue("ambiguous_opening", f"Baie {item.kind} : aucun mur parent unique et compatible.")
            continue
        index, lo, hi = association
        wall = axes[index]
        refs = []
        for room in rooms:
            span = contact_axes(wall, room)
            if span and span[0] - 1e-5 <= lo and hi <= span[1] + 1e-5:
                refs.append(room.id)
        if len(refs) != (1 if wall.exterior else 2):
            issue("opening_adjacency", f"Baie {item.kind} : pièces desservies incertaines.")
            continue
        offset, width = lo - wall.lo, hi - lo
        if any(b.wall == index and min(b.offset+b.width, offset+width) > max(b.offset, offset) + 1e-5 for b in bays):
            issue("overlapping_openings", "Deux baies détectées se recouvrent sur un mur.")
            continue
        bays.append(Bay(item.kind, index, offset, width, refs))
    if not any(b.kind == "door" and axes[b.wall].exterior for b in bays):
        issue("no_entrance", "Aucune porte d'entrée identifiable sur les façades détectées.")
    return Topology(axes, rooms, bays, diagnostics)
