"""Recover unvectorized wall strips supported by the dense region prediction."""
import numpy as np
from scipy import ndimage as ndi
from shapely.geometry import Point, box
from shapely.ops import unary_union

from .analysis import Detection
from .topology import polygon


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
