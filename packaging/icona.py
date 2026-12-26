"""Crea l'icona per Windows (.ico) o macOS (.icns) dal disegno SVG.

Uso:  python packaging/icona.py uscita.ico
"""
import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QBuffer, QByteArray  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

SVG = Path(__file__).resolve().parent.parent / "pergamena" / "assets" / "pergamena.svg"


def png(size: int) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    QSvgRenderer(str(SVG)).render(painter)
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def ico() -> bytes:
    sizes = (16, 24, 32, 48, 64, 128, 256)
    images = [png(s) for s in sizes]
    head, offset = struct.pack("<3H", 0, 1, len(sizes)), 6 + 16 * len(sizes)
    for size, data in zip(sizes, images, strict=True):
        head += struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return head + b"".join(images)


def icns() -> bytes:
    kinds = ((b"icp4", 16), (b"icp5", 32), (b"icp6", 64), (b"ic07", 128), (b"ic08", 256), (b"ic09", 512),
             (b"ic10", 1024), (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512))
    body = b"".join(kind + struct.pack(">I", 8 + len(data)) + data for kind, data in ((k, png(s)) for k, s in kinds))
    return b"icns" + struct.pack(">I", 8 + len(body)) + body


if __name__ == "__main__":
    app = QGuiApplication([])
    target = Path(sys.argv[1])
    target.write_bytes(icns() if target.suffix == ".icns" else ico())
