"""Schermata iniziale: apri, cerca uno strumento, riprendi un documento."""
from __future__ import annotations

import datetime
import logging
import os
import unicodedata

import pymupdf
from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .i18n import tr
from .paths import ASSETS
from .theme import theme
from .widgets import IconTile, label

log = logging.getLogger(__name__)
PATH = Qt.ItemDataRole.UserRole


def plain(text: str) -> str:
    """Minuscole senza accenti: «perché» si trova anche scrivendo «perche»."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


class Tool(QPushButton):
    """Strumento con icona, nome e una riga che dice a cosa serve."""

    def __init__(self, icon: str, hue: str, title: str, text: str, words: str = "", role: str = "tile") -> None:
        super().__init__()
        self.setProperty("role", role)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.needle = plain(f"{title} {text} {words}")
        row = QHBoxLayout(self)
        big = role != "tile"
        row.setContentsMargins(*((16, 14, 14, 14) if big else (8, 7, 8, 7)))
        row.setSpacing(14 if big else 11)
        self.icon_name, self.pic = icon, None
        if role == "hero":
            self.pic = QLabel()
            row.addWidget(self.pic)
        else:
            self.tile = IconTile(icon, hue, 44 if big else 36)
            row.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignTop if not big else Qt.AlignmentFlag.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = label(title, "strong", True)
        note = label(text, "small", True)
        col.addWidget(name)
        col.addWidget(note)
        col.addStretch(1)
        row.addLayout(col, 1)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.restyle()

    def restyle(self) -> None:
        if self.pic is not None:
            self.pic.setPixmap(theme.pixmap(self.icon_name, theme.p.on_fill, theme.px(34)))
        else:
            self.tile.restyle()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self.layout().heightForWidth(width)

    def sizeHint(self) -> QSize:
        width = theme.px(220)
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        return QSize(theme.px(150), theme.px(48))


class Grid(QWidget):
    """Griglia che cambia numero di colonne con lo spazio e salta ciò che è nascosto."""

    def __init__(self, items: list[QWidget], width: int, most: int = 4) -> None:
        super().__init__()
        self.items, self.width_, self.most = items, width, most
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        self._state = None

    def arrange(self) -> None:
        shown = [w for w in self.items if not w.property("off")]
        columns = max(1, min(self.most, self.width() // theme.px(self.width_)))
        state = columns, tuple(map(id, shown))
        if state == self._state:
            return
        self._state = state
        for w in self.items:
            self.grid.removeWidget(w)
            w.setVisible(w in shown)
        for k in range(self.most):
            self.grid.setColumnStretch(k, 1 if k < columns else 0)
        for k, w in enumerate(shown):
            self.grid.addWidget(w, k // columns, k % columns)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.arrange()


class Home(QScrollArea):
    openPath = Signal(str)
    command = Signal(str)
    CARDS = (("export_word", "file-type", "convert", tr("Converti in Word"), tr(
            "Con titoli, colonne, tabelle e stile")),
             ("open_ocr", "scan-text", "read", tr("Leggi una scansione"), tr("Riconosce il testo con l'OCR")),
             ("merge", "merge", "pages", tr("Unisci file"), tr("Più PDF e immagini in uno solo")),
             ("sign", "signature", "sign", tr("Firma un documento"), tr("Con il tuo certificato digitale")))
    TOOLS = (
        (tr("Converti ed esporta"), "convert", (
            ("export_word", "file-type", tr("PDF in Word"), tr("Anche PowerPoint, LibreOffice ed EPUB"),
             tr("docx pptx odt ods odp rtf html")),
            ("export_tables", "file-spreadsheet", tr("PDF in Excel"), tr(
                    "Solo le tabelle, pronte da calcolare"), "xlsx"),
            ("export_images", "file-image", tr("PDF in immagini"), tr("PNG o JPEG, una per pagina"), tr("foto jpg")),
            ("office_to_pdf", "arrow-right-left", tr("Da Office a PDF"), tr("Word, Excel, PowerPoint, LibreOffice"),
             tr("docx xlsx pptx odt ods odp csv")),
            ("images_to_pdf", "images", tr("Da immagini a PDF"), tr("Foto e scansioni in un documento"), tr("jpg png")),
            ("save_images", "download", tr("Estrai le foto"), tr("Salva le immagini del documento"), ""),
            ("compress", "gauge", tr("Riduci il peso"), tr("Per inviarlo per email o PEC"), tr("comprimi leggero")),
            ("pdfa", "archive", "PDF/A", tr("Il formato per la conservazione"), "archivio"),
            ("gray", "blend", tr("Scala di grigi"), tr("Per stampare senza colore"), tr("bianco nero toner")),
            ("batch", "files", tr("Molti file insieme"), tr("La stessa operazione su un gruppo"),
             tr("lotto serie cartella")))),
        (tr("Compila e firma"), "sign", (
            ("seal", "pen-line", tr("Firma a mano"), tr("Scritta, disegnata o da una foto"), tr("autografa sigla")),
            ("auto_fields", "wand-sparkles", tr("Modulo compilabile"), tr("Trova da solo righe e caselle"), "campi"),
            ("find_folder", "folder-search", tr("Cerca in una cartella"), tr("Dentro tutti i PDF insieme"),
             tr("trova parole")),
            ("measure_scale", "ruler-dimension-line", tr("Misura un disegno"), tr("Distanze e superfici in scala"),
             tr("pianta planimetria")))),
        (tr("Pagine"), "pages", (
            ("split", "scissors", tr("Dividi"), tr("Per pagine, segnalibri o peso"), "separa"),
            ("numbers", "hash", tr("Numera le pagine"), tr("Con intestazione e piè di pagina"), "testata"),
            ("watermark", "droplets", tr("Filigrana"), tr("Una scritta su ogni pagina"), "bozza"),
            ("overlay", "layers", tr("Carta intestata"), tr("Sovrappone un PDF a un altro"), "sfondo"),
            ("booklet", "book-open", tr("Opuscolo"), tr("Da piegare e pinzare"), "libretto"),
            ("poster", "maximize", tr("Poster"), tr("Una pagina su più fogli"), ""),
            ("layout", "grid-2x2", tr("Più pagine per foglio"), tr("Per risparmiare carta"), "2 4 affiancate"),
            ("deskew", "scan-line", tr("Raddrizza scansioni"), tr("Mette in piano le pagine storte"), "storto"))),
        (tr("Proteggi e verifica"), "protect", (
            ("verify", "badge-check", tr("Controlla le firme"), tr("Chi ha firmato, e se è ancora valido"),
             "verifica p7m"),
            ("protect", "lock", tr("Password"), tr("Cifra il file con AES a 256 bit"), "proteggi"),
            ("scrub", "shield", tr("Togli i dati nascosti"), tr("Autore, script, allegati, miniature"),
             tr("metadati privacy")),
            ("compare", "git-compare", tr("Confronta versioni"), tr("Mostra che cosa è cambiato"), "differenze"),
            ("a11y", "accessibility", tr("Accessibilità"), tr("Controlla se tutti possono leggerlo"),
             tr("screen reader")))),
    )

    def __init__(self, settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWidgetResizable(True)
        self.setAcceptDrops(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget(objectName="root")
        self.setWidget(page)
        outer = QHBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)
        col = QVBoxLayout()
        outer.addLayout(col, 9)
        outer.addStretch(1)
        col.setContentsMargins(14, 30, 14, 30)
        col.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(16)
        self.logo = QLabel()
        head.addWidget(self.logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label(tr("Cosa facciamo oggi?"), "h1"))
        titles.addWidget(label(tr("Trascina qui un file, oppure scegli da dove cominciare. Resta tutto sul tuo "
                                  "computer."),
                               "muted", True))
        head.addLayout(titles, 1)
        col.addLayout(head)
        col.addSpacing(6)

        self.find = QLineEdit(objectName="search", placeholderText=tr("Cerca uno strumento: Word, unire, firma…"))
        self.find.setAccessibleName(tr("Cerca uno strumento"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._filter)
        self.find.returnPressed.connect(self._first)
        col.addWidget(self.find)
        col.addSpacing(4)

        hero = Tool("folder-open", "read", tr("Apri un documento"), tr("PDF, immagini, EPUB, XPS, file firmati .p7m"),
                    role="hero")
        self.cards = [hero]
        hero.clicked.connect(lambda: self.command.emit("open"))
        for name, icon, hue, title, text in self.CARDS:
            b = Tool(icon, hue, title, text, role="card")
            b.clicked.connect(lambda _=False, n=name: self.command.emit(n))
            self.cards.append(b)
        self.card_grid = Grid(self.cards, 208, 5)
        col.addWidget(self.card_grid)

        self.recent_box = QWidget()
        recents = QVBoxLayout(self.recent_box)
        recents.setContentsMargins(0, 12, 0, 0)
        recents.addWidget(label(tr("Riprendi da dove eri"), "h2"))
        self.recent = QListWidget(objectName="recent")
        self.recent.setAccessibleName(tr("File recenti"))
        self.recent.setViewMode(QListView.ViewMode.IconMode)
        self.recent.setFlow(QListView.Flow.LeftToRight)
        self.recent.setWrapping(False)
        self.recent.setMovement(QListView.Movement.Static)
        self.recent.setWordWrap(True)
        self.recent.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.recent.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._menu)
        self.recent.itemActivated.connect(self._open)
        self.recent.itemClicked.connect(self._open)
        self.empty = label(tr("I documenti che apri compariranno qui."), "muted", True)
        recents.addWidget(self.empty)
        recents.addWidget(self.recent)
        col.addWidget(self.recent_box)

        self.sections = []
        for title, hue, items in self.TOOLS:
            box = QWidget()
            column = QVBoxLayout(box)
            column.setContentsMargins(0, 14, 0, 0)
            column.addWidget(label(title, "h2"))
            tools = []
            for name, icon, text, note, words in items:
                b = Tool(icon, hue, text, note, f"{words} {title}")
                b.clicked.connect(lambda _=False, n=name: self.command.emit(n))
                tools.append(b)
            grid = Grid(tools, 250, 4)
            column.addWidget(grid)
            col.addWidget(box)
            self.sections.append((box, grid, tools))
        self.nothing = label(tr("Nessuno strumento con questo nome. Prova con una parola più semplice, oppure premi "
                             "Ctrl+K dentro un documento per cercare fra tutti i comandi."), "muted", True)
        self.nothing.hide()
        col.addWidget(self.nothing)
        col.addStretch(1)
        self._thumbs: dict[tuple, QIcon] = {}
        self._queue: list[QListWidgetItem] = []
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._thumb)
        settings.changed.connect(lambda k: k == "recents" and self.refresh())
        self.refresh()

    # ------------------------------------------------------------ ricerca degli strumenti
    def _filter(self, text: str) -> None:
        words = plain(text).split()
        found = 0
        for box, grid, tools in self.sections:
            for t in tools:
                t.setProperty("off", not all(w in t.needle for w in words))
            here = [t for t in tools if not t.property("off")]
            found += len(here)
            box.setVisible(bool(here))
            grid.arrange()
        for w in (self.card_grid, self.recent_box):
            w.setVisible(not words)
        self.nothing.setVisible(not found)
        self.find.setAccessibleDescription(tr("{0} strumenti trovati").format(found) if words else "")

    def _first(self) -> None:
        first = next((t for _, _, tools in self.sections for t in tools if not t.property("off")), None)
        if first and self.find.text().strip():
            first.click()

    # ------------------------------------------------------------ documenti recenti
    def refresh(self) -> None:
        for w in self.findChildren(Tool):
            w.restyle()
        self.logo.setPixmap(QIcon(str(ASSETS / "pergamena.svg")).pixmap(theme.px(56), theme.px(56)))
        for grid in [self.card_grid, *(g for _, g, _ in self.sections)]:
            grid._state = None
            grid.arrange()
        self.recent.clear()
        self._queue.clear()
        self.recent.setIconSize(QSize(theme.px(112), theme.px(140)))
        cell = QSize(theme.px(148), theme.px(196))
        for path in self.settings.recents():
            if not os.path.isfile(path):
                continue
            changed = os.path.getmtime(path)
            when = datetime.datetime.fromtimestamp(changed).strftime("%d/%m/%Y")
            folder = os.path.dirname(path).replace(os.path.expanduser("~"), "~", 1)
            name = os.path.basename(path)
            short = name if len(name) < 34 else f"{name[:18]}…{name[-13:]}"
            item = QListWidgetItem(self._paper(None), f"{short}\n{when}")
            item.setData(PATH, path)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, tr("{0}, in {1}, modificato il {2}").format(name, folder,
                                                                                                         when))
            item.setToolTip(tr("{0}\nModificato il {1}").format(path, when))
            item.setSizeHint(cell)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.recent.addItem(item)
            self._queue.append(item)
        has = self.recent.count() > 0
        self.recent.setFixedHeight(cell.height() + theme.px(20))
        self.recent.setVisible(has)
        self.empty.setVisible(not has)
        self._timer.start()

    def _thumb(self) -> None:
        """Una copertina alla volta, senza far aspettare la finestra. Restano solo in memoria."""
        if not self._queue:
            return
        item = self._queue.pop(0)
        path = item.data(PATH)
        try:
            key = path, os.path.getmtime(path), theme.key, theme.scale
            if key not in self._thumbs:
                img = None
                if os.path.getsize(path) < 60_000_000:
                    with pymupdf.open(path) as doc:
                        if not doc.needs_pass:
                            r = doc[0].rect
                            k = 2 * min(theme.px(108) / r.width, theme.px(134) / r.height)
                            pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(k, k), alpha=False)
                            img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                                         QImage.Format.Format_RGB888).copy()
                self._thumbs[key] = self._paper(img)
            item.setIcon(self._thumbs[key])
        except Exception:       # file rovinato o non PDF: resta il foglio generico
            log.debug("copertina non disponibile", exc_info=True)
        self._timer.start()

    def _paper(self, img: QImage | None) -> QIcon:
        w, h = theme.px(112) * 2, theme.px(140) * 2
        pix = QPixmap(w, h)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = QSize(img.width(), img.height()) if img else QSize(round(h * .68), h - 12)
        size.scale(w - 8, h - 12, Qt.AspectRatioMode.KeepAspectRatio)
        box = QRectF((w - size.width()) / 2, h - 6 - size.height(), size.width(), size.height())
        p.setPen(Qt.PenStyle.NoPen)
        for k in (3, 2, 1):
            p.setBrush(QColor(0, 0, 0, 14))
            p.drawRoundedRect(box.adjusted(-k, -k + 2, k, k + 2), 5, 5)
        if img:
            p.drawImage(box, img)
        else:
            p.setBrush(QColor(theme.p.raised))
            p.drawRect(box)
            side = theme.px(34) * 2
            p.drawPixmap(round(box.center().x() - side / 2), round(box.center().y() - side / 2),
                         theme.pixmap("file-text", theme.p.accent, side))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.p.control), 1.5))
        p.drawRect(box)
        p.end()
        icon = QIcon(pix)
        icon.addPixmap(pix, QIcon.Mode.Selected)
        return icon

    def _open(self, item: QListWidgetItem) -> None:
        self.openPath.emit(item.data(PATH))

    def _menu(self, pos) -> None:
        item = self.recent.itemAt(pos)
        if item is None:
            return
        path = item.data(PATH)
        menu = QMenu(self)
        menu.addAction(tr("Apri"), lambda: self.openPath.emit(path))
        menu.addAction(tr("Togli da questo elenco"), lambda: self.settings.remove_recent(path))
        menu.addAction(tr("Svuota l'elenco"), self.settings.clear_recents)
        menu.exec(self.recent.mapToGlobal(pos))

    # ------------------------------------------------------------ trascinamento
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:
        e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.openPath.emit(u.toLocalFile())
