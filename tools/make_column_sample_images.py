#!/usr/bin/env python3
"""Generate sample images for the column layout check."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "content" / "column" / "posts" / "sample-column"

TEAL = (62, 139, 157)
CORAL = (224, 125, 104)
CREAM = (247, 241, 230)
NAVY = (28, 36, 48)
WHITE = (255, 255, 255)


def latin(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if Path(path).exists():
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def jp(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def paint(path: Path, size: tuple[int, int], label: str, subtitle: str, accent: tuple[int, int, int]) -> None:
    img = Image.new("RGB", size, CREAM)
    draw = ImageDraw.Draw(img)
    w, h = size
    draw.rectangle((0, 0, int(w * 0.34), h), fill=TEAL)
    draw.ellipse((int(w * 0.16), int(h * 0.24), int(w * 0.50), int(h * 0.80)), fill=accent)
    draw.rounded_rectangle((40, 40, 228, 100), radius=28, fill=WHITE)
    draw.text((68, 56), "SAMPLE", font=latin(26), fill=NAVY)
    text_x = int(w * 0.56)
    draw.text((text_x, int(h * 0.56)), "GOOD VIBES AGENCY", font=latin(26), fill=NAVY)
    draw.text((text_x, int(h * 0.64)), label, font=jp(58), fill=NAVY)
    draw.text((text_x, int(h * 0.80)), subtitle, font=jp(26), fill=NAVY)
    img.save(path, "PNG")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    paint(OUT / "thumb.png", (1200, 750), "コラム", "表示確認用サンプル", CORAL)
    paint(OUT / "figure.png", (1200, 750), "図の確認", "本文中の画像サンプル", TEAL)
    print(f"wrote images in {OUT}")


if __name__ == "__main__":
    main()
