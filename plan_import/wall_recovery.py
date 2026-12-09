"""Refine decoded walls with evidence from the dense region prediction."""
from time import perf_counter

import numpy as np
from scipy import ndimage as ndi
from shapely.geometry import Point, box
from shapely.ops import unary_union

from .analysis import Detection, Diagnostic, WALL_JUNCTION_ARMS
from .topology import get_axis, polygon


def bridge_wall_bands(prediction, candidates, junctions, *, perpendicular=True):
    """Extend measured bands across short, continuously supported gaps."""
    t = prediction.transform
    walls = [(i, axis) for i, item in enumerate(candidates)
             if item.kind == "wall" and (axis := get_axis(polygon(item))) is not None]
    probabilities = prediction.regions[2]
    marks = [(mark.point, WALL_JUNCTION_ARMS[mark.channel]) for mark in junctions
             if mark.channel < len(WALL_JUNCTION_ARMS) and mark.score >= .35]
    extensions = {}

    def supported(axis, lo, hi, width):
        min_x, min_y, max_x, max_y = band(axis, lo, hi, width / 2).bounds
        x0, x1 = (round(x*t.resized_width/t.width+t.pad_left) for x in (min_x, max_x))
        y0, y1 = (round(y*t.resized_height/t.height+t.pad_top) for y in (min_y, max_y))
        core = probabilities[max(t.pad_top, y0):min(t.pad_top+t.resized_height, y1),
                             max(t.pad_left, x0):min(t.pad_left+t.resized_width, x1)]
        if not core.size:
            return False
        along = np.max(core, axis=0 if axis.horizontal else 1)
        return (core.mean() >= .56 and np.mean(along >= .55) >= .85
                and (len(along) < 3 or np.min(along[1:-1]) >= .42))

    for index, axis in walls:
        for positive, endpoint in enumerate((axis.lo, axis.hi)):
            targets = []
            for other_index, other in walls:
                if other_index == index:
                    continue
                width = min(axis.thickness, other.thickness)
                if axis.horizontal == other.horizontal:
                    target = other.lo if positive else other.hi
                    gap = (target-endpoint) * (1 if positive else -1)
                    if (not 0 < gap <= 2.5*width or abs(other.line-axis.line) > .28*width
                            or abs(other.thickness-axis.thickness) > .40*max(axis.thickness, other.thickness)):
                        continue
                elif perpendicular:
                    target = other.line
                    gap = (target-endpoint) * (1 if positive else -1)
                    if not (.75*other.thickness < gap <= 1.65*other.thickness
                            and other.lo <= axis.line <= other.hi):
                        continue
                    incoming = (3 if positive else 1) if axis.horizontal else (0 if positive else 2)
                    before, after = (0, 2) if axis.horizontal else (3, 1)
                    required = {incoming}
                    if axis.line - other.lo >= width/2:
                        required.add(before)
                    if other.hi - axis.line >= width/2:
                        required.add(after)
                    x, y = axis.point(target)
                    if len(required) < 2 or not any(required.issubset(directions)
                            and max(abs(x-px), abs(y-py)) <= .65*width for (px, py), directions in marks):
                        continue
                else:
                    continue
                if supported(axis, min(endpoint, target), max(endpoint, target), width):
                    targets.append((gap, target))
            if targets:
                targets.sort()
                if len(targets) == 1 or abs(targets[1][1]-targets[0][1]) <= .25*axis.thickness:
                    extensions[index, positive] = targets[0][1]

    refined = list(candidates)
    count = 0
    for index, axis in walls:
        lo = extensions.get((index, 0), axis.lo)
        hi = extensions.get((index, 1), axis.hi)
        if lo == axis.lo and hi == axis.hi:
            continue
        item = refined[index]
        pieces = [polygon(item)]
        if lo < axis.lo:
            pieces.append(band(axis, lo, axis.lo, axis.thickness))
        if hi > axis.hi:
            pieces.append(band(axis, axis.hi, hi, axis.thickness))
        patched = unary_union(pieces)
        if patched.geom_type == "Polygon" and patched.is_valid:
            refined[index] = item.model_copy(update={"points": list(patched.exterior.coords)[:-1],
                                                     "holes": [list(r.coords)[:-1] for r in patched.interiors]})
            count += 1
    return refined, count


