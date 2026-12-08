"""Draw the app icon and write packaging/icon.icns.

Run with: uv run --with pillow python packaging/make_icon.py
Needs macOS (it uses `iconutil`). The result is checked in, so this only needs
running again to change the design.

The design: a dark rounded square holding a current trace in the app's amber,
a quiet baseline with one burst and its min/max shading, between two blue
timing markers.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 1024
SS = 4  # supersampling
HERE = Path(__file__).resolve().parent

AMBER = (245, 165, 36)
BLUE = (59, 130, 246)
BLUE_HI = (127, 179, 255)


# The trace as corner points on a 0..1 grid: (x, height above the baseline).
TRACE = [
    (0.00, 0.0), (0.15, 0.0), (0.15, 0.2), (0.21, 0.2), (0.21, 0.0),  # a small wake-up
    (0.42, 0.0), (0.47, 1.0), (0.63, 1.0),  # the burst
    (0.63, 0.5), (0.72, 0.5), (0.78, 0.0), (1.00, 0.0),  # receive, then back to sleep
]


def draw() -> Image.Image:
    n = SIZE * SS
    k = n / 1024  # the design is laid out on a 1024 grid
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))

    # macOS icon shape: an 824 square with rounded corners, centred, with a soft shadow.
    box = (100 * k, 100 * k, 924 * k, 924 * k)
    radius = 185 * k
    shadow = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((box[0], box[1] + 12 * k, box[2], box[3] + 12 * k), radius, fill=(0, 0, 0, 110))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(14 * k)))

    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius, fill=255)

    # Background: a vertical gradient in the app's panel colours.
    face = Image.new("RGB", (n, n))  # RGB, so the translucent fills below blend
    px = ImageDraw.Draw(face)
    top, bottom = (44, 49, 56), (20, 22, 25)
    for y in range(n):
        t = min(1.0, max(0.0, (y - box[1]) / (box[3] - box[1])))
        px.line([(0, y), (n, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    d = ImageDraw.Draw(face, "RGBA")

    left, right = 190 * k, 834 * k
    base, peak = 690 * k, 330 * k
    # Faint grid.
    for gy in (330, 450, 570, 690):
        d.line([(left, gy * k), (right, gy * k)], fill=(255, 255, 255, 14), width=round(3 * k))

    pts = [(left + x * (right - left), base - y * (base - peak)) for x, y in TRACE]
    # Shading under the trace, then the trace with round corners.
    d.polygon([(left, base), *pts, (right, base)], fill=AMBER + (70,))
    d.line(pts, fill=AMBER, width=round(26 * k))
    r = 13 * k
    for x, y in pts:
        d.ellipse((x - r, y - r, x + r, y + r), fill=AMBER)

    # Two timing markers around the burst, with a span bar between them.
    m1, m2 = left + 0.34 * (right - left), left + 0.86 * (right - left)
    for m in (m1, m2):
        d.line([(m, 250 * k), (m, 770 * k)], fill=BLUE_HI + (230,), width=round(12 * k))
    d.rounded_rectangle((m1, 236 * k, m2, 262 * k), 13 * k, fill=BLUE + (255,))

    img.paste(face, (0, 0), mask)
    # A thin light rim so the shape reads on dark backgrounds.
    rim = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle(box, radius, outline=(255, 255, 255, 30), width=round(3 * k))
    img.alpha_composite(rim)
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def main() -> None:
    icon = draw()
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            icon.resize((size, size), Image.LANCZOS).save(iconset / f"icon_{size}x{size}.png")
            icon.resize((size * 2, size * 2), Image.LANCZOS).save(iconset / f"icon_{size}x{size}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(HERE / "icon.icns")], check=True)
    print("wrote", HERE / "icon.icns")


if __name__ == "__main__":
    main()
