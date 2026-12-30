"""Finestre di dialogo."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pymupdf
from PySide6.QtCore import QEvent, QSize, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, CHANGELOG, __version__, i18n, ocr
from .engine import CALCS, PdfError, parse_ranges
from .export import OPEN
from .i18n import tr
from .panels import SignaturesPanel
from .paths import log_file
from .theme import theme
from .tools import LAYOUTS, OFFICE, PAPERS
from .widgets import ColorButton, IconTile, button, label

PDF_FILTER = tr("PDF (*.pdf);;Tutti i file (*)")
OFFICE_FILTER = tr("Documenti da ufficio ({0})").format(' '.join('*' + e for e in OFFICE))
OPEN_FILTER = (tr("Documenti (*.pdf *.xps *.epub *.mobi *.fb2 *.cbz *.svg *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp "
               "*.p7m *.p7s *.xml *.txt *.md);;"
               "PDF (*.pdf);;Tutti i file (*)"))
ANY_FILTER = OPEN_FILTER.replace(" *.md)", f" *.md {' '.join('*' + e for e in OFFICE)})", 1)
IMAGE_FILTER = tr("Immagini (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.gif)")


def ask(parent, title: str, text: str, yes: str, *, danger: bool = False, no: str = tr("Annulla")) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(title)
    box.setInformativeText(text)
    box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
    ok = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton(no, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel if danger else ok)
    box.setEscapeButton(cancel)
    box.exec()
    return box.buttonRole(box.clickedButton()) == QMessageBox.ButtonRole.AcceptRole


def tell(parent, title: str, text: str, icon=QMessageBox.Icon.Information) -> None:
    box = QMessageBox(icon, title, title, parent=parent)
    box.setInformativeText(text)
    box.addButton(tr("Ho capito"), QMessageBox.ButtonRole.AcceptRole)
    box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    box.exec()


class _Body(QScrollArea):
    """Il contenuto di una finestra: alto quanto serve, e scorre se lo schermo è basso o il testo ingrandito."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWidget(QWidget())

    def sizeHint(self) -> QSize:
        inner = self.widget()
        width = max(inner.sizeHint().width(), self.window().minimumWidth())
        layout = inner.layout()
        height = layout.heightForWidth(width) if layout.hasHeightForWidth() else inner.sizeHint().height()
        most = self.screen().availableGeometry().height() * 8 // 10
        return QSize(width, min(height, most))

    def minimumSizeHint(self) -> QSize:
        return QSize(self.widget().minimumSizeHint().width(), min(self.sizeHint().height(), theme.px(160)))


class FormDialog(QDialog):
    """Base: icona, titolo, spiegazione, campi, errore in linea, pulsanti con verbi chiari."""
    ICON = ("settings", "read")

    def __init__(self, parent, title: str, intro: str = "", ok: str = tr("Applica"), width: int = 460) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(theme.px(width))
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        self.body = body = _Body()
        self.outer = QVBoxLayout(body.widget())
        self.outer.setContentsMargins(24, 22, 24, 20)
        self.outer.setSpacing(12)
        whole.addWidget(body, 1)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(IconTile(*self.ICON, 42), 0, Qt.AlignmentFlag.AlignTop)
        titles = QVBoxLayout()
        titles.setSpacing(3)
        titles.addWidget(label(title, "h2", True))
        if intro:
            titles.addWidget(label(intro, "muted", True))
        titles.addStretch(1)
        head.addLayout(titles, 1)
        self.outer.addLayout(head)
        self.outer.addSpacing(4)
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.outer.addLayout(self.form)
        self.error = label("", "bad", True)
        self.error.hide()
        self.outer.addWidget(self.error)
        foot = QFrame(objectName="dialogfoot")
        self.buttons = QHBoxLayout(foot)
        self.buttons.setContentsMargins(24, 12, 24, 12)
        self.buttons.addStretch(1)
        self.cancel = button(tr("Annulla"), slot=self.reject)
        self.ok = button(ok, "primary", slot=self._submit)
        self.ok.setDefault(True)
        self.buttons.addWidget(self.cancel)
        self.buttons.addWidget(self.ok)
        whole.addWidget(foot)

    def showEvent(self, e) -> None:
        """Si parte dal primo campo, e i pulsanti in fondo vengono per ultimi anche con Tab."""
        super().showEvent(e)
        fields = [w for w in self.body.widget().findChildren(QWidget)
                  if w.focusPolicy() & Qt.FocusPolicy.TabFocus and w.isVisible() and w.isEnabled()]
        chain = [*fields, *(b for b in (self.cancel, self.ok) if b.isVisible())]
        for a, b in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(a, b)
        if fields and self.focusWidget() not in fields:
            fields[0].setFocus(Qt.FocusReason.OtherFocusReason)

    def row(self, title: str, w: QWidget, tip: str = "") -> QWidget:
        lab = label(title)
        lab.setBuddy(w)
        w.setAccessibleName(title)
        if tip:
            w.setToolTip(tip)
        self.form.addRow(lab, w)
        return w

    def note(self, text: str) -> None:
        self.form.addRow(label(text, "small", True))

    def check(self) -> None:
        """Le sottoclassi sollevano PdfError se qualcosa non va."""

    def _submit(self) -> None:
        try:
            self.check()
        except PdfError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()


class PagesField(QWidget):
    """Quali pagine: dalla prima all'ultima se non tocchi nulla, due caselle per un tratto, un elenco per il resto."""

    def __init__(self, count: int, default: str = "") -> None:
        super().__init__()
        self.count = max(1, count)
        self.first, self.last = QSpinBox(), QSpinBox()
        for box, value, name in ((self.first, 1, tr("Dalla pagina")), (self.last, self.count, tr("Alla pagina"))):
            box.setRange(1, self.count)
            box.setValue(value)
            box.setAccessibleName(name)
            box.setToolTip(name)
        self.first.valueChanged.connect(lambda v: self.last.setValue(max(v, self.last.value())))
        self.last.valueChanged.connect(lambda v: self.first.setValue(min(v, self.first.value())))
        self.list = QLineEdit()
        self.list.setPlaceholderText(tr("Oppure un elenco: 1-3, 5, 8-"))
        self.list.setAccessibleName(tr("Elenco di pagine, al posto delle due caselle"))
        self.list.setToolTip(tr("Per pagine sparse scrivi un elenco, per esempio 1-3, 5, 8-. Se resta vuoto valgono "
                                "le due caselle, che all'inizio prendono tutto il documento."))
        self.list.textChanged.connect(self._dim)
        self.unset = False
        for signal in (self.first.valueChanged, self.last.valueChanged, self.list.textEdited,
                       self.first.editingFinished, self.last.editingFinished):
            signal.connect(lambda *_: setattr(self, "unset", False))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(label(tr("da")))
        row.addWidget(self.first)
        row.addWidget(label(tr("a")))
        row.addWidget(self.last)
        row.addWidget(self.list, 1)
        self.setFocusProxy(self.first)
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", default)
        if m and 1 <= int(m[1]) <= int(m[2] or m[1]) <= self.count:
            self.last.setValue(int(m[2] or m[1]))
            self.first.setValue(int(m[1]))
        else:
            self.list.setText(default)

    def _dim(self) -> None:
        for box in (self.first, self.last):
            box.setEnabled(not self.list.text().strip())

    def text(self) -> str:
        if self.unset:
            return ""
        return self.list.text().strip() or f"{self.first.value()}-{self.last.value()}"

    def setText(self, text: str) -> None:
        self.list.setText(text)

    def clear(self) -> None:
        """Nessuna scelta: serve dove prendere tutto sarebbe un danno, e finché non si tocca nulla il testo è vuoto."""
        self.list.clear()
        self.unset = True


