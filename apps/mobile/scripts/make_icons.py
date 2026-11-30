"""Generate the app icons: a white knight on the app's green, with a small bar chart.

Run from apps/mobile:  python3 scripts/make_icons.py   (needs Pillow and the DejaVu Sans font)
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

GREEN = (47, 107, 79)
CREAM = (246, 244, 239)
WHITE = (255, 255, 255)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
OUT = Path(__file__).resolve().parent.parent / "assets"


def knight(size: int, fg, bg, scale: float = 0.62, bars: bool = True) -> Image.Image:
    img = Image.new("RGBA", (size, size), bg)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, int(size * scale))
    glyph = "♞"
    box = d.textbbox((0, 0), glyph, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    x = (size - w) / 2 - box[0] - (size * 0.12 if bars else 0)
    y = (size - h) / 2 - box[1]
    d.text((x, y), glyph, font=font, fill=fg)
    if bars:  # three rising bars: "analysis"
        bw, gap = size * 0.055, size * 0.03
        base = size * 0.74
        left = size * 0.63
        for i, hgt in enumerate((0.10, 0.17, 0.25)):
            x0 = left + i * (bw + gap)
            d.rounded_rectangle([x0, base - size * hgt, x0 + bw, base], radius=bw * 0.3, fill=fg)
    return img


def main() -> None:
    knight(1024, WHITE, GREEN + (255,)).convert("RGB").save(OUT / "icon.png")
    # Android adaptive icon: foreground on transparent (system crops to a shape), solid background, monochrome.
    knight(1024, WHITE, (0, 0, 0, 0), scale=0.42).save(OUT / "android-icon-foreground.png")
    Image.new("RGB", (1024, 1024), GREEN).save(OUT / "android-icon-background.png")
    knight(1024, WHITE, (0, 0, 0, 0), scale=0.42).save(OUT / "android-icon-monochrome.png")
    knight(1024, GREEN, (0, 0, 0, 0), scale=0.5, bars=True).save(OUT / "splash-icon.png")
    knight(48, WHITE, GREEN + (255,), scale=0.7, bars=False).save(OUT / "favicon.png")
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
