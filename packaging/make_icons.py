"""Draw the SageBox icon for each platform into ``packaging/icons`` (not committed).

    uv run --extra desktop --group packaging python packaging/make_icons.py

The artwork is one SVG, ``src/sagebox/desktop/icon.svg``, which the window uses too. Qt renders it at 1024 px and Pillow writes
the platform formats, so the repository holds no binary artwork.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

OUT = Path(__file__).resolve().parent / "icons"
SOURCE = Path(__file__).resolve().parent.parent / "src" / "sagebox" / "desktop" / "icon.svg"
SIZE = 1024


def draw() -> Image.Image:
    canvas = QImage(SIZE, SIZE, QImage.Format.Format_RGBA8888)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    QSvgRenderer(str(SOURCE)).render(painter)
    painter.end()
    return Image.frombytes("RGBA", (SIZE, SIZE), bytes(canvas.constBits()))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image = draw()
    image.resize((512, 512), Image.Resampling.LANCZOS).save(OUT / "sagebox.png")
    image.save(OUT / "sagebox.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    image.save(OUT / "sagebox.icns")
    print(f"Wrote {', '.join(sorted(p.name for p in OUT.iterdir()))} in {OUT}")


if __name__ == "__main__":
    main()
