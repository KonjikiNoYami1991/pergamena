"""Pannelli laterali: segnalibri, ricerca, commenti, firme, allegati, lettura facile."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from . import marks, verifica
from .engine import PdfDoc
from .i18n import tr
from .speech import Speaker, guess_language, sentences
from .theme import theme
from .widgets import button, flow, icon_button, label

ROLE = Qt.ItemDataRole.UserRole


def _column(w: QWidget, title: str) -> QVBoxLayout:
    box = QVBoxLayout(w)
    box.setContentsMargins(12, 12, 12, 12)
    box.setSpacing(8)
    box.addWidget(label(title, "h2"))
    return box


def _filler() -> QWidget:
    """Spazio che tiene in alto l'avviso quando l'elenco è vuoto."""
    w = QWidget()
    w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
    return w


class TocPanel(QWidget):
    goTo = Signal(int)
    addRequested = Signal()
    renameRequested = Signal(int, str)
    fromTitles = Signal()
    failed = Signal(object)

    def __init__(self, pdf: PdfDoc) -> None:
        super().__init__()
        self.pdf = pdf
        self.page = lambda: 0           # la pagina che si sta guardando, la dà la scheda
        box = _column(self, tr("Segnalibri"))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setAccessibleName(tr("Segnalibri"))
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.empty = label(tr("Nessun segnalibro. Aggiungine uno per ritrovare subito la pagina che stai leggendo, "
                           "oppure falli creare dai titoli del documento."), "muted", True)
        box.addWidget(self.empty)
        self.auto = button(tr("Crea dai titoli"), icon="wand-sparkles", slot=self.fromTitles.emit,
                           tip=tr("Riconosce titoli e sottotitoli e ne fa un indice"))
        box.addWidget(self.auto)
        self.filler = _filler()
        box.addWidget(self.filler)
        box.addWidget(self.tree, 1)
        self.remove = button(tr("Elimina"), icon="trash-2", slot=self._delete, tip=tr(
                "Elimina il segnalibro scelto (Canc)"))
        self.more = button(tr("Cambia"), icon="pencil", tip=tr("Rinomina, sposta, metti dentro o fuori"))
        menu = QMenu(self)
        actions = (
            (tr("Rinomina…"), "pencil", self._rename),
            (tr("Punta alla pagina che vedo"), "bookmark", lambda: self._change(
                lambda k: self.pdf.edit_bookmark(k, page=self.page()))),
            (tr("Sposta su"), "arrow-up", lambda: self._change(lambda k: self.pdf.move_bookmark(k, -1))),
            (tr("Sposta giù"), "arrow-down", lambda: self._change(lambda k: self.pdf.move_bookmark(k, 1))),
            (tr("Metti dentro il precedente"), "chevrons-right", lambda: self._change(
                lambda k: self.pdf.nest_bookmark(k, 1))),
            (tr("Porta fuori di un livello"), "chevrons-left", lambda: self._change(
                lambda k: self.pdf.nest_bookmark(k, -1))))
        self.changes = [menu.addAction(text, slot) for text, _, slot in actions]
        for a, (_, icon, _) in zip(self.changes, actions, strict=True):
            theme.set_icon(a, icon)
        menu.addSeparator()
        theme.set_icon(menu.addAction(tr("Crea dai titoli"), self.fromTitles.emit), "wand-sparkles")
        self.more.setMenu(menu)
        for keys, action in (("F2", 0), ("Ctrl+Up", 2), ("Ctrl+Down", 3), ("Ctrl+Right", 4), ("Ctrl+Left", 5)):
            self.changes[action].setShortcut(QKeySequence(keys))
            self.changes[action].setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            self.tree.addAction(self.changes[action])
        self.tree.customContextMenuRequested.connect(
            lambda pos: self.tree.currentItem() and menu.exec(self.tree.viewport().mapToGlobal(pos)))
        box.addWidget(flow(button(tr("Aggiungi"), icon="plus", slot=self.addRequested.emit,
                                  tip=tr("Aggiunge un segnalibro alla pagina corrente")), self.more, self.remove))
        self.tree.itemClicked.connect(lambda it: self.goTo.emit(it.data(0, ROLE)))
        self.tree.itemActivated.connect(lambda it: self.goTo.emit(it.data(0, ROLE)))
        self.tree.currentItemChanged.connect(lambda it, _old: self._enable(it is not None))
        self.tree.installEventFilter(self)
        self.refresh()

    def _enable(self, on: bool) -> None:
        self.remove.setEnabled(on)
        for a in self.changes:
            a.setEnabled(on)

    def eventFilter(self, _w, e) -> bool:
        if e.type() == QEvent.Type.KeyPress and e.key() == Qt.Key.Key_Delete and self.tree.currentItem():
            self._delete()
            return True
        return False

    def index(self) -> int:
        item = self.tree.currentItem()
        return item.data(0, ROLE + 1) if item else -1

    def refresh(self, keep: int = -1) -> None:
        keep = self.index() if keep < 0 else keep
        opened = {it.text(0): it.isExpanded() for it in self._items()}
        self.tree.clear()
        stack: list[tuple[int, object]] = [(0, self.tree.invisibleRootItem())]
        toc = self.pdf.toc()
        for index, (level, title, page) in enumerate(toc):
            while stack[-1][0] >= level:
                stack.pop()
            item = QTreeWidgetItem(stack[-1][1], [title])
            item.setData(0, ROLE, page)
            item.setData(0, ROLE + 1, index)
            item.setToolTip(0, tr("{0}, pagina {1}").format(title, page + 1))
            stack.append((level, item))
            if index == keep:
                self.tree.setCurrentItem(item)
        for item in self._items():
            item.setExpanded(opened.get(item.text(0), item.parent() is None and len(toc) < 60))
        self.empty.setVisible(not toc)
        self.auto.setVisible(not toc)
        self.filler.setVisible(not toc)
        self.tree.setVisible(bool(toc))
        self._enable(self.tree.currentItem() is not None)

    def _items(self) -> list:
        it, out = QTreeWidgetItemIterator(self.tree), []
        while it.value():
            out.append(it.value())
            it += 1
        return out

    def _change(self, fn) -> None:
        k = self.index()
        if k < 0:
            return
        try:
            to = fn(k)
            self.refresh(to if isinstance(to, int) and not isinstance(to, bool) else k)
        except Exception as exc:
            self.failed.emit(exc)

    def _rename(self) -> None:
        if self.index() >= 0:
            self.renameRequested.emit(self.index(), self.tree.currentItem().text(0))

    def _delete(self) -> None:
        self._change(lambda k: self.pdf.delete_bookmark(k))


class SearchPanel(QWidget):
    hitsChanged = Signal(list, int)
    markAll = Signal(list)
    replaceOne = Signal(object, str, str, dict)     # risultato, cercato, nuovo, opzioni
    replaceAll = Signal(str, str, dict)

    def __init__(self, pdf: PdfDoc) -> None:
        super().__init__()
        self.pdf = pdf
        self.hits: list = []
        self.current = -1
        self._page = 0
        self._start = 0
        self._needle = ""
        self._after = -1
        box = _column(self, tr("Cerca"))
        self.field = QLineEdit(placeholderText=tr("Parola o frase, poi Invio"))
        self.field.setAccessibleName(tr("Testo da cercare"))
        self.field.setClearButtonEnabled(True)
        box.addWidget(self.field)
        self.case = QCheckBox(tr("Maiuscole e minuscole"))
        self.whole = QCheckBox(tr("Solo parole intere"))
        self.fuzzy = QCheckBox(tr("Tollera errori di battitura"))
        self.fuzzy.setToolTip(tr("Trova anche parole quasi uguali: utile sui documenti passati dall'OCR"))
        box.addWidget(self.case)
        box.addWidget(self.whole)
        box.addWidget(self.fuzzy)
        row = QHBoxLayout()
        self.status = label("", "muted")
        row.addWidget(self.status, 1)
        for name, tip, by in (("chevron-up", tr("Risultato precedente (Maiusc+F3)"), -1),
                              ("chevron-down", tr("Risultato successivo (F3)"), 1)):
            b = icon_button(name, tip, lambda d=by: self.step(d))
            row.addWidget(b)
        box.addLayout(row)
        self.swap = QWidget()
        grid = QVBoxLayout(self.swap)
        grid.setContentsMargins(0, 0, 0, 4)
        self.new = QLineEdit(placeholderText=tr("Sostituisci con"))
        self.new.setAccessibleName(tr("Testo nuovo"))
        self.new.returnPressed.connect(self._replace)
        grid.addWidget(self.new)
        line = QHBoxLayout()
        self.one = button(tr("Sostituisci"), slot=self._replace, tip=tr(
                "Cambia il risultato scelto e passa al successivo"))
        self.all = button(tr("Tutti"), slot=self._replace_all, tip=tr("Cambia tutti i risultati in un colpo solo. "
                                                               "Un solo Annulla riporta tutto com'era"))
        line.addWidget(self.one, 1)
        line.addWidget(self.all, 1)
        grid.addLayout(line)
        self.swap.hide()
        self.opener = button(tr("Sostituisci…"), icon="replace", slot=lambda: self.show_replace(True),
                             tip=tr("Scrivi al posto del testo trovato (Ctrl+H)"))
        box.addWidget(self.opener)
        box.addWidget(self.swap)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setAccessibleName(tr("Risultati"))
        box.addWidget(self.list, 1)
        self.mark = button(tr("Segna tutti da oscurare"), icon="square-check",
                           slot=lambda: self.markAll.emit(self.hits),
                           tip=tr("Copre ogni risultato con un riquadro da oscurare. Nulla è rimosso finché non "
                                  "applichi."))
        self.mark.hide()
        box.addWidget(self.mark)
        self.timer = QTimer(self, singleShot=True, interval=0)
        self.timer.timeout.connect(self._scan)
        self.debounce = QTimer(self, singleShot=True, interval=350)
        self.debounce.timeout.connect(self.start)
        self.field.textChanged.connect(lambda _t: self.debounce.start())
        self.field.returnPressed.connect(self._enter)
        self.case.toggled.connect(lambda _v: self.start())
        self.whole.toggled.connect(lambda _v: self.start())
        self.fuzzy.toggled.connect(lambda _v: self.start())
        self.list.currentRowChanged.connect(self._select)

    def set_start(self, page: int) -> None:
        self._start = page

    def show_replace(self, on: bool) -> None:
        self.swap.setVisible(on)
        self.opener.setVisible(not on)
        if on:
            self.fuzzy.setChecked(False)
            self._sync()
            (self.new if self.field.text() else self.field).setFocus()

    def _options(self) -> dict:
        return {"case": self.case.isChecked(), "whole": self.whole.isChecked()}

    def _sync(self) -> None:
        self.fuzzy.setEnabled(not (self.case.isChecked() or self.whole.isChecked() or self.swap.isVisibleTo(self)))
        for w in (self.one, self.all):
            w.setEnabled(bool(self.hits))

    def _replace(self) -> None:
        if 0 <= self.current < len(self.hits):
            self._start, self._after = self.hits[self.current].page, self.current
            self.replaceOne.emit(self.hits[self.current], self._needle, self.new.text(), self._options())
            self.start()

    def _replace_all(self) -> None:
        if self.hits:
            self.replaceAll.emit(self._needle, self.new.text(), self._options())
            self.start()

    def _enter(self) -> None:
        if self.field.text().strip() != self._needle:
            self.start()
        else:
            self.step(1)

    def start(self) -> None:
        self.debounce.stop()
        self.timer.stop()
        self._needle = self.field.text().strip()
        self.hits, self.current, self._page = [], -1, 0
        self.list.clear()
        self.mark.hide()
        self.hitsChanged.emit([], -1)
        self._sync()
        self.status.setText(tr("Cerco…") if self._needle else "")
        if self._needle:
            self.timer.start()

    def _scan(self) -> None:
        if self.pdf.doc is None:
            return
        for _ in range(4):
            if self._page >= self.pdf.count:
                break
            found = self.pdf.search(self._page, self._needle, case=self.case.isChecked(),
                                    whole=self.whole.isChecked(),
                                    fuzzy=self.fuzzy.isChecked() and self.fuzzy.isEnabled())
            for hit in found:
                self.hits.append(hit)
                if len(self.hits) <= 2000:
                    item = QListWidgetItem(tr("Pagina {0}\n{1}").format(hit.page + 1, ' '.join(hit.text.split())))
                    self.list.addItem(item)
            self._page += 1
        n = len(self.hits)
        if self.current < 0 and n and (self._after < 0 or n > self._after or self._page >= self.pdf.count):
            first = next((k for k, h in enumerate(self.hits) if h.page >= self._start), None)
            if self._after >= 0:                    # dopo una sostituzione si resta dove si era
                first, self._after = min(self._after, n - 1), -1
            if first is not None or self._page >= self.pdf.count:
                self._show(first or 0)
        if self._page < self.pdf.count:
            self.status.setText(tr("{0} risultati, pagina {1} di {2}…").format(n, self._page, self.pdf.count))
            self.timer.start()
        else:
            self._sync()
            self._summary()
            self.mark.setVisible(bool(n))
            self.hitsChanged.emit(self.hits, self.current)

    def _summary(self) -> None:
        n = len(self.hits)
        if n:
            self.status.setText(tr("{0} di {1}").format(self.current + 1, n))
        else:
            no_text = not any(self.pdf.has_text(i) for i in range(min(3, self.pdf.count)))
            self.status.setText(tr("Nessun risultato: serve l'OCR") if no_text else tr("Nessun risultato"))

    def _show(self, k: int) -> None:
        self.current = k
        self.list.blockSignals(True)
        self.list.setCurrentRow(k)
        self.list.blockSignals(False)
        self._summary()
        self.hitsChanged.emit(self.hits, k)

    def _select(self, row: int) -> None:
        if row >= 0:
            self._show(row)

    def step(self, by: int) -> None:
        if self.hits:
            self._show((self.current + by) % len(self.hits))


class CommentsPanel(QWidget):
    picked = Signal(object)
    editRequested = Signal(object)
    deleteRequested = Signal(object)
    replyRequested = Signal(object)
    stateRequested = Signal(object, str)
    exportRequested = Signal()
    SHOW = ((tr("Tutti"), "all"), (tr("Da chiudere"), "open"), (tr("Chiusi"), "closed"), (tr("Solo con testo"), "text"))

    def __init__(self, pdf: PdfDoc) -> None:
        super().__init__()
        self.pdf = pdf
        box = _column(self, tr("Commenti"))
        self.empty = label("", "muted", True)
        self.find = QLineEdit(placeholderText=tr("Cerca nei commenti"))
        self.find.setAccessibleName(tr("Cerca nei commenti"))
        self.find.setClearButtonEnabled(True)
        self.show_ = QComboBox()
        self.show_.setAccessibleName(tr("Quali commenti mostrare"))
        for text, key in self.SHOW:
            self.show_.addItem(text, key)
        box.addWidget(self.find)
        box.addWidget(self.show_)
        box.addWidget(self.empty)
        self.filler = _filler()
        box.addWidget(self.filler)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setAccessibleName(tr("Commenti e annotazioni"))
        box.addWidget(self.list, 1)
        self.reply = button(tr("Rispondi"), icon="reply", slot=lambda: self._emit(self.replyRequested))
        self.state = button(tr("Segna chiuso"), icon="circle-check", slot=self._toggle,
                            tip=tr("Chiude il commento, o lo riapre. Lo vede anche Acrobat"))
        self.edit = button(tr("Modifica"), icon="pencil", slot=lambda: self._emit(self.editRequested))
        self.remove = button(tr("Elimina"), icon="trash-2", slot=lambda: self._emit(self.deleteRequested))
        self.actions_ = flow(self.reply, self.state, self.edit, self.remove)
        box.addWidget(self.actions_)
        self.export = button(tr("Riepilogo…"), icon="clipboard-list", slot=self.exportRequested.emit,
                             tip=tr("Tutti i commenti in un file da leggere, stampare o aprire con Excel"))
        box.addWidget(self.export)
        self.list.itemClicked.connect(lambda _i: self._emit(self.picked))
        self.list.itemActivated.connect(lambda _i: self._emit(self.picked))
        self.list.currentRowChanged.connect(self._enable)
        self.find.textChanged.connect(lambda _t: self.refresh())
        self.show_.currentIndexChanged.connect(lambda _i: self.refresh())

    def _enable(self, row: int) -> None:
        for b in (self.edit, self.remove, self.reply, self.state):
            b.setEnabled(row >= 0)
        a = self.list.item(row).data(ROLE) if row >= 0 else None
        self.state.setText(tr("Riapri") if a and a.state else tr("Segna chiuso"))

    def _emit(self, signal) -> None:
        item = self.list.currentItem()
        if item:
            signal.emit(item.data(ROLE))

    def _toggle(self) -> None:
        item = self.list.currentItem()
        if item:
            self.stateRequested.emit(item.data(ROLE), "" if item.data(ROLE).state else "Completed")

    def _wanted(self, a) -> bool:
        key, needle = self.show_.currentData(), self.find.text().strip().casefold()
        everything = " ".join([a.name, a.author, a.text, *(f"{r.author} {r.text}" for r in a.replies)]).casefold()
        return needle in everything and (key == "all" or key == "text" and bool(a.text.strip() or a.replies)
                                         or key == ("closed" if a.state else "open"))

    def refresh(self) -> None:
        old = self.list.currentItem()
        old = old.data(ROLE).xref if old else 0
        self.list.clear()
        total = 0
        for i in range(self.pdf.count):
            for a in self.pdf.annots(i):
                total += 1
                if not self._wanted(a):
                    continue
                text = " ".join(a.text.split())
                parts = [tr("{0}, pagina {1}").format(a.name, i + 1) + (f", {a.author}" if a.author else "")]
                if a.state:
                    parts[0] = f"✓ {marks.STATES.get(a.state, tr('Chiuso'))}: {parts[0]}"
                parts += [text] * bool(text)
                parts += [f"↳ {r.author + ': ' if r.author else ''}{' '.join(r.text.split())}" for r in a.replies]
                item = QListWidgetItem("\n".join(parts))
                item.setData(ROLE, a)
                self.list.addItem(item)
                if a.xref == old:
                    self.list.setCurrentItem(item)
        has = self.list.count() > 0
        self.empty.setText(tr("Nessun commento corrisponde a questa scelta.") if total else
                           tr("Ancora nessun commento. Apri Annota per evidenziare, scrivere note o disegnare."))
        self.empty.setVisible(not has)
        self.filler.setVisible(not has)
        self.list.setVisible(has)
        for w in (self.find, self.show_, self.export, self.actions_):
            w.setVisible(total > 0)
        self._enable(self.list.currentRow())


class _Press(QLabel):
    """Titolo di una casella, che può andare a capo: un clic sul titolo vale come un clic sulla casella."""

    def __init__(self, text: str, box: QCheckBox) -> None:
        super().__init__(text)
        self.setWordWrap(True)
        self.setMinimumWidth(0)
        self.box = box

    def mouseReleaseEvent(self, e) -> None:
        self.box.toggle()
        self.box.setFocus()


class _Tall(QWidget):
    """Contenuto di un'area che scorre: alto quanto serve ai testi che vanno a capo, alla larghezza che ha."""

    def _fit(self) -> None:
        box = self.layout()
        if box is not None and self.width() > 0:
            need = box.totalHeightForWidth(self.width())
            if need > 0 and need != self.minimumHeight():
                self.setMinimumHeight(need)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()

    def event(self, e) -> bool:
        done = super().event(e)
        if e.type() == QEvent.Type.LayoutRequest:
            self._fit()
        return done


