"""Explicit edits in the oriented source raster, replayed against the original prediction."""
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from .analysis import Detection, Point, Record

MAX_EDITS = 128


class Edit(Record):
    action: Literal["add", "replace", "remove", "confirm"]
    target: int | None = Field(default=None, ge=0)
    kind: Literal["room", "wall", "door", "window"]
    corners: tuple[Point, Point] | None = None

    @model_validator(mode="after")
    def check_action(self):
        if ((self.target is None) != (self.action == "add")
                or (self.corners is None) != (self.action in ("remove", "confirm"))):
            raise ValueError("Cible ou rectangle incompatible avec la correction.")
        return self


class Corrections(Record):
    evidence_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    edits: list[Edit] = Field(min_length=1, max_length=MAX_EDITS)


class CorrectionError(ValueError):
    pass


def evidence_key(analysis):
    fields = {"image_sha256", "checkpoint_sha256", "model_revision", "transform", "detections", "junctions"}
    if analysis.opening_proposals:
        fields.add("opening_proposals")
    evidence = analysis.model_dump_json(include=fields)
    return sha256(evidence.encode()).hexdigest()


def apply_edits(analysis, changes):
    if changes.evidence_key != evidence_key(analysis):
        raise CorrectionError("Les détections ont changé. Relancez l’analyse avant de les corriger.")
    items = list(analysis.detections)
    used = set()
    for edit in changes.edits:
        original = None
        if edit.target is not None:
            if (edit.target in used or edit.target >= len(analysis.detections)
                    or analysis.detections[edit.target].kind != edit.kind):
                raise CorrectionError("La cible de correction est invalide ou utilisée deux fois.")
            original = items[edit.target]
            used.add(edit.target)
        if edit.action == "remove":
            items[edit.target] = None
            continue
        if edit.action == "confirm":
            if edit.target not in analysis.opening_proposals:
                raise CorrectionError("Seule une proposition de baie peut être confirmée.")
            continue
        (x, y), (xx, yy) = edit.corners
        left, right = sorted((x, xx))
        top, bottom = sorted((y, yy))
        if not (0 <= left < right <= analysis.transform.width and 0 <= top < bottom <= analysis.transform.height):
            raise CorrectionError("Tracez un rectangle non vide à l’intérieur de l’image.")
        points = [(left,top), (right,top), (right,bottom), (left,bottom)]
        item = Detection(kind=edit.kind, label=original.label if original else
                         ("other" if edit.kind == "room" else edit.kind), score=original.score if original else 1.,
                         points=points)
        if original is None:
            items.append(item)
        else:
            items[edit.target] = item
    retained = [(i, item) for i, item in enumerate(items) if item is not None]
    proposals = {i: analysis.opening_proposals[original] for i, (original, _) in enumerate(retained)
                 if original in analysis.opening_proposals and original not in used}
    return analysis.model_copy(update={"detections": [item for _, item in retained],
                                       "wall_alternatives": {}, "opening_proposals": proposals})


def repairable_source(analysis):
    """Assess the original evidence even if a draft temporarily removes every room."""
    from .topology import get_axis, polygon
    from .classical import REVISION

    if analysis.model_revision in ("trace", REVISION):
        return True

    if any(d.severity == "error" for d in analysis.diagnostics):
        return False
    directions = set()
    for item in analysis.detections:
        if item.kind == "wall":
            shape = polygon(item)
            axis = get_axis(shape) if shape.is_valid else None
            if axis:
                directions.add(axis.horizontal)
    kinds = {d.kind for d in analysis.detections}
    if "wall" not in kinds:
        return "room" in kinds and bool(kinds & {"door", "window"})
    return len(directions) == 2 or bool(directions and "room" in kinds)


def delivery_state(analysis, diagnostics, assisted):
    errors = [d.code for d in diagnostics if d.severity == "error"]
    if not errors:
        return "assisted" if assisted else "automatic"
    correctable = {"irregular_room", "overlapping_rooms", "unsupported_envelope", "unconnected_wall",
                   "ambiguous_opening", "overlapping_openings", "opening_adjacency", "no_entrance",
                   "insufficient_evidence", "unsupported_wall", "invalid_geometry", "invalid_plan"}
    if set(errors) <= correctable and repairable_source(analysis):
        return "correction_required"
    return "unsupported"


def review_targets(analysis, topology, opening_hints=None):
    """Indices in the original overlay for a short, evidence-based review queue."""
    from shapely.geometry import LineString, box
    from shapely.ops import polygonize, unary_union
    from .topology import attached_opening, opening_candidates, polygon

    floor = unary_union([box(*r.bounds) for r in topology.rooms])
    lines = [LineString([w.point(w.lo), w.point(w.hi)]) for w in topology.walls]
    shell = unary_union(list(polygonize(unary_union(lines))))
    targets = []
    for i, item in enumerate(analysis.detections):
        shape = polygon(item)
        if shape.is_empty or not shape.is_valid:
            continue
        if item.kind in ("door", "window"):
            if i in topology.accepted_openings:
                continue
            ranked = opening_candidates(shape, topology.walls)
            issue = topology.unresolved_openings.get(i)
            proposal = i in analysis.opening_proposals
            if proposal or issue or attached_opening(ranked, topology.walls, topology.rooms) is None:
                targets.append((0, i))
                if opening_hints is not None:
                    if issue == "overlapping_openings":
                        hint = "Cette baie chevauche une autre baie. Vérifiez les jambages ou écartez le doublon."
                    elif not ranked:
                        hint = "Aucun mur compatible. Vérifiez le mur et les extrémités de la baie."
                    else:
                        hosts = [f"{index+1} ({'façade' if topology.walls[index].exterior else 'cloison'})"
                                 for cost, index, _, _ in ranked if cost-ranked[0][0] < .23]
                        hint = f"Mur(s) candidat(s) {', '.join(hosts)}. Vérifiez les pièces desservies sur toute la largeur."
                    opening_hints[i] = ("Comparez la baie proposée à l’image. " if proposal else "") + hint
        elif item.kind == "room" and floor.intersection(shape).area < .78*shape.area:
            targets.append((1, i))
        elif item.kind == "wall" and not shell.intersects(shape.representative_point()):
            targets.append((2, i))
    return [i for _, i in sorted(targets, key=lambda target: (-target[0], target[1]))]
