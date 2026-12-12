"""Measure orthogonal bands and aperture symbols on the original raster (CV worker)."""
from hashlib import sha256
from statistics import median
from time import perf_counter

from .analysis import Detection, ImageAnalysis, RasterTransform
from .preprocess import read_raster
from .topology import Axis, join_axes

REVISION = "opencv-bands-v1"


def rectangle(kind, wall, lo, hi):
    half = wall.thickness / 2
    points = []
    for along, across in ((lo, -half), (hi, -half), (hi, half), (lo, half)):
        x, y = wall.point(along)
        points.append((x, y + across) if wall.horizontal else (x + across, y))
    return Detection(kind=kind, label=kind, score=1, points=points)


def _runs(gray):
    import cv2
    import numpy as np

    # Directional opening as in PR 6's _seal. Keep gaps for symbol inspection
    # instead of closing a fixed metric length before scale is known.
    size = min(gray.shape)
    # Include the light hatch strokes of partitions. Thin ink is removed by
    # the two-dimensional kernel even when it crosses the entire drawing.
    mask = (gray <= 225).astype("uint8")
    depth = max(3, round(size / 190)) | 1
    length = max(9, round(size / 65)) | 1
    kernel = np.ones((depth, length), np.uint8)
    runs = []
    for horizontal, ink in ((True, mask), (False, mask.T)):
        strips = cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel)
        stats = cv2.connectedComponentsWithStats(strips)[2][1:]
        for x, y, width, height, area in stats:
            if height > size / 25 or area < .72 * width * height or width < height:
                continue
            runs.append(Axis(horizontal, float(y + height/2), float(x), float(x+width), float(height)))
    if not runs or len(runs) > 350:
        return []
    typical = median(w.thickness for w in sorted(runs, key=lambda w: w.hi-w.lo, reverse=True)[:10])
    return [w for w in runs if .48 * typical <= w.thickness <= 1.7 * typical]


def _symbol(mask, expanded, wall, lo, hi):
    """Parallel glazing lines or a quarter-circle meeting a perpendicular leaf."""
    import numpy as np

    ink = mask if wall.horizontal else mask.T
    y, t, span = wall.line, wall.thickness, hi-lo
    if span < 2*t or span > 17*t:
        return None
    a, b = round(lo+.08*span), round(hi-.08*span)
    strip = ink[max(0, round(y-.6*t)):round(y+.6*t)+1, a:b]
    if not strip.size:
        return None
    lines = np.flatnonzero(strip.mean(axis=1) > .72)
    if len(lines) and lines[-1]-lines[0] > .55*t:
        return "window"
    # Bypass doors have two offset panels meeting near mid-span.
    mid = strip.shape[1] // 2
    left = np.flatnonzero(strip[:, :mid].mean(axis=1) > .72)
    right = np.flatnonzero(strip[:, mid:].mean(axis=1) > .72)
    if (len(left) and len(right) and strip.mean(axis=1).max() >= .60 and span > 6*t
            and max(left.max()-right.min(), right.max()-left.min()) > .5*t):
        return "door"
    if span > 6*t and len(np.flatnonzero(strip.mean(axis=1) > .45)) >= 3:
        tracks = np.flatnonzero(strip.mean(axis=1) > .45)
        if tracks[-1]-tracks[0] >= .65*t and strip.mean(axis=1).max() >= .75:
            return "door"
    if span > 11*t:
        return None
    # A dashed swing is common on construction sheets. Require a leaf and
    # support around the arc, allowing for jamb and line thickness.
    expanded = expanded if wall.horizontal else expanded.T
    angle = np.linspace(.12, 1.44, 42)
    sine, cosine = np.sin(angle), np.cos(angle)
    for hinge, direction in ((lo, 1), (hi, -1)):
        for sign in (-1, 1):
            rows = slice(max(0, round(y+min(sign*.9, sign*.15)*span)),
                         round(y+max(sign*.9, sign*.15)*span))
            if rows.stop <= rows.start:
                continue
            start = max(0, round(hinge-t))
            leaf = ink[rows, start:round(hinge+t)]
            if not leaf.size or leaf.mean(axis=0).max() < .90:
                continue
            peaks = np.flatnonzero(leaf.mean(axis=0) >= .90)
            for stroke in np.split(peaks, np.flatnonzero(np.diff(peaks) > 1)+1):
                if len(stroke) >= .4*t:
                    continue
                edge = start + stroke.mean()
                radius = np.linspace(span-t, span+.45*t, 12)[:, None]
                xs = np.rint(edge + direction*radius*cosine).astype(int)
                # Check the leaf starts at this same pivot. A nearby straight
                # stroke and a swing around a different corner are insufficient.
                for offset in np.linspace(-.75, 1, 9)*t:
                    pivot = y+sign*offset
                    root = np.rint(pivot + sign*np.linspace(.20*t, .16*span, 12)).astype(int)
                    tip = np.rint(edge + direction*radius[:, 0]).astype(int)
                    ys = np.rint(pivot + sign*radius*sine).astype(int)
                    valid = ((xs >= 0) & (xs < ink.shape[1]) & (ys >= 0) & (ys < ink.shape[0])).all(axis=-1)
                    valid &= abs(tip-(hi if direction > 0 else lo)) <= .85*t
                    if (not valid.any() or root.min() < 0 or root.max() >= ink.shape[0]
                            or expanded[root, round(edge)].mean() < .55):
                        continue
                    hits = expanded[ys[valid], xs[valid]]
                    distributed = hits.reshape(len(hits), 3, -1).mean(axis=-1).min(axis=-1)
                    if ((hits.mean(axis=-1) >= .43) & (distributed >= .20)).any():
                        return "door"
    return None


