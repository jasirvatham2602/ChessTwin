"""The logo: a knight, with its twin facing the other way behind it. Draws every icon the app needs, and
src/components/logo-paths.ts for the in-app mark, from one set of curves.

Run from apps/mobile:  python3 scripts/make_icons.py   (needs Pillow)
"""

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
GREEN, TWIN, LIME = (15, 36, 25), (63, 122, 82), (214, 242, 94)

# A knight facing left in a 100 x 100 box. M/L take a point, C takes two control points and a point.
KNIGHT = [
    ("M", 27, 88), ("L", 75, 88),
    ("C", 78, 70, 77, 54, 70, 41), ("C", 64, 30, 56, 23, 46, 19),
    ("L", 43, 8), ("L", 35, 19),
    ("C", 28, 26, 21, 38, 14, 52), ("C", 12, 57, 14, 63, 19, 65), ("C", 23, 67, 27, 65, 30, 61),
    ("C", 36, 60, 42, 58, 47, 53),
    ("C", 48, 66, 31, 70, 27, 88),
]
EYE = (37.5, 34.5, 3.6)
# Where the two sit in the 100 x 100 mark: (scale, dx, dy); the twin is mirrored.
FRONT, BACK = (0.75, 1.5, 7.5), (0.75, 23.5, 7.5)
BASE = (21.0, 78.5, 79.0, 85.0)  # left, top, right, bottom of the foot they share


def points(path, place, mirror=False, steps=40):
    s, dx, dy = place
    f = lambda x, y: ((100 - x if mirror else x) * s + dx, y * s + dy)  # noqa: E731
    out, cur = [], None
    for op, *a in path:
        if op in "ML":
            cur = (a[0], a[1])
            out.append(f(*cur))
        else:
            p0, p1, p2, p3 = cur, (a[0], a[1]), (a[2], a[3]), (a[4], a[5])
            for i in range(1, steps + 1):
                t, u = i / steps, 1 - i / steps
                out.append(f(*(u**3 * p0[k] + 3 * u * u * t * p1[k] + 3 * u * t * t * p2[k] + t**3 * p3[k] for k in (0, 1))))
            cur = p3
    return out


def svg_path(path, place, mirror=False):
    s, dx, dy = place
    f = lambda x, y: f"{round((100 - x if mirror else x) * s + dx, 2):g} {round(y * s + dy, 2):g}"  # noqa: E731
    return " ".join(op + " ".join(f(a[i], a[i + 1]) for i in range(0, len(a), 2)) for op, *a in path) + " Z"


def mark(size, zoom=1.0, colors=(LIME, TWIN), bg=None):
    """The mark with a transparent (or solid) background, drawn large and scaled down for smooth edges."""
    k = 4
    n = size * k
    at = lambda p: [((x - 50) * zoom + 50) * n / 100 for x in p]  # noqa: E731
    layer = Image.new("RGBA", (n, n), (*(bg or GREEN), 255 if bg else 0))
    masks = []
    for place, mirror in ((BACK, True), (FRONT, False)):
        m = Image.new("L", (n, n), 0)
        d = ImageDraw.Draw(m)
        d.polygon([tuple(at(p)) for p in points(KNIGHT, place, mirror)], fill=255)
        if not mirror:
            s, dx, dy = place
            (cx, cy), r = at((EYE[0] * s + dx, EYE[1] * s + dy)), EYE[2] * s * zoom * n / 100
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)
        masks.append(m)
    # A thin gap keeps the two apart where they meet.
    gap = Image.new("L", (n, n), 0)
    pts = points(KNIGHT, FRONT)
    ImageDraw.Draw(gap).line([tuple(at(p)) for p in pts + pts[:2]], fill=255, width=int(n * 0.034 * zoom), joint="curve")
    body = Image.new("L", (n, n), 0)
    ImageDraw.Draw(body).polygon([tuple(at(p)) for p in points(KNIGHT, FRONT)], fill=255)
    back = ImageChops.subtract(ImageChops.subtract(masks[0], gap), body)
    layer.paste(Image.new("RGBA", (n, n), (*colors[1], 255)), mask=back)
    layer.paste(Image.new("RGBA", (n, n), (*colors[0], 255)), mask=masks[1])
    (x0, y0), (x1, y1) = at(BASE[:2]), at(BASE[2:])
    ImageDraw.Draw(layer).rounded_rectangle([x0, y0, x1, y1], (y1 - y0) / 2, fill=(*colors[0], 255))
    return layer.resize((size, size), Image.LANCZOS)


def rounded(img, radius):
    k = 4
    m = Image.new("L", (img.width * k, img.height * k), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, m.width - 1, m.height - 1], int(radius * m.width), fill=255)
    out = img.copy()
    out.putalpha(m.resize(img.size, Image.LANCZOS))
    return out


def main():
    a, p = ROOT / "assets", ROOT / "public"
    full = mark(1024, bg=GREEN).convert("RGB")  # iOS icons must not have transparency
    full.save(a / "icon.png", optimize=True)
    for name, size in (("apple-touch-icon", 180), ("icon-192", 192), ("icon-512", 512)):
        full.resize((size, size), Image.LANCZOS).save(p / f"{name}.png", optimize=True)
    rounded(full.resize((96, 96), Image.LANCZOS).convert("RGBA"), 0.24).save(a / "favicon.png", optimize=True)
    # Android crops to the middle 66%, and tints the monochrome one itself.
    mark(1024, zoom=0.66).save(a / "android-icon-foreground.png", optimize=True)
    mark(1024, zoom=0.66, colors=((255, 255, 255), (150, 150, 150))).save(a / "android-icon-monochrome.png", optimize=True)
    Image.new("RGB", (1024, 1024), GREEN).save(a / "android-icon-background.png", optimize=True)
    rounded(full.resize((720, 720), Image.LANCZOS).convert("RGBA"), 0.24).save(a / "splash-icon.png", optimize=True)
    s, dx, dy = FRONT
    (ROOT / "src/components/logo-paths.ts").write_text(
        "// Made by scripts/make_icons.py from the same curves as the app icons.\n"
        f"export const FRONT = '{svg_path(KNIGHT, FRONT)}';\n"
        f"export const BACK = '{svg_path(KNIGHT, BACK, True)}';\n"
        f"export const EYE = {{ cx: {EYE[0] * s + dx:g}, cy: {EYE[1] * s + dy:g}, r: {EYE[2] * s:g} }};\n"
        f"export const BASE = {{ x: {BASE[0]:g}, y: {BASE[1]:g}, width: {BASE[2] - BASE[0]:g}, height: {BASE[3] - BASE[1]:g}, rx: {(BASE[3] - BASE[1]) / 2:g} }};\n"
    )


if __name__ == "__main__":
    main()