def band(axis, lo, hi, width):
    near, far = axis.line-width/2, axis.line+width/2
    return box(lo, near, hi, far) if axis.horizontal else box(near, lo, far, hi)


def align_wall_step_faces(prediction, candidates):
    """Reconcile a measured room-side edge across two touching wall thicknesses."""
    t = prediction.transform
    walls = []
    for i, item in enumerate(candidates):
        if item.kind == "wall":
            shape = polygon(item)
            axis = get_axis(shape)
            if axis is not None and shape.equals(shape.envelope):
                walls.append((i, axis))
    regions = prediction.regions
    pairs = {}

    def measured_edge(axis, side):
        axis_size = t.resized_width if axis.horizontal else t.resized_height
        across_size = t.resized_height if axis.horizontal else t.resized_width
        along_pad, across_pad = (t.pad_left, t.pad_top) if axis.horizontal else (t.pad_top, t.pad_left)
        along_scale = axis_size / (t.width if axis.horizontal else t.height)
        across_scale = across_size / (t.height if axis.horizontal else t.width)
        lo, hi = ((axis.lo+p*(axis.hi-axis.lo))*along_scale+along_pad for p in (.20, .80))
        samples = np.unique(np.linspace(lo, hi, 11).astype(int))
        face = axis.line+side*axis.thickness/2
        radius = max(1, .55*axis.thickness*across_scale)
        center = face*across_scale+across_pad
        edges = np.arange(max(across_pad+1, int(np.ceil(center-radius))),
                          min(across_pad+across_size, int(np.floor(center+radius))+1))
        if len(samples) < 5 or not len(edges):
            return None
        mask = regions[2].T if axis.horizontal else regions[2]
        # Work in [along, across]; class scores use the same raster alignment.
        field = regions.transpose(0, 2, 1) if axis.horizontal else regions
        inside, outside = (edges-1, edges) if side > 0 else (edges, edges-1)
        observed = []
        for row in samples:
            labels = field[:, row, outside].argmax(axis=0)
            supported = ((mask[row, inside] >= .52) & (mask[row, outside] < .50)
                         & (labels >= 3) & (labels != 8))
            if supported.any():
                choices = edges[supported]
                observed.append(int(choices[np.argmin(np.abs(choices-center))]))
        if len(observed) < .65*len(samples):
            return None
        edge = float(np.median(observed))
        if np.mean(np.abs(np.asarray(observed)-edge) <= 1) < .75:
            return None
        return edge, center, across_pad, across_scale

    for i, (first_id, first) in enumerate(walls):
        for second_id, second in walls[i+1:]:
            width = min(first.thickness, second.thickness)
            if (first.horizontal != second.horizontal or abs(first.line-second.line) > .18*width
                    or max(first.thickness, second.thickness) < 1.55*width
                    or min(abs(first.lo-second.hi), abs(first.hi-second.lo)) > .35*width
                    or first.hi-first.lo < 2*first.thickness or second.hi-second.lo < 2*second.thickness):
                continue
            for side in (-1, 1):
                a, b = measured_edge(first, side), measured_edge(second, side)
                if a is None or b is None or abs(a[0]-b[0]) > 1:
                    continue
                edge = (a[0]+b[0])/2
                if max(abs(edge-a[1]), abs(edge-b[1])) < 1:
                    continue
                if (abs(edge-a[1]) > max(1, .55*first.thickness*a[3])
                        or abs(edge-b[1]) > max(1, .55*second.thickness*b[3])):
                    continue
                face = (edge-a[2])/a[3]
                if any((face-wall.line)*side <= 0 for wall in (first, second)):
                    continue
                pairs.setdefault(first_id, []).append((second_id, side, face))
                pairs.setdefault(second_id, []).append((first_id, side, face))

    refined = list(candidates)
    for i, wall in walls:
        changes = pairs.get(i, ())
        if len(changes) != 1:
            continue
        neighbor, side, face = changes[0]
        if len(pairs[neighbor]) != 1:
            continue
        opposite = wall.line-side*wall.thickness/2
        near, far = sorted((face, opposite))
        shape = (box(wall.lo, near, wall.hi, far) if wall.horizontal
                 else box(near, wall.lo, far, wall.hi))
        refined[i] = refined[i].model_copy(update={"points": list(shape.exterior.coords)[:-1], "holes": []})
    return refined, sum(a is not b for a, b in zip(refined, candidates, strict=True))