class SignaturesPanel(QWidget):
    verifyRequested = Signal()
    signRequested = Signal()
    saveRequested = Signal(object)
    placeRequested = Signal(object)         # la firma di cui mostrare il punto nella pagina
    revisionRequested = Signal(object)      # la firma di cui aprire il documento com'era
    certRequested = Signal(object)          # la firma di cui mostrare il certificato

    def __init__(self, title: str = tr("Firme"), can_sign: bool = True) -> None:
        super().__init__()
        self.report = None
        self.places = None
        self.box = _column(self, title)
        inner = _Tall()
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(6)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(inner)
        self.box.addWidget(area, 1)
        self.save = button(tr("Salva rapporto…"), icon="download", slot=lambda: self.saveRequested.emit(self.report),
                           tip=tr("Esito e controlli in una pagina HTML o in un file di testo"))
        self.check = button(tr("Controlla di nuovo"), icon="rotate-cw", slot=self.verifyRequested.emit)
        self.box.addWidget(self.save)
        self.box.addWidget(self.check)
        if can_sign:
            self.box.addWidget(button(tr("Firma il documento"), icon="signature", slot=self.signRequested.emit))
        self.show_report(None)

    def _clear(self) -> None:
        while self.body.count():
            w = self.body.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()

    def show_text(self, text: str, again: bool = False) -> None:
        self._clear()
        self.report = None
        self.save.hide()
        self.check.setVisible(again)
        self.body.addWidget(label(text, "muted", True))
        self.body.addStretch(1)

    def _more(self, title: str, items: list) -> None:
        """Elenco di controlli chiuso finché non lo si chiede."""
        text = label(verifica.checks_html(items), "small", True)
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                     | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        text.hide()
        # la casella senza testo e il titolo in un'etichetta che va a capo: una casella con un titolo lungo
        # allargherebbe tutto il pannello oltre lo spazio che ha, tagliando i testi a destra
        switch = QCheckBox()
        switch.setAccessibleName(title)
        switch.toggled.connect(text.setVisible)
        name = _Press(title, switch)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(name, 1)
        self.body.addLayout(row)
        self.body.addWidget(text)

    def _actions(self, sig) -> None:
        """Ciò che si può fare con una firma: andare al suo punto, vedere il documento com'era, il certificato."""
        place = self.places.get(sig.campo) if self.places is not None and sig.campo else None
        menu = QMenu(self)
        if place is not None and place.page is not None:
            menu.addAction(tr("Vai alla firma, pagina {0}").format(place.page + 1),
                           lambda: self.placeRequested.emit(sig))
        elif place is not None:
            self.body.addWidget(label(tr("Firma senza aspetto visibile: non ha un punto nella pagina."), "small", True))
        if place is not None:
            menu.addAction(tr("Apri il documento com'era a questa firma"), lambda: self.revisionRequested.emit(sig))
        if sig.cert_der:
            menu.addAction(tr("Mostra il certificato…"), lambda: self.certRequested.emit(sig))
        if menu.isEmpty():
            return
        more = button(tr("Azioni"), icon="chevron-down", tip=tr(
            "Vai al punto della firma, apri il documento com'era, guarda e salva il certificato"))
        more.setAccessibleName(tr("Azioni sulla firma di {0}").format(sig.firmatario))
        more.setMenu(menu)
        self.body.addWidget(more)

    def show_report(self, report, places: dict | None = None) -> None:
        """`places` sono i campi firma del PDF aperto (sigview.places); senza, il file non è un PDF da mostrare."""
        self.places = places
        if report is None:
            self.show_text(tr("Questo documento non è firmato."))
            return
        self._clear()
        self.report = report
        self.save.show()
        self.check.show()
        if report.error:
            self.body.addWidget(label(report.error, "bad", True))
        elif not report.signatures:
            self.body.addWidget(label(tr("Nessuna firma digitale presente."), "muted", True))
        heads = {"ok": tr("Verificata"), "warn": tr("Attenzione"), "bad": tr("Non valida")}
        for sig in report.signatures:
            level = verifica.level(sig)
            what = "" if sig.tipo == "Firma" else f"{sig.tipo}: "
            self.body.addWidget(label(f"{what}{sig.firmatario}", "", True))
            self.body.addWidget(label(f"{heads[level]}. {sig.esito}", level, True))
            facts = "\n".join(f"{k}: {v}" for k, v in verifica.facts(sig))
            if facts:
                self.body.addWidget(label(facts, "small", True))
            if sig.conclusione:
                self.body.addWidget(label(sig.conclusione, "small", True))
            for note in sig.note:
                self.body.addWidget(label(note, "small", True))
            if sig.controlli:
                self._more(tr("{0} controlli").format(len(sig.controlli)), sig.controlli)
            if sig.requisiti:
                self._more(tr("Requisiti eIDAS, art. {0}").format(sig.articolo), sig.requisiti)
            self._actions(sig)
        for note in report.doc.note:
            self.body.addWidget(label(note, "small", True))
        self.body.addWidget(label(tr("{0}. Verifica tecnica: Pergamena non è un servizio di convalida qualificato "
                                     "(art. 33 eIDAS).").format(report.trust), "small", True))
        for w in self.body.parentWidget().findChildren(QLabel):
            policy = w.sizePolicy()                 # una parola lunga non deve allargare il pannello
            policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
            w.setSizePolicy(policy)
        self.body.addStretch(1)         # tiene tutto in alto senza togliere ai testi l'altezza che serve loro