def pages_field(count: int, default: str = "") -> PagesField:
    return PagesField(count, default)


class TextDialog(FormDialog):
    """Una riga o più righe di testo."""
    ICON = ("text-cursor-input", "edit")

    def __init__(self, parent, title: str, field: str, value: str = "", *, multi: bool = False,
                 ok: str = tr("Salva"), intro: str = "", required: bool = True, password: bool = False) -> None:
        super().__init__(parent, title, intro, ok)
        self.required = required
        self.edit = QPlainTextEdit(value) if multi else QLineEdit(value)
        if password:
            self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        if multi:
            self.edit.setTabChangesFocus(True)
            self.edit.setMinimumHeight(theme.px(120))
        self.row(field, self.edit)
        self.edit.setFocus()

    def value(self) -> str:
        return self.edit.toPlainText() if isinstance(self.edit, QPlainTextEdit) else self.edit.text()

    def check(self) -> None:
        if self.required and not self.value().strip():
            raise PdfError(tr("Scrivi qualcosa prima di continuare."))

    @classmethod
    def get(cls, *args, **kw) -> str | None:
        d = cls(*args, **kw)
        return d.value() if d.exec() else None


class ObjectStyleDialog(FormDialog):
    """Colore e spessore dei tracciati scelti: si cambia solo ciò che è spuntato."""
    ICON = ("palette", "edit")

    def __init__(self, parent, filled: int, stroked: int) -> None:
        super().__init__(parent, tr("Aspetto degli oggetti"),
                         tr("Vale per i tracciati scelti: linee, riquadri, forme. Le immagini restano come sono."),
                         tr("Applica"))
        self.fill_on = QCheckBox(tr("Cambia il riempimento"))
        self.fill = ColorButton("#1c5fd1", tr("Colore di riempimento"))
        self.stroke_on = QCheckBox(tr("Cambia il colore del contorno"))
        self.stroke = ColorButton("#000000", tr("Colore del contorno"))
        self.width_on = QCheckBox(tr("Cambia lo spessore del contorno"))
        self.width = QDoubleSpinBox()
        self.width.setRange(0.1, 50)
        self.width.setSingleStep(0.25)
        self.width.setValue(1)
        self.width.setSuffix(" pt")
        self.width.setAccessibleName(tr("Spessore del contorno in punti"))
        for box, field, some in ((self.fill_on, self.fill, filled), (self.stroke_on, self.stroke, stroked),
                                 (self.width_on, self.width, stroked)):
            field.setAccessibleName(field.accessibleName() or box.text())
            field.setEnabled(False)
            box.toggled.connect(field.setEnabled)
            box.setEnabled(bool(some))
            self.form.addRow(box, field)
        if not filled:
            self.fill_on.setToolTip(tr("Nessuno degli oggetti scelti ha un riempimento."))
        if not stroked:
            for box in (self.stroke_on, self.width_on):
                box.setToolTip(tr("Nessuno degli oggetti scelti ha un contorno."))

    def check(self) -> None:
        if not (self.fill_on.isChecked() or self.stroke_on.isChecked() or self.width_on.isChecked()):
            raise PdfError(tr("Spunta almeno una cosa da cambiare."))

    def values(self) -> dict:
        def rgb(value: str) -> tuple:
            return tuple(int(value[k:k + 2], 16) / 255 for k in (1, 3, 5))
        out = {}
        if self.fill_on.isChecked():
            out["fill"] = rgb(self.fill.color)
        if self.stroke_on.isChecked():
            out["stroke"] = rgb(self.stroke.color)
        if self.width_on.isChecked():
            out["width"] = self.width.value()
        return out


class ProtectDialog(FormDialog):
    ICON = ("lock", "protect")

    def __init__(self, parent) -> None:
        super().__init__(parent, tr("Proteggi con password"), tr("Il file sarà cifrato con AES a 256 bit al prossimo "
                         "salvataggio. Se perdi la password, nessuno può recuperare il contenuto."),
                         tr("Imposta protezione"))
        self.user = self.row(tr("Password per aprire"), self._pw())
        self.again = self.row(tr("Ripeti la password"), self._pw())
        self.owner = self.row(tr("Password del proprietario"), self._pw(),
                              tr("Serve per cambiare i permessi. Se la lasci vuota ne viene creata una casuale."))
        self.form.addRow(button(tr("Crea una password sicura"), icon="key-round", slot=self._generate))
        self.printing = QCheckBox(tr("Consenti la stampa"))
        self.copying = QCheckBox(tr("Consenti di copiare il testo"))
        self.editing = QCheckBox(tr("Consenti modifiche e commenti"))
        for w in (self.printing, self.copying, self.editing):
            w.setChecked(True)
            self.form.addRow(w)
        self.note(tr("I permessi sono un'indicazione che i programmi corretti rispettano, non una barriera tecnica. "
                  "Gli screen reader possono sempre leggere il testo."))

    @staticmethod
    def _pw() -> QLineEdit:
        w = QLineEdit()
        w.setEchoMode(QLineEdit.EchoMode.Password)
        return w

    def _generate(self) -> None:
        import secrets
        letters = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"   # niente simboli che si confondono
        text = "-".join("".join(secrets.choice(letters) for _ in range(5)) for _ in range(4))
        for w in (self.user, self.again):
            w.setEchoMode(QLineEdit.EchoMode.Normal)
            w.setText(text)
        self.user.setFocus()
        self.user.selectAll()

    def check(self) -> None:
        if self.user.text() != self.again.text():
            raise PdfError(tr("Le due password per aprire non coincidono."))
        limited = not all(w.isChecked() for w in (self.printing, self.copying, self.editing))
        if not self.user.text() and not limited and not self.owner.text():
            raise PdfError(tr("Scegli una password, oppure limita almeno un permesso."))
        if self.owner.text() and self.owner.text() == self.user.text():
            raise PdfError(tr("La password del proprietario deve essere diversa da quella per aprire."))

    def values(self) -> tuple[str, str, int]:
        import secrets
        perm = pymupdf.PDF_PERM_ACCESSIBILITY
        if self.printing.isChecked():
            perm |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
        if self.copying.isChecked():
            perm |= pymupdf.PDF_PERM_COPY
        if self.editing.isChecked():
            perm |= (pymupdf.PDF_PERM_MODIFY | pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM
                     | pymupdf.PDF_PERM_ASSEMBLE)
        return self.user.text(), self.owner.text() or secrets.token_urlsafe(24), int(perm)


class FilePick(QWidget):
    def __init__(self, title: str, filters: str) -> None:
        super().__init__()
        self.title, self.filters = title, filters
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setAccessibleName(title)
        row.addWidget(self.edit, 1)
        row.addWidget(button(tr("Sfoglia…"), slot=self._browse))
        self.setFocusProxy(self.edit)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self.title, str(Path.home()), self.filters)
        if path:
            self.edit.setText(path)


