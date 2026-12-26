"""Schermata iniziale."""
from __future__ import annotations

import datetime
import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .theme import theme
from .widgets import FlowLayout, button, label


class Card(QPushButton):
    """Azione grande con icona, titolo e spiegazione."""

    def __init__(self, icon: str, title: str, text: str) -> None:
        super().__init__()
        self.setProperty("role", "card")
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.icon_name, self.pic = icon, QLabel()
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 16, 14, 16)
        row.setSpacing(14)
        row.addWidget(self.pic)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(label(title, "strong", True))
        col.addWidget(label(text, "small", True))
        row.addLayout(col, 1)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.restyle()

    def restyle(self) -> None:
        self.pic.setPixmap(theme.pixmap(self.icon_name, theme.p.accent, theme.px(30)))
        self.setMinimumHeight(theme.px(88))

    def sizeHint(self) -> QSize:
        return QSize(theme.px(230), max(theme.px(88), self.layout().sizeHint().height()))


class Home(QScrollArea):
    openPath = Signal(str)
    command = Signal(str)
    CARDS = (("open", "folder-open", "Apri un documento", "PDF, immagini, EPUB, XPS"),
             ("merge", "merge", "Unisci file", "Più PDF e immagini in uno solo"),
             ("images_to_pdf", "file-image", "Immagini in PDF", "Foto e scansioni in un documento"),
             ("open_ocr", "scan-text", "Leggi una scansione", "Riconosce il testo con l'OCR"))
    TOOLS = (
        ("Converti", (("office_to_pdf", "file-type", "Da Word o Excel a PDF"),
                      ("export_word", "file-text", "PDF in Word"),
                      ("export_tables", "file-spreadsheet", "PDF in Excel"), ("export_images", "file-image",
                                                                              "PDF in immagini"),
                      ("save_images", "images", "Estrai foto"), ("pdfa", "archive", "PDF/A"),
                      ("gray", "blend", "Scala di grigi"), ("compress", "gauge", "Riduci peso"))),
        ("Organizza", (("split", "scissors", "Dividi"), ("numbers", "hash", "Numera pagine"),
                       ("watermark", "droplets", "Filigrana"), ("overlay", "layers", "Carta intestata"),
                       ("booklet", "book-open", "Opuscolo"), ("poster", "maximize", "Poster"),
                       ("layout", "grid-2x2", "Più pagine per foglio"),
                       ("deskew", "scan-line", "Raddrizza scansioni"))),
        ("Proteggi e controlla", (("compare", "git-compare", "Confronta versioni"), ("sign", "signature", "Firma"),
                                  ("verify", "badge-check", "Controlla firme"), ("protect", "lock", "Password"),
                                  ("scrub", "shield", "Togli dati nascosti"),
                                  ("a11y", "accessibility", "Accessibilità"))),
    )

    def __init__(self, settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWidgetResizable(True)
        self.setAcceptDrops(True)
        page = QWidget(objectName="root")
        self.setWidget(page)
        outer = QHBoxLayout(page)
        outer.addStretch(1)
        col = QVBoxLayout()
        outer.addLayout(col, 6)
        outer.addStretch(1)
        col.setContentsMargins(12, 34, 12, 24)
        col.setSpacing(12)
        col.addWidget(label("Cosa leggiamo oggi?", "h1"))
        col.addWidget(label("Trascina qui un file, oppure scegli da dove cominciare.", "muted", True))
        self.cards = QGridLayout()
        self.cards.setSpacing(12)
        self.card_widgets = []
        for name, icon, title, text in self.CARDS:
            b = Card(icon, title, text)
            b.clicked.connect(lambda _=False, n=name: self.command.emit(n))
            self.card_widgets.append(b)
        col.addSpacing(8)
        col.addLayout(self.cards)
        col.addSpacing(14)
        self.recent_title = label("File recenti", "h2")
        col.addWidget(self.recent_title)
        self.recent = QListWidget()
        self.recent.setAccessibleName("File recenti")
        self.recent.itemActivated.connect(lambda it: self.openPath.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.recent.itemClicked.connect(lambda it: self.openPath.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.empty = label("I documenti che apri compariranno qui.", "muted", True)
        col.addWidget(self.empty)
        col.addWidget(self.recent)
        col.addSpacing(14)
        col.addWidget(label("Tutti gli strumenti", "h2"))
        col.addWidget(label("Scegli cosa fare: ti chiedo il file subito dopo. Lavora tutto sul tuo computer.", "muted",
                            True))
        for title, items in self.TOOLS:
            col.addWidget(label(title, "strong"))
            box = QWidget()
            policy = box.sizePolicy()
            policy.setHeightForWidth(True)
            box.setSizePolicy(policy)
            flow = FlowLayout(box, gap=8, margins=(0, 0, 0, 6))
            for name, icon, text in items:
                flow.addWidget(button(text, icon=icon, slot=lambda n=name: self.command.emit(n)))
            col.addWidget(box)
        settings.changed.connect(lambda k: k == "recents" and self.refresh())
        self._columns = 0
        self._arrange()
        self.refresh()

    def _arrange(self) -> None:
        columns = 4 if self.width() > theme.px(1120) else 2 if self.width() > theme.px(560) else 1
        if columns == self._columns:
            return
        self._columns = columns
        for k, b in enumerate(self.card_widgets):
            self.cards.addWidget(b, k // columns, k % columns)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._arrange()

    def refresh(self) -> None:
        for card in self.card_widgets:
            card.restyle()
        self.recent.clear()
        for path in self.settings.recents():
            if not os.path.isfile(path):
                continue
            when = datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%d/%m/%Y")
            folder = os.path.dirname(path).replace(os.path.expanduser("~"), "~", 1)
            item = QListWidgetItem(theme.icon("file-text", theme.p.accent),
                                   f"{os.path.basename(path)}\n{folder}, modificato il {when}")
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            self.recent.addItem(item)
        has = self.recent.count() > 0
        if has:
            row = max(self.recent.sizeHintForRow(0), theme.px(44))
            self.recent.setFixedHeight(row * min(5, self.recent.count()) + theme.px(20))
        self.recent.setVisible(has)
        self.empty.setVisible(not has)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:
        e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.openPath.emit(u.toLocalFile())
