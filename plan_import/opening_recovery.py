"""Recover missing opening spans from model probabilities and directional endpoints."""
from time import perf_counter

import numpy as np
from scipy import ndimage
from shapely.geometry import box

from .analysis import Detection
from .topology import get_axis, polygon


def _endpoint(peaks, along, across, edge, center, tolerance, depth):
    nearby = [j for j in peaks if abs(j.point[along]-edge) <= tolerance
              and abs(j.point[across]-center) <= depth]
    return max(nearby, key=lambda j: j.score, default=None)


def _wall_support(bounds, horizontal, walls):
    for wall in walls:
        if wall.horizontal != horizontal:
            continue
        lo, hi, near, far = wall.span(bounds)
        width = hi-lo
        if not 2*wall.thickness <= width <= 40*wall.thickness:
            continue
        if abs((near+far)/2-wall.line) > .65*wall.thickness:
            continue
        support_gap = min(2.5*wall.thickness, .22*width)
        if wall.hi-wall.lo >= .3*width and wall.hi >= lo-support_gap and wall.lo <= hi+support_gap:
            return True
    return False


def recover_opening_proposals(prediction, analysis):
    """Append evidence for missing apertures after the primary decoder and wall refinement."""
    if analysis.opening_proposals:
        return analysis
    start = perf_counter()
    transform = prediction.transform
    crop = np.s_[transform.pad_top:transform.pad_top+transform.resized_height,
                 transform.pad_left:transform.pad_left+transform.resized_width]
    icons = prediction.icons[:, crop[0], crop[1]]
    labels = icons.argmax(axis=0)
    decoded = [polygon(d) for d in analysis.detections if d.kind in ("door", "window")]
    walls = [axis for d in analysis.detections if d.kind == "wall"
             and (axis := get_axis(polygon(d))) is not None]
    peaks = {channel: [j for j in analysis.junctions if j.channel == channel and j.score >= .25]
             for channel in range(13, 17)}
    proposals = []
    for channel, kind in ((1, "window"), (2, "door")):
        probabilities = icons[channel]
        mask = (labels == channel) & (probabilities >= .46)
        components, _ = ndimage.label(mask)
        for index, slices in enumerate(ndimage.find_objects(components), 1):
            ys, xs = slices
            pixels = (xs.stop-xs.start, ys.stop-ys.start)
            along = 0 if pixels[0] >= pixels[1] else 1
            across = 1-along
            if pixels[along] < max(8, 2.2*pixels[across]):
                continue
            component = components[slices] == index
            confidence = float(probabilities[slices][component].mean())
            if confidence < .68 or component.mean() < .62:
                continue
            low = transform.restore(xs.start+transform.pad_left, ys.start+transform.pad_top)
            high = transform.restore(xs.stop+transform.pad_left, ys.stop+transform.pad_top)
            width, depth = high[along]-low[along], high[across]-low[across]
            center = (low[across]+high[across])/2
            endpoint_channels = (13, 14) if along == 0 else (15, 16)
            first, last = [_endpoint(peaks[c], along, across, edge, center, .28*width, .8*depth)
                           for c, edge in zip(endpoint_channels, (low[along], high[along]), strict=True)]
            if first is None or last is None or abs(first.point[across]-last.point[across]) > .65*depth:
                continue
            # Endpoints refine the component span, while the component supplies
            # across-wall extent and prevents two unrelated peaks spanning empty space.
            lo, hi = list(low), list(high)
            lo[along], hi[along] = first.point[along], last.point[along]
            if hi[along]-lo[along] < .72*width:
                continue
            scale = pixels[along]/width
            span = slice(int(lo[along]*scale), int(np.ceil(hi[along]*scale)))
            support = mask[ys, span].any(axis=0) if along == 0 else mask[span, xs].any(axis=1)
            if not support.size or support.mean() < .80:
                continue
            shape = box(*lo, *hi)
            if any(shape.intersection(d).area >= .35*min(shape.area, d.area) for d in decoded):
                continue
            if not _wall_support(shape.bounds, along == 0, walls):
                continue
            strong = min(first.score, last.score) >= .60 and confidence >= .72
            proposals.append((confidence, kind, shape, strong))

    items = list(analysis.detections)
    status = {}
    for confidence, kind, shape, strong in sorted(proposals, key=lambda p: (-p[0], p[1], p[2].bounds)):
        if len(status) == 24 or len(items) == 600:
            break
        if any(shape.intersection(previous).area >= .35*min(shape.area, previous.area)
               for previous in decoded):
            continue
        decoded.append(shape)
        status[len(items)] = strong
        items.append(Detection(kind=kind, label=kind, score=confidence, points=list(shape.exterior.coords)[:-1]))
    return analysis.model_copy(update={"detections": items, "opening_proposals": status,
                                       "postprocess_seconds": analysis.postprocess_seconds + perf_counter()-start})
