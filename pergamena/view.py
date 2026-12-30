"""Vista delle pagine: scorrimento continuo, selezione, strumenti e campi modulo."""
from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass

import pymupdf
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
    QColor,
    QCursor,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QAbstractScrollArea, QComboBox, QLineEdit, QPlainTextEdit, QToolTip

from . import edit_ops, objects, reflow
from .editor import BlockEditor
from .engine import MOVABLE, RESIZABLE, AnnotInfo, PdfDoc, SearchHit
from .i18n import tr
from .theme import theme

GAP = 18
MAX_PIXELS = 14_000_000
CACHE_PIXELS = 90_000_000
ZOOM_MIN, ZOOM_MAX = .1, 16.0

DRAG_RECT = {"rect", "circle", "freetext", "stamp", "redact", "field_text", "field_check", "field_combo", "image_new",
             "qr_new", "area", "snapshot", "link", "seal"}
DRAG_LINE = {"line", "arrow", "callout", "measure"}
PATH = {"polyline", "polygon", "cloud", "measure_path", "measure_area"}     # un punto a ogni tocco
CLICK = {"note", "check", "cross", "dot", "date"}
MARKUP = {"highlight", "underline", "strikeout", "squiggly"}
TEXT_TOOLS = MARKUP | {"select", "redact_text"}


@dataclass
class Cached:
    pix: QPixmap
    scale: float