class ConvertDialog(FormDialog):
    """Da PDF a documento modificabile: formato, pagine e, per le scansioni, la lettura del testo."""
    ICON = ("file-type", "convert")
    KINDS = (
        ("docx", tr("Word (.docx)"), tr("Stessi caratteri, colori, tabelle, colonne e margini, tutto modificabile. Si "
                                        "apre "
                                 "anche con LibreOffice, Google Documenti e Pages.")),
        ("xlsx", tr("Excel (.xlsx)"), tr("Solo le tabelle, una per foglio, con bordi, colori, celle unite e numeri "
                                         "veri.")),
        ("pptx", tr("PowerPoint (.pptx)"), tr("Una diapositiva per pagina: testo, tabelle e immagini al loro posto, "
                                       "tutto modificabile.")),
        ("odt", tr("LibreOffice Writer (.odt)"), tr("Come Word, nel formato aperto OpenDocument.")),
        ("ods", tr("LibreOffice Calc (.ods)"), tr("Come Excel, nel formato aperto OpenDocument.")),
        ("odp", tr("LibreOffice Impress (.odp)"), tr("Come PowerPoint, nel formato aperto OpenDocument.")),
        ("epub", tr("Libro elettronico (.epub)"), tr("Per lettori di ebook: il testo si adatta allo schermo e c'è "
                                                     "l'indice.")),
        ("html", tr("Pagina web (.html)"), tr("Un solo file, immagini comprese, che si adatta allo schermo.")),
        ("md", tr("Markdown (.md)"), tr("Titoli, elenchi e tabelle in testo semplice, senza immagini né colori.")),
        ("rtf", tr("Rich Text (.rtf)"), tr("Per programmi vecchi o molto semplici.")),
        ("doc", tr("Word 97-2003 (.doc)"), tr("Solo se chi lo riceve ha un Word molto vecchio.")),
        ("xls", tr("Excel 97-2003 (.xls)"), tr("Solo se chi lo riceve ha un Excel molto vecchio.")),
        ("ppt", tr("PowerPoint 97-2003 (.ppt)"), tr("Solo se chi lo riceve ha un PowerPoint molto vecchio.")),
    )

    STYLES = (
        ("auto", tr("Scelta automatica"), tr("Pergamena guarda le pagine: testo che scorre per lettere e relazioni, "
                                      "posizione fissa per manuali, cataloghi e volantini.")),
        ("fixed", tr("Fedele: ogni riquadro al suo posto"), tr("La pagina resta identica, con il testo in caselle. Si "
                                                        "corregge e si riscrive tutto, ma il testo non scorre da una "
                                                        "casella all'altra né da una pagina alla successiva.")),
        ("flow", tr("Scorrevole: testo continuo"), tr("Il testo scorre come in un documento scritto a mano: comodo per "
                                               "riscrivere e aggiungere. Le pagine molto disegnate cambiano aspetto.")),
    )
    TEXTS = ("docx", "odt", "rtf", "doc")       # i formati in cui l'impaginazione si può scegliere
    PAGED = (*TEXTS, "pptx", "odp", "ppt")      # i formati che hanno una pagina con una misura

    def __init__(self, parent, count: int, scans: int, kind: str, langs: str, office: bool,
                 style: str = "auto", other_paper: bool = False, a4: bool = False) -> None:
        super().__init__(parent, tr("Converti in documento modificabile"), tr(
                "Il PDF resta com'è: si crea un file nuovo."),
                         tr("Converti"), 520)
        self.count, self.office = count, office
        self.kind = QComboBox()
        for code, name, _ in self.KINDS:
            self.kind.addItem(name, code)
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)))
        self.row(tr("Formato"), self.kind)
        self.about = label("", "small", True)
        self.form.addRow("", self.about)
        self.kind.currentIndexChanged.connect(self._explain)
        self.style = QComboBox()
        for code, name, _ in self.STYLES:
            self.style.addItem(name, code)
        self.style.setCurrentIndex(max(0, self.style.findData(style)))
        self.row(tr("Impaginazione"), self.style)
        self.how = label("", "small", True)
        self.form.addRow("", self.how)
        self.style.currentIndexChanged.connect(self._explain)
        self.pages = pages_field(count, "")
        self.row(tr("Pagine"), self.pages)
        self.a4 = QCheckBox(tr("Adatta le pagine al formato A4"))
        self.a4.setToolTip(tr("Le pagine di un altro formato, per esempio Letter, si rimpiccioliscono o si "
                              "ingrandiscono fino a stare in un A4. Testo e figure cambiano misura insieme."))
        self.a4.setChecked(a4)
        self.a4.setVisible(other_paper)         # se è già tutto A4 non c'è niente da scegliere
        if other_paper:
            self.form.addRow("", self.a4)
        self.read = QCheckBox(tr("Leggi il testo delle scansioni (OCR)"))
        self.langs = QComboBox()
        if scans:
            known = ocr.languages()
            self.read.setChecked(bool(known))
            self.read.setEnabled(bool(known))
            self.form.addRow("", self.read)
            both = "+".join(c for c in ("ita", "eng") if c in known)
            for code in dict.fromkeys([langs, both, *known]):
                if code and all(c in known for c in code.split("+")):
                    self.langs.addItem(" e ".join(ocr.name(c) for c in code.split("+")), code)
            self.row(tr("Lingua"), self.langs)
            self.read.toggled.connect(self.langs.setEnabled)
            what = tr("Una pagina è una fotografia") if scans == 1 else tr("{0} pagine sono fotografie").format(scans)
            self.note(tr("{0}, senza testo: per modificarle va prima letto. Dopo, controlla: la lettura può sbagliare "
                         "qualche lettera.").format(what))
        self._explain()

    def _explain(self) -> None:
        code, _, text = self.KINDS[self.kind.currentIndex()]
        if code in OPEN and not self.office:
            text += tr(" Serve LibreOffice, che qui non è installato.")
        self.about.setText(text)
        free = code in self.TEXTS
        self.style.setEnabled(free)
        self.a4.setEnabled(code in self.PAGED)
        self.how.setText(self.STYLES[self.style.currentIndex()][2] if free else
                         tr("Si sceglie solo per i documenti di testo."))

    def check(self) -> None:
        parse_ranges(self.pages.text(), self.count)
        code = self.kind.currentData()
        if code in OPEN and not self.office:
            raise PdfError(tr("Per questo formato serve LibreOffice. Scegli .{0}: LibreOffice lo "
                              "apre comunque.").format(OPEN[code]))

    def ocr_langs(self) -> str:
        return self.langs.currentData() or "" if self.read.isChecked() else ""

    def layout_style(self) -> str:
        return self.style.currentData() if self.kind.currentData() in self.TEXTS else "auto"

    def paper(self) -> str:
        return "a4" if self.a4.isVisibleTo(self) and self.a4.isEnabled() and self.a4.isChecked() else ""

    def chosen(self) -> list[int]:
        return parse_ranges(self.pages.text(), self.count)


