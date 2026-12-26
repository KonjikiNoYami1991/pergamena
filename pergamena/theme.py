"""Temi: una tavolozza per tema, un solo foglio di stile, icone ricolorate."""
from __future__ import annotations

import weakref
from dataclasses import dataclass

import shiboken6
from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from .paths import ASSETS


@dataclass(frozen=True)
class Palette:
    name: str
    dark: bool
    bg: str            # cornice della finestra
    surface: str       # pannelli e barre
    raised: str        # pulsanti, campi, schede
    canvas: str        # dietro le pagine
    border: str
    control: str       # bordo dei controlli (almeno 3:1)
    text: str
    muted: str
    accent: str        # testo e icone attive
    fill: str          # sfondo del pulsante principale
    on_fill: str
    tint: str          # sfondo di ciò che è selezionato
    ok: str
    warn: str
    bad: str
    focus: str


PALETTES = {
    "light": Palette("Chiaro", False, "#eceff3", "#ffffff", "#f3f5f8", "#d9dee6", "#d3d9e2", "#7b8696",
                     "#1a2130", "#525e70", "#a3341f", "#b23a22", "#ffffff", "#fbe6e0",
                     "#1d7040", "#8a5300", "#b3261e", "#1c5fd1"),
    "medium": Palette("Intermedio", True, "#3a404b", "#454c58", "#525a68", "#2f343d", "#5d6675", "#a9b2c1",
                      "#f5f6f8", "#d8dde5", "#ffcdba", "#ffb39a", "#33150c", "#665552",
                      "#a5e3ba", "#ffd890", "#ffc2bb", "#a9ccff"),
    "dark": Palette("Scuro", True, "#13151a", "#1c1f26", "#282c35", "#0d0f13", "#323742", "#727c8e",
                    "#eceef2", "#a5aebd", "#ff9d82", "#ff8a6b", "#2c0f07", "#40261f",
                    "#74d397", "#f2bf62", "#ff938a", "#7db4ff"),
    "contrast": Palette("Alto contrasto", True, "#000000", "#000000", "#000000", "#000000", "#ffffff", "#ffffff",
                        "#ffffff", "#ffffff", "#ffff00", "#ffff00", "#000000", "#3d3d00",
                        "#00ff6a", "#ffff00", "#ff9c9c", "#00ffff"),
}


