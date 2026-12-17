"""Public image importer. The app process never loads the model."""
from .analysis import Point
from .calibration import Reference
from .worker import worker


def import_plan(image: bytes, known_dimension_m: float | None,
                *, points: tuple[Point, Point] | None = None, include_analysis: bool = False,
                corrections=None, mode="auto") -> dict:
    # Preserve the original API for callers that only send the building width.
    if mode == "auto" and points is None and known_dimension_m is not None and corrections is None:
        from .legacy import import_plan as import_by_width

        return import_by_width(image, known_dimension_m)

    from hashlib import sha256
    from .conversion import Preview, convert
    from .corrections import (MAX_EDITS, CorrectionError, apply_edits, delivery_state,
                              evidence_key, repairable_source, review_targets)
    from .optimizer import resolve
    from .classical import REVISION
    from .raster_geometry import from_bands

    analysis = worker.ask(image) if mode == "auto" else worker.ask(image, mode)
    if corrections and not repairable_source(analysis):
        raise CorrectionError("L’image ne contient pas de structure exploitable à corriger.")
    reference = None if points is None or known_dimension_m is None else Reference(
        start=points[0], end=points[1], distance_m=known_dimension_m)
    working = apply_edits(analysis, corrections) if corrections else analysis
    topology = from_bands(working) if analysis.model_revision in (REVISION, "trace") else resolve(working)
    review = {"state": delivery_state(analysis, topology.diagnostics, bool(corrections)),
              "evidence_key": evidence_key(analysis), "max_edits": MAX_EDITS}
    if include_analysis and review["state"] != "unsupported":
        review["geometry"] = topology.pixel_preview()
    if corrections:
        review["edits"] = [edit.model_dump(exclude_none=True) for edit in corrections.edits]
    if review["state"] == "correction_required" or (review["state"] != "unsupported" and working.opening_proposals):
        removed = {e.target for e in corrections.edits if e.action == "remove"} if corrections else set()
        original = [i for i in range(len(analysis.detections)) if i not in removed]
        hints = {}
        targets = review_targets(working, topology, hints)
        added = [f"added-{i}" for i,e in enumerate(corrections.edits) if e.action == "add"] if corrections else []
        identifiers = original + added
        review["targets"] = [identifiers[i] for i in dict.fromkeys([*topology.room_splits, *targets])]
        review["room_splits"] = {str(identifiers[i]): bounds for i, bounds in topology.room_splits.items()}
        review["opening_hints"] = {str(identifiers[i]): hint for i,hint in hints.items()}
        review["room_fragments"] = {str(identifiers[i]): bounds for i, bounds in topology.room_fragments.items()}
        review["accepted_proposals"] = sorted(identifiers[i] for i in topology.accepted_openings)
    try:
        plan, warnings = convert(working, reference, topology=topology)
    except Preview as exc:
        issues = topology.diagnostics if exc.status == "calibration_required" else exc.analysis.diagnostics
        if exc.status == "unsupported_geometry":
            review["state"] = delivery_state(analysis, issues, bool(corrections))
        exc.analysis = analysis.model_copy(update={"diagnostics": issues})
        exc.review = review
        raise
    if corrections:
        suffix = sha256(corrections.model_dump_json().encode()).hexdigest()[:12]
        plan.plan_id = f"import-assisted-{analysis.image_sha256[:12]}-{suffix}"
        warnings.insert(0, f"Reconstruction assistée avec {len(corrections.edits)} correction(s) explicite(s).")
    result = plan.model_dump(mode="json")
    result["warnings"] = warnings
    if include_analysis:
        result["analysis"] = analysis.model_dump(mode="json")
        result["review"] = review
    return result