class OcrDialog(FormDialog):
    ICON = ("scan-text", "read")

    def __init__(self, parent, count: int, scans: list[int], langs: str) -> None:
        super().__init__(parent, tr("Riconosci testo (OCR)"), tr("Rende le scansioni ricercabili, copiabili e "
                                                                 "leggibili ad "
                         "alta voce. L'aspetto delle pagine non cambia e tutto resta sul tuo computer."), tr("Avvia"))
        self.count = count
        self.pages = pages_field(count, _compact(scans) if scans else "")
        self.row(tr("Pagine"), self.pages)
        self.note(tr("{0} pagine non hanno testo: le ho già scelte.").format(len(scans)) if scans else
                  tr("Tutte le pagine hanno già del testo: ripetere l'OCR lo raddoppierebbe. "
                  "Indica solo quelle che servono."))
        if not scans:
            self.pages.clear()
        self.chosen_langs = langs.split("+")
        self.boxes: list[tuple[str, QCheckBox]] = []
        self.holder = QWidget()
        self.holder.setAccessibleName(tr("Lingue del documento"))
        self.column = QVBoxLayout(self.holder)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.form.addRow(label(tr("Lingue")), self.holder)
        self._fill()
        if ocr.tesserocr is not None:
            self.form.addRow("", button(tr("Altre lingue…"), icon="download", slot=self._more,
                                        tip=tr("Scarica altre lingue dal progetto Tesseract")))
        elif "ita" not in ocr.languages():
            self.note(tr("Manca l'italiano. ") + ocr.install_hint())

    def _fill(self) -> None:
        for _, box in self.boxes:
            box.deleteLater()
        self.boxes = []
        for code in sorted(ocr.languages(), key=lambda c: (c not in ocr.NAMES, ocr.name(c))):
            box = QCheckBox(ocr.name(code))
            box.setChecked(code in self.chosen_langs)
            self.boxes.append((code, box))
            self.column.addWidget(box)
        if self.boxes and not any(b.isChecked() for _, b in self.boxes):
            self.boxes[0][1].setChecked(True)

    def _more(self) -> None:
        before = set(ocr.languages())
        LanguagesDialog(self).exec()
        self.chosen_langs = [*self.langs().split("+"), *(set(ocr.languages()) - before)]
        self._fill()

    def langs(self) -> str:
        return "+".join(c for c, b in self.boxes if b.isChecked())

    def check(self) -> None:
        if not self.pages.text():
            raise PdfError(tr("Indica le pagine da leggere: qui tutte hanno già del testo."))
        parse_ranges(self.pages.text(), self.count)
        if not self.langs():
            raise PdfError(tr("Scegli almeno una lingua."))

    def chosen(self) -> list[int]:
        return parse_ranges(self.pages.text(), self.count)


class _Download(QThread):
    step = Signal(int, int)

    def __init__(self, code: str, parent) -> None:
        super().__init__(parent)
        self.code, self.error = code, ""

    def run(self) -> None:
        try:
            ocr.download(self.code, self.step.emit, self.isInterruptionRequested)
        except (PdfError, OSError) as exc:
            self.error = str(exc)


class LanguagesDialog(FormDialog):
    """Lingue di Tesseract: si scaricano una alla volta dal sito ufficiale del progetto."""
    ICON = ("globe", "read")

    def __init__(self, parent) -> None:
        super().__init__(parent, tr("Lingue per il riconoscimento"), tr(
                "Italiano e inglese sono già dentro Pergamena. Le "
                         "altre arrivano dal progetto Tesseract su GitHub e vengono controllate prima dell'uso."),
                         tr("Chiudi"), 520)
        self.cancel.hide()
        self.job: _Download | None = None
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.row(tr("Trova una lingua"), self.filter)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Lingue disponibili"))
        self.list.setMinimumHeight(theme.px(260))
        self.form.addRow(self.list)
        self.bar = QProgressBar()
        self.bar.setAccessibleName(tr("Scaricamento"))
        self.bar.hide()
        self.form.addRow(self.bar)
        self.act = button(tr("Scarica"), icon="download", slot=self._act)
        self.form.addRow(self.act)
        self.filter.textChanged.connect(lambda _t: self._fill())
        self.list.currentRowChanged.connect(lambda _r: self._sync())
        self.list.itemDoubleClicked.connect(lambda _i: self._act())
        self._fill()

    def _fill(self, keep: str = "") -> None:
        here = ocr.languages()
        words = self.filter.text().strip().lower()
        self.list.clear()
        for code, (title, size, _) in ocr.CATALOG.items():
            if words in title.lower():
                state = tr("installata") if code in here else i18n.decimal(f"{size / 1e6:.1f} MB")
                item = QListWidgetItem(f"{title}, {state}")
                item.setData(Qt.ItemDataRole.UserRole, code)
                self.list.addItem(item)
                if code == keep:
                    self.list.setCurrentItem(item)
        if self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        self._sync()

    def _code(self) -> str:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else ""

    def _sync(self) -> None:
        have = self._code() in ocr.languages()
        self.act.setText(tr("Interrompi") if self.job else tr("Rimuovi") if have else tr("Scarica"))
        theme.set_icon(self.act, "x" if self.job else "trash-2" if have else "download")
        self.act.setEnabled(bool(self._code()))

    def _act(self) -> None:
        code = self._code()
        self.error.hide()
        if self.job:
            self.job.requestInterruption()
        elif code in ocr.languages():
            ocr.remove(code)
            self._fill(code)
        elif code:
            self.job = _Download(code, self)
            self.bar.setRange(0, 0)
            self.bar.show()
            self.job.step.connect(lambda n, total: (self.bar.setRange(0, total), self.bar.setValue(n)))
            self.job.finished.connect(self._done)
            self.job.start()
            self._sync()

    def _done(self) -> None:
        job, self.job = self.job, None
        self.bar.hide()
        if job.error:
            self.error.setText(job.error)
            self.error.show()
        self._fill(job.code)

    def done(self, result: int) -> None:
        if self.job:
            self.job.requestInterruption()
            self.job.wait()
        super().done(result)


def _compact(pages: list[int]) -> str:
    out: list[list[int]] = []
    for p in sorted(pages):
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return ", ".join(str(a + 1) if a == b else f"{a + 1}-{b + 1}" for a, b in out)


class StampDialog(FormDialog):
    ICON = ("hash", "pages")

    def __init__(self, parent, count: int, watermark: bool) -> None:
        super().__init__(parent, tr("Filigrana") if watermark else tr("Numeri, intestazione e piè di pagina"),
                         '' if watermark else tr("Scrivi un testo qualsiasi: {n} diventa il numero della pagina, {tot} "
                                                 "il "
                         "totale."), tr("Aggiungi"))
        self.count = count
        self.text = self.row(tr("Testo"), QLineEdit("BOZZA" if watermark else "{n} di {tot}"))
        self.size = QSpinBox()
        self.size.setRange(6, 200)
        self.size.setValue(72 if watermark else 10)
        self.row(tr("Grandezza"), self.size)
        self.color = ColorButton("#d92d20" if watermark else "#000000", tr("Colore del testo"))
        self.row(tr("Colore"), self.color)
        self.place, self.first = QComboBox(), QSpinBox()
        for name, key in ((tr("In basso al centro"), "bc"), (tr("In basso a sinistra"), "bl"),
                          (tr("In basso a destra"), "br"),
                          (tr("In alto al centro"), "tc"), (tr("In alto a sinistra"), "tl"), (tr("In alto a destra"),
                                                                                              "tr")):
            self.place.addItem(name, key)
        self.first.setRange(0, 99999)
        self.first.setSpecialValueText(tr("dal numero vero della pagina"))
        if not watermark:
            self.row(tr("Posizione"), self.place)
            self.row(tr("Conta"), self.first, tr("Per esempio 1, se la copertina non va numerata"))
        self.pages = self.row(tr("Pagine"), pages_field(count))

    def check(self) -> None:
        parse_ranges(self.pages.text(), self.count)
        if not self.text.text().strip():
            raise PdfError(tr("Scrivi il testo da aggiungere."))


