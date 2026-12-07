"""Recover unvectorized wall strips supported by the dense region prediction."""
import numpy as np
from scipy import ndimage as ndi
from shapely.geometry import Point, box
from shapely.ops import unary_union

from .analysis import Detection
from .topology import get_axis, polygon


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
