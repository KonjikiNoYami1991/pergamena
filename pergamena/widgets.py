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
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .i18n import tr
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


class IconTile(QLabel):
    """Icona su un quadrato del colore della sua famiglia."""

    def __init__(self, icon: str, hue: str, size: int = 38) -> None:
        super().__init__()
        self.icon, self.hue, self.side = icon, hue, size
        self.setProperty("role", "tile")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.restyle()

    def restyle(self) -> None:
        ink, back = theme.p.hues[self.hue]
        self.setFixedSize(theme.px(self.side), theme.px(self.side))
        self.setPixmap(theme.pixmap(self.icon, ink, theme.px(self.side * .55)))
        line = f"border: 1px solid {ink};" if ink == "#ffff00" else ""
        self.setStyleSheet(f"background: {back}; {line} border-radius: {theme.px(self.side * .29)}px;")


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
            if size.width() > right - x0 > 0 and it.hasHeightForWidth():
                size = QSize(right - x0, it.heightForWidth(right - x0))
            if x + size.width() > right and row:
                flush()
                x, y, row, line = x0, y + line + self.gap, [], 0
            row.append((it, x, size))
            x += size.width() + self.gap
            line = max(line, size.height())
        flush()
        return y + line + m.bottom() - rect.y()


class Cluster(QWidget):
    """Gruppo di comandi con il suo nome sotto; il nome accompagna anche gli screen reader."""

    def __init__(self, title: str, widgets: list) -> None:
        super().__init__()
        self.setAccessibleName(title)
        self.row = FlowLayout(gap=2, margins=(0, 0, 0, 0))
        box = QVBoxLayout(self)
        box.setContentsMargins(6, 0, 6, 0)
        box.setSpacing(1)
        for w in widgets:
            self.row.addWidget(w)
        box.addLayout(self.row)
        self.title = label(title, "caption")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.title)

    def sizeHint(self) -> QSize:
        items = [self.row.itemAt(k).sizeHint() for k in range(self.row.count())]
        width = sum(s.width() + self.row.gap for s in items) - self.row.gap
        width = max(width, self.title.sizeHint().width()) + 13
        return QSize(width, self.heightForWidth(width))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self.row.heightForWidth(width - 12) + 1 + self.title.sizeHint().height()


class ToolStrip(QWidget):
    """Una sola riga di gruppi: quelli che non ci stanno passano nel menu «Altro», con gli stessi nomi."""

    def __init__(self, groups: list[tuple[str, list[QWidget], list]]) -> None:
        """`groups`: titolo, widget, azioni da mettere nel menu (vuoto se il gruppo deve restare sempre in vista)."""
        super().__init__()
        self.groups = [(Cluster(title, widgets), separator(), title, actions) for title, widgets, actions in groups]
        self.more = QToolButton()
        self.more.setText(tr("Altro"))
        self.more.setAccessibleName(tr("Altri comandi di questa barra"))
        self.more.setToolTip(tr("Altri comandi che qui non trovano posto"))
        self.more.setProperty("role", "tool")
        self.more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        theme.set_icon(self.more, "ellipsis")
        self.menu = QMenu(self.more)
        self.more.setMenu(self.menu)
        for w in (*(w for g in self.groups for w in g[:2]), self.more):
            w.setParent(self)
        self._shown: tuple | None = None

    def strip_height(self) -> int:
        return max(c.sizeHint().height() for c, *_ in self.groups) + 8

    def sizeHint(self) -> QSize:
        return QSize(theme.px(300), self.strip_height())

    def minimumSizeHint(self) -> QSize:
        return QSize(theme.px(120), self.strip_height())

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.arrange()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.arrange()

    def arrange(self) -> None:
        gap, width = 4, self.width() - 12
        sizes = [c.sizeHint().width() + 2 * gap + 1 for c, *_ in self.groups]
        room = width - (self.more.sizeHint().width() + gap if sum(sizes) > width else 0)
        # chi non ha azioni da menu (colore, spessore) prende posto per primo
        keep = {k for k, g in enumerate(self.groups) if not g[3]}
        room -= sum(sizes[k] for k in keep)
        for k in range(len(self.groups)):
            if k in keep:
                continue
            if sizes[k] > room:
                break
            keep.add(k)
            room -= sizes[k]
        x, height = 6, self.height()
        for k, (cluster, line, _, _) in enumerate(self.groups):
            cluster.setVisible(k in keep)
            line.setVisible(k in keep and k + 1 < len(self.groups))
            if k in keep:
                cluster.setGeometry(x, 5, sizes[k] - 2 * gap - 1, height - 8)
                x += sizes[k] - gap - 1
                line.setGeometry(x, 10, 1, height - 20)
                x += gap + 1
        rest = [g for k, g in enumerate(self.groups) if k not in keep]
        self.more.setVisible(bool(rest))
        size = self.more.sizeHint()
        self.more.setGeometry(x + 2, 5, size.width(), size.height())
        if self._shown != tuple(keep):
            self._shown = tuple(keep)
            self.menu.clear()
            for _, _, title, actions in rest:
                sub = self.menu if len(rest) == 1 else self.menu.addMenu(title)
                sub.addActions(actions)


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
    SWATCHES = ((tr("Giallo"), "#ffd43b"), (tr("Verde"), "#5fd17a"), (tr("Azzurro"), "#58b6ff"), (tr("Rosa"),
                                                                                                  "#ff86b3"),
                (tr("Arancio"), "#ff9f40"), (tr("Rosso"), "#d92d20"), (tr("Blu"), "#1c5fd1"), (tr("Verde scuro"),
                                                                                               "#1d7040"),
                (tr("Viola"), "#7a3fc4"), (tr("Nero"), "#000000"), (tr("Grigio"), "#6b7280"), (tr("Bianco"), "#ffffff"))

    def __init__(self, color: str, name: str = tr("Colore"), parent=None) -> None:
        super().__init__(parent)
        self.color, self.name = color, name
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        for title, value in self.SWATCHES:
            menu.addAction(self._chip(value), title, lambda v=value: self.set_color(v, True))
        menu.addSeparator()
        menu.addAction(tr("Altro colore…"), self._custom)
        self.setMenu(menu)
        self.setText(tr("Colore"))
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