class LayoutDialog(FormDialog):
    ICON = ("grid-2x2", "pages")
    HELP = {"booklet": tr("Stampa fronte-retro girando sul lato corto, poi piega e pinza al centro."),
            "poster2": tr("Le pagine vicine ripetono 10 mm: servono per incollare i fogli."),
            "halves": tr("Per le scansioni di libri aperti. Ogni pagina larga ne diventa due.")}

    def __init__(self, parent, kind: str = "") -> None:
        super().__init__(parent, tr("Impagina"), tr("Crea un documento nuovo. L'originale non cambia. Commenti e "
                                                    "moduli "
                         "vengono fissati nella pagina, i collegamenti si perdono."), tr("Crea"))
        self.kind, self.paper = QComboBox(), QComboBox()
        for key, name in LAYOUTS:
            self.kind.addItem(name, key)
        for p in PAPERS:
            self.paper.addItem(p.upper() if len(p) == 2 else p.capitalize(), p)
        self.paper.setCurrentIndex(1)
        self.border = QCheckBox(tr("Bordo sottile attorno alle pagine"))
        self.row(tr("Disposizione"), self.kind)
        self.row(tr("Carta"), self.paper)
        self.form.addRow(self.border)
        self.hint = label("", "small", True)
        self.form.addRow(self.hint)
        self.kind.currentIndexChanged.connect(self._sync)
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)))
        self._sync()

    def _sync(self) -> None:
        kind = self.kind.currentData()
        self.border.setEnabled(kind.endswith("up"))
        self.paper.setEnabled(kind != "halves")
        self.hint.setText(self.HELP.get(kind[:-1] + "2" if kind.startswith("poster") else kind, ""))

    def values(self) -> list[str]:
        border = self.border.isEnabled() and self.border.isChecked()
        return [self.kind.currentData(), self.paper.currentData(), "1" if border else "0"]


class OverlayDialog(FormDialog):
    ICON = ("layers", "pages")

    def __init__(self, parent, count: int) -> None:
        super().__init__(parent, tr("Sovrapponi un PDF"), tr("Per esempio una carta intestata o un modulo già "
                                                             "stampato."),
                         tr("Sovrapponi"))
        self.count = count
        self.file = self.row(tr("PDF da aggiungere"), FilePick(tr("PDF da aggiungere"), PDF_FILTER))
        self.where = QComboBox()
        self.where.addItem(tr("Sotto il contenuto, come una carta intestata"), True)
        self.where.addItem(tr("Sopra il contenuto, come un timbro"), False)
        self.row(tr("Posizione"), self.where)
        self.repeat = QCheckBox(tr("Ripeti l'ultima pagina fino alla fine"))
        self.repeat.setChecked(True)
        self.form.addRow(self.repeat)
        self.pages = self.row(tr("Pagine"), pages_field(count))

    def check(self) -> None:
        parse_ranges(self.pages.text(), self.count)
        if not os.path.isfile(self.file.edit.text()):
            raise PdfError(tr("Scegli il PDF da aggiungere."))


class CropDialog(FormDialog):
    ICON = ("minimize-2", "pages")

    def __init__(self, parent, count: int, page: int) -> None:
        super().__init__(parent, tr("Ritaglia margini"), tr("Millimetri da nascondere su ogni lato. Il contenuto "
                                                            "tagliato "
                         "resta nel file: per eliminarlo davvero usa Oscura."), tr("Ritaglia"))
        self.count = count
        self.sides = []
        for name in (tr("Sinistra"), tr("Alto"), tr("Destra"), tr("Basso")):
            w = QSpinBox()
            w.setRange(0, 500)
            w.setSuffix(" mm")
            self.sides.append(w)
            self.row(name, w)
        self.pages = self.row(tr("Pagine"), pages_field(count, str(page + 1)))

    def check(self) -> None:
        parse_ranges(self.pages.text(), self.count)
        if not any(w.value() for w in self.sides):
            raise PdfError(tr("Indica almeno un margine da ritagliare."))

    def margins(self) -> tuple:
        return tuple(w.value() * 72 / 25.4 for w in self.sides)


class WebDialog(FormDialog):
    ICON = ("globe", "convert")

    def __init__(self, parent, start: str = "") -> None:
        super().__init__(parent, tr("Da pagina web a PDF"), tr("La pagina viene aperta senza finestra dal browser che "
                                                               "hai già "
                         "(Chrome, Edge, Chromium, Brave o Vivaldi) e stampata in PDF, con testo vero e collegamenti. "
                         "Le pagine che chiedono di accedere si vedono come a chi non è entrato."), tr("Crea il PDF"),
                         width=560)
        self.url = self.row(tr("Indirizzo"), QLineEdit(start))
        self.url.setPlaceholderText("https://www.esempio.it/pagina")
        self.header = QCheckBox(tr("Aggiungi in cima data e titolo, in fondo indirizzo e numero di pagina"))
        self.form.addRow("", self.header)

    def check(self) -> None:
        from . import web
        web.address(self.url.text())
        if not web.browser():
            raise PdfError(web.HINT)


class CalcDialog(FormDialog):
    """Un campo che si riempie da solo: somma, prodotto, media, minimo o massimo di altri campi."""
    ICON = ("list-checks", "edit")

    def __init__(self, parent, pdf, fields: list[tuple[str, int, int, str]]) -> None:
        super().__init__(parent, tr("Calcolo del campo"), tr("Il campo scelto si riempie da solo con i numeri degli "
                                                             "altri, "
                         "e si aggiorna a ogni modifica. Funziona anche in Acrobat e negli altri lettori che fanno "
                         "i calcoli."), tr("Applica"), width=520)
        self.pdf, self.fields = pdf, fields
        self.target = QComboBox()
        for text, _, _, _ in fields:
            self.target.addItem(text)
        self.row(tr("Campo del risultato"), self.target)
        self.op = QComboBox()
        self.op.addItem(tr("Nessun calcolo"), None)
        for key, text in CALCS.items():
            self.op.addItem(text, key)
        self.row(tr("Operazione"), self.op)
        self.sources = QListWidget()
        self.sources.setMinimumHeight(theme.px(150))
        self.row(tr("Campi da cui prendere i numeri"), self.sources, tr("Spazio per spuntare o togliere"))
        self.digits = QSpinBox()
        self.digits.setRange(0, 6)
        self.row(tr("Cifre dopo la virgola"), self.digits)
        self.warn = label("", "small", True)
        self.form.addRow(self.warn)
        self.target.currentIndexChanged.connect(self._load)
        self.op.currentIndexChanged.connect(lambda: self.sources.setEnabled(self.op.currentData() is not None))
        self._load()

    def _load(self) -> None:
        _, _, xref, own = self.fields[self.target.currentIndex()]
        now = self.pdf.calculation(xref)
        op, names, digits = now or (None, [], 2)
        self.op.setCurrentIndex(max(0, self.op.findData(op)))
        self.digits.setValue(digits)
        self.sources.clear()
        seen = set()
        for _, _, _, name in self.fields:
            if name == own or name in seen:
                continue
            seen.add(name)
            item = QListWidgetItem(name, self.sources)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if name in names else Qt.CheckState.Unchecked)
        self.sources.setEnabled(op is not None)
        custom = now is None and self.pdf.has_script(xref)
        self.warn.setText(tr("Questo campo ha già un calcolo scritto a mano da chi ha fatto il modulo: "
                          "se applichi, lo sostituisci.") if custom else "")
        self.warn.setVisible(custom)

    def values(self) -> tuple[int, int, str | None, list[str], int]:
        _, page, xref, _ = self.fields[self.target.currentIndex()]
        names = [self.sources.item(k).text() for k in range(self.sources.count())
                 if self.sources.item(k).checkState() == Qt.CheckState.Checked]
        return page, xref, self.op.currentData(), names, self.digits.value()

    def check(self) -> None:
        if self.op.currentData() and not self.values()[3]:
            raise PdfError(tr("Spunta almeno un campo da cui prendere i numeri."))