class PageView(QAbstractScrollArea):
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    linkActivated = Signal(dict)
    message = Signal(str, str)              # testo, livello
    pointsDrawn = Signal(str, int, list)    # strumento, pagina, punti
    historyChanged = Signal()
    autoStopped = Signal()
    toolFinished = Signal()
    regionDrawn = Signal(str, int, object)  # strumento, pagina, rettangolo modello
    pointPicked = Signal(str, int, object)
    contextRequested = Signal(object, object)
    selectionSettled = Signal()
    failed = Signal(object)
    filesDropped = Signal(list)

    def __init__(self, pdf: PdfDoc, settings, parent=None) -> None:
        super().__init__(parent)
        self.pdf, self.settings = pdf, settings
        self.zoom, self.fit = 1.0, "width"
        self.columns = 1
        self.tool = "select"
        self.color, self.line_width = "#ffd43b", 2.0
        self.hits: list[SearchHit] = []
        self.hit_index = -1
        self.reading: tuple[int, list] | None = None   # riquadri della frase letta ad alta voce
        self.selection: tuple[int, int, int] | None = None  # pagina, da, a
        self.selected: AnnotInfo | edit_ops.ImageTarget | None = None
        self._sizes: list[tuple[float, float]] = []
        self._rects: list[QRectF] = []
        self._total = QSize(0, 0)
        self._cache: OrderedDict[int, Cached] = OrderedDict()
        self._sharp: tuple | None = None    # (pagina, area mostrata, pixmap)
        self._targets: dict[tuple, list] = {}
        self._hover: tuple | None = None
        self._flash: tuple[int, pymupdf.Rect] | None = None        # riquadro mostrato per un momento
        self.picked: tuple[int, tuple[int, ...]] | None = None      # oggetti grafici scelti: pagina, indici
        self._press: tuple | None = None
        self._drag: dict | None = None
        self._stroke: list[QPointF] = []
        self._points: dict | None = None    # disegno a più punti in corso: pagina, punti
        self._cross: QPointF | None = None  # puntatore mosso con le frecce
        self.measure = lambda _tool, _points: ""        # testo del valore mentre si disegna
        self.seal: dict | None = None
        self._back: list[tuple[int, float]] = []
        self._ahead: list[tuple[int, float]] = []
        self._auto = QTimer(self, interval=30)
        self._auto.timeout.connect(self._auto_step)
        self._auto_speed, self._auto_rest = 40.0, 0.0
        self._editor = None
        self._by_key = False
        self.blocks = BlockEditor(self, settings)
        self.blocks.closed.connect(self.setFocus)
        self._page = 0
        self._mouse_y = -1
        self._wheel = 0

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr("Pagine del documento"))
        self.setFrameShape(self.Shape.NoFrame)
        self.setAcceptDrops(True)
        self.viewport().setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.grabGesture(Qt.GestureType.PinchGesture)
        self.horizontalScrollBar().setSingleStep(40)
        self.verticalScrollBar().setSingleStep(60)
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._render_next)
        self._settle = QTimer(self, singleShot=True, interval=140)
        self._settle.timeout.connect(self._render_sharp)
        self._announce = QTimer(self, singleShot=True, interval=500)
        self._announce.timeout.connect(self._describe)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(self._scrolled)
        pdf.pagesChanged.connect(self._doc_changed)
        settings.changed.connect(self._setting_changed)
        self._measure()

    # ------------------------------------------------------------ disposizione
    def _measure(self) -> None:
        self._sizes = [self.pdf.size(i) for i in range(self.pdf.count)]
        self._layout()

    def _rows(self) -> list[list[int]]:
        n = len(self._sizes)
        if self.columns == 1:
            return [[i] for i in range(n)]
        if self.columns == 3:       # due pagine con copertina da sola
            return [[0]] * bool(n) + [list(range(i, min(i + 2, n))) for i in range(1, n, 2)]
        return [list(range(i, min(i + 2, n))) for i in range(0, n, 2)]

    def _unit(self) -> float:
        """Pixel logici per punto PDF al 100%."""
        return 96 / 72

    def _fit_zoom(self) -> float:
        rows = self._rows()
        if not rows or self.fit == "none":
            return self.zoom
        w = max(self.viewport().width() - 2 * GAP, 80)
        h = max(self.viewport().height() - 2 * GAP, 80)
        if self.fit == "page":
            row = next((r for r in rows if self._page in r), rows[0])
            rw = sum(self._sizes[i][0] for i in row) * self._unit()
            rh = max(self._sizes[i][1] for i in row) * self._unit()
            z = min((w - GAP * (len(row) - 1)) / rw, h / rh)
        else:
            widest = max(rows, key=lambda r: sum(self._sizes[i][0] for i in r))
            z = (w - GAP * (len(widest) - 1)) / (sum(self._sizes[i][0] for i in widest) * self._unit())
            z = min(z, 3.0)
        return max(ZOOM_MIN, min(ZOOM_MAX, z))

    def _layout(self) -> None:
        self.zoom = self._fit_zoom()
        s = self.zoom * self._unit()
        rows = self._rows()
        widths = [sum(self._sizes[i][0] * s for i in r) + GAP * (len(r) - 1) for r in rows]
        inner = max([*widths, self.viewport().width() - 2 * GAP])
        self._rects = [QRectF()] * len(self._sizes)
        y = float(GAP)
        for row, width in zip(rows, widths, strict=True):
            x = GAP + (inner - width) / 2
            height = max(self._sizes[i][1] for i in row) * s
            for i in row:
                pw, ph = self._sizes[i][0] * s, self._sizes[i][1] * s
                self._rects[i] = QRectF(round(x), round(y + (height - ph) / 2), pw, ph)
                x += pw + GAP
            y += height + GAP
        self._total = QSize(int(inner + 2 * GAP), int(y))
        vp = self.viewport().size()
        for bar, total, page in ((self.horizontalScrollBar(), self._total.width(), vp.width()),
                                 (self.verticalScrollBar(), self._total.height(), vp.height())):
            bar.setPageStep(page)
            bar.setRange(0, max(0, total - page))
        self._place_editor()
        self._schedule()
        self.zoomChanged.emit(self.zoom)

    def resizeEvent(self, event) -> None:
        anchor = self._anchor()
        self._layout()
        self._restore_anchor(anchor)

    def _anchor(self) -> tuple[int, float] | None:
        if not self._rects or self._rects[min(self._page, len(self._rects) - 1)].height() <= 0:
            return None
        i = min(self._page, len(self._rects) - 1)
        return i, (self.verticalScrollBar().value() - self._rects[i].top()) / self._rects[i].height()

    def _restore_anchor(self, anchor) -> None:
        if anchor and anchor[0] < len(self._rects):
            r = self._rects[anchor[0]]
            self.verticalScrollBar().setValue(round(r.top() + anchor[1] * r.height()))

    def offset(self) -> QPointF:
        return QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def visible_pages(self) -> list[int]:
        area = QRectF(self.offset(), self.viewport().size().toSizeF())
        return [i for i, r in enumerate(self._rects) if r.intersects(area)]

    # ------------------------------------------------------------ navigazione
    @property
    def page(self) -> int:
        return self._page

    def go_to(self, i: int, y: float | None = None) -> None:
        """Porta in vista la pagina `i`; `y` è in punti dall'alto, come mostrata."""
        if not self._rects:
            return
        i = max(0, min(len(self._rects) - 1, i))
        if abs(i - self._page) > (1 if self.columns == 1 else 2):
            self._remember()
        r = self._rects[i]
        top = r.top() - GAP if y is None else r.top() + y * self.zoom * self._unit() - self.viewport().height() * .3
        self.verticalScrollBar().setValue(round(top))
        self._set_page(i)
        if self.fit == "page" and self.columns == 1:
            self._layout()
            self.verticalScrollBar().setValue(round(self._rects[i].top() - GAP))

    # --- avanti e indietro fra i punti visitati, come in un browser
    def _here(self) -> tuple[int, float]:
        r = self._rects[self._page]
        return self._page, (self.verticalScrollBar().value() - r.top()) / max(1.0, r.height())

    def _remember(self) -> None:
        self._back = [*self._back, self._here()][-50:]
        self._ahead.clear()
        self.historyChanged.emit()

    def can_travel(self) -> tuple[bool, bool]:
        return bool(self._back), bool(self._ahead)

    def travel(self, back: bool = True) -> None:
        source, other = (self._back, self._ahead) if back else (self._ahead, self._back)
        if not source or not self._rects:
            return
        other.append(self._here())
        i, k = source.pop()
        i = min(i, len(self._rects) - 1)
        self.verticalScrollBar().setValue(round(self._rects[i].top() + k * self._rects[i].height()))
        self._set_page(i)
        self.historyChanged.emit()

    # --- scorrimento automatico: parte solo se lo si chiede, si ferma con Spazio o Esc
    def set_auto(self, on: bool) -> None:
        if on == self._auto.isActive():
            return
        if on:
            self._auto.start()
            self.setFocus()
        else:
            self._auto.stop()
            self.autoStopped.emit()

    def _auto_step(self) -> None:
        bar = self.verticalScrollBar()
        self._auto_rest += self._auto_speed * self._auto.interval() / 1000
        whole = int(self._auto_rest)
        self._auto_rest -= whole
        bar.setValue(bar.value() + whole)
        if bar.value() >= bar.maximum():
            self.set_auto(False)

    def flash(self, i: int, rect, ms: int = 4000) -> None:
        """Porta in vista un riquadro della pagina e lo incornicia per qualche secondo."""
        self.show_rect(i, rect)
        self._flash = (i, pymupdf.Rect(rect))
        self.viewport().update()
        QTimer.singleShot(ms, self, self._unflash)

    def _unflash(self) -> None:
        self._flash = None
        self.viewport().update()

    def show_rect(self, i: int, rect) -> None:
        r = self.pdf.to_display(i, rect)
        shown = self._to_view(i, r)
        if not self.viewport().rect().adjusted(0, 40, 0, -40).contains(shown.toRect()):
            self.go_to(i, r.y0)
            s = self.zoom * self._unit()
            x = self._rects[i].left() + r.x0 * s
            bar = self.horizontalScrollBar()
            if not bar.value() <= x <= bar.value() + self.viewport().width():
                bar.setValue(int(x - 60))
        self._set_page(i)

    def set_zoom(self, zoom: float, at: QPointF | None = None) -> None:
        at = at or QPointF(self.viewport().width() / 2, self.viewport().height() / 2)
        old = self.zoom
        self.fit = "none"
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        if abs(zoom - old) < 1e-4:
            self.zoomChanged.emit(self.zoom)
            return
        pos = self.offset() + at
        i = self._nearest(pos)
        rel = QPointF(0, 0)
        if i is not None:
            r = self._rects[i]
            rel = QPointF((pos.x() - r.left()) / r.width(), (pos.y() - r.top()) / r.height())
        self.zoom = zoom
        self._layout()
        if i is not None:
            r = self._rects[i]
            self.horizontalScrollBar().setValue(round(r.left() + rel.x() * r.width() - at.x()))
            self.verticalScrollBar().setValue(round(r.top() + rel.y() * r.height() - at.y()))

    def set_fit(self, mode: str) -> None:
        anchor = self._anchor()
        self.fit = mode
        self._layout()
        if mode == "page":
            self.go_to(self._page)
        else:
            self._restore_anchor(anchor)

    def set_columns(self, n: int) -> None:
        self.columns = n
        page = self._page
        self._layout()
        self.go_to(page)

    def _nearest(self, pos: QPointF) -> int | None:
        best, dist = None, math.inf
        for i, r in enumerate(self._rects):
            dx = max(r.left() - pos.x(), 0, pos.x() - r.right())
            dy = max(r.top() - pos.y(), 0, pos.y() - r.bottom())
            d = dx * dx + dy * dy
            if d < dist:
                best, dist = i, d
            if d == 0:
                break
        return best

    def _scrolled(self) -> None:
        self._place_editor()
        h = self.viewport().height()
        area = QRectF(self.offset(), self.viewport().size().toSizeF())
        bar = self.verticalScrollBar()
        pages = self.visible_pages()
        if pages:
            if bar.value() >= bar.maximum() and bar.maximum() > 0:
                best = pages[-1]
            else:
                best = max(pages, key=lambda i: (min(round(self._rects[i].intersected(area).height()), h * .5), -i))
            self._set_page(best)
        self._schedule()

    def _set_page(self, i: int) -> None:
        if i != self._page:
            self._page = i
            self.pageChanged.emit(i)
            self._announce.start()

    def _describe(self) -> None:
        """Dà agli screen reader il testo della pagina corrente."""
        if self.pdf.doc is None or self._page >= self.pdf.count:
            return
        text = " ".join(t for t, _ in self.pdf.reading_text(self._page))
        self.setAccessibleName(tr("Pagina {0} di {1}").format(self._page + 1, self.pdf.count))
        self.setAccessibleDescription(text[:4000] or tr("Pagina senza testo riconosciuto. "
                                      "Puoi usare Riconosci testo, OCR."))
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.NameChanged))

    # ------------------------------------------------------------ disegno pagine
    def _doc_changed(self, pages) -> None:
        self._targets.clear()
        self._sharp = None
        self._hover = None
        self.blocks.cancel()
        self.close_editor()
        if pages is None:
            self._cache.clear()
            self.selection = self.selected = self.picked = None
            self.hits, self.hit_index = [], -1
            anchor = self._anchor()
            self._measure()
            self._page = min(self._page, max(0, self.pdf.count - 1))
            self._restore_anchor(anchor)
        else:
            for i in pages:
                if i in self._cache:
                    self._cache[i].scale = -1       # resta visibile finché non arriva la nuova
            if self.selected and self.selected.page in pages:
                self.selected = None
            if self.picked and self.picked[0] in pages:
                self._keep_picked()
        self._schedule()
        self._later_settle()

    def _setting_changed(self, key: str) -> None:
        if key == "page_colors":
            self._cache.clear()
            self._sharp = None
            self._schedule()
        elif key == "ruler":
            self.viewport().update()

    def _schedule(self) -> None:
        self.viewport().update()
        self._timer.start()

    def _target_scale(self, i: int) -> float:
        s = self.zoom * self._unit() * self.devicePixelRatioF()
        w, h = self._sizes[i]
        area = w * h * s * s
        return s if area <= MAX_PIXELS else s * math.sqrt(MAX_PIXELS / area)

    def _render_next(self) -> None:
        """Una pagina per giro di eventi: la finestra resta reattiva."""
        if self.pdf.doc is None or not self.isVisible():
            return
        seen = self.visible_pages()
        if not seen:
            return
        around = [i for i in (seen[-1] + 1, seen[0] - 1) if 0 <= i < self.pdf.count]
        for i in seen + around:
            want = self._target_scale(i)
            have = self._cache.get(i)
            if have is None or abs(have.scale - want) > 1e-3:
                img = self.pdf.render(i, want, colors=self.settings.get("page_colors"))
                self._cache[i] = Cached(QPixmap.fromImage(img), want)
                self._cache.move_to_end(i)
                self._trim(set(seen + around))
                self.viewport().update()
                self._timer.start()
                return
        self._settle.start()

    def _trim(self, keep: set[int]) -> None:
        total = sum(c.pix.width() * c.pix.height() for c in self._cache.values())
        for i in list(self._cache):
            if total <= CACHE_PIXELS:
                break
            if i not in keep:
                c = self._cache.pop(i)
                total -= c.pix.width() * c.pix.height()

    def _render_sharp(self) -> None:
        """Oltre il limite di memoria ridisegna nitida solo la parte visibile."""
        if self.pdf.doc is None or self._page >= len(self._rects):
            return
        full = self.zoom * self._unit() * self.devicePixelRatioF()
        i = self._page
        if self._target_scale(i) >= full - 1e-3:
            self._sharp = None
            return
        r = self._rects[i]
        shown = QRectF(self.offset(), self.viewport().size().toSizeF()).intersected(r)
        if shown.isEmpty():
            return
        s = self.zoom * self._unit()
        clip = pymupdf.Rect((shown.left() - r.left()) / s, (shown.top() - r.top()) / s,
                            (shown.right() - r.left()) / s, (shown.bottom() - r.top()) / s)
        img = self.pdf.render(i, full, clip, self.settings.get("page_colors"))
        self._sharp = (i, clip, QPixmap.fromImage(img), self.zoom)
        self.viewport().update()

    # ------------------------------------------------------------ coordinate
    def _to_view(self, i: int, r) -> QRectF:
        s, o, base = self.zoom * self._unit(), self.offset(), self._rects[i]
        return QRectF(base.left() - o.x() + r.x0 * s, base.top() - o.y() + r.y0 * s, r.width * s, r.height * s)

    def model_to_view(self, i: int, rect) -> QRectF:
        return self._to_view(i, self.pdf.to_display(i, rect))

    def _locate(self, pos: QPointF, clamp: int | None = None) -> tuple[int, pymupdf.Point] | None:
        at = pos + self.offset()
        i = clamp
        if i is None:
            i = next((k for k, r in enumerate(self._rects) if r.contains(at)), None)
            if i is None:
                return None
        r, s = self._rects[i], self.zoom * self._unit()
        x = min(max(at.x() - r.left(), 0), r.width()) / s
        y = min(max(at.y() - r.top(), 0), r.height()) / s
        return i, self.pdf.to_model(i, x, y)

    # ------------------------------------------------------------ paint
    def paintEvent(self, _event) -> None:
        p = QPainter(self.viewport())
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        pal = theme.p
        p.fillRect(self.viewport().rect(), QColor(pal.canvas))
        o = self.offset()
        colors = self.settings.get("page_colors")
        blank = {"night": "#1c1e24", "sepia": "#f7edd8", "contrast": "#000000"}.get(colors, "#ffffff")
        for i in self.visible_pages():
            r = self._rects[i].translated(-o)
            if theme.key != "contrast":
                for k, alpha in ((5, 10), (3, 18), (1, 30)):
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(0, 0, 0, alpha))
                    p.drawRoundedRect(r.adjusted(-k, -k + 2, k, k + 2), k, k)
            p.fillRect(r, QColor(blank))
            c = self._cache.get(i)
            if c:
                p.drawPixmap(r, c.pix, QRectF(c.pix.rect()))
            if self._sharp and self._sharp[0] == i and self._sharp[3] == self.zoom:
                clip = self._sharp[1]
                p.drawPixmap(self._to_view(i, clip), self._sharp[2], QRectF(self._sharp[2].rect()))
            if colors in ("night", "contrast") or theme.key == "contrast":
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(pal.border), 1))
                p.drawRect(r)
            self._paint_overlays(p, i)
        self._paint_ruler(p)
        if self.hasFocus() and self._by_key:            # il bordo serve a chi si muove da tastiera
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(pal.focus), 2))
            p.drawRect(self.viewport().rect().adjusted(1, 1, -1, -1))

    def _paint_overlays(self, p: QPainter, i: int) -> None:
        for k, hit in enumerate(self.hits):
            if hit.page != i:
                continue
            current = k == self.hit_index
            for q in hit.quads:
                r = self.model_to_view(i, q.rect)
                p.fillRect(r, QColor(255, 140, 0, 130) if current else QColor(255, 214, 0, 90))
                if current:
                    p.setPen(QPen(QColor("#b34700"), 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(r)
        if self.tool == "link":
            p.setBrush(QColor(28, 110, 232, 30))
            p.setPen(QPen(QColor("#1c6ee8"), 1.5, Qt.PenStyle.DashLine))
            for ln in self.pdf.links(i):
                p.drawRect(self._to_view(i, pymupdf.Rect(ln["from"])))
        if self.reading and self.reading[0] == i:
            for rect in self.reading[1]:
                p.fillRect(self.model_to_view(i, rect), QColor(70, 150, 255, 70))
        if self.selection and self.selection[0] == i:
            for rect in self.pdf.line_rects(self.selected_chars()):
                p.fillRect(self.model_to_view(i, rect), QColor(60, 130, 246, 85))
        if self.tool in ("edit_text", "image") and self._hover and self._hover[0] == i:
            p.setPen(QPen(QColor("#1c6ee8"), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(QColor(28, 110, 232, 24))
            p.drawRoundedRect(self.model_to_view(i, self._hover[1].bbox).adjusted(-3, -2, 3, 2), 3, 3)
        if self.selected and self.selected.page == i:
            self._paint_selected(p)
        if self.tool == "object":
            self._paint_objects(p, i)
        if self._flash and self._flash[0] == i:
            r = self.model_to_view(i, self._flash[1]).adjusted(-4, -4, 4, 4)
            p.setBrush(QColor(28, 110, 232, 30))
            for color, width in (("#ffffff", 6), ("#1c6ee8", 3)):       # bordo doppio: si vede su chiaro e su scuro
                p.setPen(QPen(QColor(color), width))
                p.drawRoundedRect(r, 4, 4)
        if self._drag and self._drag["page"] == i:
            self._paint_drag(p)
        if self._stroke and self._press and self._press[0] == i:
            path = QPainterPath(self._stroke[0])
            for pt in self._stroke[1:]:
                path.lineTo(pt)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(self.color), self.line_width * self.zoom * self._unit(),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
        if self._points and self._points["page"] == i:
            self._paint_points(p)
        if self._cross and self.hasFocus():
            for color, width in (("#ffffff", 4), ("#1c6ee8", 2)):       # si vede su qualunque sfondo
                p.setPen(QPen(QColor(color), width))
                p.drawLine(self._cross - QPointF(12, 0), self._cross + QPointF(12, 0))
                p.drawLine(self._cross - QPointF(0, 12), self._cross + QPointF(0, 12))

    def _paint_points(self, p: QPainter) -> None:
        d = self._points
        i = d["page"]
        shown = [self._to_view(i, self.pdf.to_display(i, pymupdf.Rect(*pt, *pt))).topLeft() for pt in d["points"]]
        shown.append(d["end"])
        p.setPen(QPen(QColor(self.color if QColor(self.color).lightness() < 200 else "#1c6ee8"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(shown)
        if self.tool in ("polygon", "cloud", "measure_area") and len(shown) > 2:
            p.setPen(QPen(QColor("#1c6ee8"), 1, Qt.PenStyle.DashLine))
            p.drawLine(shown[-1], shown[0])
        p.setPen(QPen(QColor("#1c6ee8"), 2))
        p.setBrush(QColor("#ffffff"))
        for q in shown[:-1]:
            p.drawEllipse(q, 4, 4)
        end = self._locate(d["end"], clamp=i)[1]
        self._paint_value(p, d["end"], self.measure(self.tool, [*d["points"], tuple(end)]))

    def _paint_value(self, p: QPainter, at: QPointF, text: str) -> None:
        if not text:
            return
        box = QRectF(p.fontMetrics().boundingRect(text)).adjusted(-7, -4, 7, 4)
        box.moveTopLeft(at + QPointF(14, 14))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1a2130"))
        p.drawRoundedRect(box, 5, 5)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_drag(self, p: QPainter) -> None:
        a, b = self._drag["start"], self._drag["end"]
        color = QColor("#111111" if self.tool.startswith("redact") else
                       self.color if self.tool in ("rect", "circle", "line", "arrow", "area") else "#1c6ee8")
        p.setPen(QPen(color, 2))
        fill = QColor(color)
        fill.setAlpha(40)
        p.setBrush(fill)
        if self.tool in DRAG_LINE:
            p.drawLine(a, b)
            if self.tool == "measure":
                i = self._drag["page"]
                self._paint_value(p, b, self.measure(self.tool, [tuple(self._locate(v, clamp=i)[1]) for v in (a, b)]))
        elif self.tool == "circle":
            p.drawEllipse(QRectF(a, b).normalized())
        else:
            p.drawRect(QRectF(a, b).normalized())

    def _selected_rect(self):
        return self.selected.rect if isinstance(self.selected, AnnotInfo) else self.selected.bbox

    def _keeps_shape(self) -> bool:
        return isinstance(self.selected, edit_ops.ImageTarget) or self.selected.subject == "Firma"

    def _resizable(self) -> bool:
        return isinstance(self.selected, edit_ops.ImageTarget) or (
            self.selected is not None and self.selected.kind in RESIZABLE)

    def _movable(self) -> bool:
        return isinstance(self.selected, edit_ops.ImageTarget) or (
            self.selected is not None and self.selected.kind in MOVABLE)

    def _handle(self, r: QRectF) -> QRectF:
        return QRectF(r.right() - 7, r.bottom() - 7, 14, 14)

    def _paint_selected(self, p: QPainter) -> None:
        r = self._press[3] if self._press and self._press[0] == "move" and self._press[3] else \
            self.model_to_view(self.selected.page, self._selected_rect())
        p.setPen(QPen(QColor("#1c6ee8"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r.adjusted(-2, -2, 2, 2))
        if self._resizable():
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(self._handle(r))

    def _paint_ruler(self, p: QPainter) -> None:
        if not self.settings.get("ruler") or self._mouse_y < 0:
            return
        half = theme.px(26)
        shade = QColor(0, 0, 0, 110)
        w, h = self.viewport().width(), self.viewport().height()
        p.fillRect(QRect(0, 0, w, self._mouse_y - half), shade)
        p.fillRect(QRect(0, self._mouse_y + half, w, h), shade)

    # ------------------------------------------------------------ testo selezionato
    def _char_index(self, i: int, pt: pymupdf.Point) -> int | None:
        chars = self.pdf.chars(i)
        if not chars:
            return None
        best, dist = None, math.inf
        for k, c in enumerate(chars):
            r = c.rect
            dx = max(r.x0 - pt.x, 0, pt.x - r.x1)
            dy = max(r.y0 - pt.y, 0, pt.y - r.y1)
            d = dx * dx + dy * dy * 9      # la riga conta più della distanza orizzontale
            if d < dist:
                best, dist = k, d
                if d == 0:
                    break
        if best is not None and pt.x > (chars[best].rect.x0 + chars[best].rect.x1) / 2:
            return best + 1
        return best

    def selected_chars(self) -> list:
        if not self.selection:
            return []
        i, a, b = self.selection
        return self.pdf.chars(i)[min(a, b):max(a, b)]

    def selected_text(self) -> str:
        return self.pdf.chars_text(self.selected_chars()).strip()

    def select_page_text(self) -> None:
        self.selection = (self._page, 0, len(self.pdf.chars(self._page)))
        self._later_settle()
        self.viewport().update()

    def _word_at(self, i: int, k: int) -> tuple[int, int]:
        chars = self.pdf.chars(i)
        k = min(k, len(chars) - 1)
        a = b = k
        while a > 0 and chars[a - 1].line == chars[k].line and (chars[a - 1].c.isalnum() or chars[a - 1].c in "'’_"):
            a -= 1
        while b < len(chars) and chars[b].line == chars[k].line and (chars[b].c.isalnum() or chars[b].c in "'’_"):
            b += 1
        return a, max(b, a + 1)

    def selection_box(self) -> QRect | None:
        """Ciò che è scelto, in coordinate della finestra."""
        if self.selection:
            i, a, b = self.selection
            a, b = sorted((a, b))
            rects = self.pdf.line_rects(self.pdf.chars(i)[a:b])
            if not rects:
                return None
            box = QRectF()
            for q in rects:
                box = box.united(self.model_to_view(i, q))
            return box.toRect()
        if self.selected is not None:
            return self.model_to_view(self.selected.page, self._selected_rect()).toRect()
        return None

    def clear_selection(self) -> None:
        self.selection = self.selected = self.picked = None
        self.selectionSettled.emit()
        self.viewport().update()

    def _later_settle(self) -> None:
        QTimer.singleShot(0, self, self.selectionSettled.emit)

    # ------------------------------------------------------------ mouse
    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self._later_settle()
        self._hover = self._drag = self._points = self._cross = None
        self._stroke = []
        self.close_editor()
        if tool not in ("select", "image"):
            self.selected = None
        if tool != "object":
            self.picked = None
        cursor = {"hand": Qt.CursorShape.OpenHandCursor, "select": Qt.CursorShape.IBeamCursor,
                  "edit_text": Qt.CursorShape.IBeamCursor, "text_new": Qt.CursorShape.IBeamCursor,
                  "image": Qt.CursorShape.ArrowCursor,
                  "object": Qt.CursorShape.ArrowCursor}.get(tool, Qt.CursorShape.CrossCursor)
        if tool in MARKUP or tool == "redact_text":
            cursor = Qt.CursorShape.IBeamCursor
        self.viewport().setCursor(QCursor(cursor))
        self.viewport().update()

    def _targets_for(self, i: int) -> list:
        key = (i, self.tool)
        if key not in self._targets:
            if self.tool == "image":
                self._targets[key] = edit_ops.image_targets(self.pdf, i)
            else:
                self._targets[key] = reflow.blocks(self.pdf, i)
        return self._targets[key]

    def _target_at(self, i: int, pt):
        found = [t for t in self._targets_for(i) if pt in t.bbox + (-2, -2, 2, 2)]
        return min(found, key=lambda t: t.bbox.get_area(), default=None)

    def _link_at(self, i: int, pt) -> dict | None:
        shown = pt * self.pdf.page(i).rotation_matrix
        return next((ln for ln in self.pdf.links(i) if shown in ln["from"]), None)

    def mousePressEvent(self, e) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        writing = self.blocks.isVisible()
        self.close_editor()
        if writing and self.tool == "text_new":     # il primo tocco fuori conferma soltanto
            return
        pos = e.position()
        if e.button() == Qt.MouseButton.MiddleButton or (e.button() == Qt.MouseButton.LeftButton
                                                         and self.tool == "hand"):
            here = self._locate(pos)
            if e.button() == Qt.MouseButton.LeftButton and here and self._click_common(*here):
                return
            self._press = ("pan", pos, self.offset())
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.selected and self._movable():
            r = self.model_to_view(self.selected.page, self._selected_rect())
            if self._resizable() and self._handle(r).adjusted(-4, -4, 4, 4).contains(pos):
                self._press = ("move", pos, r, None, True)
                return
            if r.contains(pos):
                self._press = ("move", pos, r, None, False)
                return
        if self.tool == "object":
            self._object_press(e, pos)
            return
        here = self._locate(pos)
        if not here:
            self.clear_selection()
            return
        i, pt = here
        if self.tool == "edit_text":
            target = self._target_at(i, pt)
            if target:
                self._hover = None
                self.blocks.open_block(target, pos.toPoint())
            else:
                self.message.emit(tr("Qui non c'è testo modificabile. Se la pagina è una scansione, "
                                  "usa prima Riconosci testo."), "info")
            return
        if self.tool == "image":
            self.selected = self._target_at(i, pt)
            self.viewport().update()
            return
        if self.tool == "text_new":
            self.blocks.open_new(i, tuple(pt))
            return
        if self.tool in CLICK:
            self.pointPicked.emit(self.tool, i, pt)
            return
        if self.tool in PATH:
            self._add_point(i, pt, pos)
            return
        if self.tool == "eraser":
            a = self.pdf.annot_at(i, pt)
            if a:
                self._try(lambda: self.pdf.delete_annot(i, a.xref))
            return
        if self.tool == "ink":
            self._press = (i, pos)
            self._stroke = [pos]
            return
        if self.tool in DRAG_RECT | DRAG_LINE:
            if self._drag:                  # secondo tocco: chiude ciò che il primo ha iniziato
                self._drag["end"] = pos
                return
            if self.tool == "link" and (link := self._link_at(i, pt)):
                self.contextRequested.emit("link", (i, link))
                return
            self._drag = {"page": i, "start": pos, "end": pos}
            return
        if self.tool == "select":
            if self._click_common(i, pt):
                return
            a = self.pdf.annot_at(i, pt)
            self.selected = a
            if a:
                self.selection = None
                self.viewport().update()
                return
        k = self._char_index(i, pt)
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and self.selection and self.selection[0] == i:
            self.selection = (i, self.selection[1], k or 0)
        else:
            self.selection = (i, k, k) if k is not None else None
        self._press = ("text", i)
        self.viewport().update()

    def _click_common(self, i: int, pt) -> bool:
        """Campi e collegamenti rispondono sia alla mano sia alla selezione."""
        w = self.pdf.widget_at(i, pt)
        if w is not None:
            self.open_field(i, w)
            return True
        link = self._link_at(i, pt)
        if link:
            self.linkActivated.emit(link)
            return True
        return False

    def mouseMoveEvent(self, e) -> None:
        pos = e.position()
        if self.settings.get("ruler"):
            self._mouse_y = int(pos.y())
            self.viewport().update()
        if self._press and self._press[0] == "pan":
            delta = pos - self._press[1]
            self.horizontalScrollBar().setValue(int(self._press[2].x() - delta.x()))
            self.verticalScrollBar().setValue(int(self._press[2].y() - delta.y()))
        elif self._press and self._press[0] == "move":
            _, start, r, _, resize = self._press
            d = pos - start
            if resize:
                new = QRectF(r)
                if self._keeps_shape():
                    k = max(.05, (r.width() + d.x()) / r.width())
                    new.setSize(r.size() * k)
                else:
                    new.setSize(r.size().grownBy(_margins(d)).expandedTo(QRectF(0, 0, 12, 12).size()))
            else:
                new = r.translated(d)
            self._press = ("move", start, r, new, resize)
            self.viewport().update()
        elif self._press and self._press[0] in ("omove", "band"):
            self._object_drag(e, pos)
        elif self._press and self._press[0] == "text":
            i = self._press[1]
            here = self._locate(pos, clamp=i)
            k = self._char_index(i, here[1])
            if k is not None and self.selection:
                self.selection = (i, self.selection[1], k)
                self.viewport().update()
            edge = self.verticalScrollBar()
            if pos.y() < 12:
                edge.setValue(edge.value() - 20)
            elif pos.y() > self.viewport().height() - 12:
                edge.setValue(edge.value() + 20)
        elif self._stroke:
            box = self._rects[self._press[0]].translated(-self.offset())
            self._stroke.append(QPointF(min(max(pos.x(), box.left()), box.right()),
                                        min(max(pos.y(), box.top()), box.bottom())))
            self.viewport().update()
        elif self._drag or self._points:
            (self._drag or self._points)["end"] = pos
            self.viewport().update()
        else:
            self._hover_at(e, pos)

    def _hover_at(self, e, pos) -> None:
        here = self._locate(pos)
        if self.tool == "object":
            t = self._object_at(*here) if here else None
            hover = (here[0], t) if t else None
            if (hover and hover[1].index) != (self._hover and self._hover[1].index):
                self._hover = hover
                self.viewport().update()
        elif self.tool in ("edit_text", "image"):
            t = self._target_at(*here) if here else None
            hover = (here[0], t) if t else None
            if (hover and hover[1]) != (self._hover and self._hover[1]):
                self._hover = hover
                self.viewport().update()
        elif self.tool in ("select", "hand") and here:
            i, pt = here
            link = self._link_at(i, pt)
            over = link or self.pdf.widget_at(i, pt)
            base = Qt.CursorShape.IBeamCursor if self.tool == "select" else Qt.CursorShape.OpenHandCursor
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if over else base)
            tip = ""
            if link:
                tip = link.get("uri") or (tr("Vai a pagina {0}").format(link["page"] + 1) if link.get('page',
                                                                                                      -1) >= 0 else "")
            else:
                a = self.pdf.annot_at(i, pt)
                if a and a.text and a.kind != "FreeText":
                    tip = a.text
            if tip:
                QToolTip.showText(e.globalPosition().toPoint(), tip[:500], self.viewport())
            else:
                QToolTip.hideText()

    def _add_point(self, i: int, pt, pos: QPointF) -> None:
        if self._points is None:
            self._points = {"page": i, "points": [], "end": pos}
            self.message.emit(tr("Tocca gli altri punti. Doppio clic o Invio per finire, Backspace toglie l'ultimo, "
                              "Esc lascia perdere."), "info")
        page = self._points["page"]
        pt = tuple(self._locate(pos, clamp=page)[1])
        if not self._points["points"] or math.dist(pt, self._points["points"][-1]) > 1:
            self._points["points"].append(pt)
        self._points["end"] = pos
        self.viewport().update()

    def _end_points(self) -> None:
        d, self._points = self._points, None
        self.viewport().update()
        if d and d["points"]:
            self.pointsDrawn.emit(self.tool, d["page"], d["points"])

    def mouseReleaseEvent(self, e) -> None:
        self._released(e)
        self.selectionSettled.emit()

    def _released(self, e) -> None:
        press, self._press = self._press, None
        if press and press[0] == "pan":
            self.set_cursor_back()
        elif press and press[0] == "move" and press[3] is not None:
            self._commit_move(press[3], press[4])
        elif press and press[0] in ("omove", "band"):
            self._object_release(press, e)
        elif press and press[0] == "text":
            if self.selection and self.selection[1] == self.selection[2]:
                self.selection = None
            if self.selection and (self.tool in MARKUP or self.tool == "redact_text"):
                self.mark_selection("redact" if self.tool == "redact_text" else self.tool)
        elif self._stroke:
            i, stroke = press[0], self._stroke
            self._stroke = []
            pts = [tuple(self._locate(p, clamp=i)[1]) for p in stroke]
            if len(pts) > 1:
                self._try(lambda: self.pdf.add_ink(i, [pts], _rgb(self.color), self.line_width,
                                                   self.settings.get("author")))
        elif self._drag:
            self._commit_drag()
        self.viewport().update()

    def set_cursor_back(self) -> None:
        selected, self_tool = self.selected, self.tool
        self.set_tool(self_tool)
        self.selected = selected

    def _model_rect(self, i: int, r: QRectF) -> pymupdf.Rect:
        a = self._locate(r.topLeft(), clamp=i)[1]
        b = self._locate(r.bottomRight(), clamp=i)[1]
        return pymupdf.Rect(a, b).normalize()

    def _commit_move(self, new: QRectF, resize: bool) -> None:
        sel = self.selected
        i = sel.page
        s = self.zoom * self._unit()
        base = self._rects[i].translated(-self.offset())
        shown = pymupdf.Rect((new.left() - base.left()) / s, (new.top() - base.top()) / s,
                             (new.right() - base.left()) / s, (new.bottom() - base.top()) / s)
        rect = (shown * self.pdf.page(i).derotation_matrix).normalize()
        if isinstance(sel, edit_ops.ImageTarget):
            if self._try(lambda: edit_ops.place_image(self.pdf, sel, rect)):
                self.selected = min(edit_ops.image_targets(self.pdf, i), default=None,
                                    key=lambda t: abs(t.bbox.x0 - rect.x0) + abs(t.bbox.y0 - rect.y0))
        elif self._try(lambda: self.pdf.set_annot_rect(i, sel.xref, rect)):
            self.selected = next((a for a in self.pdf.annots(i) if a.xref == sel.xref), None)

    def _wait_second(self, d: dict) -> None:
        """Chi non può trascinare tocca due volte: un angolo, poi quello opposto."""
        if not d.get("armed"):
            self._drag = {**d, "armed": True}
            self.message.emit(tr("Ora tocca l'altro capo. Esc per lasciar perdere."), "info")

    def _commit_drag(self) -> None:
        d, self._drag = self._drag, None
        i = d["page"]
        a, b = self._locate(d["start"], clamp=i)[1], self._locate(d["end"], clamp=i)[1]
        size = QRectF(d["start"], d["end"]).normalized().size()
        if self.tool in DRAG_LINE:
            if size.width() + size.height() <= 6:
                self._wait_second(d)
            elif self.tool in ("callout", "measure"):
                self.pointsDrawn.emit(self.tool, i, [tuple(a), tuple(b)])
            else:
                self._try(lambda: self.pdf.add_shape(i, self.tool, tuple(a), tuple(b), _rgb(self.color),
                                                     self.line_width, self.settings.get("author")))
            return
        rect = pymupdf.Rect(a, b).normalize()
        if size.width() < 6 or size.height() < 6:
            # un clic senza trascinare usa una misura comoda
            w, h = {"field_check": (14, 14), "stamp": (170, 44)}.get(self.tool, (180, 24))
            if self.tool in ("rect", "circle", "redact", "image_new", "qr_new", "area", "snapshot", "link"):
                self._wait_second(d)
                return
            if self.tool == "seal" and self.seal:
                k = min(self.seal["width"] / self.seal["w"], 90 / self.seal["h"])
                w, h = self.seal["w"] * k, self.seal["h"] * k
            start = a * self.pdf.page(i).rotation_matrix - (
                (w / 2, h / 2) if self.tool in ("seal", "field_check") else (0, 0))
            pw, ph = self.pdf.size(i)
            x, y = max(0, min(start.x, pw - w)), max(0, min(start.y, ph - h))
            rect = (pymupdf.Rect(x, y, x + w, y + h) * self.pdf.page(i).derotation_matrix).normalize()
        if self.tool in ("rect", "circle"):
            self._try(lambda: self.pdf.add_shape(i, self.tool, tuple(rect.tl), tuple(rect.br), _rgb(self.color),
                                                 self.line_width, self.settings.get("author")))
        elif self.tool == "redact":
            self._try(lambda: self.pdf.add_redaction(i, [rect]))
        else:
            self.regionDrawn.emit(self.tool, i, rect)

    def mark_selection(self, kind: str) -> bool:
        """Applica evidenziazione, sottolineatura o oscuramento al testo selezionato."""
        rects = self.pdf.line_rects(self.selected_chars())
        if not rects:
            return False
        i = self.selection[0]
        self.selection = None
        if kind == "redact":
            return self._try(lambda: self.pdf.add_redaction(i, rects))
        return self._try(lambda: self.pdf.add_markup(i, kind, rects, _rgb(self.color), self.settings.get("author")))

    def delete_selected(self) -> bool:
        if self.picked:
            (i, which), self.picked = self.picked, None
            done = self._try(lambda: objects.delete(self.pdf, i, list(which)))
            if done:
                self._tell(tr("Eliminati {0} oggetti.").format(len(which)) if len(which) > 1 else tr(
                    "Oggetto eliminato."))
            self._later_settle()
            return done
        sel, self.selected = self.selected, None
        if isinstance(sel, edit_ops.ImageTarget):
            return self._try(lambda: edit_ops.delete_image(self.pdf, sel))
        if sel is not None:
            return self._try(lambda: self.pdf.delete_annot(sel.page, sel.xref))
        return False

    # ------------------------------------------------------------ oggetti grafici già nella pagina
    def _objs(self, i: int) -> list:
        key = (i, "object")
        if key not in self._targets:
            try:
                self._targets[key] = objects.objects(self.pdf, i)
            except Exception as exc:
                self._targets[key] = []
                self.failed.emit(exc)
        return self._targets[key]

    def _object_at(self, i: int, pt):
        shown = pt * self.pdf.page(i).rotation_matrix
        found = [o for o in self._objs(i) if shown in o.bbox + (-2, -2, 2, 2)]
        return min(found, key=lambda o: (o.bbox.get_area(), -o.index), default=None)

    def picked_objects(self) -> list:
        if not self.picked:
            return []
        items = self._objs(self.picked[0])
        return [items[k] for k in self.picked[1] if k < len(items)]

    def _keep_picked(self) -> None:
        """Dopo una modifica restano scelti gli stessi oggetti, se ci sono ancora."""
        i, which = self.picked
        which = tuple(k for k in which if k < len(self._objs(i)))
        self.picked = (i, which) if which else None

    def _picked_box(self) -> pymupdf.Rect | None:
        box = None
        for o in self.picked_objects():
            box = pymupdf.Rect(o.bbox) if box is None else box | o.bbox
        return box

    def _tell(self, text: str) -> None:
        self.setAccessibleDescription(text)
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.DescriptionChanged))

    def pick_objects(self, i: int, which) -> None:
        which = tuple(sorted(set(which)))
        self.picked = (i, which) if which else None
        self._hover = None
        if which:
            kinds = {"path": tr("tracciato"), "image": tr("immagine"), "form": tr("disegno composto"),
                     "group": tr("disegno ritagliato")}
            if len(which) == 1:
                o = self._objs(i)[which[0]]
                text = tr("Scelto un oggetto: {0}, pagina {1}. Frecce per spostarlo, Canc per eliminarlo, Invio per "
                          "prendere tutto il disegno.").format(kinds[o.kind], i + 1)
            else:
                text = tr("Scelti {0} oggetti a pagina {1}. Frecce per spostarli, Canc per "
                          "eliminarli.").format(len(which), i + 1)
            self._tell(text)
        self.selectionSettled.emit()
        self.viewport().update()

    def pick_group(self) -> None:
        """Allarga la scelta a tutto il disegno di cui gli oggetti fanno parte: un logo, uno schema."""
        if not self.picked:
            return
        i, items = self.picked[0], self._objs(self.picked[0])
        which = {o.index for one in self.picked_objects() for o in objects.group_of(items, one)}
        self.pick_objects(i, which)

    def pick_all_objects(self) -> None:
        self.pick_objects(self._page, [o.index for o in self._objs(self._page)])

    def _object_press(self, e, pos: QPointF) -> None:
        shift = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
        box = self._picked_box()
        if box is not None and not shift:
            r = self._to_view(self.picked[0], box)
            if self._handle(r).adjusted(-4, -4, 4, 4).contains(pos):
                self._press = ("omove", pos, r, None, True)
                return
            if r.adjusted(-3, -3, 3, 3).contains(pos):
                self._press = ("omove", pos, r, None, False)
                return
        here = self._locate(pos)
        if not here:
            self.clear_selection()
            return
        i, pt = here
        one = self._object_at(i, pt)
        if one is None:
            self._press = ("band", pos, pos, i, shift)
            return
        if shift and self.picked and self.picked[0] == i:
            self.pick_objects(i, set(self.picked[1]) ^ {one.index})
        else:
            self.pick_objects(i, [one.index])
            r = self._to_view(i, one.bbox)
            self._press = ("omove", pos, r, None, False)      # si può trascinare subito, senza un secondo tocco

    def _object_drag(self, e, pos: QPointF) -> None:
        if self._press[0] == "band":
            _, start, _, i, shift = self._press
            self._press = ("band", start, pos, i, shift)
        else:
            _, start, r, _, resize = self._press
            d = pos - start
            if abs(d.x()) + abs(d.y()) < 3:
                return
            if resize:
                new = QRectF(r)
                if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and r.width() > 1:    # Maiusc tiene le proporzioni
                    new.setSize(r.size() * max(.02, (r.width() + d.x()) / r.width()))
                else:
                    new.setSize(r.size().grownBy(_margins(d)).expandedTo(QRectF(0, 0, 4, 4).size()))
            else:
                new = r.translated(d)
            self._press = ("omove", start, r, new, resize)
        self.viewport().update()

    def _object_release(self, press, e) -> None:
        if press[0] == "band":
            _, start, end, i, shift = press
            band = QRectF(start, end).normalized()
            if band.width() + band.height() < 6:
                if not shift:
                    self.clear_selection()
                return
            base, s = self._rects[i].translated(-self.offset()), self.zoom * self._unit()
            area = pymupdf.Rect((band.left() - base.left()) / s, (band.top() - base.top()) / s,
                                (band.right() - base.left()) / s, (band.bottom() - base.top()) / s)
            inside = {o.index for o in self._objs(i) if area.contains(o.bbox)}
            if shift and self.picked and self.picked[0] == i:
                inside |= set(self.picked[1])
            self.pick_objects(i, inside)
            if not inside:
                self.message.emit(tr("Nel riquadro non c'è un oggetto intero. Tocca l'oggetto, oppure trascina "
                                     "tutto attorno."), "info")
            return
        _, start, r, new, resize = press
        if new is None:
            if not resize and self.picked and len(self.picked[1]) > 1:      # un tocco dentro la scelta: resta solo lui
                here = self._locate(e.position())
                one = self._object_at(*here) if here else None
                if one is not None:
                    self.pick_objects(here[0], [one.index])
            return
        i, which = self.picked
        s = self.zoom * self._unit()
        old = self._picked_box()
        if resize:
            target = pymupdf.Rect(old.x0, old.y0, old.x0 + new.width() / s, old.y0 + new.height() / s)
            self._try(lambda: objects.fit(self.pdf, i, list(which), old, target))
        else:
            self._try(lambda: objects.move(self.pdf, i, list(which), (new.left() - r.left()) / s,
                                           (new.top() - r.top()) / s))

    def _paint_objects(self, p: QPainter, i: int) -> None:
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self._hover and self._hover[0] == i and not self._press:
            p.setPen(QPen(QColor("#1c6ee8"), 1.5, Qt.PenStyle.DashLine))
            p.drawRect(self._to_view(i, self._hover[1].bbox).adjusted(-2, -2, 2, 2))
        if self._press and self._press[0] == "band" and self._press[3] == i:
            p.setPen(QPen(QColor("#1c6ee8"), 1, Qt.PenStyle.DashLine))
            p.setBrush(QColor(28, 110, 232, 28))
            p.drawRect(QRectF(self._press[1], self._press[2]).normalized())
            p.setBrush(Qt.BrushStyle.NoBrush)
        if not self.picked or self.picked[0] != i:
            return
        found = self.picked_objects()
        box = self._picked_box()
        if box is None:
            return
        r = self._to_view(i, box)
        moving = self._press and self._press[0] == "omove" and self._press[3] is not None
        if moving:
            r = self._press[3]
        elif len(found) > 1:
            p.setPen(QPen(QColor("#1c6ee8"), 1))
            for o in found[:400]:
                p.drawRect(self._to_view(i, o.bbox))
        for color, width, style in (("#ffffff", 4, Qt.PenStyle.SolidLine), ("#1c6ee8", 2, Qt.PenStyle.SolidLine)):
            p.setPen(QPen(QColor(color), width, style))         # bordo doppio: si vede su chiaro e su scuro
            p.drawRect(r.adjusted(-2, -2, 2, 2))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(self._handle(r))

    def _step_object(self, forward: bool) -> bool:
        i = self.picked[0] if self.picked else self._page
        found = self._objs(i)
        k = self.picked[1][-1 if forward else 0] + (1 if forward else -1) if self.picked else (
            0 if forward else len(found) - 1)
        while not 0 <= k < len(found):
            i += 1 if forward else -1
            if not 0 <= i < self.pdf.count:
                self.picked = None
                self.viewport().update()
                return False
            found = self._objs(i)
            k = 0 if forward else len(found) - 1
        self.show_rect(i, (found[k].bbox * self.pdf.page(i).derotation_matrix).normalize())
        self.pick_objects(i, [k])
        return True

    def _try(self, fn) -> bool:
        try:
            fn()
        except Exception as exc:
            self.failed.emit(exc)
            return False
        return True

    def mouseDoubleClickEvent(self, e) -> None:
        here = self._locate(e.position())
        if self._points:
            self._end_points()
            return
        if self.tool in CLICK | DRAG_RECT | DRAG_LINE | PATH:   # due tocchi svelti restano due tocchi
            self.mousePressEvent(e)
            return
        if self.tool == "object" and here and e.button() == Qt.MouseButton.LeftButton:
            one = self._object_at(*here)
            if one:
                self.pick_objects(here[0], [o.index for o in objects.group_of(self._objs(here[0]), one)])
            return
        if self.tool != "select" or not here or e.button() != Qt.MouseButton.LeftButton:
            return
        i, pt = here
        a = self.pdf.annot_at(i, pt)
        if a:
            self.contextRequested.emit("edit_annot", a)
            return
        k = self._char_index(i, pt)
        if k is not None:
            self.selection = (i, *self._word_at(i, k))
            self.viewport().update()

    def contextMenuEvent(self, e) -> None:
        here = self._locate(QPointF(self.viewport().mapFromGlobal(e.globalPos())))
        if here and self.tool in ("select", "hand", "image"):
            a = self.pdf.annot_at(*here)
            if a:
                self.selected = a
                self.viewport().update()
        if self._points:
            self._end_points()
            return
        self.contextRequested.emit("menu", e.globalPos())

    def leaveEvent(self, _e) -> None:
        self._mouse_y = -1
        self.viewport().update()

    # ------------------------------------------------------------ rotella, gesti, tastiera
    def wheelEvent(self, e) -> None:
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._wheel += e.angleDelta().y() or e.pixelDelta().y()
            if abs(self._wheel) >= 30:
                self.set_zoom(self.zoom * 1.0018 ** self._wheel, e.position())
                self._wheel = 0
            e.accept()
            return
        super().wheelEvent(e)

    def viewportEvent(self, e) -> bool:
        if e.type() == QEvent.Type.Gesture:
            return self._gesture(e)
        return super().viewportEvent(e)

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.Gesture:
            return self._gesture(e)
        if e.type() == QEvent.Type.ShortcutOverride and e.key() in (
                Qt.Key.Key_Escape, Qt.Key.Key_Delete, Qt.Key.Key_Space) and not e.modifiers():
            e.accept()
            return True
        return super().event(e)

    def _gesture(self, e) -> bool:
        pinch = e.gesture(Qt.GestureType.PinchGesture)
        if pinch:
            at = QPointF(self.viewport().mapFromGlobal(pinch.hotSpot().toPoint()))
            self.set_zoom(self.zoom * pinch.scaleFactor(), at)
        return True

    def _draw_key(self, e) -> bool:
        """Disegnare senza mouse: le frecce muovono un puntatore, Invio tocca."""
        k = e.key()
        if k in ARROWS:
            if self._cross is None:
                r = self._rects[self._page].translated(-self.offset()).intersected(QRectF(self.viewport().rect()))
                self._cross = r.center()
            n = 1 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 12
            dx, dy = ARROWS[k]
            area = QRectF(self.viewport().rect()).adjusted(2, 2, -2, -2)
            self._cross = QPointF(min(max(self._cross.x() + dx * n, area.left()), area.right()),
                                  min(max(self._cross.y() + dy * n, area.top()), area.bottom()))
            if self._drag or self._points:
                (self._drag or self._points)["end"] = self._cross
            self.viewport().update()
            return True
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            points = self._points and self._points["points"]
            here = self._locate(self._cross) if self._cross else None
            if points and (not here or math.dist(here[1], points[-1]) < 2):
                self._end_points()          # Invio due volte nello stesso punto: finito
            elif self._cross:
                left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
                spot, place = self._cross, self.viewport().mapToGlobal(self._cross)
                for kind, call in ((QEvent.Type.MouseButtonPress, self.mousePressEvent),
                                   (QEvent.Type.MouseButtonRelease, self.mouseReleaseEvent)):
                    call(QMouseEvent(kind, spot, place, left, left, none))
            else:
                return False
            return True
        if k == Qt.Key.Key_Backspace and self._points:
            self._points["points"].pop()
            if not self._points["points"]:
                self._points = None
            self.viewport().update()
            return True
        return False

    def keyPressEvent(self, e) -> None:
        bar, k = self.verticalScrollBar(), e.key()
        plain = not e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        step = self.viewport().height() - 60
        if self._auto.isActive() and plain:
            if k in (Qt.Key.Key_Space, Qt.Key.Key_Escape):
                self.set_auto(False)
                return
            if k in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                self._auto_speed = max(10.0, min(400.0, self._auto_speed * (1.25 if k == Qt.Key.Key_Down else .8)))
                return
        if self.tool in DRAG_RECT | DRAG_LINE | PATH | CLICK | {"text_new", "eraser"} and plain and self._draw_key(e):
            return
        if k in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp) and plain:
            down = k == Qt.Key.Key_PageDown
            if self.fit == "page":
                self.go_to(self._page + (1 if down else -1) * (2 if self.columns > 1 else 1))
            else:
                bar.setValue(bar.value() + (step if down else -step))
        elif k == Qt.Key.Key_Space and plain:
            up = e.modifiers() & Qt.KeyboardModifier.ShiftModifier
            bar.setValue(bar.value() + (-step if up else step))
        elif k == Qt.Key.Key_Home:
            self.go_to(0)
        elif k == Qt.Key.Key_End:
            self.go_to(self.pdf.count - 1)
        elif k == Qt.Key.Key_Escape:
            if self._drag or self._points or self._stroke or self.selection or self.selected or self.picked:
                self._drag, self._points, self._stroke, self._press = None, None, [], None
                self.clear_selection()
            else:
                self.toolFinished.emit()
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._hover and self.tool == "edit_text":
            self.blocks.open_block(self._hover[1])
        elif k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.picked:
            self.delete_selected()
        elif k == Qt.Key.Key_Delete and self.selected:
            self.delete_selected()
        elif self.picked and k in ARROWS and plain:
            dx, dy = ARROWS[k]
            n = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            i, which = self.picked
            self._try(lambda: objects.move(self.pdf, i, list(which), dx * n, dy * n))
        elif self.tool == "object" and k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.picked:
            self.pick_group()
        elif self.selected and self._movable() and k in ARROWS and plain:
            dx, dy = ARROWS[k]
            n = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            s = self.zoom * self._unit()
            r = self.model_to_view(self.selected.page, self._selected_rect())
            self._commit_move(r.translated(dx * n * s, dy * n * s), False)
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right) and plain and not self.horizontalScrollBar().maximum():
            self.go_to(self._page + (1 if k == Qt.Key.Key_Right else -1) * (2 if self.columns > 1 else 1))
        else:
            super().keyPressEvent(e)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Con gli strumenti di modifica, Tab passa da un testo o da un'immagine alla successiva."""
        if self.tool == "object" and self._step_object(forward):
            return True
        if self.tool in ("edit_text", "image") and self._step_target(forward):
            return True
        return super().focusNextPrevChild(forward)

    def _step_target(self, forward: bool) -> bool:
        i = self._hover[0] if self._hover else self._page
        found = self._targets_for(i)
        k = next((n for n, t in enumerate(found) if self._hover and t is self._hover[1]), None)
        k = (0 if forward else len(found) - 1) if k is None else k + (1 if forward else -1)
        while not 0 <= k < len(found):
            i += 1 if forward else -1
            if not 0 <= i < self.pdf.count:
                self._hover = None
                self.viewport().update()
                return False
            found = self._targets_for(i)
            k = 0 if forward else len(found) - 1
        self._hover = (i, found[k])
        self.show_rect(i, found[k].bbox)
        if self.tool == "image":
            self.selected = found[k]
            text = tr("Immagine {0} di {1}, pagina {2}. Frecce per spostarla, Canc "
                      "per eliminarla.").format(k + 1, len(found), i + 1)
        else:
            text = tr("Premi Invio per modificare: {0}").format(found[k].text[:300])
        self.setAccessibleDescription(text)
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.DescriptionChanged))
        self.viewport().update()
        return True

    # ------------------------------------------------------------ campi dei moduli
    def next_field(self, back: bool = False) -> bool:
        """Passa al campo successivo del modulo, anche su altre pagine."""
        order = []
        for i in range(self.pdf.count):
            ws = [w for w in self.pdf.widgets(i) if _editable(w)]
            placed = [(self.pdf.to_display(i, w.rect), w.xref) for w in ws]
            placed.sort(key=lambda t: (round(t[0].y0 / 8), t[0].x0))
            order += [(i, xref) for _, xref in placed]
        if not order:
            return False
        here = (self._editor.field if self._editor else None)
        if here in order:
            k = (order.index(here) + (-1 if back else 1)) % len(order)
        else:
            k = next((n for n, (i, _) in enumerate(order) if i >= self._page), 0)
        i, xref = order[k]
        self.close_editor()
        w = next((w for w in self.pdf.widgets(i) if w.xref == xref), None)
        if w is not None:
            self.show_rect(i, w.rect)
            self.open_field(i, w, by_key=True)
        return True

    def open_field(self, i: int, w, by_key: bool = False) -> None:
        self.close_editor()
        if w.field_flags & pymupdf.PDF_FIELD_IS_READ_ONLY:
            self.message.emit(tr("Questo campo è di sola lettura."), "info")
            return
        kind = w.field_type
        label = w.field_label or w.field_name or tr("Campo")
        if kind in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON) and not by_key:
            self._toggle(i, w)
            return
        if kind == pymupdf.PDF_WIDGET_TYPE_SIGNATURE:
            self.message.emit(tr("Campo firma: usa Proteggi e firma, poi Firma digitale."), "info")
            return
        if kind == pymupdf.PDF_WIDGET_TYPE_BUTTON:
            self.message.emit(tr("I pulsanti con script non sono supportati."), "info")
            return
        if kind in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
            ed = _CheckEditor(self, lambda: self._toggle(i, w))
        elif kind in (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX):
            ed = _ComboEditor(self)
            for c in w.choice_values or ():
                ed.addItem(str(c[1] if isinstance(c, list | tuple) else c))
            ed.setCurrentText(str(w.field_value or ""))
            ed.activated.connect(lambda _n: self._store(ed.currentText()))
        elif w.field_flags & pymupdf.PDF_TX_FIELD_IS_MULTILINE:
            ed = _MultiEditor(self)
            ed.setPlainText(w.field_value or "")
        else:
            ed = _LineEditor(self)
            ed.setText(self.pdf.typed(w))
            if w.text_maxlen:
                ed.setMaxLength(w.text_maxlen)
            if w.field_flags & pymupdf.PDF_TX_FIELD_IS_PASSWORD:
                ed.setEchoMode(QLineEdit.EchoMode.Password)
            ed.returnPressed.connect(lambda: self.next_field())
            ed.selectAll()
        ed.setObjectName("fieldeditor")
        ed.setAccessibleName(label)
        ed.setToolTip(label)
        ed.field, ed.rect_model, ed.initial = (i, w.xref), pymupdf.Rect(w.rect), _value(ed)
        self._editor = ed
        self._place_editor()
        ed.show()
        ed.setFocus(Qt.FocusReason.TabFocusReason)

    def _toggle(self, i: int, w) -> None:
        on = w.field_value not in (False, None, "", "Off")
        if w.field_type == pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON and on:
            return
        self._try(lambda: self.pdf.set_field(i, w.xref, not on))

    def _store(self, value: str) -> None:
        ed = self._editor
        if ed is not None and value != ed.initial:
            ed.initial = value
            i, xref = ed.field
            # l'editor si chiude dentro set_field: prima si stacca
            self._editor = None
            ed.hide()
            ed.deleteLater()
            self._try(lambda: self.pdf.set_field(i, xref, value))

    def close_editor(self, save: bool = True) -> None:
        if self.blocks.isVisible():
            self.blocks.commit() if save else self.blocks.cancel()
        ed = self._editor
        if ed is None:
            return
        value = _value(ed)
        if save and value is not None and value != ed.initial:
            self._store(value)
            return
        self._editor = None
        ed.hide()
        ed.deleteLater()

    def _place_editor(self) -> None:
        self.selectionSettled.emit()
        self.blocks.place()
        ed = self._editor
        if ed is None or ed.field[0] >= len(self._rects):
            return
        r = self.model_to_view(ed.field[0], ed.rect_model).toRect()
        size = max(9, min(int(r.height() * .55), theme.px(26))) if not isinstance(ed, QPlainTextEdit) \
            else max(9, int(11 * self.zoom * self._unit()))
        ed.setStyleSheet(f"#fieldeditor {{ font-size: {size}px; padding: 0 3px; border-radius: 3px;"
                         f" background: #ffffff; color: #10131a; border: 2px solid #1c6ee8; }}")
        ed.setGeometry(r.adjusted(-2, -2, 2, 2))

    def focusInEvent(self, e) -> None:
        super().focusInEvent(e)
        self._by_key = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                      Qt.FocusReason.ShortcutFocusReason)
        self.viewport().update()

    def focusOutEvent(self, e) -> None:
        super().focusOutEvent(e)
        self.viewport().update()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._schedule()
        self._announce.start()

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:
        e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        self.filesDropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def copy(self) -> bool:
        text = self.selected_text()
        if not text:
            return False
        self.pdf.require(pymupdf.PDF_PERM_COPY, tr("copiare il testo"))
        QGuiApplication.clipboard().setText(text)
        return True


