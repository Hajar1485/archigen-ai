"""Extensions graphiques facultatives du Plan 1.1, en mètres dans le repère du plan."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, model_validator

Ref = Annotated[str, Field(min_length=1, pattern=r"\S")]
Origin = Literal["measured", "extracted", "manual", "inferred", "assumed", "illustrative"]
Texture = Literal["plaster", "concrete", "wood", "tile", "glass", "metal", "asphalt", "grass", "slate"]


class VisualRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    provenance: Origin = "assumed"


class Material(VisualRecord):
    kind: Texture
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
    roughness: float = Field(default=0.8, ge=0, le=1)
    texture: Texture | None = None  # clé de texture procédurale locale
    repeat_m: PositiveFloat = 1


class Finish(VisualRecord):
    material: Ref


class Joinery(VisualRecord):
    frame_material: Ref | None = None
    frame_width: PositiveFloat = 0.045
    frame_depth: PositiveFloat = 0.07


class Door(Joinery):
    leaf_material: Ref | None = None
    leaf_thickness: PositiveFloat = 0.04
    operation: Literal["hinged", "sliding"] = "hinged"
    hinge: Literal["start", "end"] | None = None


class Window(Joinery):
    glazing_material: Ref | None = None
    columns: int = Field(default=1, ge=1, le=8)
    rows: int = Field(default=1, ge=1, le=8)


class Roof(VisualRecord):
    kind: Literal["flat", "shed", "gable", "hip"]
    ridge_axis: Literal["x", "y"] = "x"
    pitch_deg: float = Field(default=25, gt=0, le=60)
    overhang: float = Field(default=0.3, ge=0, le=2)
    thickness: PositiveFloat = 0.14
    material: Ref | None = None


class Rect(VisualRecord):
    x: float
    y: float
    w: PositiveFloat
    h: PositiveFloat


class Furniture(Rect):
    room_id: Ref
    kind: Literal["bed", "table", "sofa"]
    height: PositiveFloat
    material: Ref | None = None


class Plant(VisualRecord):
    x: float
    y: float
    kind: Literal["tree", "shrub", "conifer"]
    radius: PositiveFloat
    height: PositiveFloat


class OutdoorObject(Rect):
    kind: Literal["bench"] = "bench"


class SiteDesign(VisualRecord):
    boundary: Rect | None = None
    elevation: float = Field(default=-0.08, ge=-0.15, le=-0.02)
    terrain_material: Ref | None = None
    access_edge: Literal["west", "east", "south", "north"] | None = None
    street_width: PositiveFloat = 5.5
    sidewalk_width: PositiveFloat = 1.4
    path_width: PositiveFloat = 1.2
    access_kind: Literal["footpath", "driveway"] = "footpath"
    street_material: Ref | None = None
    paving_material: Ref | None = None
    gardens: list[Rect] = Field(default_factory=list, max_length=32)
    objects: list[OutdoorObject] = Field(default_factory=list, max_length=32)
    plants: list[Plant] = Field(default_factory=list, max_length=96)
    seed: int = Field(default=73, ge=0, le=4294967295)


class Visualization(VisualRecord):
    materials: dict[Ref, Material] = Field(default_factory=dict)
    wall_finishes: dict[Ref, Finish] = Field(default_factory=dict)
    floor_finishes: dict[Ref, Finish] = Field(default_factory=dict)
    doors: dict[Ref, Door] = Field(default_factory=dict)
    windows: dict[Ref, Window] = Field(default_factory=dict)
    roof: Roof | None = None
    furniture: list[Furniture] = Field(default_factory=list, max_length=128)
    site: SiteDesign | None = None

    @model_validator(mode="after")
    def check_materials(self):
        uses = [finish.material for finish in (*self.wall_finishes.values(), *self.floor_finishes.values())]
        for item in (*self.doors.values(), *self.windows.values(), self.roof, self.site, *self.furniture):
            if item:
                uses.extend(getattr(item, key) for key in type(item).model_fields
                            if key == "material" or key.endswith("_material"))
        if any(ref is not None and ref not in self.materials for ref in uses):
            raise ValueError("Référence à un matériau visuel inconnu")
        return self

    def check_plan(self, plan):
        rooms = {r.id: r for r in plan.rooms}
        walls = {w.id: w for w in plan.walls}
        openings = {o.id: o for o in plan.openings}
        if self.wall_finishes.keys() - walls.keys() or self.floor_finishes.keys() - rooms.keys():
            raise ValueError("Support de finition inconnu")
        for kind, details in (("window", self.windows), ("door", self.doors)):
            for key, detail in details.items():
                o = openings.get(key)
                if o is None or o.kind != kind:
                    raise ValueError("Type de baie incompatible avec la menuiserie")
                w = walls[o.wall_id]
                if detail.frame_depth > w.thickness or 2 * detail.frame_width >= min(o.width, o.height):
                    raise ValueError("Cadre trop grand pour la baie")
                if isinstance(detail, Door) and detail.leaf_thickness > w.thickness:
                    raise ValueError("Épaisseur de porte supérieure au mur")
                if isinstance(detail, Window) and (detail.columns+1)*detail.frame_width >= o.width:
                    raise ValueError("Trop de montants pour la largeur de baie")
                if isinstance(detail, Window) and (detail.rows+1)*detail.frame_width >= o.height:
                    raise ValueError("Trop de traverses pour la hauteur de baie")
        for f in self.furniture:
            r = rooms.get(f.room_id)
            if (not r or f.x < r.x or f.y < r.y or f.x+f.w > r.x+r.w or f.y+f.h > r.y+r.h
                    or f.height > plan.wall_height):
                raise ValueError("Meuble hors de sa pièce")
        b = self.site.boundary if self.site else None
        if b and plan.site and (b.x < 0 or b.y < 0 or b.x+b.w > plan.site.width or b.y+b.h > plan.site.depth):
            raise ValueError("Limite de parcelle hors du terrain")