class ImagesDialog(FormDialog):
    ICON = ("file-image", "convert")

    def __init__(self, parent, count: int) -> None:
        super().__init__(parent, tr("Esporta come immagini"), tr("Un file per ogni pagina, nella cartella che scegli "
                                                                 "dopo."),
                         tr("Scegli cartella"))
        self.count = count
        self.pages = self.row(tr("Pagine"), pages_field(count))
        self.fmt = QComboBox()
        self.fmt.addItem(tr("PNG, nitido per testo e grafica"), "png")
        self.fmt.addItem(tr("JPEG, più leggero per le foto"), "jpg")
        self.row(tr("Formato"), self.fmt)
        self.dpi = QSpinBox()
        self.dpi.setRange(36, 600)
        self.dpi.setValue(150)
        self.dpi.setSuffix(" dpi")
        self.row(tr("Risoluzione"), self.dpi)

    def check(self) -> None:
        parse_ranges(self.pages.text(), self.count)


class SplitDialog(FormDialog):
    ICON = ("scissors", "pages")
    WAYS = ((tr("Un file ogni tot pagine"), "every"), (tr("Agli intervalli che scrivo"), "ranges"),
            (tr("A ogni segnalibro principale"), "bookmarks"), (tr("Alle pagine vuote"), "blank"),
            (tr("Quando supera un peso"), "size"))

    def __init__(self, parent, count: int, bookmarks: int) -> None:
        super().__init__(parent, tr("Dividi documento"), tr("Il documento ha {0} pagine. L'originale "
                                                            "non cambia.").format(count),
                         tr("Scegli cartella"))
        self.count = count
        self.way = QComboBox()
        for text, key in self.WAYS:
            if key != "bookmarks" or bookmarks > 1:
                self.way.addItem(text, key)
        self.row(tr("Dove dividere"), self.way)
        self.every = QSpinBox()
        self.every.setRange(1, max(1, count - 1))
        self.every.setSuffix(tr(" pagine per file"))
        self.row(tr("Un file ogni"), self.every)
        self.ranges = self.row(tr("Intervalli"), QLineEdit(), tr("Un file per ogni intervallo"))
        self.ranges.setPlaceholderText(tr("Esempio: 1-3; 4-10; 11, 15-"))
        self.size = QSpinBox()
        self.size.setRange(1, 2000)
        self.size.setValue(10)
        self.size.setSuffix(tr(" MB al massimo"))
        self.row(tr("Peso di ogni file"), self.size)
        self.way.currentIndexChanged.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        for w, key in ((self.every, "every"), (self.ranges, "ranges"), (self.size, "size")):
            self.form.setRowVisible(w, self.way.currentData() == key)

    def check(self) -> None:
        if self.way.currentData() == "ranges":
            self.parts()

    def parts(self) -> list[list[int]]:
        out = [parse_ranges(p, self.count) for p in self.ranges.text().split(";") if p.strip()]
        if not out:
            raise PdfError(tr("Scrivi almeno un intervallo, per esempio 1-3; 4-10."))
        return out


class LinkDialog(FormDialog):
    ICON = ("link-2", "edit")

    def __init__(self, parent, count: int, old: dict | None = None) -> None:
        super().__init__(parent, tr("Modifica collegamento") if old else tr("Nuovo collegamento"),
                         tr("Chi tocca l'area viene portato dove "
                            "decidi tu."), tr("Salva") if old else tr("Crea collegamento"))
        self.kind = QComboBox()
        self.kind.addItem(tr("A una pagina di questo documento"), "page")
        self.kind.addItem(tr("A un indirizzo web o di posta"), "uri")
        self.row(tr("Porta"), self.kind)
        self.page = QSpinBox()
        self.page.setRange(1, count)
        self.row(tr("Pagina"), self.page)
        self.uri = self.row(tr("Indirizzo"), QLineEdit())
        self.uri.setPlaceholderText(tr("www.esempio.it oppure nome@esempio.it"))
        self.kind.currentIndexChanged.connect(self._sync)
        self.dropped = False
        if old:
            uri = old.get("uri") or ""
            self.kind.setCurrentIndex(1 if uri else 0)
            self.uri.setText(uri)
            self.page.setValue(max(0, old.get("page", 0)) + 1)
            self.form.addRow(button(tr("Elimina questo collegamento"), icon="trash-2", slot=self._drop))
        self._sync()

    def _sync(self) -> None:
        self.form.setRowVisible(self.page, self.kind.currentData() == "page")
        self.form.setRowVisible(self.uri, self.kind.currentData() == "uri")

    def _drop(self) -> None:
        self.dropped = True
        self.accept()

    def check(self) -> None:
        if self.kind.currentData() == "uri" and not self.uri.text().strip():
            raise PdfError(tr("Scrivi l'indirizzo."))

    def target(self) -> dict:
        if self.kind.currentData() == "uri":
            return {"uri": self.uri.text().strip()}
        return {"page": self.page.value() - 1}


class ScaleDialog(FormDialog):
    """Quanto vale davvero ciò che si misura sul disegno."""
    ICON = ("ruler-dimension-line", "edit")
    RATIOS = ("1", "10", "20", "50", "100", "200", "500", "1000", "2000", "5000", "10000")

    def __init__(self, parent, ratio: str, unit: str, known: float = 0) -> None:
        """`known`: lunghezza sulla carta, in punti, della misura scelta: serve per tarare."""
        super().__init__(parent, tr("Scala delle misure"), tr("Per piante e disegni tecnici: 1:100 vuol dire che un "
                         "centimetro sulla carta è un metro nella realtà."), tr("Usa questa scala"))
        self.known = known
        self.ratio = QComboBox()
        self.ratio.setEditable(True)
        self.ratio.addItems([f"1:{r}" for r in self.RATIOS])
        self.ratio.setCurrentText(f"1:{ratio}")
        self.row(tr("Scala"), self.ratio)
        self.unit = QComboBox()
        for name, value in (("millimetri", "mm"), ("centimetri", "cm"), ("metri", "m"), ("chilometri", "km"),
                            ("pollici", "in"), ("piedi", "ft")):
            self.unit.addItem(name, value)
        self.unit.setCurrentIndex(max(0, self.unit.findData(unit)))
        self.row(tr("Unità"), self.unit)
        self.real = QLineEdit()
        self.real.setPlaceholderText(tr("Esempio: 3,5"))
        if known:
            self.row(tr("La misura scelta vale davvero"), self.real, tr("Lascia vuoto per usare la scala qui sopra"))
        else:
            self.note(tr("Non conosci la scala? Misura una distanza nota, scegli quella misura e torna qui: "
                      "calcolo la scala da lì."))

    @staticmethod
    def _number(text: str) -> float:
        try:
            value = float(text.replace(",", "."))
        except ValueError:
            value = 0
        if not 0 < value < 1e9:
            raise PdfError(tr("Scrivi un numero maggiore di zero."))
        return value

    def check(self) -> None:
        self.value()

    def value(self) -> tuple[str, str]:
        from .marks import UNITS
        unit = self.unit.currentData()
        if self.known and self.real.text().strip():
            ratio = self._number(self.real.text()) * UNITS[unit] / self.known
        else:
            ratio = self._number(self.ratio.currentText().split(":")[-1].strip())
        return f"{ratio:.6g}", unit


