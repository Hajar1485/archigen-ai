"""One reference on a uniformly scaled, rectified floor-plan image."""
from math import dist

from pydantic import Field

from .analysis import Point, RasterTransform, Record


class Reference(Record):
    start: Point
    end: Point
    distance_m: float = Field(gt=0)

    def measure(self, image: RasterTransform) -> float:
        for x, y in (self.start, self.end):
            if not (0 <= x <= image.width and 0 <= y <= image.height):
                raise ValueError("Les deux points doivent être dans l'image orientée.")
        pixels = dist(self.start, self.end)
        if pixels < 5:
            raise ValueError("Choisissez deux points distants d'au moins 5 pixels.")
        return self.distance_m / pixels

    def provenance(self) -> str:
        points = " → ".join(f"({x:.6g}, {y:.6g})" for x, y in (self.start, self.end))
        return f"Cote saisie de {self.distance_m:.8g} m, raster orienté EXIF, points {points} px."
