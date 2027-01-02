"""Scrivere sulla pagina: un riquadro con il cursore sopra il paragrafo, e la barra dei formati accanto."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import QButtonGroup, QDoubleSpinBox, QFrame, QLabel, QTextEdit, QVBoxLayout, QWidget

from . import reflow
from .edit_ops import Style
from .i18n import tr
from .layout import SYMBOLS, font_name
from .widgets import ColorButton, FlowLayout, button, icon_button, separator

STYLE = QTextFormat.Property.UserProperty.value         # posizione dell'aspetto originale nell'elenco
SIZE = STYLE + 1                                        # corpo in punti: quello a schermo è arrotondato
LINK = STYLE + 2
EDGE = 9                                                # bordo da cui si trascina il riquadro
ALIGN = (("left", tr("Allinea a sinistra"), "text-align-start", Qt.AlignmentFlag.AlignLeft),
         ("center", tr("Centra"), "text-align-center", Qt.AlignmentFlag.AlignHCenter),
         ("right", tr("Allinea a destra"), "text-align-end", Qt.AlignmentFlag.AlignRight),
         ("justify", tr("Giustifica"), "text-align-justify", Qt.AlignmentFlag.AlignJustify))
# stesse larghezze del carattere che spesso manca
TWINS = {"Calibri": "Carlito", "Cambria": "Caladea", "Arial": "Liberation Sans", "Times New Roman": "Liberation Serif",
         "Courier New": "Liberation Mono"}
NEW = Style("Helvetica", 12, (0, 0, 0), False, False, False, False)


class _Text(QTextEdit):
    """Accetta solo testo semplice: l'aspetto è quello del punto in cui si scrive."""

    def insertFromMimeData(self, source) -> None:
        if source.hasText():
            self.textCursor().insertText(source.text().replace("\r", ""), self.currentCharFormat())

    def canInsertFromMimeData(self, source) -> bool:
        return source.hasText()


