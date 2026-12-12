"""Source evidence in continuous coordinates of the EXIF-oriented raster."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Point = tuple[float, float]
OFFICIAL_SHA256 = "dd20b4e1bf1d670f2125107b079df06958b1ccd36e49a464ab739aeb00b8e7a2"
# CubiCasa wall arms use up, right, down and left, in that order.
WALL_JUNCTION_ARMS = ((2,), (3,), (0,), (1,), (0, 3), (0, 1), (1, 2), (2, 3),
                      (1, 2, 3), (0, 2, 3), (0, 1, 3), (0, 1, 2), (0, 1, 2, 3))


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class RasterTransform(Record):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    resized_width: int = Field(gt=0)
    resized_height: int = Field(gt=0)
    pad_left: int = Field(ge=0)
    pad_top: int = Field(ge=0)
    input_width: int = Field(gt=0)
    input_height: int = Field(gt=0)
    exif_orientation: int = Field(default=1, ge=1, le=8)
    # The single-pass model applies no crop or additional rotation.
    crop: Literal[None] = None
    rotation_deg: Literal[0] = 0

    @model_validator(mode="after")
    def fits_input(self):
        if (self.resized_width + self.pad_left > self.input_width
                or self.resized_height + self.pad_top > self.input_height):
            raise ValueError("Image redimensionnée hors de l'entrée réseau")
        return self

    def restore(self, x: float, y: float) -> Point:
        return ((x - self.pad_left) * self.width / self.resized_width,
                (y - self.pad_top) * self.height / self.resized_height)


class Detection(Record):
    kind: Literal["room", "wall", "door", "window", "outside", "railing"]
    label: str
    score: float = Field(ge=0, le=1)
    points: list[Point] = Field(min_length=3, max_length=2048)
    holes: list[list[Point]] = Field(default_factory=list, max_length=32)


class Junction(Record):
    point: Point
    channel: int = Field(ge=0, lt=21)
    score: float = Field(ge=0, le=1)


class Diagnostic(Record):
    code: str
    message: str
    severity: Literal["warning", "error"] = "error"


class RoomLabel(Record):
    text: str = Field(min_length=1, max_length=80)
    point: Point


class ImageAnalysis(Record):
    image_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    model_revision: str
    checkpoint_sha256: str | None = Field(pattern=r"^[a-f0-9]{64}$")
    transform: RasterTransform
    detections: list[Detection] = Field(max_length=600)
    junctions: list[Junction] = Field(max_length=2100)
    diagnostics: list[Diagnostic] = Field(default_factory=list)
    inference_seconds: float = Field(ge=0)
    postprocess_seconds: float = Field(ge=0)
    peak_working_set_mib: float | None = Field(default=None, ge=0)
    selected_resolution: int | None = Field(default=None, gt=0)
    attempted_resolutions: list[int] = Field(default_factory=list, max_length=3)
    # Optional replacements measured from the dense wall mask before it leaves the CV worker.
    wall_alternatives: dict[int, Detection] = Field(default_factory=dict, max_length=12)
    # Detection indices proposed by dense decoding. True allows automatic placement.
    opening_proposals: dict[int, bool] = Field(default_factory=dict, max_length=24)
    room_labels: list[RoomLabel] = Field(default_factory=list, max_length=100,
                                         exclude_if=lambda value: not value)