def _folds(bands, expanded):
    """Look for two opposed pairs of diagonal door leaves between parallel returns."""
    import numpy as np

    found = []
    for horizontal in (True, False):
        ink = expanded if horizontal else expanded.T
        supports = sorted((v for v in bands if v.horizontal != horizontal), key=lambda v: v.line)
        for i, first in enumerate(supports):
            for last in supports[i+1:]:
                t = min(first.thickness, last.thickness)
                lo, hi = first.line + first.thickness/2, last.line - last.thickness/2
                width = hi-lo
                if not 6*t <= width <= 13*t:
                    continue
                start = max(first.lo-t, last.lo-t, width*.25)
                stop = min(first.hi+t, last.hi+t, ink.shape[0]-width*.25)
                if stop <= start:
                    continue
                centres = np.arange(start, stop, 2.)[:, None]
                # A bi-fold symbol has a short reveal on each jamb, two equal
                # leaves near each end, and blank space between the pairs.
                best = None
                for side in (-1, 1):
                    for inset in (.04, .10):
                        step = np.linspace(0, .16, 15)
                        xx = np.rint((inset + np.r_[step, .32-step])*width)
                        rows = np.rint(centres + side*width*np.tile(step, 2)).astype(int)
                        hits = np.minimum(ink[rows, np.rint(lo+xx).astype(int)],
                                          ink[rows, np.rint(hi-xx).astype(int)])
                        score = hits.reshape(len(centres), 2, -1).mean(axis=2).min(axis=1)
                        for pos in np.flatnonzero(score > .74):
                            line = float(centres[pos, 0])
                            if any(w.horizontal == horizontal and abs(w.line-line) < 2*max(w.thickness,t)
                                   and min(hi, w.hi) > max(lo, w.lo) for w in bands):
                                continue
                            middle = ink[round(line-.2*t):round(line+.2*t)+1, round(lo+.43*width):round(hi-.43*width)]
                            if middle.size and middle.mean() < .40 and (best is None or score[pos] > best[0]):
                                best = score[pos], line
                if best:
                    wall = Axis(horizontal, best[1], first.line, last.line, t)
                    found.append(("door", wall, lo, hi))
    return found


