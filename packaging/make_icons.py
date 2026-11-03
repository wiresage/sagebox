"""Draw the SageBox icon and write it for each platform into ``packaging/icons`` (not committed).

    uv run --group packaging python packaging/make_icons.py

A shield on a dark rounded square, drawn at 1024 px and scaled down, so the repository holds no binary artwork.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "icons"
SIZE = 1024
BACKGROUND = (17, 23, 30, 255)
ACCENT = (76, 141, 255, 255)
LIGHT = (230, 235, 240, 255)


def draw() -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas = ImageDraw.Draw(image)
    canvas.rounded_rectangle((32, 32, SIZE - 32, SIZE - 32), radius=220, fill=BACKGROUND)
    # the shield
    shield = [(512, 170), (800, 280), (800, 560), (512, 860), (224, 560), (224, 280)]
    canvas.polygon(shield, fill=ACCENT)
    inner = [(512, 250), (730, 334), (730, 540), (512, 770), (294, 540), (294, 334)]
    canvas.polygon(inner, fill=BACKGROUND)
    # a router: a flat box with three ports and two antennas
    canvas.rounded_rectangle((372, 500, 652, 600), radius=24, fill=LIGHT)
    for x in (424, 512, 600):
        canvas.ellipse((x - 14, 540, x + 14, 568), fill=BACKGROUND)
    canvas.line((420, 500, 380, 400), fill=LIGHT, width=22)
    canvas.line((604, 500, 644, 400), fill=LIGHT, width=22)
    canvas.ellipse((360, 380, 400, 420), fill=ACCENT)
    canvas.ellipse((624, 380, 664, 420), fill=ACCENT)
    return image


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image = draw()
    image.resize((512, 512), Image.Resampling.LANCZOS).save(OUT / "sagebox.png")
    image.save(OUT / "sagebox.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    image.save(OUT / "sagebox.icns")
    print(f"Wrote {', '.join(sorted(p.name for p in OUT.iterdir()))} in {OUT}")


if __name__ == "__main__":
    main()
