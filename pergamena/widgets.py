"""Piccoli componenti condivisi."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QToolButton,
    QWidget,
)

from .theme import theme


def label(text: str, role: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def button(text: str, role: str = "", icon: str = "", slot=None, tip: str = "") -> QPushButton:
    w = QPushButton(f" {text}" if icon else text)
    if icon:
        w.setAccessibleName(text)
    if role:
        w.setProperty("role", role)
    if icon:
        theme.set_icon(w, icon, "on_fill" if role == "primary" else "bad" if role == "danger" else "")
    if tip:
        w.setToolTip(tip)
    if slot:
        w.clicked.connect(lambda _=False: slot())
    w.setAutoDefault(role == "primary")
    return w


def icon_button(icon: str, tip: str, slot=None, role: str = "") -> QToolButton:
    w = QToolButton()
    if role:
        w.setProperty("role", role)
    theme.set_icon(w, icon)
    w.setToolTip(tip)
    w.setAccessibleName(tip)
    if slot:
        w.clicked.connect(lambda _=False: slot())
    return w


def separator() -> QFrame:
    w = QFrame(objectName="sep")
    w.setFixedWidth(1)
    return w


class FlowLayout(QLayout):
    """Dispone i widget in riga e va a capo: con testo ingrandito nulla sparisce."""

    def __init__(self, parent=None, gap: int = 4, margins=(8, 4, 8, 4)) -> None:
        super().__init__(parent)
        self._items: list = []
        self.gap = gap
        self.setContentsMargins(*margins)

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), dry=True)

    def setGeometry(self, rect) -> None:
        super().setGeometry(rect)
        self._place(rect)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _place(self, rect, dry: bool = False) -> int:
        m = self.contentsMargins()
        x0, x, y, row = rect.x() + m.left(), rect.x() + m.left(), rect.y() + m.top(), []
        right, line = rect.right() - m.right(), 0

        def flush() -> None:
            if not dry:
                for it, px, size in row:
                    if it.widget() and it.widget().objectName() == "sep":
                        it.setGeometry(QRect(px, y + 6, size.width(), max(8, line - 12)))
                    else:
                        it.setGeometry(QRect(QPoint(px, y + (line - size.height()) // 2), size))

        for it in self._items:
            if it.widget() and it.widget().isHidden():
                continue
            size = it.sizeHint()
            if x + size.width() > right and row:
                flush()
                x, y, row, line = x0, y + line + self.gap, [], 0
            row.append((it, x, size))
            x += size.width() + self.gap
            line = max(line, size.height())
        flush()
        return y + line + m.bottom() - rect.y()


def flow(*widgets, gap: int = 6) -> QWidget:
    """Riga di pulsanti che va a capo invece di tagliare le scritte."""
    box = QWidget()
    layout = FlowLayout(box, gap=gap, margins=(0, 0, 0, 0))
    for w in widgets:
        layout.addWidget(w)
    policy = box.sizePolicy()
    policy.setHeightForWidth(True)
    box.setSizePolicy(policy)
    return box


class ColorButton(QToolButton):
    """Colore con campioni pronti, ognuno con un nome leggibile dagli screen reader."""
    picked = Signal(str)
    SWATCHES = (("Giallo", "#ffd43b"), ("Verde", "#5fd17a"), ("Azzurro", "#58b6ff"), ("Rosa", "#ff86b3"),
                ("Arancio", "#ff9f40"), ("Rosso", "#d92d20"), ("Blu", "#1c5fd1"), ("Verde scuro", "#1d7040"),
                ("Viola", "#7a3fc4"), ("Nero", "#000000"), ("Grigio", "#6b7280"), ("Bianco", "#ffffff"))

    def __init__(self, color: str, name: str = "Colore", parent=None) -> None:
        super().__init__(parent)
        from PySide6.QtWidgets import QMenu
        self.color, self.name = color, name
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        for title, value in self.SWATCHES:
            menu.addAction(self._chip(value), title, lambda v=value: self.set_color(v, True))
        menu.addSeparator()
        menu.addAction("Altro colore…", self._custom)
        self.setMenu(menu)
        self.setText("Colore")
        self.setProperty("role", "tool")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setIconSize(QSize(theme.px(20), theme.px(20)))
        self.set_color(color)

    def _chip(self, value: str) -> QIcon:
        pix = QPixmap(48, 48)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(value))
        p.setPen(QColor(theme.p.control))
        p.drawEllipse(4, 4, 40, 40)
        p.end()
        return QIcon(pix)

    def _custom(self) -> None:
        c = QColorDialog.getColor(QColor(self.color), self.window(), self.name)
        if c.isValid():
            self.set_color(c.name(), True)

    def set_color(self, value: str, notify: bool = False) -> None:
        self.color = value
        self.setIcon(self._chip(value))
        title = next((t for t, v in self.SWATCHES if v == value), value)
        self.setToolTip(f"{self.name}: {title}")
        self.setAccessibleName(f"{self.name}: {title}")
        if notify:
            self.picked.emit(value)


class Toast(QFrame):
    """Messaggio breve in basso. Lo stesso testo resta nella barra di stato."""
    ICONS = {"ok": "badge-check", "info": "info", "warn": "triangle-alert", "bad": "badge-x"}

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, objectName="toast")
        self.icon, self.text = QLabel(), label("", wrap=True)
        self.action = button("")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        row.addWidget(self.icon)
        row.addWidget(self.text, 1)
        row.addWidget(self.action)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self._slot = None
        self.action.clicked.connect(self._run)
        self.hide()

    def _run(self) -> None:
        self.hide()
        if self._slot:
            self._slot()

    def show_message(self, text: str, level: str = "info", action: str = "", slot=None) -> None:
        p = theme.p
        color = {"ok": p.ok, "warn": p.warn, "bad": p.bad}.get(level, p.accent)
        self.icon.setPixmap(theme.pixmap(self.ICONS[level], color, theme.px(22)))
        self.text.setText(text)
        self.action.setVisible(bool(action))
        self.action.setText(action)
        self._slot = slot
        self.place()
        self.show()
        self.raise_()
        self.timer.start(max(4500, 70 * len(text)))

    def place(self) -> None:
        width = min(theme.px(560), self.parent().width() - 40)
        self.setFixedWidth(width)
        height = max(self.sizeHint().height(), self.heightForWidth(width))
        self.setGeometry((self.parent().width() - width) // 2, self.parent().height() - height - theme.px(58),
                         width, height)