def _bands(gray):
    import cv2
    import numpy as np

    runs = _runs(gray)
    if not runs or len(runs) > 160:
        return [], []
    ink = (gray < 200).astype("uint8")
    expanded = cv2.dilate(ink, np.ones((5, 5), np.uint8))
    bands, symbols = [], []
    # Join compatible strips only across a measured symbol or a sub-stroke break.
    for run in sorted(runs, key=lambda w: w.lo):
        for other in reversed(bands):
            t = min(other.thickness, run.thickness)
            if other.horizontal != run.horizontal or abs(other.line-run.line) > .32*t:
                continue
            gap = run.lo-other.hi
            kind = _symbol(ink, expanded, other, other.hi, run.lo)
            if not kind and gap > .35*t:
                continue
            if kind:
                symbols.append((kind, other, other.hi, run.lo))
            other.hi = max(other.hi, run.hi)
            break
        else:
            bands.append(run)

    # Doors at a corner can end at the face of a perpendicular band.
    for wall in bands:
        for side in (-1, 1):
            end = wall.lo if side < 0 else wall.hi
            candidates = [v for v in bands if v.horizontal != wall.horizontal
                          and v.lo-wall.thickness <= wall.line <= v.hi+wall.thickness
                          and (v.line-end)*side > v.thickness]
            if not candidates:
                continue
            host = min(candidates, key=lambda v: abs(v.line-end))
            lo, hi = sorted((end, host.line-side*host.thickness/2))
            if any(v is not wall and v.horizontal == wall.horizontal and abs(v.line-wall.line) < wall.thickness
                   and min(hi, v.hi) > max(lo, v.lo) for v in bands):
                continue
            kind = _symbol(ink, expanded, wall, lo, hi)
            if kind:
                symbols.append((kind, wall, lo, hi))
                if side < 0:
                    wall.lo = host.line
                else:
                    wall.hi = host.line
    folds = _folds(bands, expanded)
    bands.extend(w for _, w, _, _ in folds)
    symbols.extend(folds)
    join_axes(bands)
    # Legends, printed dimensions and furniture rarely share the wall network.
    from shapely.geometry import LineString
    lines = [LineString([w.point(w.lo), w.point(w.hi)]) for w in bands]
    remaining = set(range(len(lines)))
    groups = []
    while remaining:
        group = {remaining.pop()}
        pending = list(group)
        while pending:
            line = lines[pending.pop()]
            neighbors = {i for i in remaining if line.intersects(lines[i])}
            remaining -= neighbors
            pending.extend(neighbors)
            group.update(neighbors)
        groups.append(group)
    main = max(groups, key=lambda g: sum(lines[i].length for i in g))
    walls = [bands[i] for i in sorted(main)]
    openings = []
    for kind, wall, lo, hi in symbols:
        if wall not in walls:
            continue
        # A full-depth, wall-width pier separates adjacent windows.
        if kind == "window":
            strip = ink if wall.horizontal else ink.T
            y, t = wall.line, wall.thickness
            section = strip[round(y-.45*t):round(y+.45*t), round(lo):round(hi)]
            origin = round(lo)
            if section.size:
                full = np.flatnonzero(section.mean(axis=0) >= .9)
                for run in np.split(full, np.flatnonzero(np.diff(full) > 1)+1):
                    if len(run) < .65*t:
                        continue
                    a, b = origin+run[0], origin+run[-1]+1
                    if a-lo > 2*t and hi-b > 2*t:
                        openings.append((kind, wall, lo, float(a)))
                        lo = float(b)
        openings.append((kind, wall, lo, hi))
    return walls, openings


def extract(image, *, trace=False):
    started = perf_counter()
    rgb, orientation = read_raster(image)
    width, height = rgb.size
    items = []
    if not trace:
        import numpy as np
        walls, openings = _bands(np.asarray(rgb.convert("L")))
        items = [rectangle("wall", w, w.lo, w.hi) for w in walls]
        items.extend(rectangle(kind, wall, lo, hi) for kind, wall, lo, hi in openings)
    transform = RasterTransform(width=width, height=height, resized_width=width, resized_height=height,
                                input_width=width, input_height=height, pad_left=0, pad_top=0,
                                exif_orientation=orientation)
    return ImageAnalysis(image_sha256=sha256(image).hexdigest(), checkpoint_sha256=None, junctions=[],
                         model_revision="trace" if trace else REVISION, transform=transform,
                         detections=items, inference_seconds=0, postprocess_seconds=perf_counter()-started)
