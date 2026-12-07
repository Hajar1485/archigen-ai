"""Preselect official plans from SVGs, independently of inference."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree

from shapely.geometry import Polygon
from shapely.ops import unary_union

from .benchmark import read_splits, write_json


def inspect_annotation(folder):
    svg = ElementTree.parse(folder / "model.svg").getroot()
    rooms, walls, room_types = [], [], Counter()
    floor_count = 0
    for group in svg.findall(".//{*}g"):
        classes = group.get("class", "").split()
        floor_count += "Floorplan" in classes
        room_type = classes[1] if len(classes) > 1 and classes[0] == "Space" else None
        is_wall = group.get("id") == "Wall"
        if not is_wall and (not room_type or room_type in {"Outdoor", "CarPort"}):
            continue
        element = group.find("{*}polygon")
        if element is None:
            raise ValueError("Architectural annotation has no boundary polygon")
        points = [tuple(map(float, pair.split(","))) for pair in element.get("points", "").split()]
        shape = Polygon(points)
        if not shape.is_valid:
            shape = shape.buffer(0)
        if shape.geom_type != "Polygon" or shape.is_empty:
            raise ValueError("Architectural annotation has an invalid boundary polygon")
        if is_wall:
            walls.append(shape)
        else:
            rooms.append(shape)
            room_types[room_type] += 1

    second_floor = any((folder / f).exists() for f in ("F2.present", "F2_scaled.png"))
    rectangularity = [p.area / p.envelope.area for p in rooms]
    envelope_overlap = max((a.envelope.intersection(b).area / min(a.area, b.area)
                            for a, b in combinations(rooms, 2)), default=0.)
    wall_fill = [p.area / p.envelope.area for p in walls]
    max_wall_area = max((p.area for p in walls), default=0.)
    substantial_walls = [p for p in walls if p.area >= .01 * max_wall_area]
    occupancy = unary_union(rooms)
    # Nearby indoor spaces across a normal wall should be connected. This is a
    # review signal, computed from the annotations independently of topology.
    bridge = max((min(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1])
                  for p in substantial_walls), default=0.)
    connected = occupancy.buffer(bridge * .7).geom_type == "Polygon" if rooms else False
    signals = {
        "multiple_levels": second_floor or floor_count != 1,
        "few_annotated_spaces": len(rooms) < 2,
        "missing_walls": not walls,
        "angled_or_irregular_walls": sum(value < .75 for value in wall_fill) > 0,
        "nonrectangular_spaces": min(rectangularity, default=0.) < .87,
        "overlapping_room_envelopes": envelope_overlap > .12,
        "disconnected_indoor_spaces": not connected,
    }
    return {"candidate": not any(signals.values()), "signals": [k for k, v in signals.items() if v],
            "rooms": len(rooms), "walls": len(walls), "room_types": dict(room_types),
            "minimum_room_fill": min(rectangularity, default=None),
            "maximum_room_envelope_overlap": envelope_overlap,
            "minimum_wall_fill": min(wall_fill, default=None)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--split", choices=("train", "val", "test"), default="val")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    official = read_splits(args.dataset)[args.split]
    records = {}
    for name in official:
        folder = args.dataset / name
        if not (folder / "model.svg").exists():
            continue
        try:
            records[name] = inspect_annotation(folder)
        except (ElementTree.ParseError, ValueError) as exc:
            records[name] = {"candidate": False, "signals": ["annotation_requires_review"], "error": str(exc)}
    candidates = [name for name, record in records.items() if record["candidate"]]
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "scope-signals.json", {"split": args.split, "official_n": len(official), "records": records})
    write_json(args.output / "candidates.json", {"split": args.split, "samples": candidates})
    print(f"{len(candidates)} candidates from {len(records)} available official {args.split} SVGs")


if __name__ == "__main__":
    main()