class MergeDialog(FormDialog):
    ICON = ("merge", "pages")

    def __init__(self, parent, files: list[str]) -> None:
        super().__init__(parent, tr("Unisci file"), tr("PDF e immagini, nell'ordine della lista. Ogni file diventa un "
                         "segnalibro."), tr("Unisci"), 560)
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setMinimumHeight(theme.px(220))
        self.list.setAccessibleName(tr("File da unire"))
        self.form.addRow(self.list)
        row = QHBoxLayout()
        row.addWidget(button(tr("Aggiungi file…"), icon="plus", slot=self._add))
        row.addWidget(button(tr("Su"), icon="chevron-up", slot=lambda: self._move(-1)))
        row.addWidget(button(tr("Giù"), icon="chevron-down", slot=lambda: self._move(1)))
        row.addWidget(button(tr("Togli"), icon="x", slot=lambda: self.list.takeItem(self.list.currentRow())))
        self.form.addRow(row)
        self._append(files)

    def _append(self, files: list[str]) -> None:
        for f in files:
            item = QListWidgetItem(os.path.basename(f))
            item.setData(Qt.ItemDataRole.UserRole, f)
            item.setToolTip(f)
            self.list.addItem(item)

    def _add(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, tr("Aggiungi file"), str(Path.home()), OPEN_FILTER)
        self._append(files)

    def _move(self, by: int) -> None:
        k = self.list.currentRow()
        if 0 <= k + by < self.list.count():
            item = self.list.takeItem(k)
            self.list.insertItem(k + by, item)
            self.list.setCurrentRow(k + by)

    def files(self) -> list[str]:
        return [self.list.item(k).data(Qt.ItemDataRole.UserRole) for k in range(self.list.count())]

    def check(self) -> None:
        if len(self.files()) < 2:
            raise PdfError(tr("Servono almeno due file."))


class PropertiesDialog(FormDialog):
    ICON = ("info", "read")

    FIELDS = (("title", tr("Titolo")), ("author", tr("Autore")), ("subject", tr("Argomento")), ('keywords',
                                                                                                tr("Parole chiave")))

    def __init__(self, parent, pdf) -> None:
        super().__init__(parent, tr("Proprietà"), ok=tr("Salva proprietà"), width=520)
        meta = pdf.metadata()
        self.edits = {k: self.row(t, QLineEdit(meta.get(k) or "")) for k, t in self.FIELDS}
        self.lang = self.row(tr("Lingua"), QLineEdit(pdf.language()),
                             tr("Codice della lingua, per esempio it-IT: serve alla sintesi vocale"))
        self.lang.setPlaceholderText("it-IT")
        w, h = pdf.size(0)
        size = f"{os.path.getsize(pdf.path) / 1024:,.0f} KB".replace(",", ".") if pdf.path else tr("non ancora salvato")
        for k, v in ((tr("Pagine"), tr("{0}, la prima è {1:.0f} × {2:.0f} mm").format(pdf.count, w / 72 * 25.4,
                                                                                      h / 72 * 25.4)),
                     (tr("Versione"), meta.get("format") or "PDF"),
                     (tr("Creato con"), meta.get("creator") or tr("Non indicato")),
                     (tr("Protezione"), meta.get("encryption") or tr("Nessuna")),
                     (tr("File"), pdf.path or tr("Non ancora salvato")),
                     (tr("Peso"), size)):
            self.form.addRow(label(k, "muted"), label(v, "", True))


class AccessibilityDialog(FormDialog):
    ICON = ("accessibility", "protect")

    def __init__(self, parent, report: list) -> None:
        super().__init__(parent, tr("Controllo accessibilità"), tr("Verifiche essenziali per chi usa uno screen "
                                                                   "reader. "
                         "Non è una certificazione PDF/UA."), tr("Chiudi"), 520)
        self.cancel.hide()
        heads = {"ok": tr("Va bene"), "warn": tr("Da migliorare"), "bad": tr("Problema")}
        for level, title, text in report:
            self.form.addRow(label(heads[level], level), label(f"{title}. {text}", "", True))


class SettingsDialog(FormDialog):
    def __init__(self, parent, settings) -> None:
        super().__init__(parent, tr("Impostazioni"), ok=tr("Chiudi"), width=540)
        self.cancel.hide()
        self.settings = settings
        languages = ((tr("Segui il sistema"), ""), *((name, code) for code, name in i18n.LANGUAGES.items()))
        self._combo(tr("Lingua"), "language", languages,
                    tr("Vale dalla prossima volta che apri Pergamena. «Segui il sistema» usa la lingua del computer "
                       "e, se non è fra queste, l'inglese."))
        self._combo(tr("Tema"), "theme", ((tr("Segui il sistema"), "system"), (tr("Chiaro"), "light"),
                                          (tr("Intermedio"), "medium"),
                                      (tr("Scuro"), "dark"), (tr("Alto contrasto"), "contrast")))
        self._combo(tr("Grandezza dell'interfaccia"), "ui_scale",
                    ((tr("Segui il sistema"), 0), *((f"{v}%", v) for v in (90, 100, 115, 130, 150, 175, 200))),
                    note=tr("«Segui il sistema» usa la grandezza dei testi scelta nel computer, letta all'avvio."))
        self._combo(tr("Colori delle pagine"), "page_colors", PAGE_COLOR_NAMES)
        self._combo(tr("Lingua della voce"), "speech_lang", ((tr("Automatica"), "auto"), (tr("Italiano"), "it"),
                                                             (tr("Inglese"), "en"),
                                                         (tr("Francese"), "fr"), (tr("Tedesco"), "de"),
                                                         (tr("Spagnolo"), "es")))
        author = QLineEdit(settings.get("author"))
        author.setPlaceholderText(tr("Vuoto: i commenti restano anonimi"))
        author.editingFinished.connect(lambda: settings.set("author", author.text().strip()))
        self.row(tr("Nome nei commenti"), author)
        for text, key in ((tr("Riapri i documenti alla pagina dove li ho lasciati"), "restore_position"),
                          (tr("All'avvio riapri i documenti dell'ultima volta"), "reopen_session"),
                          (tr("Righello di lettura: scurisce tutto tranne la riga sotto il puntatore"), "ruler"),
                          (tr("Verifica le firme anche in rete: Trusted List, revoche (OCSP e CRL)"), "verify_online")):
            box = QCheckBox(text)
            box.setChecked(settings.get(key))
            box.toggled.connect(lambda v, k=key: settings.set(k, v))
            self.form.addRow(box)
        self.certs = label("", "small", True)
        row = QHBoxLayout()
        row.addWidget(button(tr("Aggiungi CA attendibile…"), icon="shield-check", slot=self._add_cert,
                             tip=tr("Certificato di un'autorità di cui ti fidi, per riconoscere chi firma")))
        row.addWidget(button(tr("Svuota elenco"), slot=self._clear_certs))
        self.form.addRow(label(tr("Verifica firme")), row)
        self.form.addRow(self.certs)
        self.form.addRow(button(tr("Cancella cronologia dei file recenti"), icon="history",
                                slot=settings.clear_recents))
        self._show_certs()

    def _combo(self, title: str, key: str, options, note: str = "") -> None:
        w = QComboBox()
        for name, value in options:
            w.addItem(name, value)
        w.setCurrentIndex(max(0, w.findData(self.settings.get(key))))
        w.currentIndexChanged.connect(lambda _i: self.settings.set(key, w.currentData()))
        self.row(title, w, note)

    def _show_certs(self) -> None:
        names = [os.path.basename(p) for p in self.settings.trusted_certs()]
        self.certs.setText(tr("Attendibili: ") + ", ".join(names) if names else
                           tr("Le CA qualificate italiane sono già riconosciute con la Trusted List AgID."))

    def _add_cert(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Certificati di CA"), str(Path.home()),
                                                tr("Certificati (*.pem *.crt *.cer *.der);;Tutti i file (*)"))
        self.settings.set_trusted_certs(sorted({*self.settings.trusted_certs(), *paths}))
        self._show_certs()

    def _clear_certs(self) -> None:
        self.settings.set_trusted_certs([])
        self._show_certs()


PAGE_COLOR_NAMES = ((tr("Originali"), "original"), (tr("Notte"), "night"), (tr("Seppia"), "sepia"),
                    (tr("Giallo su nero"), "contrast"))


