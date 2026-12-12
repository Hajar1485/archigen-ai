from io import BytesIO

import pytest

from plan_import import preprocess

Image = pytest.importorskip("PIL.Image")


@pytest.mark.parametrize("horizontal", [True, False])
def test_swing_needs_a_leaf_rooted_at_the_same_pivot(horizontal):
    import numpy as np
    cv2 = pytest.importorskip("cv2")
    from plan_import.classical import _symbol
    from plan_import.topology import Axis

    for disconnected in (False, True):
        ink = np.zeros((220, 270), dtype=np.uint8)
        cv2.line(ink, (80, 104 if disconnected else 80), (80, 160), 1, 2)
        cv2.ellipse(ink, (80, 80), (80, 80), 0, 0, 90, 1, 2)
        if not horizontal:
            ink = ink.T.copy()
        expanded = cv2.dilate(ink, np.ones((5, 5), dtype=np.uint8))
        assert _symbol(ink, expanded, Axis(horizontal, 80, 40, 160, 10), 80, 160) == (
            None if disconnected else "door"
        )


def test_room_labels_use_only_printed_words_and_keep_the_anchor():
    from plan_import.room_labels import _labels

    def word(text, x):
        return {"text": text, "x": x, "y": 10, "w": 20, "h": 8}
    labels = _labels([[word("BEDROOM", 5), word("2", 27), word("REFRIGERATOR", 95)]], 2, 3)
    assert [(label.text, label.point) for label in labels] == [("BEDROOM 2", (52, 42))]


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
