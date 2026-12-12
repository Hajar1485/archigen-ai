"""Recover a shared orthogonal wall graph from detected pixel geometry."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from itertools import product
from math import hypot
from statistics import median

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union

from common.schema import FloorSpace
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
    unresolved_openings: dict[int, str] = field(default_factory=dict)
    room_fragments: dict[int, list[tuple[float, float, float, float]]] = field(default_factory=dict)
    accepted_openings: set[int] = field(default_factory=set)
    room_splits: dict[int, list[tuple[float, float, float, float]]] = field(default_factory=dict)
    spaces: list[FloorSpace] = field(default_factory=list)

    def pixel_preview(self):
        """Geometry in the EXIF-oriented input raster, including partial fits."""
        def span(wall, lo, hi):
            return [wall.point(lo), wall.point(hi)]

        return {"rooms": [r.bounds for r in self.rooms],
                "walls": [span(w, w.lo, w.hi) for w in self.walls],
                "wall_widths": [w.thickness for w in self.walls],
                "openings": [{"kind": b.kind, "points": span(self.walls[b.wall],
                             self.walls[b.wall].lo+b.offset, self.walls[b.wall].lo+b.offset+b.width)}
                             for b in self.bays]}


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
        for near_end, endpoint in enumerate((wall.lo, wall.hi)):
            candidates = [other for other in axes
                          if other.horizontal != wall.horizontal
                          and other.lo - .75*wall.thickness <= wall.line <= other.hi + .75*wall.thickness
                          and abs(other.line - endpoint) <= .75*other.thickness]
            if not candidates:
                endpoints.append(endpoint)
                continue
            best = min(candidates, key=lambda other: (abs(other.line-endpoint), other.line))
            # A facade can step in thickness at this junction. When its two
            # measured bands share a face and arrive from opposite directions,
            # the connecting partition must reach both centerlines.
            if abs(best.lo-wall.line) <= .75*wall.thickness:
                arriving = [other for other in candidates if abs(other.hi-wall.line) <= .75*wall.thickness]
            elif abs(best.hi-wall.line) <= .75*wall.thickness:
                arriving = [other for other in candidates if abs(other.lo-wall.line) <= .75*wall.thickness]
            else:
                arriving = []
            shared = [other.line for other in arriving if other is not best and any(
                abs((other.line + side*other.thickness/2)-(best.line + side*best.thickness/2))
                <= .15*min(other.thickness, best.thickness) for side in (-1, 1))]
            endpoints.append((max if near_end else min)(best.line, *shared) if shared else best.line)
        snaps.append(endpoints)
    for wall, (lo, hi) in zip(axes, snaps, strict=True):
        if hi > lo:
            wall.lo, wall.hi = lo, hi


def room_fit(shape, label, score, index, axes, shell=None, occupied=(), solid=None, apertures=(), neighbors=()):
    x0, y0, x1, y1 = shape.bounds
    bounds = [x0, y0, x1, y1]
    choices, observed, partial_faces = [], [], []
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
            if b-a >= .20*(hi-lo):
                structural_edges.append(face)
            if abs(face - bounds[side]) <= max(2.5, 1.55 * wall.thickness):
                faces.setdefault(face, []).append((a, b))
        candidates, partial = [], []
        for face, spans in faces.items():
            covered, end = 0.0, lo
            for a, b in sorted(spans):
                covered += max(0.0, b - max(a, end))
                end = max(end, b)
            if covered >= .40 * (hi - lo):
                candidates.append((abs(face - bounds[side]), -covered, face))
            elif covered >= .17 * (hi - lo):
                partial.append((abs(face - bounds[side]), -covered, face))
        choices.append([face for _, _, face in sorted(candidates)[:3]])
        partial_faces.append([face for _, _, face in sorted(partial)[:2]])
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
                         or (length >= .20*(hi-lo)
                             and any(abs(edge-face) < 1e-5 for face in structural_edges))][:3])
    # An open-plan zone can have a segmentation boundary without a wall.
    # Retain that observed edge only with corroboration in both orientations.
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
                side_index = (1 if wall.horizontal else 0) if side > 0 else (3 if wall.horizontal else 2)
                face = wall.line + side * wall.thickness/2
                if abs(face-bounds[side_index]) <= 1.55*wall.thickness and face not in choices[side_index]:
                    choices[side_index].append(face)
                break

    soft_edges = [i for i, candidates in enumerate(choices) if not candidates]
    anchored = bool(choices[0] or choices[2]) and bool(choices[1] or choices[3])
    if not anchored and score >= .50 and fill >= .90 and len(soft_edges) == 2:
        # A pass-through zone can have two structural sides and two open ends.
        # Require an observed adjacent floor contour at both ends of the zone.
        parallel_ends = soft_edges in ([0, 2], [1, 3])
        if parallel_ends:
            linked = []
            for side in soft_edges:
                across = side % 2
                along = 1-across
                start, end = bounds[along], bounds[along+2]
                edge = bounds[side]
                line = LineString([(start, edge), (end, edge)] if across == 1 else [(edge, start), (edge, end)])
                direction = -1 if side < 2 else 1
                tolerance = min(3., .02*(end-start))
                linked.append(any((region.bounds[across if direction < 0 else across+2] - edge)*direction > tolerance
                                  and line.intersection(region.boundary.buffer(tolerance)).length >= .50*line.length
                                  for region in neighbors))
            anchored = all(linked)
    if soft_edges and not (anchored and (any(observed) or (score >= .50 and fill >= .86 and any(partial_faces)))):
        return None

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
    if not anchored or (best is not None and not supported):
        return best
    if best is None and fill >= .86 and score >= .50:
        # A nearly coincident neighboring floor edge can constrain a soft seam.
        # Keep the cut local to the detected bounds and require substantial shared span.
        for side, (axis, other_side) in enumerate(((0, 2), (1, 3), (0, 0), (1, 1))):
            across = 1-axis
            span = bounds[across+2]-bounds[across]
            tolerance = .14*(bounds[axis+2]-bounds[axis])
            observed[side].extend(partial_faces[side])
            for neighbor in occupied:
                nearby = neighbor.bounds
                edge = nearby[other_side]
                overlap = min(bounds[across+2], nearby[across+2])-max(bounds[across], nearby[across])
                seam_tolerance = min(2.5, .02*span)
                edge_lo, edge_hi = max(bounds[across], nearby[across]), min(bounds[across+2], nearby[across+2])
                edge_segment = LineString(((edge, edge_lo), (edge, edge_hi)) if axis == 0 else
                                          ((edge_lo, edge), (edge_hi, edge))) if overlap > 0 else None
                observed_seam = (edge_segment is not None and
                                 edge_segment.intersection(shape.boundary.buffer(seam_tolerance)).length >= .65*overlap)
                if overlap >= .15*span and (abs(edge-bounds[side]) <= tolerance or observed_seam):
                    observed[side].append(edge)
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


def corner_projection(wall, lo, hi, axes, shell):
    """Recognize a thin wall end beyond a supported exterior corner."""
    length = hi-lo
    for end, direction in ((lo, -1), (hi, 1)):
        corner = Point(wall.point(end))
        if not shell.boundary.covers(corner):
            continue
        continuations = [other for other in axes
                         if other is not wall and other.horizontal == wall.horizontal and other.line == wall.line
                         and (other.lo if direction > 0 else other.hi) == end
                         and other.thickness >= 2*wall.thickness and other.hi-other.lo >= 2*length]
        transverse = [other for other in axes if other.horizontal != wall.horizontal and other.line == end
                      and other.lo <= wall.line <= other.hi and other.thickness >= 2*wall.thickness]
        if any(length <= 2*min(a.thickness, b.thickness)
               and shell.boundary.intersection(LineString([a.point(a.lo), a.point(a.hi)])).length >= length
               and shell.boundary.intersection(LineString([b.point(b.lo), b.point(b.hi)])).length >= length
               for a in continuations for b in transverse):
            return True
    return False


def wall_parts(axes, shell, outside, rooms, bays, railings=()):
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
            outdoor = False
            if not segment.intersection(shell).length:
                meets_facade = segment.intersects(shell.boundary)
                coverage = (segment.intersection(outdoor_support).length / segment.length
                            if outdoor_support is not None else 0.)
                enclosure_free = not any(band.intersects(shape) for _, shape in bays) and not any(
                    band.intersection(shape).area > .10 * band.area for _, shape in rooms)
                opposite_rail = False
                if meets_facade and enclosure_free and coverage < .35:
                    for rail in railings:
                        ra, rb, near, far = wall.span(rail.bounds)
                        if (min(hi, rb)-max(lo, ra) >= .70*(hi-lo) and far-near <= 2*wall.thickness
                                and wall.thickness < min(abs(wall.line-near), abs(wall.line-far))
                                <= 4*(hi-lo) and rail.distance(shell.boundary) <= 2*wall.thickness):
                            opposite_rail = True
                            break
                outdoor = enclosure_free and (coverage >= .85 or (meets_facade and (
                    coverage >= .35 or opposite_rail or corner_projection(wall, lo, hi, axes, shell))))
            if outdoor:
                accessory_n += 1
            elif (not any(inside) and hi-lo <= 2.5*wall.thickness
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


def face_contact(wall, bounds):
    lo, hi, near, far = wall.span(bounds)
    left = abs(far - (wall.line - wall.thickness / 2)) < 1e-5
    right = abs(near - (wall.line + wall.thickness / 2)) < 1e-5
    if (left or right) and min(hi, wall.hi) > max(lo, wall.lo):
        return lo, hi
    return None


def contact_axes(wall, room):
    return face_contact(wall, room.bounds)


def opening_span(lo, hi, wall, spans):
    """Intersect the whole aperture with every required wall-face contact."""
    start = max(lo, *(span[0] for span in spans))
    end = min(hi, *(span[1] for span in spans))
    if start < end and (hi-lo)-(end-start) <= min(.10*(hi-lo), .35*wall.thickness):
        return start, end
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
            span = opening_span(lo, hi, wall, [span for _, span in group])
            if span is not None:
                matches.append((index, *span, [room for room, _ in group]))
    return matches[0] if len(matches) == 1 else None


def opening_room_regions(detections, cells, walls, ranks, solid):
    """Recover room faces from rectangular wall cells claimed by one room mask."""
    apertures = [ranked[0][1:] for ranked in ranks if len(ranked) == 1]
    if not apertures or len(detections) > 24 or len(cells) > 80:
        return [], {}
    claimed = {}
    for cell in cells:
        if cell.area < .98 * box(*cell.bounds).area:
            continue
        owners = [(i, shape.intersection(cell)) for i, (_, shape) in enumerate(detections)]
        owners = [(i, part) for i, part in owners if part.area >= .65 * cell.area]
        if len(owners) != 1:
            continue
        i, part = owners[0]
        if part.geom_type != "Polygon" or part.area < .90 * cell.area:
            continue
        if any((span := face_contact(walls[w], cell.bounds))
               and opening_span(lo, hi, walls[w], [span]) for w, lo, hi in apertures):
            claimed.setdefault(i, []).append((cell, part))
    regions = []
    fragments = {}
    for i, (item, shape) in enumerate(detections):
        parts = claimed.get(i, ())
        free = shape.difference(solid)
        remainder = free.difference(unary_union([cell for cell, _ in parts])) if parts else free
        if not parts or remainder.area < .08 * free.area:
            regions.append((item, shape))
            continue
        if remainder.geom_type != "Polygon" or any(part.area < .08 * free.area for _, part in parts):
            regions.append((item, shape))
            continue
        fragments[i] = [f"room-{j}" for j in range(len(regions)+1, len(regions)+len(parts)+1)]
        regions.extend((item, part) for _, part in parts)
        regions.append((item, remainder))
    return regions, fragments


def place_openings(detected_bays, axes, rooms, ranks):
    bays, issues = [], {}
    for (source, item, _), ranked in zip(detected_bays, ranks, strict=True):
        match = attached_opening(ranked, axes, rooms)
        if match is None:
            issues[source] = "opening_adjacency" if ranked else "ambiguous_opening"
            continue
        index, lo, hi, refs = match
        wall = axes[index]
        if not append_bay(bays, Bay(item.kind, index, lo-wall.lo, hi-lo, refs), wall.thickness):
            issues[source] = "overlapping_openings"
    return bays, issues


def opening_diagnostics(analysis, axes, bays, issues):
    for source, code in issues.items():
        kind = analysis.detections[source].kind
        message = {
            "ambiguous_opening": f"Baie {kind} : aucun mur compatible.",
            "opening_adjacency": f"Baie {kind} : mur ou pièces desservies incertains.",
            "overlapping_openings": "Deux baies détectées se recouvrent sur un mur.",
        }
        yield Diagnostic(code=code, message=message[code])
    if not any(b.kind == "door" and axes[b.wall].exterior for b in bays):
        yield Diagnostic(code="no_entrance", message="Aucune porte d'entrée identifiable sur les façades détectées.")


def align_open_zone_seams(rooms, evidence_by_id, axes, ranks):
    """Move a virtual seam off a facade aperture, preserving the floor union."""
    for ranked in ranks:
        if len(ranked) != 1 or attached_opening(ranked, axes, rooms) is not None:
            continue
        _, index, lo, hi = ranked[0]
        wall = axes[index]
        if not wall.exterior:
            continue
        touching = [(j, *span) for j, room in enumerate(rooms)
                    if (span := contact_axes(wall, room)) is not None and min(hi, span[1]) > max(lo, span[0])]
        if len(touching) != 2:
            continue
        (i, start, seam), (j, right_start, end) = sorted(touching, key=lambda part: part[1])
        if not (start <= lo < seam == right_start < hi <= end):
            continue
        first, second = rooms[i], rooms[j]
        first_span, second_span = wall.span(first.bounds), wall.span(second.bounds)
        if first_span[2:] != second_span[2:]:
            continue
        across_start, across_end = first_span[2:]
        if any(w.horizontal != wall.horizontal and min(w.hi, across_end) > max(w.lo, across_start)
               and lo-w.thickness/2 < w.line < hi+w.thickness/2 for w in axes):
            continue
        along = 0 if wall.horizontal else 1
        previously_attached = [(r, attached_opening(r, axes, rooms)) for r in ranks if r]
        for target in sorted((lo, hi), key=lambda value: abs(value-seam)):
            left, right = list(first.bounds), list(second.bounds)
            left[along+2] = right[along] = target
            trial = list(rooms)
            acceptable = True
            for position, bounds in ((i, left), (j, right)):
                source = evidence_by_id[rooms[position].id]
                rectangle = box(*bounds)
                overlap = source.intersection(rectangle).area
                lost, added = 1-overlap/source.area, 1-overlap/rectangle.area
                iou = overlap/(source.area + rectangle.area-overlap)
                if iou < .72 or max(lost, added) > .22:
                    acceptable = False
                    break
                trial[position] = replace(rooms[position], bounds=tuple(bounds), iou=iou,
                                          lost_fraction=lost, added_fraction=added)
            if (acceptable and attached_opening(ranked, axes, trial) is not None
                    and all(previous is None or attached_opening(r, axes, trial) == previous
                            for r, previous in previously_attached)):
                rooms[:] = trial
                break


def append_bay(bays, bay, thickness):
    """Unshare a rounding-overlapped jamb for two otherwise distinct windows."""
    overlaps = [other for other in bays if other.wall == bay.wall
                and min(other.offset+other.width, bay.offset+bay.width) > max(other.offset, bay.offset) + 1e-5]
    if overlaps:
        if len(overlaps) != 1:
            return False
        other = overlaps[0]
        first, second = sorted((other, bay), key=lambda b: b.offset)
        overlap = first.offset + first.width - second.offset
        end = second.offset + second.width
        if (first.kind != "window" or second.kind != "window" or first.rooms != second.rooms
                or not first.offset < second.offset < first.offset+first.width < end
                or overlap > min(.15*thickness, .08*min(first.width, second.width))):
            return False
        boundary = second.offset + overlap/2
        first.width = boundary - first.offset
        second.offset, second.width = boundary, end-boundary
    bays.append(bay)
    return True


def attach_opening_proposals(analysis, topology):
    """Try dense proposals on final walls without changing established architecture."""
    if not analysis.opening_proposals or not topology.rooms:
        return topology
    bays = list(topology.bays)
    accepted = set()
    primary = [polygon(item) for i, item in enumerate(analysis.detections)
               if i not in analysis.opening_proposals and item.kind in ("door", "window")]
    for source, strong in analysis.opening_proposals.items():
        if not strong:
            continue
        item = analysis.detections[source]
        shape = polygon(item)
        if any(shape.intersection(other).area >= .35*min(shape.area, other.area) for other in primary):
            continue
        candidate = opening_candidate(shape, topology.walls)
        if candidate is None:
            continue
        index, lo, hi = candidate
        wall = topology.walls[index]
        start, end, near, far = wall.span(shape.bounds)
        if end-start < 2*(far-near) or abs((near+far)/2-wall.line) > .40*wall.thickness:
            continue
        match = attached_opening([(0, index, lo, hi)], topology.walls, topology.rooms)
        if match is None:
            continue
        _, lo, hi, rooms = match
        offset, width = lo-wall.lo, hi-lo
        if any(b.wall == index and min(hi-wall.lo, b.offset+b.width) > max(offset, b.offset)
               for b in bays):
            continue
        bays.append(Bay(item.kind, index, offset, width, rooms))
        primary.append(shape)
        accepted.add(source)
    if not accepted:
        return topology
    entrance = any(b.kind == "door" and topology.walls[b.wall].exterior for b in bays)
    diagnostics = [d for d in topology.diagnostics if not (entrance and d.code == "no_entrance")]
    diagnostics.append(Diagnostic(code="recovered_openings", severity="warning",
                                  message=f"{len(accepted)} baie(s) récupérée(s) à vérifier sur l’image."))
    return replace(topology, bays=bays, diagnostics=diagnostics, accepted_openings=accepted)


def redundant_room_fragment(item, shape, occupied, axes, solid):
    """Reject a narrow low-confidence fringe already explained by fitted rooms."""
    if item.score > .55 or not occupied or not axes:
        return False
    free = shape.difference(solid)
    if free.is_empty:
        return False
    min_x, min_y, max_x, max_y = free.bounds
    thickness = median(wall.thickness for wall in axes)
    if free.area > 2*thickness*max(max_x-min_x, max_y-min_y):
        return False
    if not any(room.area >= 6*free.area and room.intersection(free).area >= .65*free.area
               for room in occupied):
        return False
    interior = unary_union(occupied)
    return (interior.intersection(free).area >= .75*free.area
            and interior.buffer(.55*thickness).covers(free))


def fit_rooms(regions, axes, shell, solid, apertures, ranks):
    rooms, occupied, sources, issues = [], [], {}, []
    regions = list(regions)

    def fit(source, blocked):
        number, detection, contour = source
        neighbors = [shape for _, shape in regions if shape is not contour]
        return room_fit(contour, detection.label, detection.score, number,
                        axes, shell, blocked, solid, apertures, neighbors)

    for index, (item, shape) in enumerate(regions, 1):
        source = (index, item, shape)
        room = fit(source, occupied)
        if room is None:
            unconstrained = fit(source, ()) if occupied else None
            if unconstrained is not None:
                # Resolve a pair of competing fits without discarding an already
                # accepted room or moving any previously attached aperture.
                overlaps = [i for i, current in enumerate(occupied)
                            if current.intersection(box(*unconstrained.bounds)).area > 1e-5]
                if len(overlaps) == 1:
                    i = overlaps[0]
                    others = occupied[:i] + occupied[i+1:]
                    proposal = fit(source, others)
                    if proposal is not None:
                        revised = fit(sources[rooms[i].id], [*others, box(*proposal.bounds)])
                        if revised is not None:
                            trial = [*rooms[:i], revised, *rooms[i+1:], proposal]
                            old = [attached_opening(ranked, axes, rooms) for ranked in ranks]
                            if all(previous is None or attached_opening(ranked, axes, trial) == previous
                                   for ranked, previous in zip(ranks, old, strict=True)):
                                rooms[i], occupied[i] = revised, box(*revised.bounds)
                                room = proposal
                if room is None:
                    issues.append((item, shape, "overlapping_rooms", f"Pièce {index} en conflit avec une autre pièce."))
            else:
                issues.append((item, shape, "irregular_room",
                               f"Pièce {index} : rectangle et contours détectés incompatibles."))
        if room is not None:
            rooms.append(room)
            occupied.append(box(*room.bounds))
            sources[room.id] = source
    evidence = {key: shape.difference(solid) for key, (_, _, shape) in sources.items()}
    diagnostics = [
        Diagnostic(code="redundant_room_fragment", severity="warning",
                   message="Une frange de segmentation se confond avec les pièces déjà ajustées.")
        if redundant_room_fragment(item, shape, occupied, axes, solid)
        else Diagnostic(code=code, message=message)
        for item, shape, code, message in issues
    ]
    return rooms, evidence, diagnostics


def reconstruct(analysis: ImageAnalysis, *, recover_opening_faces: bool = True) -> Topology:
    diagnostics = list(analysis.diagnostics)

    def issue(code, message):
        diagnostics.append(Diagnostic(code=code, message=message))

    detected_rooms, detected_bays, outdoor_shapes, railings, axes = [], [], [], [], []
    room_sources = []
    for index, item in enumerate(analysis.detections):
        if index in analysis.opening_proposals:
            continue
        if item.kind in ("outside", "railing"):
            outside = polygon(item)
            if outside.is_valid and item.score >= .50:
                outdoor_shapes.append(outside)
                if item.kind == "railing":
                    railings.append(outside)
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
            room_sources.append(index)
        else:
            detected_bays.append((index, item, shape))

    bay_shapes = [(item, shape) for _, item, shape in detected_bays]
    junctions = [j.point for j in analysis.junctions if j.channel < 13]
    axes = merge_axes(axes, [p for _, p in bay_shapes], junctions)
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
    axes, accessory_n = wall_parts(axes, shell, outside, detected_rooms, bay_shapes, railings)
    if accessory_n:
        diagnostics.append(Diagnostic(code="outdoor_wall_fragment", severity="warning",
                                      message=f"{accessory_n} segment(s) extérieur(s) hors du bâtiment."))
    free_cells, solid = clear_cells(cells, axes)
    room_regions = separate_rooms(detected_rooms, free_cells, solid)
    aperture_ranks = [opening_candidates(shape, axes) for _, shape in bay_shapes]
    apertures = [(axes[index], lo, hi) for ranked in aperture_ranks
                 if ranked and (len(ranked) == 1 or ranked[1][0] - ranked[0][0] >= .23)
                 for _, index, lo, hi in ranked[:1]]

    rooms, evidence_by_id, room_issues = fit_rooms(room_regions, axes, shell, solid, apertures, aperture_ranks)
    align_open_zone_seams(rooms, evidence_by_id, axes, aperture_ranks)
    bays, opening_issues = place_openings(detected_bays, axes, rooms, aperture_ranks)

    room_fragments = {}
    if recover_opening_faces and opening_issues and any(d.severity == "error" for d in room_issues):
        regions, fragments = opening_room_regions(detected_rooms, free_cells, axes, aperture_ranks, solid)
        if fragments:
            fitted, evidence, fit_issues = fit_rooms(regions, axes, shell, solid, apertures, aperture_ranks)
            align_open_zone_seams(fitted, evidence, axes, aperture_ranks)
            recovered, pending = place_openings(detected_bays, axes, fitted, aperture_ranks)

            def geometry(placed, floor):
                bounds = {room.id: room.bounds for room in floor}
                return {(bay.kind, bay.wall, bay.offset, bay.width, tuple(bounds[r] for r in bay.rooms))
                        for bay in placed}

            if (len(recovered) > len(bays) and pending.keys() <= opening_issues.keys()
                    and sum(d.severity == "error" for d in fit_issues)
                    <= sum(d.severity == "error" for d in room_issues)
                    and {r.bounds for r in rooms} <= {r.bounds for r in fitted}
                    and geometry(bays, rooms) <= geometry(recovered, fitted)):
                rooms, room_issues, bays, opening_issues = fitted, fit_issues, recovered, pending
                for source, identifiers in fragments.items():
                    bounds = [r.bounds for r in fitted if r.id in identifiers]
                    if bounds:
                        room_fragments[room_sources[source]] = bounds
    diagnostics.extend(room_issues)

    for wall in axes:
        wall.rooms = [room.id for room in rooms if contact_axes(wall, room) is not None]
        midpoint = (wall.lo + wall.hi) / 2
        x, y = wall.point(midpoint)
        sample = wall.thickness * .65
        sides = ((x, y - sample), (x, y + sample)) if wall.horizontal else ((x - sample, y), (x + sample, y))
        if not any(shell.covers(Point(p)) for p in sides):
            issue("unconnected_wall", "Un mur est isolé hors de l'enveloppe détectée.")

    diagnostics.extend(opening_diagnostics(analysis, axes, bays, opening_issues))
    return Topology(axes, rooms, bays, diagnostics, opening_issues, room_fragments)
