"""Rank model candidates using only their own image evidence and geometry."""
from dataclasses import dataclass
from statistics import mean
from time import perf_counter

from shapely.geometry import LineString, box
from shapely.ops import polygonize, unary_union

from .analysis import ImageAnalysis
from .topology import polygon, reconstruct

RESOLUTIONS = (512, 640, 768)


@dataclass(frozen=True)
class CandidateQuality:
    errors: int
    room_coverage: float
    footprint_coverage: float
    attachment: float
    confidence: float

    @property
    def key(self):
        completeness = .40*self.room_coverage + .35*self.footprint_coverage + .25*self.attachment
        score = .80*completeness + .20*self.confidence - .025*min(self.errors, 12)
        return self.errors == 0, score, -self.errors

    @property
    def ready_early(self):
        return (self.errors == 0 and self.room_coverage >= .90 and self.footprint_coverage >= .86
                and self.attachment >= .98 and self.confidence >= .74)


def quality(analysis):
    # Keep inference and wall-mask selection independent of the final
    # opening-recovery pass used by the importer.
    topology = reconstruct(analysis, recover_opening_faces=False)
    errors = sum(d.severity == "error" for d in topology.diagnostics)
    rooms = unary_union([box(*r.bounds) for r in topology.rooms])
    walls = [LineString([w.point(w.lo), w.point(w.hi)]) for w in topology.walls]
    shell = unary_union(list(polygonize(unary_union(walls))))
    strips = unary_union([line.buffer(wall.thickness/2, cap_style=3)
                          for line, wall in zip(walls, topology.walls, strict=True)])
    free = shell.difference(strips)
    evidence = [polygon(d) for d in analysis.detections if d.kind == "room"]
    observed = unary_union([shape for shape in evidence if shape.is_valid]).difference(strips)
    coverage = rooms.intersection(observed).area / observed.area if observed.area else 0.
    footprint = rooms.intersection(free).area / free.area if free.area else 0.
    primary = [d for i, d in enumerate(analysis.detections) if i not in analysis.opening_proposals]
    groups = ([d.score for d in primary if d.kind in kinds]
              for kinds in (("room",), ("wall",), ("door", "window")))
    confidence = mean(mean(scores) if scores else 0. for scores in groups)
    openings = sum(d.kind in ("door", "window") for d in primary)
    # A discarded but nondegenerate aperture is still uncertainty about how
    # complete the candidate is. It should not make early acceptance easier.
    uncertain = sum(d.code == "unsupported_aperture" for d in analysis.diagnostics)
    attached = min(1., len(topology.bays)/(openings+.5*uncertain)) if openings else 0.
    return CandidateQuality(errors, coverage, footprint, attached, confidence)


def select_analysis(candidates) -> ImageAnalysis:
    """Consume candidates lazily, preserving a strong early result and honest timings."""
    winner = None
    attempted = []
    inference = postprocess = 0.
    peak = None
    for resolution, analysis in candidates:
        start = perf_counter()
        result = quality(analysis)
        inference += analysis.inference_seconds
        postprocess += analysis.postprocess_seconds + perf_counter() - start
        if analysis.peak_working_set_mib is not None:
            peak = max(peak or 0., analysis.peak_working_set_mib)
        attempted.append(resolution)
        if winner is None or result.key > winner[0].key:
            winner = result, resolution, analysis
        if result.ready_early:
            break
    if winner is None:
        raise ValueError("No inference candidate is available")
    _, resolution, analysis = winner
    return analysis.model_copy(update={"selected_resolution": resolution, "attempted_resolutions": attempted,
                                       "inference_seconds": inference, "postprocess_seconds": postprocess,
                                       "peak_working_set_mib": peak})
