"""Public image importer. The app process never loads the model."""
from .analysis import Point
from .calibration import Reference
from .worker import worker


def import_plan(image: bytes, known_dimension_m: float | None,
                *, points: tuple[Point, Point] | None = None, include_analysis: bool = False) -> dict:
    from .conversion import convert

    analysis = worker.ask(image)
    reference = None if points is None or known_dimension_m is None else Reference(
        start=points[0], end=points[1], distance_m=known_dimension_m)
    plan, warnings = convert(analysis, reference)
    result = plan.model_dump(mode="json")
    result["warnings"] = warnings
    if include_analysis:
        result["analysis"] = analysis.model_dump(mode="json")
    return result