class AttachmentsPanel(QWidget):
    saveRequested = Signal(int)
    addRequested = Signal()
    deleteRequested = Signal(int)

    def __init__(self, pdf: PdfDoc) -> None:
        super().__init__()
        self.pdf = pdf
        box = _column(self, tr("Allegati"))
        self.empty = label(tr("Nessun file allegato a questo PDF."), "muted", True)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Allegati"))
        box.addWidget(self.empty)
        box.addWidget(self.list, 1)
        self.save = button(tr("Salva con nome…"), icon="download",
                           slot=lambda: self.saveRequested.emit(self.list.currentRow()))
        self.remove = button(tr("Elimina"), icon="trash-2",
                             slot=lambda: self.deleteRequested.emit(self.list.currentRow()))
        box.addWidget(self.save)
        box.addWidget(self.remove)
        box.addWidget(button(tr("Aggiungi file"), icon="paperclip", slot=self.addRequested.emit))
        self.list.currentRowChanged.connect(self._enable)

    def _enable(self, row: int) -> None:
        self.save.setEnabled(row >= 0)
        self.remove.setEnabled(row >= 0)

    def refresh(self) -> None:
        self.list.clear()
        for a in self.pdf.attachments():
            self.list.addItem(f"{a.get('ufilename') or a.get('filename') or a.get('name')}\n"
                              f"{a.get('size', a.get('length', 0)) / 1024:.0f} KB")
        has = self.list.count() > 0
        self.empty.setVisible(not has)
        self.list.setVisible(has)
        self._enable(-1)