def luminance(color: str) -> float:
    c = QColor(color)
    out = []
    for v in (c.redF(), c.greenF(), c.blueF()):
        out.append(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
    return .2126 * out[0] + .7152 * out[1] + .0722 * out[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + .05) / (lo + .05)


class Theme:
    """Tema attivo. I widget leggono da qui e si ridisegnano quando cambia."""

    def __init__(self) -> None:
        self.p = PALETTES["light"]
        self.key = "light"
        self.scale = 1.0
        self._icons: dict[tuple, QIcon] = {}
        self._bound: list[tuple] = []

    def set_icon(self, target, name: str, attr: str = "") -> None:
        """Assegna un'icona che seguirà i cambi di tema; `attr` è un colore della tavolozza."""
        self._bound = [b for b in self._bound if b[0]() is not None and b[0]() is not target]
        self._bound.append((weakref.ref(target), name, attr))
        self._draw(target, name, attr)

    def _draw(self, target, name: str, attr: str) -> None:
        target.setIcon(self.icon(name, getattr(self.p, attr) if attr else None))
        if hasattr(target, "setIconSize"):
            target.setIconSize(QSize(self.px(20), self.px(20)))

    def resolve(self, choice: str) -> str:
        if choice in PALETTES:
            return choice
        dark = QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        return "dark" if dark else "light"

    def px(self, value: float) -> int:
        return round(value * self.scale)

    def apply(self, app: QApplication, choice: str, scale: int) -> None:
        self.key = self.resolve(choice)
        self.p = PALETTES[self.key]
        self.scale = scale / 100
        self._icons.clear()
        p, pal = self.p, QPalette()
        role = QPalette.ColorRole
        for r, c in ((role.Window, p.surface), (role.WindowText, p.text), (role.Base, p.raised),
                     (role.AlternateBase, p.surface), (role.Text, p.text), (role.Button, p.raised),
                     (role.ButtonText, p.text), (role.ToolTipBase, p.surface), (role.ToolTipText, p.text),
                     (role.Highlight, p.fill), (role.HighlightedText, p.on_fill), (role.Link, p.accent),
                     (role.PlaceholderText, p.muted), (role.Mid, p.border), (role.Dark, p.border),
                     (role.Light, p.raised), (role.Accent, p.fill)):
            pal.setColor(r, QColor(c))
        for r in (role.WindowText, role.Text, role.ButtonText):
            pal.setColor(QPalette.ColorGroup.Disabled, r, QColor(p.muted))
        app.setPalette(pal)
        font = QFont("Inter")
        font.setPixelSize(self.px(14))
        app.setFont(font)
        app.setStyleSheet(self.qss())
        for ref, name, attr in list(self._bound):
            target = ref()
            if target is not None and shiboken6.isValid(target):
                self._draw(target, name, attr)

    def icon(self, name: str, color: str | None = None) -> QIcon:
        key = (name, color or self.p.text, self.p.muted)
        if key not in self._icons:
            icon = QIcon()
            for mode, c in ((QIcon.Mode.Normal, key[1]), (QIcon.Mode.Active, key[1]),
                            (QIcon.Mode.Selected, key[1])):
                icon.addPixmap(self.pixmap(name, c, 48), mode)
            faded = QColor(self.p.muted)
            faded.setAlphaF(.55)
            icon.addPixmap(self.pixmap(name, faded.name(QColor.NameFormat.HexArgb), 48), QIcon.Mode.Disabled)
            self._icons[key] = icon
        return self._icons[key]

    def pixmap(self, name: str, color: str, size: int) -> QPixmap:
        path = ASSETS / "icons" / f"{name}.svg"
        c = QColor(color)
        svg = path.read_text(encoding="utf-8").replace("currentColor", c.name())
        pix = QPixmap(QSize(size, size))
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setOpacity(c.alphaF())
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size, size))
        painter.end()
        return pix

    def qss(self) -> str:
        p, x = self.p, self.px
        hover = "#333300" if self.key == "contrast" else p.tint
        icons = (ASSETS / "icons").as_posix()
        return f"""
* {{ outline: none; }}
QWidget {{ color: {p.text}; font-size: {x(14)}px; }}
QMainWindow, #root {{ background: {p.bg}; }}
QDialog, #surface {{ background: {p.surface}; }}
QToolTip {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.control}; padding: {x(6)}px; }}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {p.muted}; }}
QLabel[role="small"] {{ color: {p.muted}; font-size: {x(12)}px; }}
QLabel[role="strong"] {{ font-weight: 650; font-size: {x(15)}px; }}
QLabel[role="h1"] {{ font-size: {x(28)}px; font-weight: 700; }}
QLabel[role="h2"] {{ font-size: {x(17)}px; font-weight: 650; }}
QLabel[role="ok"] {{ color: {p.ok}; }} QLabel[role="warn"] {{ color: {p.warn}; }}
QLabel[role="bad"] {{ color: {p.bad}; }}

QToolButton, QPushButton {{ background: transparent; border: 2px solid transparent; border-radius: {x(8)}px;
    padding: {x(5)}px {x(9)}px; }}
QPushButton {{ background: {p.raised}; border-color: {p.control if self.key == "contrast" else p.raised};
    padding: {x(7)}px {x(16)}px; }}
QToolButton:hover, QPushButton:hover {{ background: {hover}; }}
QToolButton:checked {{ background: {p.tint}; color: {p.accent}; }}
QToolButton:pressed, QPushButton:pressed {{ background: {p.border}; color: {"#000000" if self.key == "contrast"
                                                                            else p.text}; }}
QToolButton:focus, QPushButton:focus {{ border-color: {p.focus}; }}
QToolButton:disabled, QPushButton:disabled {{ color: {p.muted}; }}
QToolButton::menu-indicator {{ image: none; }}
QPushButton[role="primary"] {{ background: {p.fill}; color: {p.on_fill}; border-color: {p.fill}; font-weight: 600; }}
QPushButton[role="primary"]:hover {{ border-color: {p.text}; }}
QPushButton[role="primary"]:focus {{ border-color: {p.focus}; }}
QPushButton[role="primary"]:disabled {{ background: {p.raised}; color: {p.muted}; border-color: {p.border}; }}
QPushButton[role="danger"] {{ color: {p.bad}; border-color: {p.bad}; background: transparent; }}
QToolButton[role="mode"] {{ font-weight: 600; padding: {x(6)}px {x(13)}px; }}
QToolButton[role="mode"]:checked {{ background: {p.fill}; color: {p.on_fill}; }}
QToolButton[role="tool"] {{ font-size: {x(12)}px; padding: {x(4)}px {x(6)}px; min-width: {x(58)}px; }}
QToolButton[role="rail"] {{ padding: {x(8)}px; }}
#sidebar QPushButton {{ padding: {x(6)}px {x(9)}px; }}
QPushButton[role="card"] {{ background: {p.surface}; border: 2px solid {p.border}; border-radius: {x(14)}px;
    padding: {x(14)}px; text-align: left; font-weight: 600; }}
QPushButton[role="card"]:hover {{ border-color: {p.accent}; }}
QPushButton[role="card"]:focus {{ border-color: {p.focus}; }}

#topbar, #toolbar, #statusbar, #sidebar, #rail, #reader {{ background: {p.surface}; }}
#topbar {{ background: {p.bg}; }}
#toolbar {{ border-bottom: 1px solid {p.border}; }}
#statusbar {{ border-top: 1px solid {p.border}; }}
#rail, #sidebar {{ border-right: 1px solid {p.border}; }}
#reader {{ border-left: 1px solid {p.border}; }}
#banner {{ background: {p.tint}; border-bottom: 1px solid {p.border}; }}
#toast, #editcard {{ background: {p.surface}; border: 1px solid {p.control}; border-radius: {x(12)}px; }}
#sep {{ background: {p.border}; }}

QTabBar {{ background: transparent; border: none; }}
QTabBar::tab {{ background: transparent; color: {p.muted}; border: 2px solid transparent; border-bottom: none;
    border-top-left-radius: {x(9)}px; border-top-right-radius: {x(9)}px;
    padding: {x(7)}px {x(10)}px; min-width: {x(90)}px; max-width: {x(230)}px; }}
QTabBar::tab:selected {{ background: {p.surface}; color: {p.text}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ color: {p.text}; }}
QTabBar:focus {{ }}
QTabBar::tab:selected:focus {{ border-color: {p.focus}; }}
QTabBar::close-button {{ image: url("{icons}/x-{"dark" if p.dark else "light"}.svg"); }}

QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTreeWidget, QListView {{
    background: {p.raised}; border: 2px solid {p.control}; border-radius: {x(8)}px; padding: {x(5)}px {x(8)}px;
    selection-background-color: {p.fill}; selection-color: {p.on_fill}; }}
QListWidget, QTreeWidget, QListView {{ border-color: {p.border}; }}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QListWidget:focus, QTreeWidget:focus, QListView:focus {{ border-color: {p.focus}; }}
QComboBox::drop-down {{ border: none; width: {x(24)}px; }}
QComboBox::down-arrow {{ image: url("{icons}/chevron-down-{"dark" if p.dark else "light"}.svg");
    width: {x(14)}px; height: {x(14)}px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.control}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; }}
#sidebar QListWidget, #sidebar QTreeWidget, #sidebar QListView {{ background: transparent; border-color: transparent;
    padding: 0; }}
#sidebar QListWidget:focus, #sidebar QTreeWidget:focus, #sidebar QListView:focus {{ border-color: {p.focus}; }}
QListWidget::item, QTreeWidget::item {{ padding: {x(7)}px {x(6)}px; border-radius: {x(6)}px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {hover}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {p.fill}; color: {p.on_fill}; }}
QTreeView::branch {{ background: transparent; }}

QMenu {{ background: {p.surface}; border: 1px solid {p.control}; padding: {x(6)}px; }}
QMenu::item {{ padding: {x(7)}px {x(26)}px {x(7)}px {x(12)}px; border-radius: {x(6)}px; }}
QMenu::item:selected {{ background: {p.fill}; color: {p.on_fill}; }}
QMenu::item:disabled {{ color: {p.muted}; }}
QMenu::icon {{ padding-left: {x(10)}px; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: {x(5)}px; }}

QCheckBox, QRadioButton {{ spacing: {x(8)}px; padding: {x(3)}px; border: 2px solid transparent;
    border-radius: {x(6)}px; }}
QCheckBox:focus, QRadioButton:focus {{ border-color: {p.focus}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: {x(18)}px; height: {x(18)}px;
    border: 2px solid {p.control}; border-radius: {x(5)}px; background: {p.raised}; }}
QRadioButton::indicator {{ border-radius: {x(11)}px; }}
QCheckBox::indicator:checked {{ background: {p.fill}; border-color: {p.fill};
    image: url("{icons}/check-{"light" if p.dark else "dark"}.svg"); }}
QRadioButton::indicator:checked {{ background: {p.fill}; border: {x(5)}px solid {p.raised};
    width: {x(12)}px; height: {x(12)}px; }}

QSlider {{ border: 2px solid transparent; border-radius: {x(6)}px; min-height: {x(24)}px; }}
QSlider:focus {{ border-color: {p.focus}; }}
QSlider::groove:horizontal {{ height: {x(4)}px; background: {p.control}; border-radius: {x(2)}px; }}
QSlider::handle:horizontal {{ width: {x(16)}px; margin: -{x(6)}px 0; border-radius: {x(8)}px; background: {p.fill}; }}
QProgressBar {{ background: {p.raised}; border: 1px solid {p.control}; border-radius: {x(6)}px; text-align: center;
    color: {p.text}; min-height: {x(18)}px; }}
QProgressBar::chunk {{ background: {p.ok if not p.dark else "#2f6b45"}; border-radius: {x(5)}px; }}
{"QProgressBar::chunk { background: #a9dcbc; }" if not p.dark else ""}

QScrollBar {{ background: transparent; border: none; }}
QScrollBar:vertical {{ width: {x(13)}px; }} QScrollBar:horizontal {{ height: {x(13)}px; }}
QScrollBar::handle {{ background: {p.control}; border-radius: {x(4)}px; margin: {x(3)}px;
    min-height: {x(36)}px; min-width: {x(36)}px; }}
QScrollBar::handle:hover {{ background: {p.accent}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; width: 0;
    height: 0; }}
QSplitter::handle {{ background: {p.border}; }}
QScrollArea {{ background: transparent; border: none; }}
"""


theme = Theme()


def load_fonts() -> None:
    for name in ("Inter.ttf", "AtkinsonHyperlegibleNext.ttf"):
        QFontDatabase.addApplicationFont(str(ASSETS / name))
