"""Firma a mano: scritta, disegnata o da una foto. Non ha valore di firma digitale."""
from __future__ import annotations

import base64

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QStackedWidget, QVBoxLayout, QWidget

from .dialogs import IMAGE_FILTER, FilePick, FormDialog
from .engine import PdfError
from .i18n import tr
from .theme import theme
from .widgets import button

INKS = ((tr("Blu"), "#1b3a8f"), (tr("Nero"), "#14161a"))
FACES = ((tr("Corsivo elegante"), "Great Vibes"), (tr("Corsivo semplice"), "Caveat"))


def _ops(path: QPainterPath, height: float) -> str:
    """Un tracciato Qt come comandi PDF, con l'asse verticale all'insù."""
    out, k = [], 0
    while k < path.elementCount():
        e = path.elementAt(k)
        kind = e.type
        if kind == QPainterPath.ElementType.MoveToElement:
            out.append(f"{e.x:.2f} {height - e.y:.2f} m")
        elif kind == QPainterPath.ElementType.LineToElement:
            out.append(f"{e.x:.2f} {height - e.y:.2f} l")
        else:
            pts = [path.elementAt(k + n) for n in range(3)]
            out.append(" ".join(f"{q.x:.2f} {height - q.y:.2f}" for q in pts) + " c")
            k += 2
        k += 1
    return "\n".join(out)


def _paint(color: str, verb: str) -> str:
    c = QColor(color)
    return f"{c.redF():.3f} {c.greenF():.3f} {c.blueF():.3f} {verb}"


def from_text(text: str, face: str, color: str) -> dict:
    font = QFont(face)
    font.setPixelSize(100)
    path = QPainterPath()
    path.addText(0, 0, font, text.strip())
    box = path.boundingRect().adjusted(-4, -4, 4, 4)
    path.translate(-box.topLeft())
    h = box.height()
    return {"w": box.width(), "h": h, "path": f"{_paint(color, 'rg')}\n{_ops(path, h)}\nf"}


def smooth(points: list[QPointF]) -> QPainterPath:
    """Curve morbide che passano per i punti medi: toglie gli spigoli del mouse."""
    path = QPainterPath(points[0])
    if len(points) < 3:
        path.lineTo(points[-1] + QPointF(.1, 0))
        return path
    for a, b in zip(points[1:-1], points[2:], strict=True):
        middle = (a + b) / 2
        path.quadTo(a, middle)
    path.lineTo(points[-1])
    return path


def from_strokes(strokes: list[list[QPointF]], color: str, width: float = 3) -> dict:
    path = QPainterPath()
    for s in strokes:
        path.addPath(smooth(s))
    box = path.boundingRect().adjusted(-width, -width, width, width)
    path.translate(-box.topLeft())
    h = box.height()
    return {"w": box.width(), "h": h, "path": f"1 J 1 j {width} w {_paint(color, 'RG')}\n{_ops(path, h)}\nS"}