class SignedFileDialog(QDialog):
    """Firme di un file che Pergamena non può mostrare (XML, buste con altri contenuti)."""

    def __init__(self, parent, path: str, content: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(os.path.basename(path))
        self.resize(theme.px(560), theme.px(620))
        self.panel = SignaturesPanel(tr("Firme di «{0}»").format(os.path.basename(path)), can_sign=False)
        box = QVBoxLayout(self)
        box.addWidget(self.panel, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button(tr("Chiudi"), slot=self.reject))
        if content:
            row.addWidget(button(tr("Estrai il documento…"), "primary", slot=self.accept))
        box.addLayout(row)


class CertificateDialog(QDialog):
    """Il certificato di una firma, con la catena che il file porta con sé, da leggere e da salvare."""
    saveRequested = Signal(object, str)         # certificati in DER, nome proposto

    def __init__(self, parent, who: str, chain: list[bytes], note: str = "") -> None:
        super().__init__(parent)
        from . import sigview
        self.sigview, self.chain = sigview, chain
        self.setWindowTitle(tr("Certificato di {0}").format(who))
        self.resize(theme.px(640), theme.px(600))
        box = QVBoxLayout(self)
        box.addWidget(label(tr("Certificato di {0}").format(who), "h2", True))
        steps = [tr("chi ha firmato"), *[tr("autorità che lo ha emesso")] * (len(chain) - 1)]
        box.addWidget(label(tr("Catena contenuta nel file, da chi ha firmato in su"), "small"))
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Certificati della catena"))
        for der, step in zip(chain, steps, strict=False):
            self.list.addItem(f"{sigview.title(der)} ({step})")
        self.list.setMaximumHeight(theme.px(34) * min(4, max(2, len(chain))) + 8)
        box.addWidget(self.list)
        if note:
            box.addWidget(label(note, "small", True))
        self.text = label("", "", True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                          | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.text.setAccessibleName(tr("Dati del certificato"))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidget(self.text)
        box.addWidget(area, 1)
        row = QHBoxLayout()
        row.addWidget(button(tr("Salva questo certificato…"), icon="download", slot=self._save_one,
                             tip=tr("In un file .cer oppure .pem")))
        if len(chain) > 1:
            row.addWidget(button(tr("Salva tutta la catena…"), icon="save-all", slot=self._save_all,
                                 tip=tr("Tutti i certificati in un solo file .pem")))
        row.addStretch(1)
        close = button(tr("Chiudi"), "primary", slot=self.accept)
        row.addWidget(close)
        box.addLayout(row)
        self.list.currentRowChanged.connect(self._show)
        self.list.setCurrentRow(0)
        self.list.setFocus()

    def _show(self, row: int) -> None:
        if not 0 <= row < len(self.chain):
            return
        import html
        rows = "".join(f"<tr><td style='padding:0 14px 6px 0'><b>{html.escape(k)}</b></td>"
                       f"<td style='padding:0 0 6px 0'>{html.escape(v)}</td></tr>"
                       for k, v in self.sigview.details(self.chain[row]))
        self.text.setText(f"<table>{rows}</table>")

    def _save_one(self) -> None:
        row = max(0, self.list.currentRow())
        self.saveRequested.emit([self.chain[row]], self.sigview.title(self.chain[row]))

    def _save_all(self) -> None:
        self.saveRequested.emit(list(self.chain), self.sigview.title(self.chain[0]))


class AboutDialog(FormDialog):
    ICON = ("info", "read")

    def __init__(self, parent) -> None:
        super().__init__(parent, f"{APP_NAME} {__version__}", tr("Lettore ed editor PDF. Niente pubblicità, "
                         "niente account, i tuoi documenti restano sul computer. In rete va solo la verifica "
                         "delle firme (liste di fiducia e revoche), e si può spegnere nelle preferenze."),
                         tr("Chiudi"), 520)
        self.cancel.hide()
        for version, date, items in CHANGELOG:
            self.form.addRow(label(f"{version}, {date}\n" + "\n".join(f"• {tr(i)}" for i in items), "", True))
        self.note(tr("Software libero con licenza AGPL 3.0 o successiva. Usa MuPDF e PyMuPDF (AGPL), Qt e PySide6 "
                  "(LGPL), pyHanko (MIT), icone Lucide (ISC), caratteri Inter e Atkinson Hyperlegible (OFL)."))
        self.note(tr("File di log: {0}").format(log_file()))


class ShortcutsDialog(FormDialog):
    ICON = ("keyboard", "read")

    def __init__(self, parent, actions) -> None:
        super().__init__(parent, tr("Scorciatoie da tastiera"), ok=tr("Chiudi"), width=520)
        self.cancel.hide()
        inner = QWidget()
        form = QFormLayout(inner)
        for a in actions:
            keys = ", ".join(s.toString(QKeySequence.SequenceFormat.NativeText) for s in a.shortcuts())
            if keys:
                form.addRow(label(keys, "muted"), label(a.text()))
        for keys, what in ((tr("Frecce sinistra e destra"), tr("Pagina precedente e successiva")),
                           (tr("Pag su, Pag giù, Spazio"), tr("Scorri")), (tr("Ctrl+rotella"),
                                                                           tr("Ingrandisci e riduci")),
                           (tr("Frecce su un elemento scelto"), tr("Sposta di un punto, con Maiusc di dieci")),
                           (tr("Canc"), tr("Elimina l'elemento scelto")), (tr("Esc"), tr("Torna alla selezione"))):
            form.addRow(label(keys, "muted"), label(what))
        area = QScrollArea()
        area.setWidget(inner)
        area.setWidgetResizable(True)
        area.setMinimumHeight(theme.px(420))
        self.form.addRow(area)


class CommandPalette(QDialog):
    """Ctrl+K: trova ogni funzione scrivendone il nome."""

    def __init__(self, parent, actions) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAccessibleName(tr("Cerca un comando"))
        self.setFixedWidth(theme.px(560))
        self.actions_list = [a for a in actions if a.isEnabled()]
        self.chosen = None
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 12, 12, 12)
        self.field = QLineEdit(placeholderText=tr("Cosa vuoi fare? Esempio: ruota, firma, tema scuro"))
        self.field.setAccessibleName(tr("Nome del comando"))
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Comandi trovati"))
        self.list.setMinimumHeight(theme.px(360))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        box.addWidget(self.field)
        box.addWidget(self.list)
        self.field.textChanged.connect(self._filter)
        self.field.installEventFilter(self)
        self.field.returnPressed.connect(self._accept)
        self.list.itemClicked.connect(lambda _i: self._accept())
        self._filter("")

    @staticmethod
    def _plain(text: str) -> str:
        import unicodedata
        return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))

    def _filter(self, text: str) -> None:
        self.list.clear()
        words = self._plain(text).split()
        found = []
        for a in self.actions_list:
            name = self._plain(a.text())
            hay = f"{name} {self._plain(a.toolTip())} {self._plain(a.property('keywords') or '')}"
            if all(w in hay for w in words):
                found.append((not all(w in name for w in words), name.find(words[0]) if words else 0, a))
        for _, _, a in sorted(found, key=lambda t: t[:2]):
            keys = a.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            item = QListWidgetItem(a.icon(), a.text() + (f"   ({keys})" if keys else ""))
            item.setData(Qt.ItemDataRole.UserRole, a)
            self.list.addItem(item)
        if not found:
            item = QListWidgetItem(tr("Nessun comando con questo nome"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def eventFilter(self, obj, e) -> bool:
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if e.key() == Qt.Key.Key_Down else -1
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
            return True
        return super().eventFilter(obj, e)

    def _accept(self) -> None:
        item = self.list.currentItem()
        self.chosen = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.accept()