def refine_wall_geometry(prediction, analysis):
    """Keep original valid geometry and accept supported corrections to failed proposals."""
    from .selection import quality

    start = perf_counter()
    faces, aligned = align_wall_step_faces(prediction, analysis.detections)
    bridged, extended = bridge_wall_bands(prediction, faces, analysis.junctions)
    selected = analysis
    if aligned or extended:
        before = quality(analysis)
        if before.errors:
            variants = []
            if aligned:
                variants.append((faces, aligned, 0))
            if extended:
                variants.append((bridged, aligned, extended))
            best = before
            for walls, align_count, bridge_count in variants:
                trial = analysis.model_copy(update={"detections": walls})
                after = quality(trial)
                if (after.errors >= best.errors or after.attachment < before.attachment
                        or after.room_coverage < before.room_coverage - .02
                        or after.footprint_coverage < before.footprint_coverage - .04):
                    continue
                diagnostics = list(analysis.diagnostics)
                if align_count:
                    diagnostics.append(Diagnostic(code="wall_step_face", severity="warning",
                                                  message="Faces de murs recalées sur le masque intérieur."))
                if bridge_count:
                    diagnostics.append(Diagnostic(code="supported_wall_connection", severity="warning",
                                                  message="Segments de murs reliés selon le masque et les jonctions."))
                selected = trial.model_copy(update={"diagnostics": diagnostics})
                best = after
            if best.errors:
                changes = {i: wall for i, wall in enumerate(bridged)
                           if wall.kind == "wall" and wall != selected.detections[i]}
                if 0 < len(changes) <= 12:
                    selected = selected.model_copy(update={"wall_alternatives": changes})
    return selected.model_copy(update={"postprocess_seconds": analysis.postprocess_seconds + perf_counter()-start})


def trim_wall_projections(prediction, candidates):
    """Clip a vectorized shoulder when the dense mask supports a continuous thinner band."""
    t = prediction.transform
    walls = []
    for index, item in enumerate(candidates):
        if item.kind == "wall":
            shape = polygon(item)
            if (axis := get_axis(shape)) is not None:
                walls.append((index, shape, axis))
    apertures = [polygon(item) for item in candidates if item.kind in ("door", "window")]
    support = np.maximum(prediction.regions[2], np.maximum(prediction.icons[1], prediction.icons[2]))

    def coverage(horizontal, lo, hi, near, far):
        a, b, c, d = (lo, near, hi, far) if horizontal else (near, lo, far, hi)
        x0, x1 = (round(x*t.resized_width/t.width+t.pad_left) for x in (a, c))
        y0, y1 = (round(y*t.resized_height/t.height+t.pad_top) for y in (b, d))
        pixels = support[y0:y1, x0:x1]
        return float((pixels >= .50).mean()) if pixels.size else 0.

    refined = list(candidates)
    count = 0
    for index, shape, axis in walls:
        neighbors = [wall for j, _, wall in walls if j != index and wall.horizontal == axis.horizontal
                     and axis.thickness >= 2.2*wall.thickness and abs(axis.line-wall.line) <= .15*wall.thickness]
        left = [w for w in neighbors if w.lo < axis.lo-w.thickness and w.hi >= axis.lo-.4*w.thickness]
        right = [w for w in neighbors if w.hi > axis.hi+w.thickness and w.lo <= axis.hi+.4*w.thickness]
        if not left or not right:
            continue
        first = min(left, key=lambda w: abs(w.hi-axis.lo))
        second = min(right, key=lambda w: abs(w.lo-axis.hi))
        thin = (first.thickness + second.thickness)/2
        if not (.72 <= first.thickness/second.thickness <= 1/.72 and axis.hi-axis.lo <= 6*thin):
            continue
        near, far = axis.line-thin/2, axis.line+thin/2
        if coverage(axis.horizontal, axis.lo, axis.hi, near, far) < .75:
            continue
        _, _, old_near, old_far = axis.span(shape.bounds)
        wings = [(old_near, near-thin*.25), (far+thin*.25, old_far)]
        if min(coverage(axis.horizontal, axis.lo, axis.hi, a, b) for a, b in wings) > .18:
            continue
        bounds = ((axis.lo, near, axis.hi, far) if axis.horizontal else (near, axis.lo, far, axis.hi))
        clipped = shape.intersection(box(*bounds))
        if clipped.geom_type != "Polygon" or clipped.is_empty:
            continue
        removed = shape.difference(clipped)
        if any(removed.intersection(bay).area > .15*bay.area for bay in apertures):
            continue
        refined[index] = refined[index].model_copy(update={"points": list(clipped.exterior.coords)[:-1],
                                                           "holes": [list(r.coords)[:-1] for r in clipped.interiors]})
        count += 1
    return refined, count


