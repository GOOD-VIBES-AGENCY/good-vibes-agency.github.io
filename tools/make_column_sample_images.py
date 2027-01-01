#!/usr/bin/env python3
"""Generate simple branded PNG assets for the sample column article."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "content" / "column" / "posts" / "sample-column"

NAVY = (11, 30, 91)
BLUE = (36, 107, 255)
CREAM = (255, 244, 224)
CORAL = (255, 90, 60)
WHITE = (255, 255, 255)


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def paint(path: Path, size: tuple[int, int], label: str, subtitle: str) -> None:
    img = Image.new("RGB", size, CREAM)
    draw = ImageDraw.Draw(img)
    w, h = size
    draw.rectangle((0, 0, w, 18), fill=BLUE)
    draw.rectangle((0, h - 18, w, h), fill=NAVY)
    draw.rounded_rectangle((48, 48, w - 48, h - 48), radius=36, outline=NAVY, width=4)
    draw.rounded_rectangle((72, h - 150, 280, h - 86), radius=24, fill=CORAL)
    draw.text((96, h - 136), "SAMPLE", font=font(28), fill=WHITE)
    draw.text((72, 120), "GOOD VIBES AGENCY", font=font(28), fill=BLUE)
    draw.text((72, 190), label, font=font(64), fill=NAVY)
    draw.text((72, 280), subtitle, font=font(28), fill=NAVY)
    img.save(path, "PNG")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    paint(OUT / "thumb.png", (1200, 630), "COLUMN", "Layout check sample")
    paint(OUT / "figure.png", (1200, 720), "FIGURE", "Sample illustration")
    print(f"wrote images in {OUT}")


if __name__ == "__main__":
    main()
