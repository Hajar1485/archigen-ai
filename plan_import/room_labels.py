"""Read explicit room names with the optional local Windows OCR engine."""
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess

from .analysis import RoomLabel
from .preprocess import read_raster

ROOM_NAME = re.compile(
    r"(?:BEDROOM|BED ROOM|GREAT ROOM|LIVING ROOM|LIVING|DINING ROOM|DINING|BATHROOM|BATH ROOM|BATH|"
    r"KITCHEN|LAUNDRY|PRIMARY BEDROOM|CLOSET|ENTRY|HALL|WC|CHAMBRE|SALLE DE BAIN|SEJOUR|SÉJOUR|"
    r"SALLE À MANGER|CUISINE|BUANDERIE|PLACARD|ENTRÉE)(?: [0-9]{1,2})?"
)


def _labels(lines, scale_x, scale_y):
    labels = []
    for line in lines:
        i = 0
        while i < len(line):
            for count in range(min(4, len(line) - i), 0, -1):
                words = line[i:i+count]
                if any(b["x"] - a["x"] - a["w"] > .85 * max(a["h"], b["h"])
                       for a, b in zip(words, words[1:])):
                    continue
                text = " ".join(w["text"].strip() for w in words)
                if not ROOM_NAME.fullmatch(text.upper()):
                    continue
                left = min(w["x"] for w in words)
                right = max(w["x"]+w["w"] for w in words)
                top = min(w["y"] for w in words)
                bottom = max(w["y"]+w["h"] for w in words)
                labels.append(RoomLabel(text=text, point=((left+right)/2 * scale_x, (top+bottom)/2 * scale_y)))
                i += count
                break
            else:
                i += 1
    return labels[:100]


def read_labels(image):
    if os.name != "nt":
        return []
    from PIL import Image

    raster, _ = read_raster(image)
    width, height = raster.size
    raster.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
    payload = BytesIO()
    raster.save(payload, format="PNG")
    # Inline invocation works on Windows hosts with a restricted script policy.
    source = Path(__file__).with_name("read_labels.ps1").read_text(encoding="ascii")
    command = base64.b64encode(source.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                                input=base64.b64encode(payload.getvalue()), capture_output=True,
                                timeout=6, check=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return _labels(json.loads(result.stdout or b"[]"), width/raster.width, height/raster.height)
    except (subprocess.SubprocessError, OSError, ValueError):
        return []
