"""Plan commun -> fichier IFC4 (rez-de-chaussée, murs droits).

Objets paramétriques, pas de maillages : chaque mur est un IfcWall extrudé, chaque baie un IfcOpeningElement
qui perce son mur et que remplit un IfcDoor ou un IfcWindow, chaque pièce un IfcSpace, chaque sol un IfcSlab.
Repère du plan conservé : mètres, x vers l'est, y vers le nord, z vers le haut, sol fini à z = 0.
"""
from __future__ import annotations

import math

from common.schema import Plan

SLAB_DEPTH = 0.20      # dalle indicative sous chaque pièce
FRAME_DEPTH = 0.06     # épaisseur du vantail ou du châssis dessiné dans la baie


class IfcUnavailable(RuntimeError):
    """La bibliothèque ifcopenshell n'est pas installée."""


def _placement(x: float, y: float, z: float, ux: float = 1.0, uy: float = 0.0):
    """Matrice 4x4 : origine (x, y, z), axe X local (ux, uy), axe Z vertical."""
    return [[ux, -uy, 0.0, x], [uy, ux, 0.0, y], [0.0, 0.0, 1.0, z], [0.0, 0.0, 0.0, 1.0]]


def plan_to_ifc(plan: Plan | dict) -> bytes:
    """Construit le fichier IFC4 du plan et renvoie son contenu."""
    try:
        import ifcopenshell
        import ifcopenshell.api.aggregate as aggregate
        import ifcopenshell.api.context as context
        import ifcopenshell.api.feature as feature
        import ifcopenshell.api.geometry as geometry
        import ifcopenshell.api.project as project_api
        import ifcopenshell.api.pset as pset
        import ifcopenshell.api.root as root
        import ifcopenshell.api.spatial as spatial
        import ifcopenshell.api.unit as unit
    except ImportError as exc:  # pragma: no cover - dépend de l'installation
        raise IfcUnavailable("Export IFC indisponible : installez ifcopenshell (pip install ifcopenshell).") from exc

    plan = plan if isinstance(plan, Plan) else Plan.model_validate(plan)
    model = project_api.create_file(version="IFC4")
    name = plan.plan_id or "plan"
    project = root.create_entity(model, ifc_class="IfcProject", name=f"ArchiGen AI - {name}")
    length = unit.add_si_unit(model, unit_type="LENGTHUNIT")
    area = unit.add_si_unit(model, unit_type="AREAUNIT")
    volume = unit.add_si_unit(model, unit_type="VOLUMEUNIT")
    unit.assign_unit(model, units=[length, area, volume])

    model3d = context.add_context(model, context_type="Model")
    body = context.add_context(model, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model3d)
    # Nord géographique. Même convention que thermal/features.py : l'axe +y pointe au cap north_angle_deg,
    # le nord vrai est donc tourné de -north_angle_deg par rapport à +y.
    angle = math.radians(plan.north_angle_deg or 0.0)
    model3d.TrueNorth = model.createIfcDirection((-math.sin(angle), math.cos(angle)))

    site = root.create_entity(model, ifc_class="IfcSite", name="Terrain")
    building = root.create_entity(model, ifc_class="IfcBuilding", name="Maison")
    storey = root.create_entity(model, ifc_class="IfcBuildingStorey", name="RDC")
    storey.Elevation = 0.0
    aggregate.assign_object(model, products=[site], relating_object=project)
    aggregate.assign_object(model, products=[building], relating_object=site)
    aggregate.assign_object(model, products=[storey], relating_object=building)

    def box(product, x, y, z, ux, uy, length_, depth, height):
        """Pavé extrudé : `length_` le long de (ux, uy), `depth` en travers, `height` vers le haut."""
        geometry.edit_object_placement(model, product=product, matrix=_placement(x, y, z, ux, uy), is_si=True)
        shape = geometry.add_wall_representation(model, context=body, length=length_, height=height, thickness=depth)
        geometry.assign_representation(model, product=product, representation=shape)

    height = plan.wall_height
    # Les murs extérieurs sont prolongés d'une demi-épaisseur pour fermer les angles.
    walls = {}
    for wall in plan.walls:
        run = math.hypot(wall.x2 - wall.x1, wall.y2 - wall.y1)
        if run <= 0:
            continue
        ux, uy = (wall.x2 - wall.x1) / run, (wall.y2 - wall.y1) / run
        extra = wall.thickness / 2 if wall.exterior else 0.0
        half = wall.thickness / 2
        entity = root.create_entity(model, ifc_class="IfcWall", name=wall.id, predefined_type="STANDARD")
        box(entity, wall.x1 - ux * extra + uy * half, wall.y1 - uy * extra - ux * half, 0.0, ux, uy, run + 2 * extra, wall.thickness, height)
        spatial.assign_container(model, products=[entity], relating_structure=storey)
        common = pset.add_pset(model, product=entity, name="Pset_WallCommon")
        pset.edit_pset(model, pset=common, properties={"IsExternal": bool(wall.exterior), "Reference": wall.id})
        walls[wall.id] = (wall, entity, ux, uy)

    classes = {"door": "IfcDoor", "window": "IfcWindow"}
    for opening in plan.openings:
        if opening.wall_id not in walls:
            continue
        wall, host, ux, uy = walls[opening.wall_id]
        half = wall.thickness / 2
        ox, oy = wall.x1 + ux * opening.offset, wall.y1 + uy * opening.offset
        top = min(opening.sill + opening.height, height)
        clear = max(top - opening.sill, 0.05)
        # Le vide dépasse le mur de 5 cm de chaque côté pour une soustraction franche.
        void = root.create_entity(model, ifc_class="IfcOpeningElement", name=f"{opening.id}-vide")
        margin = 0.05
        box(void, ox + uy * (half + margin), oy - ux * (half + margin), opening.sill, ux, uy, opening.width, wall.thickness + 2 * margin, clear)
        feature.add_feature(model, feature=void, element=host)
        if opening.kind not in classes:
            continue                                   # baie libre : le vide suffit
        filling = root.create_entity(model, ifc_class=classes[opening.kind], name=opening.id)
        filling.OverallWidth, filling.OverallHeight = opening.width, clear
        box(filling, ox + uy * FRAME_DEPTH / 2, oy - ux * FRAME_DEPTH / 2, opening.sill, ux, uy, opening.width, FRAME_DEPTH, clear)
        spatial.assign_container(model, products=[filling], relating_structure=storey)
        feature.add_filling(model, opening=void, element=filling)
        name_ = "Pset_DoorCommon" if opening.kind == "door" else "Pset_WindowCommon"
        pset.edit_pset(model, pset=pset.add_pset(model, product=filling, name=name_),
                       properties={"IsExternal": bool(wall.exterior), "Reference": opening.id})

    # Pièces : pour un plan importé, les rectangles d'un même espace portent le nom de l'espace.
    labels = {}
    for index, space in enumerate((plan.import_metadata.spaces if plan.import_metadata else None) or []):
        for room_id in space.room_ids:
            labels[room_id] = space.name or f"Espace {index + 1}"
    for room in plan.rooms:
        space = root.create_entity(model, ifc_class="IfcSpace", name=room.id, predefined_type="INTERNAL")
        space.LongName = labels.get(room.id) or room.name or room.id
        box(space, room.x, room.y, 0.0, 1.0, 0.0, room.w, room.h, height)
        aggregate.assign_object(model, products=[space], relating_object=storey)
        quantities = pset.add_qto(model, product=space, name="Qto_SpaceBaseQuantities")
        pset.edit_qto(model, qto=quantities, properties={"NetFloorArea": round(room.w * room.h, 4), "Height": height})
        slab = root.create_entity(model, ifc_class="IfcSlab", name=f"sol-{room.id}", predefined_type="FLOOR")
        box(slab, room.x, room.y, -SLAB_DEPTH, 1.0, 0.0, room.w, room.h, SLAB_DEPTH)
        spatial.assign_container(model, products=[slab], relating_structure=storey)

    return model.to_string().encode("utf-8")