def recover_walls(prediction, candidates, junctions):
    t = prediction.transform
    crop = (slice(t.pad_top, t.pad_top+t.resized_height),
            slice(t.pad_left, t.pad_left+t.resized_width))
    probabilities = prediction.regions[(2, *crop)]
    semantic = prediction.regions[(slice(None), *crop)].argmax(axis=0) == 2
    foreground = semantic & (probabilities >= .55)
    length = max(8, round(max(foreground.shape) * .03))
    observed = unary_union([polygon(item) for item in candidates if item.kind == "wall"])
    existing = observed
    junction_points = [Point(mark.point) for mark in junctions if mark.channel < 13]
    proposals = []
    for horizontal in (True, False):
        footprint = np.ones((1, length) if horizontal else (length, 1), dtype=bool)
        strips = ndi.binary_opening(foreground, structure=footprint)
        labels, _ = ndi.label(strips)
        for index, extent in enumerate(ndi.find_objects(labels), 1):
            if extent is None:
                continue
            ys, xs = extent
            width, height = xs.stop-xs.start, ys.stop-ys.start
            along, thickness = (width, height) if horizontal else (height, width)
            component = labels[extent] == index
            if along < 3*thickness or thickness < 2 or component.mean() < .82:
                continue
            confidence = float(probabilities[extent][component].mean())
            if confidence < .72:
                continue
            left, top = t.restore(xs.start+t.pad_left, ys.start+t.pad_top)
            right, bottom = t.restore(xs.stop+t.pad_left, ys.stop+t.pad_top)
            rectangle = box(left, top, right, bottom)
            if horizontal:
                endpoints = [(left, (top+bottom)/2), (right, (top+bottom)/2)]
                tolerance = bottom-top
            else:
                endpoints = [((left+right)/2, top), ((left+right)/2, bottom)]
                tolerance = right-left
            endpoints = [Point(endpoint) for endpoint in endpoints]
            if not any(observed.distance(end) <= tolerance or
                       any(mark.distance(end) <= tolerance for mark in junction_points)
                       for end in endpoints):
                continue
            # Retain only strips mostly missing from the junction decoder.
            if rectangle.intersection(existing).area > .25*rectangle.area:
                continue
            proposals.append((confidence, rectangle))
    output = []
    for confidence, shape in sorted(proposals, key=lambda item: (-item[0], item[1].bounds)):
        if shape.intersection(existing).area > .25*shape.area:
            continue
        output.append(Detection(kind="wall", label="wall", score=confidence,
                                points=list(shape.exterior.coords)[:-1]))
        existing = existing.union(shape)
    return output
