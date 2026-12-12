"""Turn measured or traced wall bands into the existing calibrated plan geometry."""
from itertools import pairwise
from statistics import median

from shapely.geometry import LineString, Point, box
from shapely.ops import polygonize, unary_union

from common.schema import FloorSpace
from .analysis import Diagnostic
from .topology import (RoomFit, Topology, contact_axes, face_contact, get_axis, join_axes,
                       opening_candidates, opening_diagnostics, opening_span, place_openings, polygon)


def _pieces(shape):
    if shape.is_empty:
        return
    if shape.geom_type == "Polygon":
        yield shape
    elif hasattr(shape, "geoms"):
        for part in shape.geoms:
            yield from _pieces(part)


def _sweep(floor, along):
    """Partition an orthogonal surface into exact rectangles without adding walls."""
    rings = [floor.exterior, *floor.interiors]
    cuts = sorted({p[along] for ring in rings for p in ring.coords})
    if len(cuts) > 128:
        return []
    result, previous = [], {}
    for lo, hi in pairwise(cuts):
        band = list(floor.bounds)
        band[along], band[along+2] = lo, hi
        current = {}
        for part in _pieces(floor.intersection(box(*band))):
            bounds = list(part.bounds)
            if abs(part.area-box(*bounds).area) > 1e-5:
                return []
            key = bounds[1-along], bounds[3-along]
            if key in previous:
                bounds = previous[key]
                bounds[along+2] = hi
            else:
                result.append(bounds)
            current[key] = bounds
        previous = current
    return [tuple(b) for b in result]


def _zones(floor, walls, spans):
    def quality(rectangles):
        contacts = sum(any((face := face_contact(walls[i], rect))
                           and opening_span(lo, hi, walls[i], [face]) for rect in rectangles)
                       for i, lo, hi in spans)
        return contacts, -len(rectangles)

    options = [_sweep(floor, axis) for axis in (0, 1)]
    return max((parts for parts in options if parts), key=quality, default=[])


def from_bands(analysis):
    walls, openings, marked = [], [], []
    issues = []

    def error(code, message):
        issues.append(Diagnostic(code=code, message=message))

    for i, item in enumerate(analysis.detections):
        shape = polygon(item)
        if item.kind == "wall":
            axis = get_axis(shape)
            if axis is None or axis.hi-axis.lo < axis.thickness:
                error("unsupported_wall", "Retracez le mur en suivant ses deux bords.")
            else:
                walls.append(axis)
        elif item.kind in ("door", "window"):
            openings.append((i, item, shape))
        elif item.kind == "room":
            marked.append(shape)
    if len(walls) < 4 or len(walls) > 100 or len(openings) > 100:
        error("insufficient_evidence", "Tracez le contour fermé du logement puis les cloisons et les baies.")
        return Topology(walls, [], [], issues)
    join_axes(walls)
    lines = [LineString([w.point(w.lo), w.point(w.hi)]) for w in walls]
    network = unary_union(lines)
    shell = unary_union(list(polygonize(network)))
    if shell.is_empty or shell.geom_type != "Polygon" or shell.interiors:
        error("unsupported_envelope", "Vérifiez les angles et fermez le contour extérieur du logement.")
        return Topology(walls, [], [], issues)
    if sum(line.length for line in lines) > network.length + 1e-5:
        error("unconnected_wall", "Des murs se superposent. Gardez un seul tracé par mur.")
    for wall, line in zip(walls, lines, strict=True):
        wall.exterior = shell.boundary.covers(line)
        if not shell.covers(line) or (not wall.exterior and line.intersection(shell.boundary).length > 1e-5):
            error("unconnected_wall", "Vérifiez les murs qui dépassent ou longent partiellement la façade.")
    # At a corner both bands extend to the outside face of the other band.
    # Flat, centreline-only caps would leave tiny notches in the floor.
    strips = []
    for w in walls:
        ends = []
        for sign, end in ((-1, w.lo), (1, w.hi)):
            cap = max((v.thickness/2 for v in walls if v.horizontal != w.horizontal
                       and v.line == end and v.lo <= w.line <= v.hi), default=0)
            ends.append(w.point(end + sign*cap))
        strips.append(LineString(ends).buffer(w.thickness/2, cap_style=2))
    solid = unary_union(strips)
    floor = shell.difference(solid)
    physical_spaces = sorted(_pieces(floor), key=lambda part: (part.bounds[1], part.bounds[0]))
    ranks = [opening_candidates(shape, walls) for _, _, shape in openings]
    spans = [ranked[0][1:] for ranked in ranks if len(ranked) == 1]
    rooms = []
    for zone in marked:
        if not floor.covers(zone):
            error("overlapping_rooms", "La pièce tracée dépasse un mur ou recouvre une autre pièce.")
            continue
        rooms.append(RoomFit(f"room-{len(rooms)+1}", "other", zone.bounds, 1, 0, 0))
        floor = floor.difference(zone)
    thickness = median(w.thickness for w in walls)
    for region in _pieces(floor):
        parts = _zones(region, walls, spans)
        if not parts or len(rooms)+len(parts) > 100:
            error("irregular_room", "Vérifiez les contours des pièces.")
            break
        for bounds in parts:
            rooms.append(RoomFit(f"room-{len(rooms)+1}", "other", bounds, 1, 0, 0))
    if not rooms or shell.area < 25*thickness**2:
        error("insufficient_evidence", "Le contour ne délimite pas de logement exploitable.")
    for w in walls:
        w.rooms = [r.id for r in rooms if contact_axes(w, r)]
    bays, pending = place_openings(openings, walls, rooms, ranks)
    issues.extend(opening_diagnostics(analysis, walls, bays, pending))
    spaces = []
    centres = {room.id: box(*room.bounds).centroid for room in rooms}
    for region in physical_spaces:
        members = [room_id for room_id, point in centres.items() if region.contains(point)]
        if not members:
            continue
        labels = [label.text for label in analysis.room_labels if region.contains(Point(label.point))]
        spaces.append(FloorSpace(id=f"space-{len(spaces)+1}", name=" / ".join(dict.fromkeys(labels))[:120],
                                 room_ids=members))
    issues.append(Diagnostic(code="floor_zones", severity="warning",
        message="Comparez chaque baie au dessin. Les espaces ouverts sont découpés en zones rectangulaires sans ajouter de cloisons."))
    return Topology(walls, rooms, bays, issues, pending, spaces=spaces)
