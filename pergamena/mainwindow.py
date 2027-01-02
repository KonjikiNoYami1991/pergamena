"""Finestra principale: schede, modalità, comandi."""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import signal
import tempfile
from pathlib import Path

import pymupdf
from PySide6.QtCore import QObject, QProcess, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QCursor, QDesktopServices, QImage, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import (
    APP_NAME,
    autofields,
    create,
    dialogs,
    edit_ops,
    marks,
    objects,
    ocr,
    paths,
    reflow,
    sigview,
    tools,
    verifica,
    worker,
)
from .batch import BatchDialog, FindDialog
from .compress import CompressDialog
from .dialogs import ANY_FILTER, IMAGE_FILTER, OFFICE_FILTER, OPEN_FILTER, PDF_FILTER, ask, tell
from .engine import PasswordNeeded, PdfDoc, PdfError, atomic_write, merge_files, parse_ranges
from .home import Home
from .i18n import tr
from .paths import log_file
from .quickbar import QuickBar
from .seal import SealDialog, pack, unpack
from .signdialog import SignDialog
from .speech import Speaker, guess_language, sentences
from .tab import DocTab
from .theme import theme
from .view import _rgb
from .watch import WatchDialog, Watcher, summary
from .widgets import ColorButton, FlowLayout, Toast, ToolStrip, button, icon_button, label

log = logging.getLogger(__name__)

MODES = (("read", tr("Leggi"), "book-open"), ("annotate", tr("Annota"), "highlighter"),
         ("forms", tr("Compila e firma"), "pen-tool"), ("edit", tr("Modifica"), "pencil"), ("pages", tr("Pagine"),
                                                                                            "layout-grid"),
         ("convert", tr("Converti ed esporta"), "arrow-right-left"), ("protect", tr("Proteggi e verifica"),
                                                                      "shield-check"))
DEFAULT_TOOL = {"edit": "edit_text"}
GROUPS = {
    "read": ((tr("Puntatore"), ("t:select", "t:hand")),
             (tr("Vista"), ("fit_width", "fit_page", "cols1", "cols2", "cols3", "split_view")),
             (tr("Leggere meglio"), ("reader", "speak", "ruler", "colors")),
             (tr("Spostarsi"), ("back", "forward", "autoscroll")),
             (tr("Documento"), ("t:snapshot", "fullscreen", "print", "properties"))),
    "annotate": ((tr("Sul testo"), ("t:highlight", "t:underline", "t:strikeout", "t:squiggly", "t:area")),
                 (tr("Commenti"), ("t:note", "t:freetext", "t:callout", "t:stamp")),
                 (tr("Disegno"), ("t:ink", "t:line", "t:arrow", "t:rect", "t:circle", "t:polyline", "t:polygon",
                             "t:cloud")),
                 (tr("Misure"), ("t:measure", "t:measure_path", "t:measure_area", "measure_scale")),
                 (tr("Aspetto"), ("*color", "*width")),
                 (tr("Correggi"), ("t:select", "t:eraser"))),
    "forms": ((tr("Compila"), ("t:select", "next_field", "t:check", "t:cross", "t:dot", "t:date")),
              (tr("Firma"), ("seal", "initials", "sign", "verify")),
              (tr("Crea un modulo"), ("auto_fields", "t:field_text", "t:field_check", "t:field_combo", "calc_field",
                                 "delete_field")),
              (tr("Concludi"), ("flatten",))),
    "edit": ((tr("Testo"), ("t:edit_text", "t:text_new", "replace")),
             (tr("Immagini"), ("t:image", "t:image_new", "image_replace", "image_align", "image_export")),
             (tr("Oggetti"), ("t:object", "object_group", "object_style")),
             (tr("Altro"), ("t:link", "t:qr_new", "delete_selected"))),
    "pages": ((tr("Ordina"), ("page_left", "page_right", "page_rotate_l", "page_rotate_r", "page_duplicate",
                          "page_delete")),
              (tr("Aggiungi"), ("page_blank", "page_insert", "merge")),
              (tr("Separa"), ("page_extract", "split")),
              (tr("Aspetto"), ("crop", "numbers", "watermark", "overlay", "layout"))),
    "convert": ((tr("In documento modificabile"), ("export_word", "export_tables", "export_text")),
                (tr("In immagini"), ("export_images", "save_images")),
                (tr("Scansioni"), ("ocr", "deskew")),
                (tr("Altre versioni del PDF"), ("compress", "gray", "raster", "pdfa")),
                (tr("Verso il PDF"), ("office_to_pdf", "images_to_pdf", "text_to_pdf", "web_to_pdf")),
                (tr("Tanti insieme"), ("batch", "sign_many", "watch_folder"))),
    "protect": ((tr("Oscura per sempre"), ("t:redact_text", "t:redact", "redact_apply")),
                (tr("Proteggi"), ("protect", "unprotect", "scrub")),
                (tr("Verifica"), ("verify", "compare", "a11y", "properties"))),
}
TOOLBARS = {mode: tuple(n for _, names in groups for n in names) for mode, groups in GROUPS.items()}
TOOLS = {
    # nome: (testo breve, nome completo, icona, scorciatoia, spiegazione)
    "select": (tr("Seleziona"), tr("Seleziona testo e oggetti"), "text-cursor", "V", tr(
            "Seleziona testo, note e campi")),
    "hand": (tr("Mano"), tr("Mano"), "hand", "H", tr("Trascina la pagina")),
    "highlight": (tr("Evidenzia"), tr("Evidenzia testo"), "highlighter", "E", tr("Trascina sul testo da evidenziare")),
    "underline": (tr("Sottolinea"), tr("Sottolinea testo"), "underline", "U", tr("Trascina sul testo da sottolineare")),
    "strikeout": (tr("Barra"), tr("Barra il testo"), "strikethrough", "B", tr("Trascina sul testo da barrare")),
    "squiggly": (tr("Ondula"), tr("Sottolineatura ondulata"), "spline", "", tr("Trascina sul testo da segnalare")),
    "note": (tr("Nota"), tr("Aggiungi nota"), "sticky-note", "N", tr("Tocca il punto dove lasciare una nota")),
    "freetext": (tr("Testo"), tr("Aggiungi casella di testo"), "type", "T", tr("Un commento scritto sulla pagina")),
    "stamp": (tr("Timbro"), tr("Aggiungi timbro"), "stamp", "", tr("Approvato, Bozza, Riservato o un testo tuo")),
    "ink": (tr("Penna"), tr("Disegna a mano"), "pen-line", "P", tr("Disegna a mano libera")),
    "line": (tr("Linea"), tr("Disegna linea"), "minus", "", tr("Trascina per tracciare una linea")),
    "arrow": (tr("Freccia"), tr("Disegna freccia"), "arrow-up-right", "", tr("Trascina per tracciare una freccia")),
    "rect": (tr("Riquadro"), tr("Disegna rettangolo"), "square", "R", tr("Trascina per disegnare un rettangolo")),
    "circle": (tr("Ellisse"), tr("Disegna ellisse"), "circle", "", tr("Trascina per disegnare un'ellisse")),
    "area": (tr("Area"), tr("Evidenzia un'area"), "square-dashed", "",
             tr("Trascina un riquadro: va bene anche su foto e scansioni")),
    "callout": (tr("Richiamo"), tr("Aggiungi richiamo con freccia"), "message-square-quote", "",
                tr("Trascina dal punto da indicare fino a dove vuoi scrivere")),
    "polyline": (tr("Spezzata"), tr("Disegna linea spezzata"), "waypoints", "",
                 tr("Tocca un punto alla volta, doppio clic per finire")),
    "polygon": (tr("Poligono"), tr("Disegna poligono"), "pentagon", '', tr(
            "Tocca un angolo alla volta, doppio clic per chiudere")),
    "cloud": (tr("Nuvola"), tr("Disegna nuvola di revisione"), "cloud", "",
              tr("Tocca un angolo alla volta, doppio clic per chiudere")),
    "measure": (tr("Distanza"), tr("Misura una distanza"), "ruler-dimension-line", '', tr(
            "Trascina da un capo all'altro")),
    "measure_path": (tr("Percorso"), tr("Misura un percorso"), "spline", "",
                     tr("Tocca un punto alla volta, doppio clic per finire")),
    "measure_area": (tr("Superficie"), tr("Misura area e perimetro"), "scaling", "",
                     tr("Tocca un angolo alla volta, doppio clic per chiudere")),
    "snapshot": (tr("Istantanea"), tr("Copia un'area come immagine"), "camera", "",
                 tr("Trascina un riquadro: lo incolli dove vuoi, come immagine")),
    "check": (tr("Spunta"), tr("Metti una spunta"), "check", '', tr("Tocca dove metterla, anche se il modulo non ha "
                                                                    "campi")),
    "cross": (tr("Croce"), tr("Metti una croce"), "x", "", tr("Tocca dove metterla, anche se il modulo non ha campi")),
    "dot": (tr("Punto"), tr("Riempi un cerchietto"), "circle-dot", "", tr("Tocca il cerchietto da riempire")),
    "date": (tr("Data"), tr("Metti la data di oggi"), "calendar", "", tr("Tocca dove scrivere la data")),
    "seal": (tr("Firma a mano"), tr("Metti la firma a mano"), "pen-line", "",
             tr("Tocca dove metterla. Poi puoi spostarla o ridurla")),
    "link": (tr("Collegamento"), tr("Crea o cambia un collegamento"), "link-2", "",
             tr("Trascina un'area per crearne uno, oppure tocca un collegamento per cambiarlo")),
    "eraser": (tr("Gomma"), tr("Cancella annotazioni"), "eraser", "", tr("Tocca un'annotazione per eliminarla")),
    "edit_text": (tr("Modifica testo"), tr("Modifica il testo"), "text-cursor-input", "",
                  tr("Tocca un paragrafo e scrivi: va a capo da solo. Da tastiera: Tab per scegliere, Invio per "
                     "scrivere")),
    "text_new": (tr("Nuovo testo"), tr("Aggiungi testo al documento"), "type", "", tr("Tocca il punto dove scrivere")),
    "image": (tr("Immagini"), tr("Sposta e ridimensiona immagini"), "image", "",
              tr("Tocca un'immagine: trascinala, ridimensionala dall'angolo o eliminala")),
    "object": (tr("Oggetti"), tr("Sposta, ridimensiona ed elimina gli oggetti della pagina"), "mouse-pointer-2", "",
               tr("Tocca una linea, un riquadro o un logo. Maiusc aggiunge, il doppio clic prende tutto il disegno, "
                  "trascinando nel vuoto ne scegli tanti")),
    "image_new": (tr("Aggiungi"), tr("Aggiungi immagine"), "image-plus", '', tr(
            "Trascina l'area dove mettere l'immagine")),
    "qr_new": (tr("Codice QR"), tr("Aggiungi codice QR"), "qr-code", "", tr("Trascina l'area dove mettere il codice")),
    "field_text": (tr("Testo"), tr("Aggiungi campo di testo"), "text-cursor-input", '',
                   tr("Trascina l'area del campo")),
    "field_check": (tr("Casella"), tr("Aggiungi casella di spunta"), "square-check", '', tr(
            "Tocca il punto o trascina l'area")),
    "field_combo": (tr("Elenco"), tr("Aggiungi elenco a discesa"), "list", "", tr("Trascina l'area dell'elenco")),
    "redact_text": (tr("Oscura testo"), tr("Segna testo da oscurare"), "eye-off", "",
                    tr("Trascina sul testo. Nulla è rimosso finché non applichi")),
    "redact": (tr("Oscura area"), tr("Segna area da oscurare"), "square-check", "",
               tr("Trascina un riquadro. Nulla è rimosso finché non applichi")),
}


class _VerifySignals(QObject):
    done = Signal(object, object)


class _Verify(QRunnable):
    def __init__(self, tab, args) -> None:
        super().__init__()
        self.tab, self.args, self.signals = tab, args, _VerifySignals()

    def run(self) -> None:
        try:
            result = verifica.verify(*self.args)
        except Exception as exc:
            log.warning("verifica firme non riuscita: %s", exc)
            result = exc
        with contextlib.suppress(RuntimeError):         # programma chiuso nel frattempo
            self.signals.done.emit(self.tab, result)


