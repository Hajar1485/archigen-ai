"""Convert calibrated pixel topology to the existing application schema."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from pydantic import ValidationError

from common.geometry_validation import validate_geometry
from common.schema import Plan

from .analysis import Diagnostic, ImageAnalysis
from .calibration import Reference
from .topology import reconstruct

ASSUMPTIONS = [
    "Hauteur des murs supposée à 2,70 m. Portes supposées à 2,10 m et au niveau du sol.",
    "Fenêtres supposées hautes de 1,20 m avec une allège de 0,90 m. Orientation géographique supposée.",
]


class Preview(Exception):
    def __init__(self, status, analysis):
        super().__init__(status)
        self.status = status
        self.analysis = analysis


def convert(analysis: ImageAnalysis, reference: Reference | None, *, topology=None):
    if reference is None:
        raise Preview("calibration_required", analysis)
    try:
        scale = reference.measure(analysis.transform)
    except ValueError as exc:
        raise Preview("invalid_calibration", _report(analysis, [
            Diagnostic(code="invalid_calibration", message=str(exc))
        ])) from exc

    if topology is None:
        topology = reconstruct(analysis)
    if any(item.severity == "error" for item in topology.diagnostics):
        raise Preview("unsupported_geometry", analysis.model_copy(update={"diagnostics": topology.diagnostics}))

    height = analysis.transform.height

    def world(u, v):
        return u * scale, (height - v) * scale

    rooms = []
    for r in topology.rooms:
        left, top, right, bottom = r.bounds
        x, y = world(left, bottom)
        rooms.append(dict(id=r.id, type=r.label, x=x, y=y, w=(right-left)*scale, h=(bottom-top)*scale))
    walls = []
    for index, w in enumerate(topology.walls, 1):
        x1, y1 = world(*w.point(w.lo))
        x2, y2 = world(*w.point(w.hi))
        walls.append(dict(id=f"wall-{index}", x1=x1, y1=y1, x2=x2, y2=y2,
                          thickness=w.thickness*scale, exterior=w.exterior, adjacent_room_ids=w.rooms))
    openings = [
        dict(id=f"opening-{index}", kind=b.kind, wall_id=walls[b.wall]["id"],
             offset=b.offset*scale, width=b.width*scale, connected_room_ids=b.rooms)
        for index, b in enumerate(topology.bays, 1)
    ]
    try:
        plan = Plan(plan_id=f"import-{analysis.image_sha256[:12]}", source="imported", unit="m",
                    rooms=rooms, walls=walls, openings=openings,
                    import_metadata=dict(image_width_px=analysis.transform.width,
                                         image_height_px=height, scale_status="calibrated",
                                         meters_per_pixel=scale, scale_provenance=reference.provenance(),
                                         spaces=topology.spaces))
    except ValidationError as exc:
        issues = [Diagnostic(code="invalid_plan", message=e["msg"]) for e in exc.errors()[:12]]
        raise Preview("unsupported_geometry", _report(analysis, issues)) from exc
    report = validate_geometry(plan, completed=True)
    if report.errors:
        issues = [Diagnostic(code="invalid_geometry", message=error) for error in report.errors]
        raise Preview("unsupported_geometry", _report(analysis, issues))
    return plan, [*ASSUMPTIONS, *(item.message for item in topology.diagnostics), *report.warnings]


def _report(analysis, diagnostics):
    return analysis.model_copy(update={"diagnostics": [*analysis.diagnostics, *diagnostics]})


def main():
    parser = argparse.ArgumentParser(description="Calibrer une analyse réalisée par le modèle officiel.")
    parser.add_argument("analysis", type=Path)
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--points", required=True, type=float, nargs=4, metavar=("X1", "Y1", "X2", "Y2"))
    parser.add_argument("--metres", required=True, type=float)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    analysis = ImageAnalysis.model_validate_json(args.analysis.read_bytes())
    if hashlib.sha256(args.image.read_bytes()).hexdigest() != analysis.image_sha256:
        parser.error("L'analyse ne correspond pas à l'image fournie.")
    x1, y1, x2, y2 = args.points
    try:
        plan, warnings = convert(analysis, Reference(start=(x1, y1), end=(x2, y2), distance_m=args.metres))
    except Preview as exc:
        parser.exit(2, "\n".join(d.message for d in exc.analysis.diagnostics) + "\n")
    args.output.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    for warning in warnings:
        print(warning)


if __name__ == "__main__":
    main()