class BlockEditor(QFrame):
    """Un paragrafo aperto. `done` porta ciò che serve al motore per riscriverlo."""
    done = Signal(object)
    closed = Signal()

    def __init__(self, view, settings) -> None:
        super().__init__(view.viewport(), objectName="blockeditor")
        self.view, self.settings = view, settings
        self.block: reflow.Block | None = None
        self.page, self.point = 0, (0.0, 0.0)
        self.styles: list[Style] = []
        self.shift, self.stretch = QPoint(0, 0), 0
        self._drag = None
        self.setMouseTracking(True)
        self.text = _Text(self)
        self.text.setFrameShape(QFrame.Shape.NoFrame)
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text.document().setDocumentMargin(0)
        self.text.setTabChangesFocus(True)
        self.text.installEventFilter(self)
        self.text.document().contentsChanged.connect(self._grow)
        # mentre si scrive: dice subito se una lettera nuova non può avere il carattere del documento
        self._watch = QTimer(self, singleShot=True, interval=350)
        self._watch.timeout.connect(self._font_hint)
        self.text.document().contentsChanged.connect(self._watch.start)
        self.text.currentCharFormatChanged.connect(self._sync)
        self.text.cursorPositionChanged.connect(lambda: self._sync(self.text.currentCharFormat()))
        self._bar(view)
        self.hide()

    def _bar(self, view) -> None:
        self.bar = QFrame(view, objectName="editcard")
        self.bar.setAccessibleName(tr("Formato del testo"))
        outer = QVBoxLayout(self.bar)
        outer.setContentsMargins(0, 0, 0, 0)
        box = QWidget()
        row = FlowLayout(box, gap=4, margins=(8, 6, 8, 6))
        policy = box.sizePolicy()
        policy.setHeightForWidth(True)
        box.setSizePolicy(policy)
        outer.addWidget(box)
        self._row = row
        self.bold = icon_button("bold", tr("Grassetto (Ctrl+B)"), lambda: self._toggle("bold"))
        self.italic = icon_button("italic", tr("Corsivo (Ctrl+I)"), lambda: self._toggle("italic"))
        self.under = icon_button("underline", tr("Sottolineato (Ctrl+U)"), lambda: self._toggle("underline"))
        self.strike = icon_button("strikethrough", tr("Barrato"), lambda: self._toggle("strike"))
        self.marks = {"bold": self.bold, "italic": self.italic, "underline": self.under, "strike": self.strike}
        self.size = QDoubleSpinBox()
        self.size.setRange(2, 400)
        self.size.setDecimals(1)
        self.size.setSuffix(" pt")
        self.size.setAccessibleName(tr("Grandezza del testo"))
        self.size.setToolTip(tr("Grandezza del testo"))
        self.size.setKeyboardTracking(False)
        self.size.valueChanged.connect(self._resize_text)
        self.color = ColorButton("#000000", tr("Colore del testo"))
        self.color.picked.connect(self._recolor)
        self.color.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.color.setProperty("role", "")
        for w in (*self.marks.values(), self.size, self.color, separator()):
            if w in self.marks.values():
                w.setCheckable(True)
            row.addWidget(w)
        self.group = QButtonGroup(self)
        self.aligns = {}
        for key, tip, icon, _ in ALIGN:
            b = icon_button(icon, tip, lambda k=key: self._align(k))
            b.setCheckable(True)
            self.group.addButton(b)
            self.aligns[key] = b
            row.addWidget(b)
        row.addWidget(separator())
        self.remove = icon_button("trash-2", tr("Elimina questo testo"), self._delete)
        row.addWidget(self.remove)
        row.addWidget(button(tr("Annulla"), slot=self.cancel, tip=tr("Lascia tutto com'era (Esc)")))
        row.addWidget(button(tr("Fatto"), "primary", slot=self.commit, tip=tr("Scrive nel documento (Ctrl+Invio)")))
        self.hint = QLabel(objectName="edithint")
        self.hint.setWordWrap(True)
        self.hint.setContentsMargins(10, 0, 10, 8)
        self.hint.setAccessibleName(tr("Carattere delle lettere nuove"))
        self.hint.hide()
        outer.addWidget(self.hint)
        self.bar.installEventFilter(self)
        self.bar.hide()

    def _font_hint(self) -> None:
        """Quali lettere appena scritte non esistono nel carattere del documento, e con che cosa verranno scritte."""
        text = ""
        if self.isVisible() and self.block is not None and self.changed():
            report = reflow.font_preview(self.view.pdf, self.page, self.pieces())
            if report["font"] and report["missing"]:
                text = tr("Il carattere del documento non ha: {0}").format(report["missing"]) + " · " + (
                    reflow.font_note(report))
        if text != self.hint.text() or self.hint.isHidden() == bool(text):
            self.hint.setText(text)
            self.hint.setVisible(bool(text))
            self._place_bar()

    # ------------------------------------------------------------ apertura
    @property
    def scale(self) -> float:
        """Punti dello schermo per ogni punto del foglio."""
        return self.view.zoom * self.view._unit()

    def open_block(self, block: reflow.Block, at: QPoint | None = None) -> None:
        self.block, self.page = block, block.page
        self.width_pt, self.align = block.width, block.align
        self.left_pt = block.left
        self._load(block.pieces, block.leading)
        self.remove.show()
        if at is not None:
            self.text.setTextCursor(self.text.cursorForPosition(self.text.mapFrom(self.parentWidget(), at)))

    def open_new(self, page: int, point: tuple[float, float]) -> None:
        self.block, self.page, self.point = None, page, point
        shown = self.view.pdf.to_display(page, (*point, *point))
        room = self.view._sizes[page][0] - shown.x0 - 24
        self.width_pt, self.align, self.left_pt = max(60, min(room, 320)), "left", 0
        size = float(self.settings.get("text_size"))
        self._load([reflow.Piece("", replace(NEW, size=size))], 1.25 * size)
        self.remove.hide()

    def _load(self, pieces: list[reflow.Piece], leading: float) -> None:
        self.leading = leading
        self.shift, self.stretch = QPoint(0, 0), 0
        self.styles = list(dict.fromkeys(p.style for p in pieces))
        self._fill(pieces)
        self.start = (self.pieces(), self.align)
        self.text.document().clearUndoRedoStacks()
        self._dress()
        self.aligns[self.align].setChecked(True)
        self.show()
        self.bar.show()
        self.raise_()
        self.bar.raise_()
        self.place()
        self.text.moveCursor(QTextCursor.MoveOperation.End)
        self._sync(self.text.currentCharFormat())
        self.text.setAccessibleName(tr("Testo del paragrafo") if self.block else tr("Testo nuovo"))
        self.text.setFocus()

    def _fill(self, pieces: list[reflow.Piece]) -> None:
        doc = self.text.document()
        doc.blockSignals(True)
        self.text.clear()
        cur = self.text.textCursor()
        cur.setBlockFormat(self._block_format())
        for p in pieces:
            cur.insertText(p.text.translate(SYMBOLS), self._format(p.style))
        if not any(p.text for p in pieces):
            self.text.setCurrentCharFormat(self._format(pieces[0].style))
        doc.blockSignals(False)

    def _block_format(self) -> QTextBlockFormat:
        f = QTextBlockFormat()
        f.setAlignment(next(a for k, _, _, a in ALIGN if k == self.align))
        f.setLineHeight(self.leading * self.scale, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
        return f

    def _format(self, style: Style, index: int | None = None) -> QTextCharFormat:
        f = QTextCharFormat()
        name = font_name(style.font)
        spare = "Liberation Mono" if style.mono else "Liberation Serif" if style.serif else "Liberation Sans"
        f.setFontFamilies([name, TWINS.get(name, name), spare])
        f.setProperty(QTextFormat.Property.FontPixelSize, max(1, round(style.size * self.scale)))
        f.setFontWeight(QFont.Weight.Bold if style.bold else QFont.Weight.Normal)
        f.setFontItalic(style.italic)
        if style.rise:
            f.setBaselineOffset(-100 * style.rise / style.size)
        f.setFontUnderline(style.underline)
        f.setFontStrikeOut(style.strike)
        f.setFontHintingPreference(QFont.HintingPreference.PreferNoHinting)
        f.setForeground(QColor.fromRgbF(*style.color))
        if index is None:
            if style not in self.styles:
                self.styles.append(style)
            index = self.styles.index(style)
        f.setProperty(STYLE, index)
        f.setProperty(SIZE, float(style.size))
        if style.link:
            f.setProperty(LINK, style.link)
        return f

    def _dress(self) -> None:
        """Lo sfondo del riquadro è quello della pagina, così il testo vecchio sotto non si vede."""
        back = "#ffffff"
        if self.block:
            shot = self.view.pdf.render(self.page, 1, self.view.pdf.to_display(self.page, self.block.bbox))
            seen = Counter(shot.pixel(x, y) for y in range(0, shot.height(), 2) for x in range(0, shot.width(), 3))
            if seen:
                back = QColor(seen.most_common(1)[0][0]).name()
        self.back = QColor(back)
        self.text.setStyleSheet(f"QTextEdit {{ background: {back}; border: 0; padding: 0;"
                                " selection-background-color: #8ab4f8; selection-color: #000000; }")

    # ------------------------------------------------------------ posizione
    def place(self) -> None:
        """Segue la pagina quando scorre o cambia ingrandimento."""
        if not self.isVisible() or self.page >= len(self.view._rects):
            return
        if getattr(self, "_scale", 0) != self.scale:
            self._scale = self.scale
            self._rescale()
        s = self.scale
        if self.block:
            shown = self.view.model_to_view(self.page, self.block.bbox)
            first = self.block.rows[0]
            line = self.text.document().firstBlock().layout()
            up = line.lineAt(0).ascent() + line.lineAt(0).y() if line.lineCount() else first.size * s
            top = shown.top() + (first.base - self.block.box.y0) * s - up
            left = shown.left()
            if (self.block.turn + self.view.pdf.page(self.page).rotation) % 360:
                top = shown.top()
        else:
            shown = self.view.model_to_view(self.page, (*self.point, *self.point))
            left, top = shown.left(), shown.top()
        width = max(24, round(self.width_pt * s) + self.stretch + 3)
        self.text.setGeometry(EDGE, EDGE, width, self._height())
        self.setGeometry(round(left) - EDGE + self.shift.x(), round(top) - EDGE + self.shift.y(),
                         width + 2 * EDGE, self._height() + 2 * EDGE)
        self._place_bar()

    def _place_bar(self) -> None:
        area = self.view.rect()
        mine = QRect(self.mapTo(self.view, QPoint(0, 0)), self.size_())
        wide = self._row.count() and sum(self._row.itemAt(k).sizeHint().width() + 4 for k in range(self._row.count())
                                         if not self._row.itemAt(k).widget().isHidden()) + 40
        width = min(area.width() - 16, wide)
        height = self._row.heightForWidth(width) + 2
        if not self.hint.isHidden():
            height += self.hint.heightForWidth(width) + 8
        x = max(8, min(mine.left(), area.width() - width - 8))
        y = mine.top() - height - 8
        if y < 8:
            y = min(mine.bottom() + 8, area.height() - height - 8)
        self.bar.setGeometry(x, y, width, height)

    def size_(self):
        return QRect(0, 0, self.width(), self.height()).size()

    def _height(self) -> int:
        self.text.document().setTextWidth(max(20, self.text.width()))
        return max(12, int(self.text.document().size().height()) + 4)

    def _grow(self) -> None:
        if self.isVisible():
            h = self._height()
            if h != self.text.height():
                self.text.setFixedHeight(h)
                self.resize(self.width(), h + 2 * EDGE)
                self._place_bar()

    def _rescale(self) -> None:
        cursor = self.text.textCursor().position()
        pieces = self.pieces() or [reflow.Piece("", self._style(self.text.currentCharFormat()))]
        self._fill(pieces)
        cur = self.text.textCursor()
        cur.setPosition(min(cursor, len(self.text.toPlainText())))
        self.text.setTextCursor(cur)

    # ------------------------------------------------------------ formato
    def _merge(self, change) -> None:
        """Applica il cambiamento a ogni tratto scelto, conservando il resto del suo aspetto."""
        cur = self.text.textCursor()
        if not cur.hasSelection():
            if self.block or not self.text.toPlainText():
                self.text.setCurrentCharFormat(self._format(change(self._style(self.text.currentCharFormat()))))
                self.text.setFocus()
                return
            cur.select(QTextCursor.SelectionType.Document)
        a, b = cur.selectionStart(), cur.selectionEnd()
        cur.beginEditBlock()
        at = a
        while at < b:
            cur.setPosition(at + 1)
            style = self._style(cur.charFormat())
            end = at + 1
            while end < b:
                cur.setPosition(end + 1)
                if self._style(cur.charFormat()) != style:
                    break
                end += 1
            cur.setPosition(at)
            cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cur.setCharFormat(self._format(change(style)))
            at = end
        cur.endEditBlock()
        cur.setPosition(a)
        cur.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
        self.text.setTextCursor(cur)
        self.text.setFocus()
        self._sync(self.text.currentCharFormat())
        self.place()

    def _toggle(self, name: str) -> None:
        on = not getattr(self._style(self.text.currentCharFormat()), name)
        if name in ("bold", "italic"):
            def change(s: Style) -> Style:
                return reflow.variant(self.view.pdf, self.page, s, on if name == "bold" else s.bold,
                                      on if name == "italic" else s.italic)
        else:
            def change(s: Style) -> Style:
                return replace(s, **{name: on})
        self._merge(change)

    def _resize_text(self, value: float) -> None:
        if not self.block and not self.text.toPlainText():
            self.leading = 1.25 * value
        self._merge(lambda s: replace(s, size=round(value, 2)))
        if self.block is None:
            self.settings.set("text_size", value)

    def _recolor(self, name: str) -> None:
        c = QColor(name)
        self._merge(lambda s: replace(s, color=(c.redF(), c.greenF(), c.blueF())))

    def _align(self, key: str) -> None:
        self.align = key
        cur = QTextCursor(self.text.document())
        cur.select(QTextCursor.SelectionType.Document)
        f = QTextBlockFormat()
        f.setAlignment(next(a for k, _, _, a in ALIGN if k == key))
        cur.mergeBlockFormat(f)
        self.text.setFocus()

    def _style(self, f: QTextCharFormat) -> Style:
        """L'aspetto di partenza è già completo: ogni formato nasce da `_format`."""
        k = f.property(STYLE)
        return self.styles[int(k)] if k is not None and int(k) < len(self.styles) else self.styles[0]

    def _sync(self, f: QTextCharFormat) -> None:
        if not self.styles:
            return
        s = self._style(f)
        for name, w in self.marks.items():
            w.setChecked(getattr(s, name))
        self.size.blockSignals(True)
        self.size.setValue(s.size)
        self.size.blockSignals(False)
        self.color.set_color(QColor.fromRgbF(*s.color).name())

    # ------------------------------------------------------------ risultato
    def pieces(self) -> list[reflow.Piece]:
        out: list[reflow.Piece] = []

        def put(text: str, style: Style) -> None:
            if out and out[-1].style == style:
                out[-1].text += text
            elif text:
                out.append(reflow.Piece(text, style))

        doc = self.text.document()
        b = doc.begin()
        style = self.styles[0] if self.styles else NEW
        while b.isValid():
            if b.blockNumber():
                put("\n", style)
            it = b.begin()
            while not it.atEnd():
                part = it.fragment()
                style = self._style(part.charFormat())
                put(part.text().replace("\u2028", "\n"), style)
                it += 1
            b = b.next()
        return out

    def changed(self) -> bool:
        pieces, align = self.start
        return self.pieces() != pieces or self.align != align or bool(self.stretch) or not self.shift.isNull()

    def commit(self) -> None:
        if not self.isVisible():
            return
        if not self.changed():
            self.cancel()
            return
        s = self.scale
        # dallo schermo alla pagina, che può essere girata
        to_model = self.view.pdf.to_model
        move = to_model(self.page, self.shift.x() / s, self.shift.y() / s) - to_model(self.page, 0, 0)
        pieces, start = self.pieces(), self.start[0]
        # i simboli mostrati con un altro segno tornano come nel documento
        if self.block and pieces == start:
            pieces = self.block.pieces
        result = {"block": self.block, "page": self.page, "pieces": pieces, "align": self.align,
                  "width": self.width_pt + self.stretch / s, "move": (move.x, move.y),
                  "text": pieces != (self.block.pieces if self.block else [])
                  or self.align != self.start[1] or bool(self.stretch), "point": self.point}
        if not self.block:
            here = self.view.pdf.to_display(self.page, (*self.point, *self.point)).tl
            result["point"] = tuple(to_model(self.page, here.x + self.shift.x() / s, here.y + self.shift.y() / s))
        self._close()
        self.done.emit(result)

    def cancel(self) -> None:
        if self.isVisible():
            self._close()

    def _close(self) -> None:
        self._watch.stop()
        self.hint.hide()
        self.hint.setText("")
        self.hide()
        self.bar.hide()
        self.closed.emit()

    def _delete(self) -> None:
        block = self.block
        self._close()
        self.done.emit({"block": block, "page": self.page, "pieces": [], "align": block.align, "width": block.width,
                        "move": (0, 0), "text": True, "point": (0, 0)})

    # ------------------------------------------------------------ tasti e trascinamento
    def eventFilter(self, obj, e) -> bool:
        if e.type() == QEvent.Type.ShortcutOverride and obj is self.text and (
                e.key() == Qt.Key.Key_Escape or e.modifiers() & Qt.KeyboardModifier.ControlModifier
                and e.key() in (Qt.Key.Key_B, Qt.Key.Key_I, Qt.Key.Key_U, Qt.Key.Key_Z, Qt.Key.Key_Y, Qt.Key.Key_A,
                                Qt.Key.Key_C, Qt.Key.Key_V, Qt.Key.Key_X, Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            e.accept()              # finché si scrive, questi tasti sono del testo e non del programma
            return True
        if e.type() != QEvent.Type.KeyPress:
            return False
        ctrl = e.modifiers() & Qt.KeyboardModifier.ControlModifier
        if e.key() == Qt.Key.Key_Escape:
            self.cancel()
            return True
        if ctrl and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit()
            return True
        if obj is not self.text:
            return False
        keys = {Qt.Key.Key_B: "bold", Qt.Key.Key_I: "italic", Qt.Key.Key_U: "underline"}
        if ctrl and e.key() in keys:
            self._toggle(keys[e.key()])
            return True
        steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if e.modifiers() & Qt.KeyboardModifier.AltModifier and e.key() in steps:
            dx, dy = steps[e.key()]
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:   # Alt+Maiusc: larghezza
                self.stretch += 8 * dx
            else:
                n = max(1, round(self.scale))
                self.shift += QPoint(dx * n, dy * n)
            self.place()
            return True
        return False

    def _on_grip(self, pos: QPoint) -> bool:
        return pos.x() >= self.width() - EDGE - 2

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            self._drag = (self._on_grip(pos), e.globalPosition().toPoint(), QPoint(self.shift), self.stretch)

    def mouseMoveEvent(self, e) -> None:
        if self._drag:
            grip, start, shift, stretch = self._drag
            d = e.globalPosition().toPoint() - start
            if grip:
                self.stretch = max(stretch + d.x(), 30 - round(self.width_pt * self.scale))
            else:
                self.shift = shift + d
            self.place()
        else:
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._on_grip(e.position().toPoint())
                           else Qt.CursorShape.SizeAllCursor)

    def mouseReleaseEvent(self, _e) -> None:
        self._drag = None
        self.text.setFocus()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        blue = QColor("#1c6ee8")
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        p.fillRect(r, self.back)
        for color, width in ((QColor("#ffffff"), 3.5), (blue, 1.8)):    # visibile su fondi chiari e scuri
            p.setPen(QPen(color, width))
            p.drawRoundedRect(r, 4, 4)
        p.setPen(QPen(QColor("#ffffff"), 1.5))
        p.setBrush(blue)
        p.drawRoundedRect(QRectF(self.width() - EDGE + 1, self.height() / 2 - 11, 7, 22), 3, 3)

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.ToolTip:
            self.setToolTip(tr("Trascina il bordo per spostare, la maniglia a destra per cambiare larghezza. "
                            "Da tastiera: Alt+frecce, Alt+Maiusc+frecce."))
        return super().event(e)
