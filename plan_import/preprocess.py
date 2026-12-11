"""Decode the actual format and keep the exact mapping back to image space."""
from io import BytesIO

from .analysis import RasterTransform

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 16_000_000


class InvalidImage(ValueError):
    pass


class UnsupportedResolution(InvalidImage):
    """The raster is valid but its short side is too small at this resolution."""


def read_raster(image: bytes):
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not image or len(image) > MAX_BYTES:
        raise InvalidImage("Image vide ou supérieure à 15 Mio.")
    try:
        with Image.open(BytesIO(image), formats=["PNG", "JPEG"]) as source:
            if source.width * source.height > MAX_PIXELS:
                raise InvalidImage("Image décodée supérieure à 16 mégapixels.")
            if getattr(source, "n_frames", 1) != 1:
                raise InvalidImage("Choisissez une image fixe d'un seul plan.")
            orientation = source.getexif().get(274, 1)
            oriented = ImageOps.exif_transpose(source).convert("RGBA")
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise InvalidImage("Impossible de décoder cette image PNG ou JPEG.") from exc

    rgb = Image.new("RGB", oriented.size, "white")
    rgb.paste(oriented, mask=oriented.getchannel("A"))
    return rgb, orientation if orientation in range(1, 9) else 1


def prepare(image: bytes, longest: int = 512):
    from PIL import Image
    import numpy as np

    if not 128 <= longest <= 768:
        raise ValueError("Résolution réseau attendue entre 128 et 768 pixels.")
    rgb, orientation = read_raster(image)
    width, height = rgb.size
    scale = longest / max(width, height)
    resized_width, resized_height = max(1, round(width * scale)), max(1, round(height * scale))
    if min(resized_width, resized_height) < 32:
        raise UnsupportedResolution("Proportions d'image incompatibles avec l'analyse du plan.")
    # The network downsamples repeatedly. Use minimal padding to multiples of 32.
    input_width = ((resized_width + 31) // 32) * 32
    input_height = ((resized_height + 31) // 32) * 32
    canvas = Image.new("RGB", (input_width, input_height), "white")
    canvas.paste(rgb.resize((resized_width, resized_height), Image.Resampling.BILINEAR))
    transform = RasterTransform(width=width, height=height, resized_width=resized_width,
                                resized_height=resized_height, pad_left=0, pad_top=0,
                                input_width=input_width, input_height=input_height,
                                exif_orientation=orientation if orientation in range(1, 9) else 1)
    pixels = np.asarray(canvas, dtype=np.float32) * (2 / 255) - 1
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None]), transform
