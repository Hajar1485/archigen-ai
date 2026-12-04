"""Create the original dimensioned two-room architectural drawing for the CV demo."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    image = Image.new("RGB", (840, 610), "white")
    draw = ImageDraw.Draw(image)
    for wall in [(100, 120, 740, 137), (100, 527, 740, 544), (100, 120, 117, 544),
                 (723, 120, 740, 544), (410, 137, 424, 527)]:
        draw.rectangle(wall, fill="#151515")
    draw.rectangle((410, 445, 426, 507), fill="white")
    draw.line((418, 445, 478, 445), fill="#252525", width=3)
    draw.arc((358, 385, 478, 505), 0, 90, fill="#252525", width=2)
    draw.rectangle((260, 527, 322, 545), fill="white")
    draw.line((260, 536, 260, 476), fill="#252525", width=3)
    draw.arc((200, 476, 320, 596), 270, 360, fill="#252525", width=2)
    for start, end in [(200, 300), (510, 650)]:
        draw.rectangle((start, 120, end, 137), fill="white", outline="#253544", width=3)
        draw.line((start, 128, end, 128), fill="#253544", width=2)
    draw.text((194, 310), "LIVING ROOM", fill="#303030", font_size=23)
    draw.text((508, 310), "BEDROOM", fill="#303030", font_size=23)
    draw.line((100, 80, 740, 80), fill="#444444", width=2)
    draw.line((100, 65, 100, 96), fill="#444444", width=2)
    draw.line((740, 65, 740, 96), fill="#444444", width=2)
    draw.text((383, 53), "8.00 m", fill="#303030", font_size=20)
    image.save(args.output)


if __name__ == "__main__":
    main()