ARROWS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}


def _margins(d: QPointF):
    from PySide6.QtCore import QMarginsF
    return QMarginsF(0, 0, d.x(), d.y())


def _rgb(color: str) -> tuple[float, float, float]:
    c = QColor(color)
    return c.redF(), c.greenF(), c.blueF()


def _editable(w) -> bool:
    return (w.field_type not in (pymupdf.PDF_WIDGET_TYPE_BUTTON, pymupdf.PDF_WIDGET_TYPE_SIGNATURE)
            and not w.field_flags & pymupdf.PDF_FIELD_IS_READ_ONLY)


def _value(ed) -> str | None:
    if isinstance(ed, QPlainTextEdit):
        return ed.toPlainText()
    if isinstance(ed, QComboBox):
        return ed.currentText()
    if isinstance(ed, _LineEditor):
        return ed.text()
    return None


class _FieldKeys:
    """Tab e Maiusc+Tab passano da un campo all'altro, Esc annulla."""

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.KeyPress:
            view = self.view
            if e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                view.next_field(back=e.key() == Qt.Key.Key_Backtab)
                return True
            if e.key() == Qt.Key.Key_Escape:
                view.close_editor(save=False)
                view.setFocus()
                return True
        return super().event(e)


class _LineEditor(_FieldKeys, QLineEdit):
    def __init__(self, view: PageView) -> None:
        super().__init__(view.viewport())
        self.view = view


class _MultiEditor(_FieldKeys, QPlainTextEdit):
    def __init__(self, view: PageView) -> None:
        super().__init__(view.viewport())
        self.view = view


class _ComboEditor(_FieldKeys, QComboBox):
    def __init__(self, view: PageView) -> None:
        super().__init__(view.viewport())
        self.view = view


class _CheckEditor(_FieldKeys, QLineEdit):
    """Riquadro di messa a fuoco per caselle e pulsanti d'opzione: Spazio li cambia."""

    def __init__(self, view: PageView, toggle) -> None:
        super().__init__(view.viewport())
        self.view, self.toggle = view, toggle
        self.setReadOnly(True)
        self.setAccessibleDescription(tr("Premi Spazio per cambiare"))

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return):
            view, (i, xref) = self.view, self.field
            self.toggle()
            w = next((w for w in view.pdf.widgets(i) if w.xref == xref), None)
            if w is not None:
                QTimer.singleShot(0, lambda: view.open_field(i, w, by_key=True))
            return True
        return super().event(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setPen(QPen(QColor("#1c6ee8"), 3))
        p.drawRect(self.rect().adjusted(1, 1, -2, -2))