def from_image(file: str, clean: bool) -> dict:
    """Foto o scansione della firma. `clean`: la carta diventa trasparente e i bordi vuoti spariscono."""
    image = QImage(file)
    if image.isNull():
        raise PdfError(tr("Non riesco a leggere questa immagine."))
    if max(image.width(), image.height()) > 1400:
        image = image.scaled(1400, 1400, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    if clean and not QImage(file).hasAlphaChannel():
        image = _lift(image)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return {"w": float(image.width()), "h": float(image.height()), "png": bytes(buffer.data())}


def _lift(image: QImage) -> QImage:
    """Più un punto è chiaro rispetto alla carta, più diventa trasparente."""
    gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
    w, h, step = gray.width(), gray.height(), gray.bytesPerLine()
    light = bytes(gray.constBits())
    seen = [0] * 256
    for y in range(h):
        for v in light[y * step:y * step + w]:
            seen[v] += 1
    paper, left = 255, w * h * .4       # la carta è il tono chiaro più comune: il 40% più luminoso
    while paper > 60 and left > seen[paper]:
        left -= seen[paper]
        paper -= 1
    top, dark = paper - 18, max(0, paper - 110)
    if top <= dark:
        return image
    fade = bytes(255 if v <= dark else 0 if v >= top else round(255 * (top - v) / (top - dark)) for v in range(256))
    alpha = QImage(b"".join(light[y * step:y * step + w].translate(fade) for y in range(h)), w, h, w,
                   QImage.Format.Format_Alpha8).copy()
    rows = [y for y in range(h) if max(light[y * step:y * step + w].translate(fade)) > 60]
    if not rows:
        raise PdfError(tr("In questa immagine non vedo una firma: prova con più luce o più contrasto."))
    cols = [x for x in range(w) if any(fade[light[y * step + x]] > 60 for y in range(rows[0], rows[-1] + 1, 2))]
    image.setAlphaChannel(alpha)
    x0, x1 = (cols[0], cols[-1]) if cols else (0, w - 1)
    return image.copy(max(0, x0 - 4), max(0, rows[0] - 4), min(w, x1 - x0 + 9), min(h, rows[-1] - rows[0] + 9))


def pack(seal: dict) -> dict:
    return {**seal, "png": base64.b64encode(seal["png"]).decode()} if seal.get("png") else seal


def unpack(data: dict) -> dict | None:
    """Una firma ricordata; `None` se il file delle preferenze è stato rovinato."""
    try:
        seal = {"w": float(data["w"]), "h": float(data["h"])}
        if min(seal.values()) <= 0:
            return None
        if data.get("png"):
            seal["png"] = base64.b64decode(data["png"])
        else:
            seal["path"] = str(data["path"])
        return seal
    except (KeyError, TypeError, ValueError):
        return None


class Pad(QWidget):
    """Foglietto su cui firmare con mouse, dito o penna."""
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.strokes: list[list[QPointF]] = []
        self.color = INKS[0][1]
        self.setMinimumHeight(theme.px(170))
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName(tr("Foglio su cui firmare col mouse, il dito o la penna"))

    def sizeHint(self) -> QSize:
        return QSize(theme.px(420), theme.px(170))

    def mousePressEvent(self, e) -> None:
        self.strokes.append([e.position()])
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.strokes and (e.position() - self.strokes[-1][-1]).manhattanLength() > 2:
            self.strokes[-1].append(e.position())
            self.update()

    def mouseReleaseEvent(self, _e) -> None:
        self.changed.emit()

    def clear(self) -> None:
        self.strokes.clear()
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(QColor(theme.p.control), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 8, 8)
        y = self.height() * .74
        p.setPen(QPen(QColor("#8a8f98"), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(20, y), QPointF(self.width() - 20, y))
        p.setPen(QPen(QColor(self.color), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for s in self.strokes:
            p.drawPath(smooth(s))


class Sample(QWidget):
    """Anteprima della firma scritta."""

    def __init__(self) -> None:
        super().__init__()
        self.text, self.face, self.color = "", FACES[0][1], INKS[0][1]
        self.setMinimumHeight(theme.px(90))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(QColor(theme.p.control), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 8, 8)
        font = QFont(self.face)
        font.setPixelSize(theme.px(44))
        p.setFont(font)
        p.setPen(QColor(self.color))
        p.drawText(self.rect().adjusted(14, 0, -14, 0), Qt.AlignmentFlag.AlignCenter, self.text or tr("La tua firma"))


class SealDialog(FormDialog):
    ICON = ("pen-line", "sign")
    WAYS = (tr("Scrivila"), tr("Disegnala"), tr("Da una foto"))

    def __init__(self, parent, what: str) -> None:
        super().__init__(parent, tr("Firma a mano") if what == "Firma" else tr("Sigla a mano"), tr(
                "Un segno grafico, come una firma fatta a penna. Non è una firma "
                         "digitale: per quella usa Firma digitale."), tr("Usa questa"), width=520)
        self.way = QComboBox()
        self.way.addItems(self.WAYS)
        self.row(tr("Come"), self.way)
        self.color = QComboBox()
        for name, value in INKS:
            self.color.addItem(name, value)
        self.row(tr("Inchiostro"), self.color)
        self.pages = QStackedWidget()
        text, box = self._page()
        self.text = QLineEdit()
        self.text.setPlaceholderText(tr("Nome e cognome") if what == "Firma" else tr("Iniziali"))
        self.text.setAccessibleName(tr("Testo della firma"))
        self.face = QComboBox()
        self.face.setAccessibleName(tr("Scrittura"))
        for name, value in FACES:
            self.face.addItem(name, value)
        self.sample = Sample()
        for w in (self.text, self.face, self.sample):
            box.addWidget(w)
        self.pages.addWidget(text)
        draw, box = self._page()
        self.pad = Pad()
        box.addWidget(self.pad)
        box.addWidget(button(tr("Ricomincia"), icon="eraser", slot=self.pad.clear))
        self.pages.addWidget(draw)
        photo, box = self._page()
        self.file = FilePick(tr("Foto della firma"), IMAGE_FILTER)
        self.clean = QCheckBox(tr("Togli lo sfondo della carta"))
        self.clean.setChecked(True)
        box.addWidget(self.file)
        box.addWidget(self.clean)
        self.pages.addWidget(photo)
        self.form.addRow(self.pages)
        self.keep = QCheckBox(tr("Ricordala su questo computer, per la prossima volta"))
        self.form.addRow(self.keep)
        self.way.currentIndexChanged.connect(self.pages.setCurrentIndex)
        self.way.currentIndexChanged.connect(lambda i: self.color.setEnabled(i < 2))
        self.text.textChanged.connect(self._preview)
        self.face.currentIndexChanged.connect(self._preview)
        self.color.currentIndexChanged.connect(self._preview)
        self.seal: dict | None = None

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        box = QVBoxLayout(w)
        box.setContentsMargins(0, 0, 0, 0)
        return w, box

    def _preview(self, *_a) -> None:
        self.sample.text, self.sample.face = self.text.text(), self.face.currentData()
        self.sample.color = self.pad.color = self.color.currentData()
        self.sample.update()
        self.pad.update()

    def check(self) -> None:
        way, color = self.way.currentIndex(), self.color.currentData()
        if way == 0:
            if not self.text.text().strip():
                raise PdfError(tr("Scrivi il testo della firma."))
            self.seal = from_text(self.text.text(), self.face.currentData(), color)
        elif way == 1:
            if not self.pad.strokes:
                raise PdfError(tr("Il foglio è ancora vuoto: firma col mouse, il dito o la penna."))
            self.seal = from_strokes(self.pad.strokes, color)
        else:
            if not self.file.edit.text().strip():
                raise PdfError(tr("Scegli la foto della firma."))
            self.seal = from_image(self.file.edit.text(), self.clean.isChecked())