class MainWindow(QMainWindow):
    def __init__(self, settings) -> None:
        super().__init__()
        self.settings = settings
        self.mode, self.tool = "read", "select"
        self.job = None                 # OCR o processo in corso
        self._verifiers: list = []
        self._closed: list[str] = []
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(640, 480)
        self.acts: dict[str, QAction] = {}
        self.voice = Speaker(self)
        self.voice.failed.connect(lambda t: tell(self, tr("Voce non disponibile"), t))
        self._actions()
        self._build()
        self._menus()
        settings.changed.connect(self._setting)
        QApplication.styleHints().colorSchemeChanged.connect(lambda _s: self._setting("theme"))
        self._sync()

    # ------------------------------------------------------------ comandi
    def _act(self, name: str, text: str, icon: str, slot, keys=(), tip: str = "", *, short: str = "", doc: bool = True,
             check: bool = False, words: str = "") -> QAction:
        a = QAction(text, self)
        if icon:
            theme.set_icon(a, icon)
            a.setProperty("icon_name", icon)
        a.setIconText(short or text)
        keys = [keys] if isinstance(keys, (str, QKeySequence.StandardKey)) else list(keys)
        seqs = list(dict.fromkeys(QKeySequence(k) for k in keys if k and QKeySequence(k).count()))
        a.setShortcuts(seqs)
        shown = seqs[0].toString(QKeySequence.SequenceFormat.NativeText) if seqs else ""
        a.setToolTip((tip or text) + (f" ({shown})" if shown else ""))
        a.setCheckable(check)
        a.setProperty("doc", doc)
        a.setProperty("keywords", words)
        a.triggered.connect((lambda v: self._safe(lambda: slot(v))) if check else (lambda _=False: self._safe(slot)))
        self.acts[name] = a
        self.addAction(a)
        return a

    def _actions(self) -> None:
        act, std = self._act, QKeySequence.StandardKey
        self.tool_group = QActionGroup(self)
        for name, (short, text, icon, key, tip) in TOOLS.items():
            a = act(f"t:{name}", text, icon, lambda _v, n=name: self.use_tool(n), key, tip, short=short, check=True)
            self.tool_group.addAction(a)
        act("open", tr("Apri…"), "folder-open", self.open_dialog, std.Open, doc=False)
        act("save", tr("Salva"), "save", self.save, std.Save)
        act("save_as", tr("Salva con nome…"), "save-all", self.save_as, "Ctrl+Shift+S")
        act("print", tr("Stampa…"), "printer", self.print_, std.Print, short=tr("Stampa"))
        act("close_tab", tr("Chiudi scheda"), "x", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W")
        act("quit", tr("Esci"), "", self.close, "Ctrl+Q", doc=False)
        act("undo", tr("Annulla"), "undo-2", self.undo, std.Undo, words=tr("indietro"))
        act("redo", tr("Ripeti"), "redo-2", self.redo, ("Ctrl+Shift+Z", "Ctrl+Y"))
        act("copy", tr("Copia testo"), "copy", self.copy, std.Copy)
        act("select_all", tr("Seleziona tutto"), "square-check", self.select_all, std.SelectAll,
            tr("Tutto il testo della pagina, oppure tutte le pagine"))
        act("find", tr("Cerca nel documento"), "search", lambda: self.panel("search"), std.Find, words=tr("trova"))
        act("replace", tr("Trova e sostituisci"), "replace", self.open_replace, "Ctrl+H",
            words=tr("cambia parola ovunque"))
        act("find_selected", tr("Cerca il testo scelto nel documento"), "search", self.find_selected)
        act("speak_selected", tr("Ascolta il testo scelto"), "volume-2", self.speak_selected, words=tr("voce"))
        act("edit_note", tr("Scrivi o cambia il commento…"), "message-square", lambda: self._edit_annot(self._annot()))
        act("find_next", tr("Risultato successivo"), "chevron-down", lambda: self.tab.search.step(1), "F3")
        act("find_prev", tr("Risultato precedente"), "chevron-up", lambda: self.tab.search.step(-1), "Shift+F3")
        act("palette", tr("Cerca un comando"), "command", self.palette_, ("Ctrl+K", "Ctrl+Shift+P"), doc=False)
        # lettura
        act("fit_width", tr("Adatta alla larghezza"), "move-horizontal", lambda: self.view.set_fit("width"), "Ctrl+2",
            short=tr("Larghezza"))
        act("fit_page", tr("Pagina intera"), "maximize", lambda: self.view.set_fit("page"), "Ctrl+0",
            short=tr("Intera"))
        act("zoom_100", tr("Dimensione reale"), "file", lambda: self.view.set_zoom(1.0), "Ctrl+1")
        act("zoom_in", tr("Ingrandisci"), "zoom-in", lambda: self.view.set_zoom(self.view.zoom * 1.2),
            ("Ctrl++", "Ctrl+="))
        act("zoom_out", tr("Riduci"), "zoom-out", lambda: self.view.set_zoom(self.view.zoom / 1.2), "Ctrl+-")
        group = QActionGroup(self)
        for n, text, short, icon in ((1, tr("Una pagina per riga"), tr("Singola"), "file"),
                                     (2, tr("Due pagine affiancate"), tr("Doppia"), "columns-2"),
                                     (3, tr("Due pagine con copertina"), tr("Libro"), "book-open")):
            a = act(f"cols{n}", text, icon, lambda _v, k=n: self.view.set_columns(k), short=short, check=True)
            group.addAction(a)
        act("reader", tr("Lettura facile"), "accessibility", self.toggle_reader, "F7",
            tr("Testo ingrandibile e lettura ad alta "
               "voce"), check=True, words=tr("accessibilità dislessia testo grande"))
        act("speak", tr("Leggi ad alta voce"), "volume-2", self.speak, "F8", tr(
                "Legge il documento con la voce di sistema"),
            short=tr("Ascolta"), words=tr("voce audio sintesi"))
        act("ruler", tr("Righello di lettura"), "ruler", lambda v: self.settings.set("ruler", v), "",
            tr("Scurisce tutto tranne la riga sotto il puntatore"), short=tr("Righello"), check=True, doc=False)
        act("colors", tr("Colori della pagina"), "contrast", self.cycle_colors, "F6",
            tr("Originali, notte, seppia, giallo su nero"), short=tr("Colori"), doc=False,
            words=tr("notte seppia contrasto scuro"))
        act("fullscreen", tr("Schermo intero"), "fullscreen", self.toggle_fullscreen, (std.FullScreen, "F11"),
            short=tr("Schermo"), doc=False, words=tr("presentazione"))
        act("first", tr("Prima pagina"), "", lambda: self.view.go_to(0), "Ctrl+Home")
        act("last", tr("Ultima pagina"), "", lambda: self.view.go_to(self.pdf.count - 1), "Ctrl+End")
        act("goto", tr("Vai a pagina…"), "hash", lambda: (self.page_box.setFocus(), self.page_box.selectAll()),
            "Ctrl+G")
        for key, icon, text in (("thumbs", "file", tr("Mostra miniature")), ("toc", "bookmark",
                                                                             tr("Mostra segnalibri")),
                                ("comments", "message-square", tr("Mostra commenti")),
                                ("signatures", "signature", tr("Mostra firme")),
                                ("attachments", "paperclip", tr("Mostra allegati"))):
            act(f"panel_{key}", text, icon, lambda k=key: self.panel(k))
        act("back", tr("Torna dove eri"), "arrow-left", lambda: self.view.travel(True), "Alt+Left",
            short=tr("Indietro"),
            tip=tr("Torna al punto che stavi guardando prima di un salto"), words=tr("precedente"))
        act("forward", tr("Vai di nuovo avanti"), "arrow-right", lambda: self.view.travel(False), "Alt+Right",
            short=tr("Avanti"))
        act("split_view", tr("Guarda due punti insieme"), "split", lambda v: self.tab.show_second(v), "F9",
            tr("Divide la finestra: a destra lo stesso documento, da scorrere a "
               "parte"), short=tr("Due viste"), check=True,
            words=tr("dividi vista confronto"))
        act("autoscroll", tr("Scorri da solo"), "move-vertical", lambda v: self.view.set_auto(v), "",
            tr("Il testo scorre da sé. Su e Giù cambiano la velocità, Spazio ferma"), short=tr("Scorri"), check=True,
            words=tr("automatico scorrimento"))
        act("reopen", tr("Riapri l'ultimo documento chiuso"), "history", self.reopen, "Ctrl+Shift+T", doc=False,
            tip=tr("Riapre la scheda chiusa per ultima, o i documenti dell'ultima volta"), words=tr("sessione"))
        act("find_folder", tr("Cerca in una cartella…"), "folder-search", self.find_folder, "Ctrl+Shift+F", doc=False,
            words=tr("trova dentro molti pdf"))
        act("side", tr("Mostra o nascondi pannello laterale"), "panel-left", self.toggle_side, "F4")
        act("bookmark", tr("Aggiungi segnalibro"), "bookmark", self.add_bookmark, "Ctrl+D")
        # modifica
        act("image_replace", tr("Sostituisci immagine…"), "replace", self.replace_image, short=tr("Sostituisci"))
        act("image_align", tr("Allinea immagine alla pagina…"), "align-center-vertical", self.align_image,
            short=tr("Allinea"),
            words=tr("centra destra sinistra"))
        act("image_export", tr("Estrai immagine…"), "download", self.export_image, short=tr("Estrai"))
        act("object_group", tr("Scegli tutto il disegno"), "layers", self.object_group, short=tr("Tutto il disegno"),
            tip=tr("Allarga la scelta a tutti i tratti dello stesso disegno, per esempio un logo"),
            words=tr("gruppo logo vettoriale"))
        act("object_style", tr("Colore e spessore degli oggetti…"), "palette", self.object_style, short=tr("Aspetto"),
            words=tr("riempimento contorno tratto linea"))
        act("delete_selected", tr("Elimina elemento scelto"), "trash-2", self.view_delete, short=tr("Elimina"))
        # pagine
        act("page_left", tr("Sposta pagine prima"), "arrow-left", lambda: self.shift_pages(-1), "Alt+Shift+Left",
            short=tr("Prima"))
        act("page_right", tr("Sposta pagine dopo"), "arrow-right", lambda: self.shift_pages(1), "Alt+Shift+Right",
            short=tr("Dopo"))
        act("page_delete", tr("Elimina pagine"), "trash-2", self.delete_pages, short=tr("Elimina"))
        act("page_rotate_l", tr("Ruota a sinistra"), "rotate-ccw", lambda: self.rotate(-90), "Ctrl+Shift+L",
            short=tr("Ruota a sin."))
        act("page_rotate_r", tr("Ruota a destra"), "rotate-cw", lambda: self.rotate(90), "Ctrl+Shift+R",
            short=tr("Ruota a des."))
        act("page_duplicate", tr("Duplica pagine"), "copy", lambda: self.pdf.duplicate_pages(self.chosen()),
            short=tr("Duplica"))
        act("page_blank", tr("Inserisci pagina vuota"), "file-plus", self.insert_blank, short=tr("Vuota"))
        act("page_insert", tr("Inserisci pagine da file…"), "file-plus-2", self.insert_files, short=tr("Da file"))
        act("page_extract", tr("Estrai pagine in un nuovo documento"), "file-output", self.extract, short=tr("Estrai"))
        act("split", tr("Dividi documento…"), "scissors", self.split, short=tr("Dividi"))
        act("merge", tr("Unisci file…"), "merge", self.merge, short=tr("Unisci"), doc=False, words=tr("combina"))
        act("images_to_pdf", tr("Crea PDF da immagini…"), "images", self.images_to_pdf, doc=False, short=tr("Da foto"),
            words=tr("foto"))
        act("crop", tr("Ritaglia margini…"), "minimize-2", self.crop, short=tr("Ritaglia"))
        act("numbers", tr("Numeri, intestazione e piè di pagina…"), "hash", lambda: self.stamp_pages(False),
            short=tr("Numeri"),
            words=tr("testata"))
        act("watermark", tr("Aggiungi filigrana…"), "droplets", lambda: self.stamp_pages(True), short=tr("Filigrana"))
        act("overlay", tr("Sovrapponi un PDF…"), "layers", self.overlay, short=tr("Sovrapponi"),
            words=tr("carta intestata"))
        act("layout", tr("Impagina per la stampa…"), "grid-2x2", self.layout_pages, short=tr("Impagina"),
            tip=tr("Più pagine per foglio, opuscolo, poster, pagine doppie, formato"),
            words=tr("opuscolo libretto poster a4 a3 fogli dividi metà"))
        act("booklet", tr("Crea opuscolo…"), "book-open", lambda: self.layout_pages("booklet"), words=tr("libretto"))
        act("poster", tr("Stampa come poster…"), "maximize", lambda: self.layout_pages("poster2"))
        # moduli
        act("next_field", tr("Campo successivo"), "chevron-right", self.next_field, "Ctrl+Shift+M",
            short=tr("Prossimo"),
            tip=tr("Va al prossimo campo da compilare. Poi usa Tab"))
        act("calc_field", tr("Calcolo del campo…"), "list-checks", self.calc_field, short=tr("Calcolo"),
            tip=tr("Fa riempire un campo da solo: somma, prodotto o media di altri campi"))
        act("delete_field", tr("Elimina campo…"), "trash-2", self.delete_field, short=tr("Elimina"))
        act("auto_fields", tr("Trova da solo i campi"), "wand-sparkles", self.auto_fields, short=tr("Automatico"),
            tip=tr("Riconosce righe, puntini e caselle da compilare e ci mette i "
                   "campi"), words=tr("modulo compilabile"))
        act("seal", tr("Metti la mia firma a mano…"), "pen-line", lambda: self.place_seal("Firma"), short=tr("A mano"),
            tip=tr("Scritta, disegnata o da una foto. Non è una firma digitale"), words=tr("autografa disegna scrivi"))
        act("initials", tr("Metti la mia sigla…"), "pencil", lambda: self.place_seal("Sigla"), short=tr("Sigla"),
            words=tr("iniziali"))
        act("flatten", tr("Rendi definitivi moduli e commenti"), "file", self.flatten, short=tr("Appiattisci"),
            words=tr("appiattisci"))
        # protezione
        act("redact_apply", tr("Applica oscuramento"), "eraser", self.apply_redactions, short=tr("Applica"),
            tip=tr("Rimuove per sempre ciò che sta sotto i riquadri"), words=tr("censura cancella"))
        act("scrub", tr("Rimuovi dati nascosti"), "shield", self.scrub, short=tr("Pulisci"),
            tip=tr("Toglie proprietà, script, allegati e miniature"), words=tr("metadati privacy"))
        act("protect", tr("Proteggi con password…"), "lock", self.protect, short=tr("Password"), words=tr("cifra"))
        act("unprotect", tr("Rimuovi protezione"), "lock-open", self.unprotect, short=tr("Sblocca"))
        act("sign", tr("Firma digitale…"), "signature", self.sign, short=tr("Firma"),
            words=tr("certificato p12 pfx pades cades p7m marca temporale"))
        act("sign_many", tr("Firma molti file…"), "signature", self.sign_many, doc=False, short=tr("Firma molti"),
            tip=tr("Una sola richiesta di password per tutto l'elenco"), words=tr("massiva serie lotto p7m"))
        act("verify", tr("Controlla firme"), "badge-check", self.verify, short=tr("Controlla"), words=tr("verifica"))
        act("measure_scale", tr("Scala delle misure…"), "ruler", self.measure_scale, short=tr("Scala"),
            words=tr("1:100 taratura"))
        # conversione
        act("watch_folder", tr("Cartella sorvegliata…"), "eye", self.watch_folder, doc=False, short=tr("Sorveglia"),
            tip=tr("Alleggerisce da sola i PDF che metti in una "
                   "cartella"), words=tr("automatica controlla comprimi peso"))
        act("batch", tr("Lavora su molti file…"), "files", self.batch, doc=False, short=tr("Molti file"),
            tip=tr("La stessa operazione su un gruppo di documenti"), words=tr("lotto serie cartella tutti"))
        act("text_to_pdf", tr("Da testo o Markdown a PDF…"), "file-text", self.text_to_pdf, doc=False,
            short=tr("Da testo"),
            words=tr("md txt"))
        act("web_to_pdf", tr("Da pagina web a PDF…"), "globe", self.web_to_pdf, doc=False, short=tr("Da web"),
            tip=tr("Stampa in PDF una pagina di internet"), words=tr("sito url html internet indirizzo link"))
        act("ocr", tr("Riconosci testo (OCR)…"), "scan-text", self.run_ocr, short="OCR",
            words=tr("scansione tesseract lingue"))
        act("deskew", tr("Raddrizza scansioni"), "scan-line", self.deskew, short=tr("Raddrizza"),
            words=tr("storto inclinato"))
        act("office_to_pdf", tr("Da Office o LibreOffice a PDF…"), "arrow-right-left", self.office_to_pdf, doc=False,
            short=tr("Da Office"),
            words=tr("docx xlsx pptx odt ods odp csv rtf libreoffice openoffice"))
        act("export_word", tr("Converti in Word o altro documento…"), "file-type", self.export_document,
            short=tr("In Word"),
            words=tr("docx pptx powerpoint odt ods odp epub libreoffice html md converti"))
        act("export_tables", tr("Converti le tabelle in Excel…"), "file-spreadsheet", self.export_tables,
            short=tr("In Excel"),
            words=tr("xlsx foglio di calcolo"))
        act("save_images", tr("Estrai tutte le immagini…"), "images", self.save_images, short=tr("Estrai foto"))
        act("gray", tr("Converti in scala di grigi"), "blend", self.gray, short=tr("Grigi"),
            words=tr("bianco e nero toner"))
        act("raster", tr("Trasforma le pagine in immagini…"), "camera", self.raster, short=tr("Solo immagini"),
            tip=tr("Copia fatta di sole immagini: il testo non si può copiare né modificare"), words=tr("rasterizza"))
        act("pdfa", tr("Converti in PDF/A per l'archivio…"), "archive", self.pdfa, short="PDF/A",
            words=tr("conservazione"))
        act("compare", tr("Confronta con una versione precedente…"), "git-compare", self.compare, short=tr("Confronta"),
            words=tr("differenze"))
        act("open_ocr", tr("Apri una scansione e riconosci il testo…"), "scan-text", self.open_ocr, doc=False)
        act("compress", tr("Riduci il peso…"), "gauge", self.compress, short=tr("Riduci"),
            words=tr("comprimi leggero dimensioni preset qualità ppi dpi email"))
        act("export_text", tr("Esporta testo…"), "file-text", self.export_text, short=tr("In testo"))
        act("export_images", tr("Esporta come immagini…"), "file-image", self.export_images, short=tr("In immagini"),
            words=tr("png jpg"))
        act("a11y", tr("Controllo accessibilità"), "accessibility", self.a11y, short=tr("Accessibile"))
        act("properties", tr("Proprietà…"), "info", self.properties, "Ctrl+I", short=tr("Proprietà"),
            words=tr("metadati titolo"))
        # programma
        for k, text, icon in (("system", tr("Tema: segui il sistema"), "monitor"), ("light", tr("Tema chiaro"), "sun"),
                              ("medium", tr("Tema intermedio"), "coffee"), ("dark", tr("Tema scuro"), "moon"),
                              ("contrast", tr("Tema ad alto contrasto"), "contrast")):
            act(f"theme_{k}", text, icon, lambda n=k: self.settings.set("theme", n), doc=False)
        act("settings", tr("Impostazioni…"), "settings", lambda: dialogs.SettingsDialog(self, self.settings).exec(),
            "Ctrl+,", doc=False)
        act("shortcuts", tr("Scorciatoie da tastiera"), "keyboard",
            lambda: dialogs.ShortcutsDialog(self, self.acts.values()).exec(), "F1", doc=False, words=tr("aiuto"))
        act("about", tr("Informazioni su {0}").format(APP_NAME), "info", lambda: dialogs.AboutDialog(self).exec(),
            doc=False)
        for k, (mode, text, icon) in enumerate(MODES):
            act(f"mode_{mode}", tr("Vai a {0}").format(text), icon, lambda m=mode: self.set_mode(m), f"Alt+{k + 1}")

    # ------------------------------------------------------------ costruzione
    def _build(self) -> None:
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.topbar = QFrame(objectName="topbar")
        top = QHBoxLayout(self.topbar)
        top.setContentsMargins(8, 6, 8, 0)
        self.menu_button = icon_button("menu", tr("Menu"))
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        top.addWidget(self.menu_button)
        self.tabs = QTabBar()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setExpanding(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabs.setDrawBase(False)
        self.tabs.setAccessibleName(tr("Documenti aperti"))
        self.tabs.addTab(tr("Inizio"))
        self.tabs.setTabButton(0, QTabBar.ButtonPosition.RightSide, None)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabMoved.connect(self._tab_moved)
        top.addWidget(self.tabs, 1)
        top.addWidget(self._tool_button("open", text=False))
        self.ask_button = button(tr("Cerca un comando"), "pill", "search", self.acts["palette"].trigger,
                                 self.acts["palette"].toolTip())
        top.addWidget(self.ask_button)
        self.theme_button = icon_button("sun", tr("Tema"))
        self.theme_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        top.addWidget(self.theme_button)
        outer.addWidget(self.topbar)

        self.modebar = QFrame(objectName="surface")
        self.modebar.setObjectName("toolbar")
        modes = QHBoxLayout(self.modebar)
        modes.setContentsMargins(8, 6, 8, 6)
        box = QWidget()
        flow = FlowLayout(box, margins=(0, 0, 0, 0))
        self.mode_buttons = {}
        self.mode_box = box
        for name, text, icon in MODES:
            b = QToolButton()
            b.setText(f" {text}")        # lo spazio stacca il testo dall'icona
            b.setAccessibleName(text)
            b.setProperty("role", "mode")
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.setToolTip(self.acts[f"mode_{name}"].toolTip())
            b.clicked.connect(lambda _=False, m=name: self.set_mode(m))
            theme.set_icon(b, icon)
            self.mode_buttons[name] = b
            flow.addWidget(b)
        modes.addWidget(box, 1)
        for name in ("undo", "redo", "find"):
            modes.addWidget(self._tool_button(name, text=False))
        self.save_button = button(tr("Salva"), icon="save", slot=self.acts["save"].trigger,
                                  tip=self.acts["save"].toolTip())
        modes.addWidget(self.save_button)
        outer.addWidget(self.modebar)

        self.toolstack = QStackedWidget()
        self.toolstack.setObjectName("toolbar")
        self.toolbars = {}
        self.color_buttons = []
        for mode, groups in GROUPS.items():
            bar = ToolStrip([(title, [self._bar_item(n) for n in names],
                              [self.acts[n] for n in names if n in self.acts]) for title, names in groups])
            self.toolbars[mode] = bar
            self.toolstack.addWidget(bar)
        outer.addWidget(self.toolstack)

        self.stack = QStackedWidget()
        self.home = Home(self.settings)
        self.home.openPath.connect(self.open_path)
        self.home.command.connect(self._from_home)
        self.stack.addWidget(self.home)
        self.home.find.setFocus()
        outer.addWidget(self.stack, 1)

        self.status = QFrame(objectName="statusbar")
        row = QHBoxLayout(self.status)
        row.setContentsMargins(12, 3, 8, 3)
        self.message = label(tr("Pronta"), "small")
        self.message.setAccessibleName(tr("Stato"))
        row.addWidget(self.message, 1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(theme.px(190))
        self.progress.setAccessibleName(tr("Avanzamento"))
        self.cancel_button = icon_button("x", tr("Interrompi"), self.cancel_job)
        self.watch_chip = button("", icon="eye", slot=self.watch_folder,
                                 tip=tr("La cartella sorvegliata è accesa: premi per cambiarla o spegnerla"))
        self.watch_chip.setProperty("role", "chip")
        row.addWidget(self.watch_chip)
        row.addWidget(self.progress)
        row.addWidget(self.cancel_button)
        self.progress.hide()
        self.cancel_button.hide()
        self.nav = QWidget()
        nav = QHBoxLayout(self.nav)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.addWidget(icon_button("chevron-left", tr("Pagina precedente"), lambda: self.view.go_to(self.view.page - 1)))
        self.page_box = QSpinBox()
        self.page_box.setAccessibleName(tr("Pagina"))
        self.page_box.setKeyboardTracking(False)
        self.page_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_box.valueChanged.connect(self._goto)
        nav.addWidget(self.page_box)
        self.count_label = label("", "small")
        nav.addWidget(self.count_label)
        nav.addWidget(icon_button("chevron-right", tr("Pagina successiva"),
                                  lambda: self.view.go_to(self.view.page + 1)))
        nav.addSpacing(10)
        nav.addWidget(self._tool_button("zoom_out", text=False))
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(0, 1000)
        self.zoom_slider.setFixedWidth(theme.px(120))
        self.zoom_slider.setAccessibleName(tr("Ingrandimento"))
        self.zoom_slider.valueChanged.connect(self._zoom_slide)
        nav.addWidget(self.zoom_slider)
        nav.addWidget(self._tool_button("zoom_in", text=False))
        self.zoom_label = label("100%", "small")
        self.zoom_label.setMinimumWidth(theme.px(44))
        nav.addWidget(self.zoom_label)
        row.addWidget(self.nav)
        outer.addWidget(self.status)
        self.toast = Toast(root)
        self.watcher = Watcher(self.settings, self)
        self.watcher.changed.connect(self._watching)
        self.watcher.made.connect(lambda name, a, b: self.say(summary(name, a, b), "ok"))
        self.watcher.failed.connect(lambda name,
                                    why: self.say(tr("Cartella sorvegliata: «{0}» saltato, {1}").format(name, why)))
        self._watching()

    def _bar_item(self, name: str) -> QWidget:
        if name == "*color":
            self.color_button = ColorButton(self.settings.get("annot_color"), tr("Colore"))
            self.color_button.picked.connect(self._color)
            return self.color_button
        if name == "*width":
            self.width_box = QSpinBox()
            self.width_box.setRange(1, 24)
            self.width_box.setValue(2)
            self.width_box.setSuffix(" pt")
            self.width_box.setAccessibleName(tr("Spessore"))
            self.width_box.setToolTip(tr("Spessore di penna, linee e forme"))
            self.width_box.valueChanged.connect(self._apply_tool)
            return self.width_box
        return self._tool_button(name)

    def _tool_button(self, name: str, text: bool = True) -> QToolButton:
        a = self.acts[name]
        b = QToolButton()
        b.setDefaultAction(a)
        b.setIconSize(QSize(theme.px(20), theme.px(20)))
        b.setAccessibleName(a.text())
        if text:
            b.setProperty("role", "tool")
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        return b

    def _menus(self) -> None:
        menu = QMenu(self)

        def add(names, target=menu) -> None:
            for n in names:
                target.addSeparator() if n == "|" else target.addAction(self.acts[n])

        add(("open", "reopen", "find_folder", "|", "save", "save_as", "print", "|"))
        hidden = {"*color", "*width"}
        for title, names in ((tr("Documento aperto"), ("undo", "redo", "|", "copy", "select_all", "find", "replace",
                                                       "|",
                                                   "bookmark", "side")),
                             (tr("Vista"), ("fit_width", "fit_page", "zoom_100", "zoom_in", "zoom_out", "|", "cols1",
                                        "cols2", "cols3", "split_view", "|", "back", "forward", "autoscroll", "|",
                                        "reader", "speak", "ruler", "colors", "fullscreen"))):
            add(names, menu.addMenu(title))
        for mode, title, icon in MODES[1:]:         # stessi nomi e stesso ordine delle barre
            sub = menu.addMenu(title)
            theme.set_icon(sub, icon)
            for k, (_, names) in enumerate(GROUPS[mode]):
                add((*(["|"] if k else []), *(n for n in names if n not in hidden)), sub)
        add(("properties", "|", "settings", "shortcuts", "about", "|", "close_tab", "quit"))
        self.menu_button.setMenu(menu)
        if paths.MACOS:
            self._mac_menus(menu)
        themes = QMenu(self)
        add([f"theme_{k}" for k in ("system", "light", "medium", "dark", "contrast")], themes)
        self.theme_button.setMenu(themes)

    def _mac_menus(self, menu: QMenu) -> None:
        """Le stesse voci anche nella barra dei menu in alto, come si usa su macOS."""
        role = QAction.MenuRole
        for name, kind in (("settings", role.PreferencesRole), ("about", role.AboutRole), ("quit", role.QuitRole)):
            self.acts[name].setMenuRole(kind)
        bar = self.menuBar()
        file = bar.addMenu(tr("File"))
        for a in menu.actions():
            if a.menu():
                bar.addMenu(a.menu())
            else:
                file.addAction(a)

    # ------------------------------------------------------------ stato
    @property
    def tab(self) -> DocTab | None:
        w = self.stack.currentWidget()
        return w if isinstance(w, DocTab) else None

    @property
    def view(self):
        return self.tab.view

    @property
    def pdf(self) -> PdfDoc:
        return self.tab.pdf

    def all_tabs(self) -> list[DocTab]:
        return [w for k in range(self.stack.count()) if isinstance(w := self.stack.widget(k), DocTab)]

    def _safe(self, fn) -> None:
        """Esegue un comando: gli errori diventano messaggi, mai chiusure improvvise."""
        try:
            fn()
        except Exception as exc:
            self.fail(exc)

    def fail(self, exc: Exception) -> None:
        if isinstance(exc, PdfError):
            tell(self, tr("Non riuscito"), str(exc), QMessageBox.Icon.Warning)
            return
        log.error("errore inatteso", exc_info=exc)
        text = tr("{0}: {1}\n\nIl documento è rimasto com'era prima del comando. I dettagli sono in:\n{2}")
        tell(self, tr("Qualcosa è andato storto"), text.format(type(exc).__name__, exc, log_file()),
             QMessageBox.Icon.Critical)

    def say(self, text: str, level: str = "info", action: str = "", slot=None) -> None:
        self.message.setText(text)
        self.toast.show_message(text, level, action, slot)

    def _sync(self) -> None:
        tab = self.tab
        has = tab is not None
        for a in self.acts.values():
            if a.property("doc"):
                a.setEnabled(has)
        self.modebar.setVisible(has and not self.isFullScreen())
        self.toolstack.setVisible(has and not self.isFullScreen())
        self.nav.setVisible(has)
        self.acts["ruler"].setChecked(self.settings.get("ruler"))
        if not has:
            self.setWindowTitle(APP_NAME)
            return
        pdf = tab.pdf
        self.acts["undo"].setEnabled(bool(pdf.undo_label()))
        self.acts["redo"].setEnabled(bool(pdf.redo_label()))
        undo, redo = pdf.undo_label(), pdf.redo_label()
        self.acts["undo"].setText(tr("Annulla {0}").format(undo.lower()) if undo else tr("Annulla"))
        self.acts["redo"].setText(tr("Ripeti {0}").format(redo.lower()) if redo else tr("Ripeti"))
        behind, ahead = tab.view.can_travel()
        self.acts["back"].setEnabled(behind)
        self.acts["forward"].setEnabled(ahead)
        self.acts["split_view"].setChecked(tab.second is not None and tab.second.isVisible())
        self.acts["save"].setEnabled(pdf.modified)
        self.save_button.setEnabled(pdf.modified)
        self.acts["reader"].setChecked(tab.reader.isVisible())
        self.acts[f"cols{tab.view.columns}"].setChecked(True)
        k = self.tabs.currentIndex()
        self.tabs.setTabText(k, ("• " if pdf.modified else "") + pdf.title.replace("&", "&&"))
        self.tabs.setTabToolTip(k, pdf.path or pdf.title)
        self.setWindowTitle(f"{pdf.title}{tr(' (modificato)') if pdf.modified else ''} – {APP_NAME}")
        self.page_box.blockSignals(True)
        self.page_box.setRange(1, max(1, pdf.count))
        self.page_box.setValue(tab.view.page + 1)
        self.page_box.blockSignals(False)
        self.count_label.setText(tr("di {0}").format(pdf.count))
        self._zoom(tab.view.zoom)
        for name, b in self.mode_buttons.items():
            b.setChecked(name == self.mode)
            theme.set_icon(b, next(i for m, _, i in MODES if m == name), "on_fill" if name == self.mode else "muted")

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        if not self.tab:
            return
        bar = self.toolbars[mode]
        self.toolstack.setCurrentWidget(bar)
        self._fit_toolbar()
        self.tab.show_grid(mode == "pages")
        self.use_tool(DEFAULT_TOOL.get(mode, "select"))
        self._sync()
        if mode == "forms":
            if self.pdf.is_xfa():
                self.say(tr("Questo modulo usa la tecnologia XFA di Adobe: potrebbe non essere compilabile "
                            "qui."), "warn")
            elif not any(self.pdf.widgets(i) for i in range(min(self.pdf.count, 40))):
                self.message.setText(tr("Nessun campo compilabile: puoi aggiungerne, oppure scrivere con Annota, "
                                        "Testo."))

    def _fit_modes(self) -> None:
        """Se i nomi non stanno su una riga resta scritto quello attivo; gli altri tengono icona e suggerimento."""
        def show(full: bool) -> int:
            for name, b in self.mode_buttons.items():
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if full or name == self.mode
                                     else Qt.ToolButtonStyle.ToolButtonIconOnly)
            return sum(b.sizeHint().width() + 4 for b in self.mode_buttons.values())
        if show(True) > self.width() - self.save_button.sizeHint().width() - theme.px(150):
            show(False)

    def _fit_toolbar(self) -> None:
        self._fit_modes()
        bar = self.toolstack.currentWidget()
        if bar:
            self.toolstack.setFixedHeight(bar.strip_height())

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit_toolbar()
        if self.toast.isVisible():
            self.toast.place()

    def use_tool(self, name: str) -> None:
        if not self.tab:
            return
        if name == "seal" and not self.view.seal:
            self.acts["t:select"].setChecked(True)
            self.place_seal("Firma")
            return
        home = next((m for m, names in TOOLBARS.items() if f"t:{name}" in names), self.mode)
        if name != "select" and f"t:{name}" not in TOOLBARS[self.mode] and home != self.mode:
            self.set_mode(home)
        if name in edit_tools() and not self._may_edit():
            name = "select"
        self.tool = name
        self.acts[f"t:{name}"].setChecked(True)
        view = self.view
        # con del testo già selezionato lo strumento agisce subito
        quick = name in ("highlight", "underline", "strikeout", "squiggly", "redact_text") and view.selection
        self._apply_tool()
        if quick and view.mark_selection("redact" if name == "redact_text" else name):
            self.use_tool("select")
            return
        self.message.setText(TOOLS[name][4])

    def _may_edit(self) -> bool:
        """Modificare un documento firmato rompe la firma: si chiede una volta sola."""
        tab = self.tab
        if not tab.pdf.signed or getattr(tab, "edit_ok", False):
            return True
        tab.edit_ok = ask(self, tr("Il documento è firmato"), tr("Modificare il contenuto rende non valide le firme "
                                                                 "presenti. "
                          "Commenti e moduli invece di solito sono consentiti."), tr("Modifica comunque"), danger=True)
        return tab.edit_ok

    def _apply_tool(self, *_a) -> None:
        if self.tab:
            view = self.view
            view.color, view.line_width = self.color_button.color, float(self.width_box.value())
            selection = view.selection
            view.set_tool(self.tool)
            view.selection = selection
            view.measure = self._measure_text

    def _color(self, value: str) -> None:
        self.settings.set("annot_color", value)
        sel = self.tab and self.view.selected
        if sel and hasattr(sel, "kind"):
            self._safe(lambda: self.pdf.set_annot_color(sel.page, sel.xref, _rgb(value)))
        self._apply_tool()

    def _setting(self, key: str) -> None:
        if key in ("theme", "ui_scale"):
            theme.apply(QApplication.instance(), self.settings.get("theme"), self.settings.get("ui_scale"))
            for b in self.findChildren(QToolButton):
                b.setIconSize(QSize(theme.px(20), theme.px(20)))
            for tab in self.all_tabs():
                tab.set_widths()
                tab.reader.restyle()
                tab._sync_rail()
                tab.view.viewport().update()
            icons = {"light": "sun", "medium": "coffee", "dark": "moon", "contrast": "contrast"}
            theme.set_icon(self.theme_button, icons[theme.key])
            self.home.refresh()
            self._sync()
            QTimer.singleShot(0, self._fit_toolbar)
        elif key == "ruler":
            self._sync()

    # ------------------------------------------------------------ schede
    def _add_tab(self, pdf: PdfDoc) -> DocTab:
        tab = DocTab(pdf, self.settings)
        self.stack.addWidget(tab)
        view = tab.view
        view.pageChanged.connect(lambda _i: self._sync_if(tab))
        view.zoomChanged.connect(lambda z: tab is self.tab and self._zoom(z))
        view.linkActivated.connect(self._link)
        view.message.connect(self.say)
        view.toolFinished.connect(lambda: self.use_tool("select"))
        tab.quick = QuickBar(view, self)
        view.blocks.done.connect(lambda r: self._safe(lambda: self._write_block(r)))
        view.regionDrawn.connect(lambda *a: self._safe(lambda: self._region(*a)))
        view.pointPicked.connect(lambda *a: self._safe(lambda: self._point(*a)))
        view.pointsDrawn.connect(lambda *a: self._safe(lambda: self._drawn(*a)))
        view.historyChanged.connect(lambda: self._sync_if(tab))
        view.autoStopped.connect(lambda: self.acts["autoscroll"].setChecked(False))
        view.contextRequested.connect(lambda *a: self._safe(lambda: self._context(*a)))
        view.failed.connect(self.fail)
        view.filesDropped.connect(lambda files: [self.open_path(f) for f in files])
        pdf.stateChanged.connect(lambda: self._sync_if(tab))
        pdf.pagesChanged.connect(lambda _p: QTimer.singleShot(0, lambda: self._sync_if(tab)))
        tab.toc.addRequested.connect(self.acts["bookmark"].trigger)
        tab.toc.failed.connect(self.fail)
        tab.toc.page = lambda: view.page
        tab.toc.renameRequested.connect(lambda k, t: self._safe(lambda: self._rename_bookmark(k, t)))
        tab.toc.fromTitles.connect(lambda: self._safe(self.bookmarks_from_titles))
        tab.search.replaceOne.connect(lambda *a: self._safe(lambda: self._replace_one(*a)))
        tab.search.replaceAll.connect(lambda *a: self._safe(lambda: self._replace_all(*a)))
        tab.search.markAll.connect(lambda hits: self._safe(lambda: self._mark_hits(hits)))
        tab.comments.editRequested.connect(lambda a: self._safe(lambda: self._edit_annot(a)))
        tab.comments.deleteRequested.connect(lambda a: self._safe(lambda: self.pdf.delete_annot(a.page, a.xref)))
        tab.comments.replyRequested.connect(lambda a: self._safe(lambda: self._reply(a)))
        tab.comments.stateRequested.connect(lambda a, state: self._safe(
            lambda: marks.set_state(self.pdf, a, state, self.settings.get("author"))))
        tab.comments.exportRequested.connect(lambda: self._safe(self.comments_summary))
        tab.signatures.verifyRequested.connect(self.acts["verify"].trigger)
        tab.signatures.saveRequested.connect(lambda r: self._safe(lambda: self._save_report(r)))
        tab.signatures.signRequested.connect(self.acts["sign"].trigger)
        tab.signatures.placeRequested.connect(lambda sig: self._safe(lambda: self._signature_place(sig)))
        tab.signatures.revisionRequested.connect(lambda sig: self._safe(lambda: self._signature_revision(sig)))
        tab.signatures.certRequested.connect(lambda sig: self._safe(lambda: self._signature_cert(sig)))
        tab.attachments.saveRequested.connect(lambda k: self._safe(lambda: self._save_attachment(k)))
        tab.attachments.addRequested.connect(lambda: self._safe(self._add_attachment))
        tab.attachments.deleteRequested.connect(lambda k: self._safe(lambda: self.pdf.delete_attachment(k)))
        tab.reader.failed.connect(lambda t: tell(self, tr("Voce non disponibile"), t))
        tab.reader.closed.connect(lambda: self._sync_if(tab))
        tab.grid.activatedPage.connect(lambda i: (self.set_mode("read"), self.view.go_to(i)))
        tab.grid.movePages.connect(lambda p, d: self._safe(lambda: self._move(p, d)))
        tab.thumbs.movePages.connect(lambda p, d: self._safe(lambda: self._move(p, d)))
        for lst in (tab.grid, tab.thumbs):
            lst.filesDropped.connect(lambda f, at: self._safe(lambda: self.pdf.insert_files(f, at)))
        tab.grid.menuRequested.connect(self._page_menu)
        k = self.tabs.addTab(pdf.title)
        self.tabs.setTabData(k, tab)
        self.tabs.setCurrentIndex(k)
        if self.tabs.currentIndex() == k:
            self._tab_changed(k)
        return tab

    def _sync_if(self, tab) -> None:
        if tab is self.tab and tab.pdf.doc is not None:
            self._sync()

    def _tab_changed(self, k: int) -> None:
        tab = self.tabs.tabData(k)
        for other in self.all_tabs():
            if other is not tab:
                other.reader.stop()
        self.stack.setCurrentWidget(tab if tab else self.home)
        if tab:
            self.set_mode(self.mode)
            if self.mode != "pages":
                tab.view.setFocus()
        self._sync()

    def _tab_moved(self, _a: int, _b: int) -> None:
        for k in range(self.tabs.count()):      # Inizio resta sempre la prima
            if self.tabs.tabData(k) is None and k != 0:
                self.tabs.blockSignals(True)
                self.tabs.moveTab(k, 0)
                self.tabs.blockSignals(False)
                break

    def close_tab(self, k: int) -> bool:
        tab = self.tabs.tabData(k)
        if tab is None:
            return False
        tab.view.close_editor()
        if tab.pdf.modified:
            self.tabs.setCurrentIndex(k)
            box = QMessageBox(QMessageBox.Icon.Question, tr("Salvare le modifiche?"),
                              tr("Salvare le modifiche a «{0}»?").format(tab.pdf.title), parent=self)
            box.setInformativeText(tr("Se non salvi, le modifiche andranno perse."))
            save = box.addButton(tr("Salva"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr("Non salvare"), QMessageBox.ButtonRole.DestructiveRole)
            box.setEscapeButton(box.addButton(tr("Annulla"), QMessageBox.ButtonRole.RejectRole))
            box.setDefaultButton(save)
            box.exec()
            role = box.buttonRole(box.clickedButton())
            if role == QMessageBox.ButtonRole.AcceptRole:
                try:
                    if not self.save():
                        return False
                except Exception as exc:
                    self.fail(exc)
                    return False
            elif role != QMessageBox.ButtonRole.DestructiveRole:
                return False
        if isinstance(self.job, ocr.OcrJob) and self.job.pdf is tab.pdf:
            self.cancel_job()
        path = tab.envelope or tab.pdf.path
        if path:
            self._closed = [*(p for p in self._closed if p != path), path][-20:]
        if tab.pdf.path and self.settings.get("restore_position"):
            self.settings.set_position(tab.pdf.path, tab.view.page)
        self.tabs.removeTab(k)
        self.stack.removeWidget(tab)
        tab.shutdown()
        tab.deleteLater()
        return True

    def closeEvent(self, e) -> None:
        opened = [t.envelope or t.pdf.path for t in self.all_tabs()]
        while self.tabs.count() > 1:
            if not self.close_tab(self.tabs.count() - 1):
                e.ignore()
                return
        self.cancel_job()
        self.watcher.timer.stop()
        if self.watcher.proc:
            self.watcher.proc.kill()
            self.watcher.proc.waitForFinished(2000)
        if any(opened):
            self.settings.set_session([p for p in opened if p])
        self.settings.sync()
        e.accept()

    # ------------------------------------------------------------ apertura e salvataggio
    def _folder(self) -> str:
        if self.tab and self.pdf.path:
            return os.path.dirname(self.pdf.path)
        recent = next((p for p in self.settings.recents() if os.path.isdir(os.path.dirname(p))), "")
        return os.path.dirname(recent) or str(Path.home())

    def reopen(self) -> None:
        paths = [self._closed.pop()] if self._closed else self.settings.session()
        paths = [p for p in paths if os.path.isfile(p)]
        if not paths:
            raise PdfError(tr("Non ci sono documenti da riaprire."))
        for p in paths:
            self.open_path(p)

    def open_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, tr("Apri"), self._folder(), ANY_FILTER)
        for f in files:
            self.open_path(f)

    def _from_home(self, name: str) -> None:
        """Dalla schermata iniziale: se serve un documento lo si sceglie, poi parte lo strumento."""
        if self.acts[name].property("doc"):
            path, _ = QFileDialog.getOpenFileName(self, self.acts[name].text().rstrip("…"), self._folder(), ANY_FILTER)
            if not path:
                return
            if path.lower().endswith(tools.OFFICE):
                self._convert_office(path, self.acts[name].trigger)
                return
            if not self.open_path(path):
                return
        self.acts[name].trigger()

    def open_path(self, path: str) -> DocTab | None:
        real = str(Path(path).resolve())
        for k in range(self.tabs.count()):
            tab = self.tabs.tabData(k)
            if tab and tab.pdf.path == real:
                self.tabs.setCurrentIndex(k)
                return tab
        if real.lower().endswith(tools.OFFICE):
            self._safe(lambda: self._convert_office(real))
            return None
        if real.lower().endswith(verifica.SIGNED):
            try:
                return self._open_signed(real)
            except Exception as exc:
                self.fail(exc)
                return None
        if real.lower().endswith(create.TEXT):
            self._safe(lambda: self._open_text(real))
            return self.tab
        pdf = self._load(path)
        if pdf is None:
            return None
        tab = self._add_tab(pdf)
        self.settings.add_recent(real)
        if pdf.path and self.settings.get("restore_position"):
            page = self.settings.position(pdf.path)
            if 0 < page < pdf.count:
                QTimer.singleShot(0, lambda: tab.view.go_to(page))
        if pdf.signed:
            self.verify(quiet=True)
        elif not any(pdf.has_text(i) for i in range(min(3, pdf.count))) and pdf.page(0).get_images():
            tab.show_banner(tr("Sembra una scansione: il testo non si può cercare né "
                               "ascoltare."), tr("Riconosci testo"),
                            self.acts["ocr"].trigger)
        elif any(pdf.widgets(i) for i in range(min(pdf.count, 10))):
            tab.show_banner(tr("Questo documento ha campi da compilare."), tr("Compila"),
                            lambda: (tab.banner.hide(), self.set_mode("forms"), self.view.next_field()))
        self.message.setText(tr("Aperto {0}").format(pdf.title))
        if pdf.repaired:
            self.say(tr("Il file era danneggiato: ho recuperato quello che si poteva. Salvane una copia."), "info",
                     tr("Salva copia"), self.acts["save_as"].trigger)
        return tab

    def _open_text(self, path: str) -> None:
        self._add_new(create.from_text(path), f"{Path(path).stem}.pdf")
        self.settings.add_recent(path)

    def web_to_pdf(self) -> None:
        text = QApplication.clipboard().text().strip()
        d = dialogs.WebDialog(self, text if text.startswith(("http://", "https://")) and len(text) < 2000 else "")
        if not d.exec():
            return
        url = d.url.text().strip()

        def done(folder: Path) -> None:
            data = (folder / "out.pdf").read_bytes()
            name = pymupdf.open("pdf", data).metadata.get("title") or tr("Pagina web")
            name = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).split())[:80].rstrip(" .") or tr("Pagina web")
            self._add_new(data, f"{name}.pdf")
            self.say(tr("Pagina trasformata in PDF: controlla e salva."), "ok")

        self.message.setText(tr("Apro la pagina e la stampo in PDF…"))
        self._process(["web", "{tmp}/out.pdf", "1" if d.header.isChecked() else "0"], url.encode(), done)

    def text_to_pdf(self) -> None:
        kinds = " ".join(f"*{k}" for k in create.TEXT)
        path, _ = QFileDialog.getOpenFileName(self, tr("Scegli un file di testo"), self._folder(),
                                              tr("Testo ({0})").format(kinds))
        if path:
            self._open_text(path)

    def _load(self, path: str) -> PdfDoc | None:
        """Apre un file chiedendo la password se serve."""
        real = str(Path(path).resolve())
        password, wrong = "", False
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            while True:
                try:
                    pdf = PdfDoc.open(path, password)
                    break
                except PasswordNeeded:
                    QApplication.setOverrideCursor(Qt.CursorShape.ArrowCursor)
                    intro = (tr("Password errata, riprova.") if wrong
                             else tr("«{0}» chiede una password.").format(os.path.basename(path)))
                    password = dialogs.TextDialog.get(self, tr("Documento protetto"), tr("Password"), ok=tr("Apri"),
                                                      password=True,
                                                      intro=intro)
                    QApplication.restoreOverrideCursor()
                    if password is None:
                        return None
                    wrong = True
        except PdfError as exc:
            QApplication.restoreOverrideCursor()
            QApplication.setOverrideCursor(Qt.CursorShape.ArrowCursor)
            self.settings.remove_recent(real)
            self.fail(exc)
            return None
        finally:
            QApplication.restoreOverrideCursor()
        return pdf

    def _add_new(self, data: bytes, title: str) -> DocTab:
        return self._add_tab(PdfDoc.from_bytes(data, title))

    def _checks_before_save(self) -> bool:
        pdf = self.pdf
        self.view.close_editor()
        if pdf.breaks_signature() and not ask(
                self, tr("La firma non sarà più valida"), tr("Le modifiche fatte cambiano i byte firmati. Per "
                                                             "conservare "
                "l'originale firmato scegli Annulla e poi Salva con nome."), tr("Salva comunque"), danger=True):
            return False
        n = pdf.redaction_count()
        return not n or ask(self, tr("Oscuramento non applicato"), tr("Ci sono {0} zone segnate ma non ancora "
                                                                      "oscurate: il contenuto sotto è ancora leggibile "
                                                                      "da chiunque.").format(n), tr("Salva così"),
                                                                      danger=True)

    def save(self) -> bool:
        pdf = self.pdf
        if not pdf.path:
            return self.save_as()
        if not self._checks_before_save():
            return False
        pdf.save()
        self.say(tr("Salvato."), "ok")
        return True

    def _ask_save(self, title: str, name: str, filters: str = PDF_FILTER, suffix: str = "pdf") -> str:
        dialog = QFileDialog(self, title, self._folder(), filters)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix(suffix)
        dialog.selectFile(name)
        return dialog.selectedFiles()[0] if dialog.exec() else ""

    def save_as(self) -> bool:
        if not self._checks_before_save():
            return False
        path = self._ask_save(tr("Salva con nome"), self.pdf.title)
        if not path:
            return False
        self.pdf.save(path)
        self.settings.add_recent(self.pdf.path)
        self.say(tr("Salvato in {0}").format(path), "ok")
        return True

    # ------------------------------------------------------------ comandi generali
    def undo(self) -> None:
        name = self.pdf.undo_label().lower()
        page = self.pdf.undo()
        if page is not None:
            self.view.go_to(page)
            self.message.setText(tr("Annullato: {0}").format(name))

    def redo(self) -> None:
        name = self.pdf.redo_label().lower()
        page = self.pdf.redo()
        if page is not None:
            self.view.go_to(page)
            self.message.setText(tr("Ripetuto: {0}").format(name))

    def copy(self) -> None:
        w = QApplication.focusWidget()
        if w is not self.view and hasattr(w, "copy"):
            w.copy()
        elif self.view.copy():
            self.message.setText(tr("Testo copiato"))
        else:
            self.message.setText(tr("Seleziona prima del testo"))

    def select_all(self) -> None:
        w = QApplication.focusWidget()
        if self.mode == "pages":
            self.tab.grid.select_pages(list(range(self.pdf.count)))
        elif w is not self.view and hasattr(w, "selectAll"):
            w.selectAll()
        elif self.tool == "object":
            self.view.pick_all_objects()
        else:
            self.view.select_page_text()

    def panel(self, key: str) -> None:
        if self.mode == "pages":
            self.set_mode("read")
        self.tab.show_panel(key)

    def toggle_side(self) -> None:
        if self.tab.sidebar.isVisible():
            self.tab.hide_panel()
        else:
            self.tab.show_panel("thumbs")

    def palette_(self) -> None:
        d = dialogs.CommandPalette(self, self.acts.values())
        top = self.mapToGlobal(self.rect().topLeft())
        d.move(top.x() + (self.width() - d.width()) // 2, top.y() + theme.px(90))
        if d.exec() and d.chosen:
            QTimer.singleShot(0, d.chosen.trigger)

    def _goto(self, n: int) -> None:
        if self.tab:
            if self.mode == "pages":
                self.tab.grid.select_pages([n - 1])
            self.view.go_to(n - 1)

    def _zoom(self, z: float) -> None:
        import math
        self.zoom_label.setText(f"{z * 100:.0f}%")
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(round(1000 * math.log(z / .1) / math.log(160)))
        self.zoom_slider.blockSignals(False)

    def _zoom_slide(self, v: int) -> None:
        if self.tab:
            self.view.set_zoom(.1 * 160 ** (v / 1000))

    def toggle_reader(self, on: bool) -> None:
        if self.mode == "pages":
            self.set_mode("read")
        self.tab.show_reader(on)
        self._sync()

    def speak(self) -> None:
        if not self.tab.reader.isVisible():
            self.toggle_reader(True)
        self.tab.reader.toggle()

    def cycle_colors(self) -> None:
        names = [v for _, v in dialogs.PAGE_COLOR_NAMES]
        now = names[(names.index(self.settings.get("page_colors")) + 1) % len(names)]
        self.settings.set("page_colors", now)
        self.message.setText(tr("Colori della pagina: ") + next(t for t, v in dialogs.PAGE_COLOR_NAMES if v == now))

    def toggle_fullscreen(self) -> None:
        full = not self.isFullScreen()
        self.showFullScreen() if full else self.showNormal()
        self.topbar.setVisible(not full)
        self.status.setVisible(not full)
        self._sync()
        if self.tab:
            self.tab.rail.setVisible(not full and self.mode != "pages")
            self.tab.sidebar.setVisible(not full and bool(self.tab.panel) and self.mode != "pages")
            if full:
                self.view.set_fit("page")
                self.view.setFocus()
                self.say(tr("Frecce per cambiare pagina, F11 per uscire."))

    def _link(self, link: dict) -> None:
        kind = link["kind"]
        if kind == pymupdf.LINK_URI:
            uri = link["uri"]
            url = QUrl(uri)
            if url.scheme() not in ("http", "https", "mailto"):
                self.say(tr("Collegamento bloccato per sicurezza: {0}").format(uri[:120]), "warn")
            elif ask(self, tr("Aprire il collegamento?"), uri, tr("Apri")):
                QDesktopServices.openUrl(url)
        elif kind in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED) and link.get("page", -1) >= 0:
            to = link.get("to")
            self.view.go_to(link["page"], to.y if to else None)
        else:
            self.say(tr("Questo collegamento porta a un altro file o programma: per sicurezza non lo apro."), "warn")

    def _context(self, what: str, data) -> None:
        if what == "edit_annot":
            self._edit_annot(data)
            return
        if what == "link":
            self._edit_link(*data)
            return
        menu = QMenu(self)
        sel, view = self.view.selected, self.view
        if sel is not None:
            if hasattr(sel, "kind"):
                menu.addAction(tr("Modifica testo del commento…"), lambda: self._safe(lambda: self._edit_annot(sel)))
                menu.addAction(tr("Rispondi…"), lambda: self._safe(lambda: self._reply(sel)))
            else:
                menu.addAction(self.acts["image_replace"])
                menu.addAction(self.acts["image_align"])
                menu.addAction(self.acts["image_export"])
            menu.addAction(tr("Elimina"), view.delete_selected)
        elif view.picked:
            menu.addAction(self.acts["object_group"])
            menu.addAction(self.acts["object_style"])
            menu.addAction(tr("Elimina"), view.delete_selected)
        elif view.selection:
            menu.addAction(self.acts["copy"])
            menu.addSeparator()
            for n in ("highlight", "underline", "strikeout", "redact_text"):
                menu.addAction(self.acts[f"t:{n}"])
        else:
            for n in ("select_all", "bookmark", "reader", "print", "properties"):
                menu.addAction(self.acts[n])
        menu.exec(data)

    def _page_menu(self, pos) -> None:
        menu = QMenu(self)
        for n in ("page_rotate_l", "page_rotate_r", "page_duplicate", "page_extract", "page_delete"):
            menu.addAction(self.acts[n])
        menu.exec(pos)

    def _edit_annot(self, a) -> None:
        text = dialogs.TextDialog.get(self, tr("Testo del commento"), tr("Testo"), a.text, multi=True, required=False)
        if text is not None:
            self.pdf.set_annot_text(a.page, a.xref, text)

    def add_bookmark(self) -> None:
        page = self.view.page
        words = self.view.selected_text() or next((t for t, _ in self.pdf.reading_text(page)),
                                                  tr("Pagina {0}").format(page + 1))
        title = dialogs.TextDialog.get(self, tr("Nuovo segnalibro"), tr("Nome per pagina {0}").format(page + 1),
                                       words[:60], ok=tr("Aggiungi"))
        if title:
            self.pdf.add_bookmark(title.strip(), page)
            self.panel("toc")

    def _rename_bookmark(self, index: int, old: str) -> None:
        title = dialogs.TextDialog.get(self, tr("Rinomina segnalibro"), tr("Nome"), old, ok=tr("Rinomina"))
        if title:
            self.pdf.edit_bookmark(index, title=title.strip())

    def bookmarks_from_titles(self) -> None:
        self._free()
        pdf = self.pdf
        if pdf.toc() and not ask(self, tr("Sostituire i segnalibri?"), tr(
                "Quelli che ci sono lasciano il posto ai titoli "
                                 "riconosciuti. Puoi annullare."), tr("Sostituisci")):
            return

        def done(folder: Path) -> None:
            toc = json.loads((folder / "toc.json").read_text(encoding="utf-8"))
            if not toc:
                self.say(tr("Non ho riconosciuto titoli in questo documento. Puoi aggiungere i segnalibri a mano."))
            elif pdf.doc is not None:
                pdf.replace_bookmarks(toc)
                self.say(tr("Segnalibri creati: {0}. Dai un'occhiata: li ho dedotti "
                            "dall'aspetto.").format(len(toc)), "ok")
        self.message.setText(tr("Cerco i titoli…"))
        self._process(["headings", "{tmp}/toc.json"], pdf.export_bytes(), done)

    # ------------------------------------------------------------ commenti
    def _reply(self, a) -> None:
        text = dialogs.TextDialog.get(self, tr("Rispondi"), tr("Risposta"), multi=True, ok=tr("Rispondi"),
                                      intro=a.text[:200])
        if text:
            marks.reply(self.pdf, a, text.strip(), self.settings.get("author"))
            self.panel("comments")

    def comments_summary(self) -> None:
        self.pdf.require(pymupdf.PDF_PERM_COPY, tr("copiare i commenti"))
        out = self._ask_save(tr("Salva il riepilogo"), tr("{0} - commenti.html").format(Path(self.pdf.title).stem),
                             tr("Pagina web (*.html);;Tabella per Excel (*.csv);;Testo (*.txt)"), "html")
        if out:
            n = marks.summary(self.pdf, out)
            self.say(tr("Riepilogo di {0} commenti pronto.").format(n), "ok", tr("Apri"),
                     lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(out)))

    # ------------------------------------------------------------ misure, firma a mano, collegamenti
    def _factor(self) -> tuple[float, str]:
        unit = self.settings.get("measure_unit")
        unit = unit if unit in marks.UNITS else "cm"
        try:
            return float(self.settings.get("measure_ratio")) / marks.UNITS[unit], unit
        except ValueError:
            return 1 / marks.UNITS[unit], unit

    def _measure_text(self, tool: str, points: list) -> str:
        kind = {"measure": "distance", "measure_path": "path", "measure_area": "area"}.get(tool)
        return marks.measured(kind, points, *self._factor()) if kind and len(points) > 1 else ""

    def measure_scale(self) -> None:
        sel, known = self.view.selected, 0
        if sel is not None and getattr(sel, "kind", "") == "Line" and marks.is_measure(self.pdf, sel.xref):
            known = marks.line_length(self.pdf, sel.page, sel.xref)
        d = dialogs.ScaleDialog(self, self.settings.get("measure_ratio"), self.settings.get("measure_unit"), known)
        if d.exec():
            ratio, unit = d.value()
            self.settings.set("measure_ratio", ratio)
            self.settings.set("measure_unit", unit)
            self.say(tr("Le prossime misure usano la scala 1:{0}.").format(ratio), "ok")

    def _drawn(self, tool: str, i: int, points: list) -> None:
        view, author = self.view, self.settings.get("author")
        if tool == "callout":
            text = dialogs.TextDialog.get(self, tr("Richiamo"), tr("Testo"), multi=True, ok=tr("Aggiungi"))
            if text:
                end = pymupdf.Point(points[1]) * self.pdf.page(i).rotation_matrix
                w, h = 170, 15 * (text.count("\n") + 1 + max(map(len, text.split("\n"))) // 30) + 8
                pw, ph = self.pdf.size(i)
                x = max(4, min(end.x if points[1][0] >= points[0][0] else end.x - w, pw - w - 4))
                y = max(4, min(end.y - h / 2, ph - h - 4))
                box = (pymupdf.Rect(x, y, x + w, y + h) * self.pdf.page(i).derotation_matrix).normalize()
                marks.add_callout(self.pdf, i, points[0], box, text, _rgb(view.color), author)
        elif tool.startswith("measure"):
            factor, unit = self._factor()
            kind = {"measure": "distance", "measure_path": "path", "measure_area": "area"}[tool]
            color = view.color if QColor(view.color).lightness() < 150 else "#1c5fd1"
            text = marks.add_measure(self.pdf, i, kind, points, _rgb(color), factor=factor, unit=unit, author=author)
            self.say(tr("Misura: {0}").format(text))
        else:
            marks.add_points(self.pdf, i, tool, points, _rgb(view.color), view.line_width, author)

    def place_seal(self, what: str, new: bool = False) -> None:
        """Firma o sigla: se ce n'è una ricordata si usa quella, altrimenti la si crea."""
        kept = None if new else unpack(self.settings.seal(what))
        if kept is None:
            d = SealDialog(self, what)
            if not d.exec():
                return
            kept = d.seal
            self.settings.set_seal(what, pack(kept) if d.keep.isChecked() else None)
        else:
            self.say(tr("{0} pronta: tocca dove metterla.").format(what), "info", tr("Cambiala"),
                     lambda: self._safe(lambda: self.place_seal(what, True)))
        self.view.seal = {**kept, "width": 150 if what == "Firma" else 46}
        self.use_tool("seal")

    def _edit_link(self, i: int, link: dict) -> None:
        d = dialogs.LinkDialog(self, self.pdf.count, link)
        if not d.exec():
            return
        if d.dropped:
            marks.delete_link(self.pdf, i, link)
        else:
            marks.set_link(self.pdf, i, None, d.target(), link)

    def _snapshot(self, i: int, rect) -> None:
        self.pdf.require(pymupdf.PDF_PERM_COPY, tr("copiare il contenuto"))
        image = self.pdf.render(i, 300 / 72, self.pdf.to_display(i, rect))
        QApplication.clipboard().setImage(image)

        def keep() -> None:
            out = self._ask_save(tr("Salva l'istantanea"), f"{Path(self.pdf.title).stem}_area.png", "PNG (*.png)",
                                 "png")
            if out and not image.save(out, "PNG"):
                raise PdfError(tr("Non riesco a scrivere {0}.").format(out))
        self.say(tr("Area copiata come immagine: puoi incollarla."), "ok", tr("Salva file"), lambda: self._safe(keep))

    # ------------------------------------------------------------ lavori su molti file
    def batch(self) -> None:
        d = BatchDialog(self, self.settings.get("ocr_langs"), self.settings)
        if self.tab and self.pdf.path:
            d.add([self.pdf.path])
        d.exec()
        if d.sign_files:
            self._sign(d.sign_files)
        elif d.compress_files:
            self._compress(d.compress_files)

    def find_folder(self) -> None:
        def show(path: str, page: int, words: str) -> None:
            if self.open_path(path):
                self.set_mode("read")
                self.view.go_to(page)
                self.panel("search")
                self.tab.search.field.setText(words)
        self.finder = FindDialog(self, self._folder())
        self.finder.openAt.connect(lambda *a: self._safe(lambda: show(*a)))
        self.finder.show()          # resta aperta: si passa da un risultato all'altro

    def auto_fields(self) -> None:
        if not self._may_edit():
            return
        n = autofields.create(self.pdf)
        if n:
            self.say(tr("Campi creati: {0}. Controlla i nomi e togli quelli di troppo.").format(n), "ok", tr("Annulla"),
                     self.acts["undo"].trigger)
        else:
            self.say(tr("Non ho trovato righe o caselle da compilare. Puoi aggiungere i campi a mano."))

    # ------------------------------------------------------------ strumenti che chiedono dati
    def _point(self, tool: str, i: int, pt) -> None:
        if tool == "note":
            text = dialogs.TextDialog.get(self, tr("Nuova nota"), tr("Testo"), multi=True, ok=tr("Aggiungi nota"))
            if text:
                self.pdf.add_note(i, tuple(pt), text, _rgb(self.view.color), self.settings.get("author"))
        elif tool in marks.TICKS:
            marks.add_tick(self.pdf, i, tool, tuple(pt), _rgb(self._ink()), 12, self.settings.get("author"))
        elif tool == "date":
            page = self.pdf.page(i)
            at = pymupdf.Point(pt) * page.rotation_matrix
            box = (pymupdf.Rect(at.x, at.y - 9, at.x + 70, at.y + 9) * page.derotation_matrix).normalize()
            self.pdf.add_freetext(i, box, marks.today(), _rgb(self._ink()), 11, self.settings.get("author"))

    def _ink(self) -> str:
        """Il colore scelto, se si legge sulla carta; altrimenti un inchiostro scuro."""
        return "#1a2130" if QColor(self.view.color).lightness() > 130 else self.view.color

    def _region(self, tool: str, i: int, rect) -> None:
        view, author = self.view, self.settings.get("author")
        if tool == "freetext":
            text = dialogs.TextDialog.get(self, tr("Casella di testo"), tr("Testo"), multi=True, ok=tr("Aggiungi"))
            if text:
                lines = text.count("\n") + 1
                shown = self.pdf.to_display(i, rect)
                need = pymupdf.Rect(shown.x0, shown.y0, shown.x1, max(shown.y1, shown.y0 + 12 * 1.35 * lines + 6))
                rect = (need * self.pdf.page(i).derotation_matrix).normalize()
                self.pdf.add_freetext(i, rect, text, _rgb(self._ink()), 12, author)
        elif tool == "area":
            marks.add_area(self.pdf, i, rect, _rgb(view.color), author)
        elif tool == "snapshot":
            self._snapshot(i, rect)
        elif tool == "link":
            d = dialogs.LinkDialog(self, self.pdf.count)
            if d.exec():
                marks.set_link(self.pdf, i, rect, d.target())
        elif tool == "seal":
            xref = marks.add_seal(self.pdf, i, self._shaped(i, rect), view.seal, author)
            self.use_tool("select")
            view.selected = next((a for a in self.pdf.annots(i) if a.xref == xref), None)
            view.selectionSettled.emit()
            view.viewport().update()
        elif tool == "stamp":
            names = ["APPROVATO", "BOZZA", "RISERVATO", "URGENTE", "PAGATO", "COPIA", "ANNULLATO"]
            text, ok = QInputDialog.getItem(self, tr("Timbro"), tr("Scegli o scrivi il testo:"), names, 0, True)
            if ok and text.strip():
                bad = text.upper() in ("URGENTE", "ANNULLATO", "RISERVATO")
                self.pdf.add_stamp(i, rect, text.strip(), _rgb("#b3261e" if bad else "#1d7040"), author)
        elif tool == "image_new":
            path, _ = QFileDialog.getOpenFileName(self, tr("Scegli immagine"), self._folder(), IMAGE_FILTER)
            if path:
                edit_ops.insert_image(self.pdf, i, rect, path)
                self.use_tool("image")
        elif tool == "qr_new":
            text = dialogs.TextDialog.get(self, tr("Codice QR"), tr("Indirizzo web o testo"), ok=tr("Crea codice"))
            if text:
                edit_ops.insert_qr(self.pdf, i, rect, text.strip())
                self.use_tool("image")
        elif tool.startswith("field_"):
            kind = tool[6:]
            name = dialogs.TextDialog.get(
                self, tr("Nuovo campo"), tr("Nome del campo"), ok=tr("Aggiungi"),
                intro=tr("Descrivi cosa va scritto: lo leggeranno anche gli screen reader."))
            if not name:
                return
            choices = None
            if kind == "combo":
                text = dialogs.TextDialog.get(self, tr("Voci dell'elenco"), tr("Una per riga"), multi=True,
                                              ok=tr("Crea elenco"))
                choices = [v.strip() for v in (text or "").splitlines() if v.strip()]
                if not choices:
                    return
            self.pdf.add_field(i, kind, rect, name.strip(), choices)

    def _shaped(self, i: int, rect) -> pymupdf.Rect:
        """Il riquadro trascinato, ristretto alle proporzioni della firma."""
        r, seal = self.pdf.to_display(i, rect), self.view.seal
        k = min(r.width / seal["w"], r.height / seal["h"])
        w, h = seal["w"] * k / 2, seal["h"] * k / 2
        c = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        return (pymupdf.Rect(c.x - w, c.y - h, c.x + w, c.y + h) * self.pdf.page(i).derotation_matrix).normalize()

    def _annot(self):
        sel = self.view.selected
        if sel is None or not hasattr(sel, "kind"):
            raise PdfError(tr("Scegli prima un commento o un disegno sulla pagina."))
        return sel

    def _chosen_text(self) -> str:
        text = " ".join(self.view.selected_text().split())
        if not text:
            raise PdfError(tr("Scegli prima del testo sulla pagina."))
        return text

    def find_selected(self) -> None:
        text = self._chosen_text()
        self.panel("search")
        self.tab.search.field.setText(text[:120])
        self.tab.search.start()

    def speak_selected(self) -> None:
        """Legge solo ciò che è scelto; premuto di nuovo si ferma."""
        if self.voice.state == "playing":
            self.voice.stop()
            return
        text = self._chosen_text()
        self.voice.lang, self.voice.rate = guess_language(text), self.settings.get("speech_rate")
        self.voice.start(sentences(text) or [text])

    def recolor_selected(self, value: str) -> None:
        sel = self._annot()
        self._safe(lambda: self.pdf.set_annot_color(sel.page, sel.xref, _rgb(value)))
        self.view.selected = next((a for a in self.pdf.annots(sel.page) if a.xref == sel.xref), None)
        self.view.selectionSettled.emit()

    def open_replace(self) -> None:
        self.panel("search")
        self.tab.search.show_replace(True)

    def _replace_one(self, hit, needle: str, new: str, options: dict) -> None:
        if self._may_edit():
            self._report(reflow.replace_one(self.pdf, hit.page, hit.quads[0].rect, needle, new, **options), new)

    def _replace_all(self, needle: str, new: str, options: dict) -> None:
        if not self._may_edit():
            return
        self.message.setText(tr("Sostituisco…"))
        self._busy(True, self.pdf.count)
        self.cancel_button.hide()
        try:
            r = reflow.replace_all(self.pdf, needle, new, list(range(self.pdf.count)), **options,
                                   progress=lambda n, tot: (self.progress.setMaximum(tot), self.progress.setValue(n),
                                                            self.progress.repaint()))
        finally:
            self._busy(False)
        notes = [tr("1 sostituzione.") if r["done"] == 1 else tr("{0} sostituzioni.").format(r['done'])]
        if r["skipped"]:
            notes.append(tr("{0} lasciate com'erano: riscriverle avrebbe rovinato altro.").format(r['skipped']))
        if r["font"]:
            notes.append(tr("Alcune lettere mancavano nel documento: ho usato {0}.").format(r['font']))
        if r["overflow"]:
            notes.append(tr("In {0} punti il testo è cresciuto e non c'è posto: controllali.").format(r['overflow']))
        self.say(" ".join(notes), "warn" if len(notes) > 1 else "ok", tr("Annulla"), self.acts["undo"].trigger)

    def _write_block(self, r: dict) -> None:
        """Ciò che esce dal riquadro di scrittura entra nella pagina."""
        block = r["block"]
        if block is None:
            reflow.insert(self.pdf, r["page"], r["point"], r["pieces"], r["width"], r["align"])
            self.message.setText(tr("Testo aggiunto"))
            return
        if r["text"]:
            move = reflow.page_delta(block, *r["move"])
            report = reflow.rewrite(self.pdf, block, r["pieces"], align=r["align"], width=r["width"], move=move)
        else:
            report = reflow.move_block(self.pdf, block, *r["move"])
        self._report(report, r["pieces"])

    def _report(self, report: dict, kept) -> None:
        notes = []
        if report["font"]:
            notes.append(tr("Il carattere originale non contiene tutte le lettere:") + " " + reflow.font_note(report))
        if report["overflow"]:
            notes.append(tr("Il testo è più lungo di prima e sotto non c'è posto: controlla che non copra altro."))
        if notes:
            mild = report.get("match") == "family" and not report["overflow"]
            self.say(" ".join(notes), "info" if mild else "warn", tr("Annulla modifica"), self.acts["undo"].trigger)
        elif not kept:
            self.say(tr("Testo eliminato."), "info", tr("Annulla"), self.acts["undo"].trigger)
        elif report["pushed"]:
            self.message.setText(tr("Testo modificato, {0} righe sotto spostate per fare "
                                    "posto").format(report["pushed"]))
        else:
            self.message.setText(tr("Testo modificato"))

    def _image(self):
        sel = self.view.selected
        if not isinstance(sel, edit_ops.ImageTarget):
            raise PdfError(tr("Scegli prima un'immagine: apri Modifica, premi Immagini e toccala."))
        return sel

    def replace_image(self) -> None:
        target = self._image()
        path, _ = QFileDialog.getOpenFileName(self, tr("Nuova immagine"), self._folder(), IMAGE_FILTER)
        if path:
            edit_ops.replace_image(self.pdf, target, path)

    def align_image(self) -> None:
        target = self._image()
        menu = QMenu(self)
        for name, x, y in ((tr("Al margine sinistro"), 0, None), (tr("Al centro in orizzontale"), .5, None),
                           (tr("Al margine destro"), 1, None), (tr("In alto"), None, 0), (tr("Al centro in verticale"),
                                                                                          None, .5),
                           (tr("In basso"), None, 1)):
            menu.addAction(name, lambda x=x, y=y: self._safe(lambda: self._align_image(target, x, y)))
        menu.exec(QCursor.pos())

    def _align_image(self, target, x: float | None, y: float | None, margin: float = 36) -> None:
        """Verso il bordo si lascia un margine; in entrambi i casi per come si vede la pagina."""
        pdf, i = self.pdf, target.page
        box, (w, h) = pdf.to_display(i, target.bbox), pdf.size(i)
        left = box.x0 if x is None else margin + x * (w - 2 * margin - box.width)
        top = box.y0 if y is None else margin + y * (h - 2 * margin - box.height)
        moved = pymupdf.Rect(left, top, left + box.width, top + box.height)
        edit_ops.place_image(pdf, target, tuple((moved * pdf.page(i).derotation_matrix).normalize()))

    def export_image(self) -> None:
        data, ext = edit_ops.image_bytes(self.pdf, self._image())
        path = self._ask_save(tr("Estrai immagine"), f"immagine.{ext}", tr("Immagine (*.{0})").format(ext), ext)
        if path:
            atomic_write(path, data)
            self.say(tr("Immagine salvata in {0}").format(path), "ok")

    def view_delete(self) -> None:
        if not self.view.delete_selected():
            self.say(tr("Scegli prima un'immagine, un oggetto o un'annotazione."))

    def _picked(self) -> list:
        if self.tool != "object":
            self.use_tool("object")
        found = self.view.picked_objects()
        if not found:
            raise PdfError(tr("Scegli prima un oggetto: toccalo con lo strumento Oggetti, oppure premi Tab."))
        return found

    def object_group(self) -> None:
        self._safe(lambda: (self._picked(), self.view.pick_group()))

    def object_style(self) -> None:
        self._safe(self._object_style)

    def _object_style(self) -> None:
        found = self._picked()
        paths = [o for o in found if o.kind == "path"]
        if not paths:
            raise PdfError(tr("Colore e spessore si cambiano solo ai tracciati. Qui hai scelto immagini o disegni "
                              "composti, che si possono spostare, ridimensionare ed eliminare."))
        d = dialogs.ObjectStyleDialog(self, sum(o.fill for o in paths), sum(o.stroke for o in paths))
        if not d.exec():
            return
        i = found[0].page
        done = objects.restyle(self.pdf, i, [o.index for o in found], **d.values())
        self.say(tr("Aspetto cambiato a {0} oggetti.").format(done), "ok")

    # ------------------------------------------------------------ pagine
    def chosen(self) -> list[int]:
        pages = self.tab.current_pages()
        if not pages:
            raise PdfError(tr("Scegli prima una o più pagine."))
        return pages

    def _select(self, pages: list[int]) -> None:
        self.tab.grid.select_pages(pages)

    def _move(self, pages: list[int], dest: int) -> None:
        at = self.pdf.move_pages(pages, dest)
        self._select(list(range(at, at + len(set(pages)))))
        self.view.go_to(at)

    def shift_pages(self, by: int) -> None:
        pages = self.chosen()
        self._move(pages, max(0, pages[0] - 1) if by < 0 else min(self.pdf.count, pages[-1] + 2))

    def delete_pages(self) -> None:
        pages = self.chosen()
        self.pdf.delete_pages(pages)
        self._select([min(pages[0], self.pdf.count - 1)])
        self.say(tr("{0} pagine eliminate.").format(len(pages)) if len(pages) > 1 else tr("Pagina eliminata."), "info",
                 tr("Annulla"),
                 self.acts["undo"].trigger)

    def rotate(self, by: int) -> None:
        pages = self.chosen()
        self.pdf.rotate(pages, by)
        self._select(pages)

    def insert_blank(self) -> None:
        last = self.chosen()[-1]
        self.pdf.insert_blank(last + 1, last)
        self._select([last + 1])

    def insert_files(self) -> None:
        at = (self.tab.current_pages() or [self.pdf.count - 1])[-1] + 1
        files, _ = QFileDialog.getOpenFileNames(self, tr("Inserisci da file"), self._folder(), OPEN_FILTER)
        if files:
            try:
                n = self.pdf.insert_files(files, at)
            except PasswordNeeded as exc:
                raise PdfError(tr("Uno dei file è protetto da password: aprilo e togli prima la protezione.")) from exc
            self._select(list(range(at, at + n)))

    def extract(self) -> None:
        pages = self.chosen()
        self._add_new(self.pdf.extract(pages), tr("{0} (estratto).pdf").format(Path(self.pdf.title).stem))

    def split(self) -> None:
        if self.pdf.count < 2:
            raise PdfError(tr("Il documento ha una sola pagina."))
        pdf = self.pdf
        d = dialogs.SplitDialog(self, pdf.count, sum(1 for level, _, _ in pdf.toc() if level == 1))
        if d.exec() and (folder := QFileDialog.getExistingDirectory(self, tr("Cartella"), self._folder())):
            parts = {"every": lambda: pdf.parts_every(d.every.value()),
                     "ranges": lambda: [(p, "") for p in d.parts()], "bookmarks": pdf.parts_bookmarks,
                     "blank": pdf.parts_blank, "size": lambda: pdf.parts_size(d.size.value() * 1_000_000)}
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                files = pdf.split(folder, parts[d.way.currentData()]())
            finally:
                QApplication.restoreOverrideCursor()
            self.say(tr("Creati {0} file in {1}").format(len(files), folder), "ok", tr("Apri cartella"),
                     lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)))

    def merge(self) -> None:
        d = dialogs.MergeDialog(self, [self.pdf.path] if self.tab and self.pdf.path else [])
        if d.exec():
            self._add_new(merge_files(d.files()), tr("Unito.pdf"))
            self.say(tr("File uniti: controlla e salva."), "ok")

    def images_to_pdf(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, tr("Scegli le immagini"), self._folder(), IMAGE_FILTER)
        if files:
            self._add_new(merge_files(files), f"{Path(files[0]).stem}.pdf")

    def crop(self) -> None:
        d = dialogs.CropDialog(self, self.pdf.count, (self.tab.current_pages() or [0])[0])
        if d.exec():
            self.pdf.crop(parse_ranges(d.pages.text(), self.pdf.count), d.margins())

    def stamp_pages(self, watermark: bool) -> None:
        d = dialogs.StampDialog(self, self.pdf.count, watermark)
        if d.exec():
            self.pdf.stamp_pages(parse_ranges(d.pages.text(), self.pdf.count), d.text.text(), watermark=watermark,
                                 size=d.size.value(), color=_rgb(d.color.color), opacity=.22 if watermark else 1,
                                 place=d.place.currentData(), first=d.first.value() or None)

    def overlay(self) -> None:
        d = dialogs.OverlayDialog(self, self.pdf.count)
        if d.exec():
            try:
                self.pdf.overlay(d.file.edit.text(), parse_ranges(d.pages.text(), self.pdf.count),
                                 under=d.where.currentData(), repeat=d.repeat.isChecked())
            except PasswordNeeded as exc:
                raise PdfError(tr("Il PDF da aggiungere è protetto: aprilo e togli prima la password.")) from exc

    def layout_pages(self, kind: str = "") -> None:
        d = dialogs.LayoutDialog(self, kind)
        if d.exec():
            self._produce(["layout", *d.values()], "impaginato", tr("Pronto: controlla l'anteprima, poi stampa o "
                                                                    "salva."))

    # ------------------------------------------------------------ moduli
    def next_field(self) -> None:
        if not self.view.next_field():
            self.say(tr("Questo documento non ha campi da compilare."))

    def delete_field(self) -> None:
        names = [(tr("{0} (pagina {1})").format(w.field_name, i + 1), i, w.xref)
                 for i in range(self.pdf.count) for w in self.pdf.widgets(i)]
        if not names:
            raise PdfError(tr("Questo documento non ha campi."))
        text, ok = QInputDialog.getItem(self, tr("Elimina campo"), tr("Campo:"), [n[0] for n in names], 0, False)
        if ok:
            _, i, xref = next(n for n in names if n[0] == text)
            self.pdf.delete_field(i, xref)

    def calc_field(self) -> None:
        if not self._may_edit():
            return
        fields = [(tr("{0} (pagina {1})").format(w.field_name, i + 1), i, w.xref, w.field_name)
                  for i in range(self.pdf.count) for w in self.pdf.widgets(i)
                  if w.field_type == pymupdf.PDF_WIDGET_TYPE_TEXT]
        if len(fields) < 2:
            raise PdfError(tr("Per un calcolo servono almeno due campi di testo: uno per il risultato e uno per i "
                              "numeri."))
        d = dialogs.CalcDialog(self, self.pdf, fields)
        if d.exec():
            i, xref, op, names, digits = d.values()
            self.pdf.set_calculation(i, xref, op, names, digits)
            self.say(tr("Calcolo applicato: prova a scrivere un numero nei campi.") if op else tr("Calcolo tolto."))

    def flatten(self) -> None:
        if ask(self, tr("Rendere definitivi moduli e commenti?"), tr("Diventano parte della pagina e non si potranno "
                                                                     "più "
               "modificare. Puoi ancora annullare finché non chiudi."), tr("Rendi definitivi")):
            self.pdf.flatten()

    # ------------------------------------------------------------ protezione e firme
    def _mark_hits(self, hits: list) -> None:
        if not self._may_edit():
            return
        with self.pdf.edit(tr("Segna risultati da oscurare"), {h.page for h in hits}):
            for h in hits:
                self.pdf.add_redaction(h.page, [q.rect for q in h.quads])
        self.set_mode("protect")
        self.say(tr("{0} risultati segnati. Controlla e poi premi Applica.").format(len(hits)), "warn")

    def apply_redactions(self) -> None:
        n = self.pdf.redaction_count()
        if not n:
            raise PdfError(tr("Non c'è ancora nulla da oscurare: usa Oscura testo oppure Oscura area."))
        if ask(self, tr("Oscurare {0} zone?").format(n), tr("Il contenuto coperto viene eliminato, insieme a titolo, "
                                                            "autore e altre "
               "proprietà. Dopo il salvataggio non si può più recuperare."), tr("Oscura per sempre"), danger=True):
            self.pdf.apply_redactions()
            self.say(tr("Contenuto rimosso. Salva per completare: conviene un nome nuovo, per tenere "
                        "l'originale."), "ok",
                     tr("Salva con nome"), self.acts["save_as"].trigger)

    def scrub(self) -> None:
        if ask(self, tr("Rimuovere i dati nascosti?"), tr("Toglie proprietà, allegati, script, miniature e risposte ai "
               "commenti. Le pagine non cambiano."), tr("Rimuovi")):
            self.pdf.scrub()
            self.say(tr("Dati nascosti rimossi."), "ok")

    def protect(self) -> None:
        self.pdf.require(pymupdf.PDF_PERM_MODIFY, tr("cambiare la protezione"))
        d = dialogs.ProtectDialog(self)
        if d.exec():
            self.pdf.protect(*d.values())
            self.say(tr("Protezione pronta: sarà attiva quando salvi."), "ok", tr("Salva"), self.acts["save"].trigger)

    def unprotect(self) -> None:
        if not self.pdf.metadata().get("encryption") and not self.pdf.encryption:
            self.say(tr("Questo documento non è protetto."))
            return
        self.pdf.unprotect()
        self.say(tr("La protezione sarà tolta quando salvi."), "info", tr("Salva"), self.acts["save"].trigger)

    def sign(self) -> None:
        pdf = self.pdf
        if pdf.redaction_count():
            raise PdfError(tr("Ci sono zone da oscurare non ancora applicate: completa prima l'oscuramento."))
        if pdf.modified and pdf.path:
            if not ask(self, tr("Salvare prima di firmare?"), tr("La firma si applica al file salvato."),
                       tr("Salva e continua")):
                return
            if not self.save():
                return
        with tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True) as tmp:
            source = pdf.path
            if not source:              # documento mai salvato: si firma una copia con lo stesso nome
                source = str(Path(tmp) / f"{Path(pdf.title).stem}.pdf")
                Path(source).write_bytes(pdf.export_bytes())
            self._sign([source], self.view.page, {source: pdf.password})

    def sign_many(self) -> None:
        self._sign([])

    def _sign(self, files: list[str], page: int = 0, passwords: dict[str, str] | None = None) -> None:
        hand = unpack(self.settings.seal("Firma"))
        d = SignDialog(self, self.settings, files, page=page, passwords=passwords,
                       hand=(lambda path: marks.seal_page(hand, path)) if hand else None)
        d.exec()
        if len(d.made) == 1 and self.open_path(d.made[0]):
            log.info("documento firmato")
            self.say(tr("Firma riuscita. Questa è la copia firmata."), "ok")

    def verify(self, quiet: bool = False) -> None:
        tab, pdf = self.tab, self.pdf
        if not quiet:
            self.panel("signatures")
        source = tab.envelope or (pdf.path if pdf.signed else "")
        if not source:
            tab.signatures.show_report(None)
            return
        if pdf.modified and not quiet:
            self.say(tr("Controllo il file salvato: le modifiche non ancora salvate non sono comprese."))
        tab.signatures.show_text(tr("Controllo le firme…"))
        self._check_signatures(tab, source, pdf.password, self._verified)

    def _check_signatures(self, target, path: str, password: str, done) -> None:
        job = _Verify(target, (path, password, self.settings.trusted_certs(), self.settings.get("verify_online")))
        job.setAutoDelete(False)
        self._verifiers.append(job)
        job.signals.done.connect(done)
        QThreadPool.globalInstance().start(job)

    def _verified(self, tab, result) -> None:
        self._verifiers = [j for j in self._verifiers if j.tab is not tab]
        if tab not in self.all_tabs():
            return
        if isinstance(result, Exception):
            tab.signatures.show_text(tr("Non riesco a controllare le firme di questo file."), again=True)
            return
        if tab.envelope and tab.pdf.signed:
            result.doc.note.append(tr("Anche il PDF dentro la busta è firmato: salvalo e riaprilo per controllare "
                                   "quelle firme."))
        tab.signatures.show_report(result, None if tab.envelope else sigview.places(tab.pdf.doc))
        tab.show_banner(result.summary, tr("Dettagli"), lambda: tab.show_panel("signatures"))

    def _signature_place(self, sig) -> None:
        place = sigview.places(self.pdf.doc).get(sig.campo)
        if place is None or place.page is None:
            raise PdfError(tr("Questa firma non ha un aspetto visibile: non c'è un punto della pagina da mostrare."))
        self.view.flash(place.page, place.rect)
        self.say(tr("La firma di {0} è a pagina {1}, nel riquadro evidenziato.").format(sig.firmatario,
                                                                                         place.page + 1))

    def _signed_parts(self) -> tuple[bytes, dict]:
        pdf = self.pdf
        if not pdf.path:
            raise PdfError(tr("Salva prima il documento: le firme si leggono dal file."))
        data = Path(pdf.path).read_bytes()
        return data, sigview.signed(data, pdf.password or "")

    def _signature_revision(self, sig) -> None:
        data, parts = self._signed_parts()
        part = parts.get(sig.campo)
        if part is None:
            raise PdfError(tr("Non trovo questa firma nel file salvato."))
        if part.whole:
            self.say(tr("Dopo la firma di {0} il file non è più cambiato: il documento aperto è già quello "
                        "firmato.").format(sig.firmatario), "ok")
            return
        old = PdfDoc.from_bytes(sigview.revision(data, part), tr("{0}, com'era alla firma di {1}.pdf").format(
            Path(self.pdf.title).stem, sig.firmatario), modified=False, password=self.pdf.password or "")
        now, then = self.pdf.count, old.count
        self._add_tab(old)
        extra = tr(" Aveva {0} pagine, adesso sono {1}.").format(then, now) if then != now else ""
        self.say(tr("Questa scheda mostra il documento com'era quando ha firmato {0}: ciò che è stato aggiunto dopo "
                    "non c'è. È una copia da consultare, il file firmato non cambia.").format(sig.firmatario) + extra)

    def _signature_cert(self, sig, parent=None) -> None:
        others: list[bytes] = []
        note = ""
        if sig.campo and parent is None:
            try:
                part = self._signed_parts()[1].get(sig.campo)
                others = part.certs if part else []
            except PdfError:
                others = []
        chain = sigview.chain(sig.cert_der, others)
        if not chain:
            raise PdfError(tr("Questa firma non porta con sé un certificato leggibile."))
        if len(chain) == 1:
            note = tr("Qui c'è solo il certificato di chi ha firmato: gli altri della catena, se servono, il "
                      "controllo li cerca nella Trusted List e in rete, ma non sono mostrati.")
        d = dialogs.CertificateDialog(parent or self, sig.firmatario, chain, note)
        d.saveRequested.connect(lambda ders, name: self._safe(lambda: self._save_certs(ders, name)))
        d.exec()

    def _save_certs(self, ders: list, name: str) -> None:
        safe = "".join(c if c.isalnum() or c in " -_." else "_" for c in name).strip() or "certificato"
        if len(ders) > 1:
            path = self._ask_save(tr("Salva la catena di certificati"), tr("{0}, catena.pem").format(safe),
                                  tr("Certificati PEM (*.pem)"), "pem")
        else:
            path = self._ask_save(tr("Salva il certificato"), f"{safe}.cer",
                                  tr("Certificato (*.cer);;Certificato PEM (*.pem)"), "cer")
        if not path:
            return
        binary = len(ders) == 1 and not path.lower().endswith(".pem")
        atomic_write(path, ders[0] if binary else sigview.pem(ders))
        self.say(tr("Certificato salvato in {0}").format(path), "ok")

    def _save_report(self, report) -> None:
        name = tr("Verifica {0}.html").format(Path(report.doc.nome).stem)
        path = self._ask_save(tr("Salva rapporto"), name, tr("Pagina HTML (*.html);;Testo (*.txt)"), "html")
        if path:
            verifica.save_report(report, path)
            self.say(tr("Rapporto salvato in {0}").format(path), "ok")

    def _open_signed(self, path: str) -> DocTab | None:
        """Busta .p7m con un PDF: lo apre in una scheda. Altri contenuti: mostra le firme e permette di estrarli."""
        name, data = "", b""
        if path.lower().endswith(".p7m"):
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                name, data = verifica.content(path)
            except PdfError as exc:
                log.info("busta senza contenuto: %s", exc)     # firma separata: si può comunque controllare
            finally:
                QApplication.restoreOverrideCursor()
        self.settings.add_recent(path)
        if path.lower().endswith(".xml"):
            data = Path(path).read_bytes()
        if create.is_invoice(data):
            title = Path(name or path).name
            tab = self._add_new(create.from_invoice(data, title), f"{Path(title).stem}.pdf")
            if name or b"Signature" in data:
                tab.envelope = path
                self.verify(quiet=True)
            return tab
        if path.lower().endswith(".xml"):
            data = b""
        if data[:1024].find(b"%PDF-") >= 0:
            tab = self._add_new(data, name)
            tab.envelope = path
            self.verify(quiet=True)
            return tab
        dialog = dialogs.SignedFileDialog(self, path, name)
        dialog.panel.saveRequested.connect(self._save_report)
        dialog.panel.certRequested.connect(lambda sig: self._safe(lambda: self._signature_cert(sig, dialog)))

        def verified(target, result) -> None:
            self._verifiers = [j for j in self._verifiers if j.tab is not target]
            if isinstance(result, Exception):
                dialog.panel.show_text(tr("Non riesco a controllare le firme di questo file."), again=True)
            else:
                dialog.panel.show_report(result)

        def check() -> None:
            dialog.panel.show_text(tr("Controllo le firme…"))
            self._check_signatures(dialog, path, "", verified)

        dialog.panel.verifyRequested.connect(check)
        check()
        if dialog.exec() and data:
            out = self._ask_save(tr("Estrai il documento firmato"), name, tr("Tutti i file (*)"), Path(name).suffix[1:])
            if out:
                atomic_write(out, data)
                self.say(tr("Salvato in {0}").format(out), "ok", tr("Apri cartella"), lambda: QDesktopServices.openUrl(
                    QUrl.fromLocalFile(os.path.dirname(out))))
        return None

    def _save_attachment(self, k: int) -> None:
        info = self.pdf.attachments()[k]
        name = os.path.basename((info.get("ufilename") or info.get("filename") or "allegato").replace("\\", "/"))
        path = self._ask_save(tr("Salva allegato"), name, tr("Tutti i file (*)"), "")
        if path:
            atomic_write(path, self.pdf.attachment_data(k))
            self.say(tr("Allegato salvato. Aprilo solo se ti fidi di chi te lo ha mandato."), "ok")

    def _add_attachment(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Allega file"), self._folder())
        if path:
            self.pdf.add_attachment(path)

    # ------------------------------------------------------------ lavori lunghi
    def _busy(self, on: bool, total: int = 0) -> None:
        self.progress.setVisible(on)
        self.cancel_button.setVisible(on)
        self.progress.setRange(0, total)
        self.progress.setValue(0)

    def _free(self) -> None:
        if self.job is not None:
            raise PdfError(tr("C'è già un'operazione in corso: aspetta che finisca o interrompila."))

    def cancel_job(self) -> None:
        job = self.job
        if isinstance(job, ocr.OcrJob):
            job.cancel()
            self.message.setText(tr("Mi fermo appena finite le pagine in lavorazione…"))
        elif isinstance(job, QProcess):
            try:
                if paths.WINDOWS:                              # anche LibreOffice e Ghostscript
                    paths.run(["taskkill", "/T", "/F", "/PID", str(job.processId())])
                else:
                    os.killpg(job.processId(), signal.SIGKILL)
            except OSError:
                job.kill()

    def run_ocr(self) -> None:
        self._free()
        if not ocr.languages():
            tell(self, tr("Serve Tesseract"), ocr.install_hint())
            return
        pdf, tab = self.pdf, self.tab
        if not self._may_edit():
            return
        scans = [i for i in range(pdf.count) if not pdf.has_text(i)]
        d = dialogs.OcrDialog(self, pdf.count, scans, self.settings.get("ocr_langs"))
        if not d.exec():
            return
        self.settings.set("ocr_langs", d.langs())
        self.job = job = ocr.OcrJob(pdf, d.chosen(), d.langs(), self)
        self._busy(True, len(job.pages))
        tab.banner.hide()
        self.message.setText(tr("Riconosco il testo…"))
        job.progress.connect(lambda n, tot: (self.progress.setValue(n),
                                             self.message.setText(tr("Riconosco il testo: {0} di {1} pagine").format(n,
                                                                                                                     tot))))
        job.finished.connect(self._ocr_done)
        try:
            job.start()
        except Exception:
            self.job = None
            self._busy(False)
            raise

    def _ocr_done(self, n: int, error: str) -> None:
        self.job = None
        self._busy(False)
        if n:
            self.say(tr("Testo riconosciuto su {0} pagine. Ora puoi cercare, copiare e ascoltare.").format(n), "ok")
        elif error:
            self.fail(PdfError(tr("Riconoscimento non riuscito: {0}").format(error)))
        else:
            self.message.setText(tr("Riconoscimento interrotto"))

    def open_ocr(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Apri una scansione"), self._folder(), OPEN_FILTER)
        if path and self.open_path(path):
            self.run_ocr()

    def _count(self, line: str) -> None:
        done, _, total = line.partition("/")
        if done.isdigit() and total.isdigit():
            self.progress.setRange(0, int(total))
            self.progress.setValue(int(done))

    def _process(self, args: list[str], source: bytes, done, password: str = "",
                 extra: dict[str, bytes] | None = None) -> None:
        """Lancia il nostro stesso programma come processo di lavoro."""
        self._free()
        tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        src = Path(tmp.name) / "in.pdf"
        src.write_bytes(source)
        for name, data in (extra or {}).items():
            (Path(tmp.name) / name).write_bytes(data)
        cmd = worker.command(args[0], str(src), *[a.replace("{tmp}", tmp.name) for a in args[1:]])
        proc = QProcess(self)
        self.job = proc

        def read() -> None:
            for line in bytes(proc.readAllStandardOutput()).decode(errors="replace").splitlines():
                self._count(line)

        def end(code: int, status) -> None:
            self.job = None
            self._busy(False)
            err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
            proc.deleteLater()
            try:
                if status != QProcess.ExitStatus.NormalExit:
                    self.message.setText(tr("Operazione interrotta"))
                elif code == 3:
                    self.message.setText("")
                    raise PdfError(err)
                elif code:
                    raise PdfError(tr("Operazione non riuscita: {0}").format(err[-300:]))
                else:
                    done(Path(tmp.name))
            except Exception as exc:
                self.fail(exc)
            finally:
                tmp.cleanup()

        proc.readyReadStandardOutput.connect(read)
        proc.finished.connect(end)
        self._busy(True)
        proc.start(cmd[0], cmd[1:])
        proc.write(f"{self.pdf.password if self.tab else ''}\n{password}\n".encode())
        proc.closeWriteChannel()

    def compress(self) -> None:
        pdf = self.pdf
        with tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True) as tmp:
            source = pdf.path
            if not source or pdf.modified:      # si comprime ciò che si vede, anche se non è ancora salvato
                source = str(Path(tmp) / f"{Path(pdf.title).stem}.pdf")
                Path(source).write_bytes(pdf.export_bytes())
            self._compress([source], {source: pdf.password})

    def watch_folder(self) -> None:
        d = WatchDialog(self, self.watcher)
        if d.exec():
            d.apply()
            if self.watcher.active:
                self.say(tr("Sorveglio «{0}»: le copie leggere vanno in "
                            "«Alleggeriti».").format(Path(self.watcher.folder).name),
                         "ok")
            else:
                self.say(tr("Cartella sorvegliata spenta."))

    def _watching(self) -> None:
        on = self.watcher.active
        self.watch_chip.setVisible(on)
        if on:
            text = tr("Sorveglio: {0}").format(Path(self.watcher.folder).name)
            self.watch_chip.setText(f" {text}")
            self.watch_chip.setAccessibleName(tr("{0}. Cartella sorvegliata accesa").format(text))

    def _compress(self, files: list[str], passwords: dict[str, str] | None = None) -> None:
        d = CompressDialog(self, self.settings, files, passwords)
        d.exec()
        if len(d.made) == 1:
            self.say(tr("Copia leggera salvata."), "ok", tr("Apri"), lambda: self.open_path(d.made[0]))
        elif d.made:
            self.say(tr("Salvate {0} copie leggere.").format(len(d.made)), "ok")

    def export_images(self) -> None:
        self.pdf.require(pymupdf.PDF_PERM_COPY, tr("esportare le pagine"))
        d = dialogs.ImagesDialog(self, self.pdf.count)
        if not d.exec():
            return
        folder = QFileDialog.getExistingDirectory(self, tr("Cartella"), self._folder())
        if not folder:
            return
        pages = parse_ranges(d.pages.text(), self.pdf.count)
        self._process(["images", folder, Path(self.pdf.title).stem, str(d.dpi.value()), d.fmt.currentData(),
                       ",".join(map(str, pages))], self.pdf.export_bytes(),
                      lambda _t: self.say(tr("{0} immagini create in {1}").format(len(pages), folder), "ok",
                                          tr("Apri cartella"),
                                          lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder))))

    def _produce(self, args: list[str], suffix: str, message) -> None:
        """Lavoro che crea un documento nuovo e lo apre in un'altra scheda."""
        self._free()
        pdf = self.pdf
        pdf.require(pymupdf.PDF_PERM_COPY, tr("crearne una versione trasformata"))
        name = f"{Path(pdf.title).stem} ({suffix}).pdf"

        def done(folder: Path) -> None:
            info = self._info(folder)
            text = message(info) if callable(message) else message
            if text is None:
                return
            self._add_new((folder / "out.pdf").read_bytes(), name)
            self.say(text, "ok")

        self.message.setText(tr("Preparo il documento…"))
        self._process(["new", "{tmp}/out.pdf", *args], pdf.export_bytes(), done)

    @staticmethod
    def _info(folder: Path) -> dict:
        path = folder / "info.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def gray(self) -> None:
        self._produce(["gray"], "grigi", tr("Ecco la versione in scala di grigi."))

    def raster(self) -> None:
        if ask(self, tr("Trasformare le pagine in immagini?"), tr("Crea una copia che si legge ma non si copia né si "
               "modifica. Pesa di più e gli screen reader non possono leggerla. L'originale non cambia."),
               tr("Crea copia")):
            self._produce(["raster", "200"], "immagini", tr("Copia fatta di sole immagini pronta da salvare."))

    def deskew(self) -> None:
        def message(info: dict) -> str | None:
            n = info.get("count", 0)
            if not n:
                self.say(tr("Nessuna pagina da raddrizzare: funziona sulle scansioni senza testo riconosciuto."))
                return None
            return tr("{0} pagine raddrizzate.").format(n) if n > 1 else tr("Una pagina raddrizzata.")
        self._produce(["deskew"], "raddrizzato", message)

    def compare(self) -> None:
        self._free()
        self.pdf.require(pymupdf.PDF_PERM_COPY, "confrontarlo")
        path, _ = QFileDialog.getOpenFileName(self, tr("Scegli la versione precedente"), self._folder(), PDF_FILTER)
        other = self._load(path) if path else None
        if other is None:
            return
        try:
            other.require(pymupdf.PDF_PERM_COPY, "confrontarlo")
            title, password, source = other.title, other.password, other.export_bytes()
        finally:
            other.close()
        pdf = self.pdf

        def done(folder: Path) -> None:
            n = self._info(folder)["count"]
            self._add_new((folder / "out.pdf").read_bytes(), tr("Confronto {0}.pdf").format(Path(pdf.title).stem))
            self.say(tr("I due documenti sono uguali.") if not n else tr("Trovata una differenza.") if n == 1 else
                     tr("Trovate {0} differenze: l'elenco è nella prima pagina.").format(n), "ok")

        self.message.setText(tr("Confronto i documenti…"))
        self._process(["new", "{tmp}/out.pdf", "compare", "{tmp}/old.pdf", title, pdf.title], pdf.export_bytes(), done,
                      password, {"old.pdf": source})

    def _save_result(self, args: list[str], out: str, name: str, message) -> None:
        """Lavoro che scrive un solo file nel posto scelto."""
        def done(folder: Path) -> None:
            atomic_write(out, (folder / name).read_bytes())
            self.say(message(self._info(folder)), "ok", tr("Apri"),
                     lambda: self.open_path(out) if name.endswith(".pdf")
                     else QDesktopServices.openUrl(QUrl.fromLocalFile(out)))
        self._process(args, self.pdf.export_bytes(), done)

    def export_document(self, kind: str = "") -> None:
        self._free()
        pdf = self.pdf
        pdf.require(pymupdf.PDF_PERM_COPY, tr("copiare il testo"))
        scans = sum(1 for i in range(pdf.count) if not pdf.has_text(i))
        from .layout import is_a4
        other = any(not is_a4(*pdf.size(i)) for i in range(pdf.count))
        d = dialogs.ConvertDialog(self, pdf.count, scans, kind or self.settings.get("convert_kind"),
                                  self.settings.get("ocr_langs"), bool(tools.find_office()),
                                  self.settings.get("convert_style"), other, self.settings.get("convert_a4"))
        if not d.exec():
            return
        kind, langs, pages, style = d.kind.currentData(), d.ocr_langs(), d.chosen(), d.layout_style()
        if kind in d.TEXTS:
            self.settings.set("convert_style", style)
        if other and kind in d.PAGED:
            self.settings.set("convert_a4", bool(d.paper()))
        stem = Path(pdf.title).stem
        out = self._ask_save(tr("Salva il documento convertito"), f"{stem}.{kind}",
                             f"{d.kind.currentText()} (*.{kind})", kind)
        if not out:
            return
        if kind not in ("xlsx", "ods", "xls"):
            self.settings.set("convert_kind", kind)

        def message(info: dict) -> str:
            if "count" in info:
                return tr("Tabelle esportate: {0}.").format(info['count']) + (
                    tr(" Erano senza bordi, quindi le colonne sono dedotte: controllale.") if info["guessed"] else "")
            text = tr("Creato {0}.").format(os.path.basename(out))
            if info.get("fixed"):
                text += tr(" Pagine a posizione fissa, perché sono molto disegnate: per il testo continuo scegli " \
                        "Scorrevole.") if style == "auto" else tr(" Pagine a posizione fissa.")
            if info["read"]:
                text += tr(" Testo letto da {0} scansioni: controllalo.").format(info['read'])
            if info["scans"]:
                text += tr(" {0} pagine sono rimaste immagini.").format(info['scans'])
            return text
        self.message.setText(tr("Leggo le scansioni e ricostruisco le "
                                "pagine…") if langs else tr("Ricostruisco le pagine…"))
        chosen = "" if len(pages) == pdf.count else ",".join(map(str, pages))
        self._save_result(["document", f"{{tmp}}/out.{kind}", kind, stem, langs, chosen, style, d.paper()],
                          out, f"out.{kind}",
                          message)

    def export_tables(self) -> None:
        self.export_document("xlsx")

    def save_images(self) -> None:
        self._free()
        self.pdf.require(pymupdf.PDF_PERM_COPY, tr("estrarre le immagini"))
        folder = QFileDialog.getExistingDirectory(self, tr("Cartella"), self._folder())
        if not folder:
            return

        def done(tmp: Path) -> None:
            n = self._info(tmp)["count"]
            if n:
                self.say(tr("Immagini estratte: {0}, in {1}").format(n, folder), "ok", tr("Apri cartella"),
                         lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)))
            else:
                self.say(tr("Il documento non contiene immagini da estrarre."))
        self._process(["save_images", folder, Path(self.pdf.title).stem], self.pdf.export_bytes(), done)

    def pdfa(self) -> None:
        self._free()
        if not paths.find("gs"):
            tell(self, tr("Serve Ghostscript"), tools.install_hint("Ghostscript", "gs"))
            return
        pdf = self.pdf
        pdf.require(pymupdf.PDF_PERM_COPY, "convertirlo")
        if pdf.signed and not ask(self, tr("Il documento è firmato"), tr(
                "La copia PDF/A non conserva le firme."), tr("Continua")):
            return
        out = self._ask_save(tr("Salva copia PDF/A"), f"{Path(pdf.title).stem}_pdfa.pdf")
        if out:
            self.message.setText(tr("Creo il PDF/A…"))
            self._save_result(["pdfa", "{tmp}/out.pdf"], out, "out.pdf", lambda _i: (
                tr("Copia PDF/A-2b creata. Se serve per obblighi di legge, falla controllare con veraPDF.")))

    def office_to_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Scegli il documento"), self._folder(), OFFICE_FILTER)
        if path:
            self._convert_office(path)

    def _convert_office(self, path: str, then=None) -> None:
        self._free()
        if not tools.find_office():
            tell(self, tr("Serve LibreOffice"), tools.install_hint("LibreOffice", "soffice"))
            return

        def done(folder: Path) -> None:
            stem = Path(path).stem
            self._add_new((folder / f"{stem}.pdf").read_bytes(), f"{stem}.pdf")
            self.say(tr("Convertito in PDF con LibreOffice: controlla e salva."), "ok")
            if then:
                then()
        self.message.setText(tr("Converto {0}…").format(os.path.basename(path)))
        self._process(["office", path, "{tmp}"], b"", done)

    def export_text(self) -> None:
        text = self.pdf.text()
        if not text.strip("\f\n "):
            raise PdfError(tr("Il documento non contiene testo: usa prima Riconosci testo."))
        path = self._ask_save(tr("Esporta testo"), f"{Path(self.pdf.title).stem}.txt", tr("Testo (*.txt)"), "txt")
        if path:
            atomic_write(path, text.encode())
            self.say(tr("Testo esportato in {0}").format(path), "ok")

    def a11y(self) -> None:
        dialogs.AccessibilityDialog(self, self.pdf.accessibility_report()).exec()

    def properties(self) -> None:
        d = dialogs.PropertiesDialog(self, self.pdf)
        old = {k: w.text() for k, w in d.edits.items()}, d.lang.text()
        if d.exec():
            new = {k: w.text().strip() for k, w in d.edits.items()}, d.lang.text().strip()
            if new != old:
                self.pdf.set_metadata(*new)

    def print_(self) -> None:
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        pdf = self.pdf
        pdf.require(pymupdf.PDF_PERM_PRINT, "stampare")
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(pdf.title)
        printer.setFromTo(1, pdf.count)
        d = QPrintDialog(printer, self)
        d.setMinMax(1, pdf.count)
        d.setOption(QPrintDialog.PrintDialogOption.PrintCurrentPage)
        if not d.exec():
            return
        mode = printer.printRange()
        if mode == QPrinter.PrintRange.CurrentPage:
            pages = [self.view.page]
        elif mode == QPrinter.PrintRange.PageRange:
            pages = list(range(max(1, printer.fromPage()) - 1, min(pdf.count, printer.toPage() or pdf.count)))
        else:
            pages = list(range(pdf.count))
        self.print_pages(printer, pages)
        self.say(tr("Documento inviato alla stampante."), "ok")

    def print_pages(self, printer, pages: list[int]) -> None:
        painter = QPainter()
        if not painter.begin(printer):
            raise PdfError(tr("La stampante non risponde. Controlla che sia accesa e configurata."))
        self._busy(True, len(pages))
        self.cancel_button.hide()
        try:
            for n, i in enumerate(pages):
                if n:
                    printer.newPage()
                area = printer.pageRect(printer.Unit.DevicePixel)
                w, h = self.pdf.size(i)
                turn = (w > h) != (area.width() > area.height())
                fit = min(area.width() / (h if turn else w), area.height() / (w if turn else h))
                scale = min(fit, 300 / 72)
                img: QImage = self.pdf.render(i, scale)
                painter.save()
                painter.translate(area.width() / 2, area.height() / 2)
                if turn:
                    painter.rotate(90)
                painter.scale(fit / scale, fit / scale)
                painter.drawImage(-img.width() / 2, -img.height() / 2, img)
                painter.restore()
                self.progress.setValue(n + 1)
                self.progress.repaint()
        finally:
            painter.end()
            self._busy(False)


def edit_tools() -> set[str]:
    return {"link", "edit_text", "text_new", "image", "object", "image_new", "qr_new", "redact", "redact_text",
            "field_text", "field_check", "field_combo"}
