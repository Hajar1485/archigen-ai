from io import BytesIO

import pytest

from plan_import import preprocess

Image = pytest.importorskip("PIL.Image")


def test_decode_rgb_and_exif_orientation():
    with pytest.raises(preprocess.InvalidImage):
        preprocess.prepare(b"not a JPEG")
    original = Image.new("RGB", (80, 40), "#ffffff")
    exif = original.getexif()
    exif[274] = 6
    buffer = BytesIO()
    original.save(buffer, format="JPEG", exif=exif)
    pixels, transform = preprocess.prepare(buffer.getvalue(), longest=128)
    assert (transform.width, transform.height, transform.exif_orientation) == (40,80,6)
    assert pixels.shape == (1,3,128,64)
    assert pixels.min() == pytest.approx(1)


def test_decoded_pixel_limit(monkeypatch):
    monkeypatch.setattr(preprocess, "MAX_PIXELS", 99)
    image = Image.new("RGB", (10, 10))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    with pytest.raises(preprocess.InvalidImage, match="mégapixels"):
        preprocess.prepare(buffer.getvalue())
