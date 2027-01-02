"""Le due immagini del setup, dal disegno dell'icona: la fascia a sinistra e il quadratino in alto a destra.

Uso: python packaging/windows/immagini.py cartella     scrive fascia.png e angolo.png
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

SVG = Path(__file__).resolve().parents[2] / "pergamena" / "assets" / "pergamena.svg"


def draw(path: Path, width: int, height: int, logo: int, ground: str | None) -> None:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(ground or Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(SVG)).render(painter, QRectF((width - logo) / 2, (height - logo) / 2, logo, logo))
    painter.end()
    if not image.save(str(path)):
        raise SystemExit(f"non riesco a scrivere {path}")


if __name__ == "__main__":
    app = QGuiApplication([])
    folder = Path(sys.argv[1])
    draw(folder / "fascia.png", 410, 797, 250, "#f6ead6")
    draw(folder / "angolo.png", 232, 232, 200, None)
