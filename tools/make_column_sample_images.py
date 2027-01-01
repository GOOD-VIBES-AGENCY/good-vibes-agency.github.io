#!/usr/bin/env python3
"""Generate original sample images for the COLUMN layout check."""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "content" / "column" / "posts" / "sample-column"

NAVY = (11, 30, 91)
BLUE = (36, 107, 255)
CORAL = (255, 90, 60)
SUN = (255, 201, 60)
CREAM = (255, 244, 224)
WHITE = (255, 255, 255)


def latin(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if Path(path).exists():
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def add_grain(img: Image.Image, amount: float = 0.07) -> Image.Image:
    rng = random.Random(11)
    grain = Image.new("RGB", img.size)
    gp = grain.load()
    w, h = img.size
    for y in range(h):
        for x in range(w):
            v = rng.randint(0, 255)
            gp[x, y] = (v, v, v)
    return Image.blend(img, grain, amount)


def lantern(draw: ImageDraw.ImageDraw, cx: int, cy: int, w: int, h: int, fill: tuple[int, int, int]) -> None:
    draw.ellipse((cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2), fill=fill)
    cap = max(5, w // 5)
    draw.rounded_rectangle((cx - cap, cy - h // 2 - 8, cx + cap, cy - h // 2 + 6), radius=3, fill=(18, 22, 40))
    draw.rounded_rectangle((cx - cap, cy + h // 2 - 6, cx + cap, cy + h // 2 + 8), radius=3, fill=(18, 22, 40))


def paint_thumb(path: Path) -> None:
    w, h = 900, 1200
    img = Image.new("RGB", (w, h), (16, 24, 58))
    px = img.load()
    rng = random.Random(7)
    for y in range(h):
        t = y / h
        r = int(22 + 36 * t)
        g = int(30 + 22 * t)
        b = int(70 - 8 * t)
        for x in range(w):
            n = rng.randint(-10, 10)
            px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))

    lights = [
        (150, 180, 92, 128, (255, 176, 64)),
        (340, 120, 108, 148, (255, 204, 78)),
        (540, 200, 86, 120, (255, 148, 58)),
        (740, 140, 98, 136, (255, 190, 70)),
        (220, 430, 78, 110, (255, 168, 62)),
        (450, 390, 120, 164, (255, 198, 74)),
        (690, 460, 88, 122, (255, 154, 60)),
        (130, 700, 70, 98, (255, 184, 68)),
        (330, 760, 100, 138, (255, 160, 58)),
        (560, 720, 84, 116, (255, 206, 80)),
        (780, 780, 76, 106, (255, 172, 64)),
        (250, 1020, 90, 124, (255, 188, 70)),
        (500, 980, 112, 154, (255, 150, 56)),
        (740, 1040, 82, 114, (255, 196, 72)),
    ]
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    for cx, cy, lw, lh, color in lights:
        gdraw.ellipse((cx - lw, cy - lh, cx + lw, cy + lh), fill=color)
    glow = glow.filter(ImageFilter.GaussianBlur(34))
    img = Image.blend(img, glow, 0.48)

    draw = ImageDraw.Draw(img, "RGBA")
    for y in (150, 410, 730, 1000):
        draw.arc((-40, y - 50, w + 40, y + 40), 200, 340, fill=(18, 22, 38, 200), width=4)
    for cx, cy, lw, lh, color in lights:
        lantern(draw, cx, cy, lw, lh, color)

    img = add_grain(img, 0.055)
    img.save(path, "JPEG", quality=88)


def paint_figure(path: Path) -> None:
    w, h = 1400, 1050
    img = Image.new("RGB", (w, h), (236, 224, 204))
    px = img.load()
    rng = random.Random(3)
    for y in range(h):
        for x in range(w):
            n = rng.randint(-7, 7)
            px[x, y] = (max(0, min(255, 236 + n)), max(0, min(255, 224 + n)), max(0, min(255, 204 + n)))

    draw = ImageDraw.Draw(img, "RGBA")
    draw.rounded_rectangle((180, 140, 1220, 920), radius=28, fill=(255, 250, 242, 255))
    draw.polygon([(250, 210), (690, 190), (710, 860), (230, 880)], fill=(255, 244, 224, 255))
    draw.polygon([(730, 200), (1160, 230), (1140, 870), (710, 850)], fill=(255, 248, 238, 255))
    for i, y in enumerate(range(280, 760, 46)):
        draw.line((290, y, 640 - (i % 3) * 30, y + 4), fill=(40, 52, 92, 180), width=3)
        draw.line((770, y + 8, 1080 - (i % 4) * 24, y + 10), fill=(40, 52, 92, 160), width=3)
    draw.rounded_rectangle((980, 640, 1048, 860), radius=10, fill=CORAL)
    draw.ellipse((300, 700, 430, 830), fill=SUN)
    draw.rounded_rectangle((70, 70, 210, 128), radius=24, fill=WHITE)
    draw.text((92, 86), "SAMPLE", font=latin(22), fill=NAVY)
    img = add_grain(img.convert("RGB"), 0.04)
    img.save(path, "JPEG", quality=88)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    paint_thumb(OUT / "thumb.jpg")
    paint_figure(OUT / "figure.jpg")
    print(f"wrote images in {OUT}")


if __name__ == "__main__":
    main()