class ReaderPanel(QWidget):
    """Lettura facile: testo della pagina ingrandibile, con voce e frase in evidenza."""
    highlight = Signal(int, object)
    pageRequested = Signal(int)
    closed = Signal()
    failed = Signal(str)

    def __init__(self, pdf: PdfDoc, settings) -> None:
        super().__init__(objectName="reader")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.pdf, self.settings = pdf, settings
        self.page = 0
        self.items: list[tuple[str, list, int, int]] = []   # frase, riquadri, inizio, fine
        self.speaker = Speaker(self)
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 12, 12, 12)
        head = QHBoxLayout()
        self.title = label(tr("Lettura facile"), "h2")
        head.addWidget(self.title, 1)
        head.addWidget(icon_button("x", tr("Chiudi la lettura facile"), self.closed.emit))
        box.addLayout(head)
        row = QHBoxLayout()
        self.font_box = QComboBox()
        self.font_box.setAccessibleName(tr("Carattere"))
        for name, value in ((tr("Alta leggibilità"), "Atkinson Hyperlegible Next"), (tr("Lineare"), "Inter"),
                            (tr("Con grazie"), "serif")):
            self.font_box.addItem(name, value)
        self.font_box.setCurrentIndex(max(0, self.font_box.findData(settings.get("reader_font"))))
        self.font_box.currentIndexChanged.connect(
            lambda _i: (settings.set("reader_font", self.font_box.currentData()), self.restyle()))
        row.addWidget(self.font_box, 1)
        box.addLayout(row)
        for title, key, lo, hi in ((tr("Grandezza"), "reader_size", 12, 48), (tr("Interlinea"), "reader_spacing", 100,
                                                                              260)):
            line = QHBoxLayout()
            line.addWidget(label(title, "small"))
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(lo, hi)
            s.setValue(settings.get(key))
            s.setAccessibleName(tr("{0} del testo").format(title))
            s.valueChanged.connect(lambda v, k=key: (settings.set(k, v), self.restyle()))
            line.addWidget(s, 1)
            box.addLayout(line)
        self.text = QTextEdit(readOnly=True)
        self.text.setAccessibleName(tr("Testo della pagina"))
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                          | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        box.addWidget(self.text, 1)
        play = QHBoxLayout()
        self.play = button(tr("Ascolta"), "primary", "play", self.toggle, tr("Legge ad alta voce da qui (F8)"))
        play.addWidget(self.play, 1)
        for icon, tip, by in (("skip-back", tr("Frase precedente"), -1), ("skip-forward", tr("Frase successiva"), 1)):
            b = icon_button(icon, tip, lambda d=by: self.speaker.skip(d))
            play.addWidget(b)
        play.addWidget(icon_button("square-stop", tr("Ferma la lettura"), self.stop))
        box.addLayout(play)
        speed = QHBoxLayout()
        speed.addWidget(label(tr("Velocità"), "small"))
        self.rate = QSlider(Qt.Orientation.Horizontal)
        self.rate.setRange(-60, 80)
        self.rate.setValue(settings.get("speech_rate"))
        self.rate.setAccessibleName(tr("Velocità della voce"))
        self.rate.valueChanged.connect(self._rate)
        speed.addWidget(self.rate, 1)
        box.addLayout(speed)
        self._rate(self.rate.value())
        self.speaker.sentenceStarted.connect(self._sentence)
        self.speaker.stateChanged.connect(self._state)
        self.speaker.finished.connect(self._next_page)
        self.speaker.failed.connect(self.failed.emit)

    def _rate(self, v: int) -> None:
        self.settings.set("speech_rate", v)
        self.speaker.rate = v

    def load(self, page: int, force: bool = False) -> None:
        if page == self.page and self.items and not force:
            return
        if self.speaker.state != "stopped" and page != self.page:
            self.stop()
        self.page = page
        paragraphs = self.pdf.reading_text(page)
        self.items = []
        full = ""
        for text, rects in paragraphs:
            if full:
                full += "\n"
            for s in sentences(text):
                self.items.append((s, rects, len(full), len(full) + len(s)))
                full += s + " "
            full = full.rstrip(" ")
        self.text.setPlainText(full or tr("Questa pagina non contiene testo: probabilmente è una scansione. "
                               "Usa Riconosci testo (OCR) per poterla leggere."))
        self.title.setText(tr("Lettura facile, pagina {0}").format(page + 1))
        self.play.setEnabled(bool(self.items))
        self.restyle()

    def restyle(self) -> None:
        font = QFont()
        name = self.settings.get("reader_font")
        if name == "serif":
            font.setStyleHint(QFont.StyleHint.Serif)
            font.setFamily("serif")
        else:
            font.setFamily(name)
        size = self.settings.get("reader_size")
        font.setPixelSize(size)
        # il foglio di stile globale vince su setFont: la misura va ripetuta qui
        self.text.setStyleSheet(f"font-family: '{font.family()}'; font-size: {size}px;")
        cur = QTextCursor(self.text.document())
        cur.select(QTextCursor.SelectionType.Document)
        fmt = QTextBlockFormat()
        fmt.setLineHeight(self.settings.get("reader_spacing"),
                          QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        fmt.setBottomMargin(size * .8)
        cur.mergeBlockFormat(fmt)

    def toggle(self) -> None:
        if self.speaker.state == "playing":
            self.speaker.pause()
        elif self.speaker.state == "paused":
            self.speaker.resume()
        elif self.items:
            lang = self.settings.get("speech_lang")
            if lang == "auto":
                lang = guess_language(" ".join(i[0] for i in self.items), (self.pdf.language() or "it")[:2].lower())
            self.speaker.lang = lang
            at = self.text.textCursor().position()
            first = next((k for k, it in enumerate(self.items) if it[3] >= at), 0)
            self.speaker.start([i[0] for i in self.items], first)

    def stop(self) -> None:
        self.speaker.stop()

    def _sentence(self, k: int) -> None:
        text, rects, a, b = self.items[k]
        cur = QTextCursor(self.text.document())
        cur.setPosition(a)
        cur.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(theme.p.fill))
        fmt.setForeground(QColor(theme.p.on_fill))
        sel = QTextEdit.ExtraSelection()
        sel.cursor, sel.format = cur, fmt
        self.text.setExtraSelections([sel])
        view = QTextCursor(self.text.document())
        view.setPosition(a)
        self.text.setTextCursor(view)
        self.text.ensureCursorVisible()
        self.highlight.emit(self.page, rects)

    def _state(self, state: str) -> None:
        names = {"playing": (tr("Pausa"), "pause"), "paused": (tr("Riprendi"), "play"), "stopped": (tr("Ascolta"),
                                                                                                    "play")}
        text, icon = names[state]
        self.play.setText(f" {text}")
        self.play.setAccessibleName(text)
        theme.set_icon(self.play, icon, "on_fill")
        if state == "stopped":
            self.text.setExtraSelections([])
            self.highlight.emit(self.page, None)

    def _next_page(self) -> None:
        """Finita la pagina continua con la prossima che contiene testo."""
        for i in range(self.page + 1, self.pdf.count):
            if self.pdf.has_text(i):
                self.load(i)
                self.pageRequested.emit(i)
                self.toggle()
                return

    def sizeHint(self) -> QSize:
        return QSize(theme.px(360), 400)
