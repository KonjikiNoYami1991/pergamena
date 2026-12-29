"""Finestra «Riduci il peso»: uno o molti file, impostazioni comuni e, dove serve, proprie di ogni file.

Il peso nuovo non è una stima: ogni file viene compresso davvero in una cartella temporanea appena cambi una
scelta, così «Salva» deve solo copiare il risultato. Gli originali non vengono mai toccati.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

import pymupdf
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .batch import BatchDialog, _Runner
from .dialogs import ask
from .engine import PdfError
from .i18n import tr
from .signing import free_name
from .squeeze import BUILT_IN, DEFAULT, Recipe, human, local
from .widgets import button, flow, label

OWN = tr("Impostazioni a mano")


def presets(settings) -> list[tuple[str, Recipe]]:
    """I preset salvati; la prima volta sono quelli di serie."""
    saved = settings._json("compress_presets", []) if settings else []
    found = [(local(str(n)), Recipe.from_dict(r)) for n, r in saved if isinstance(r, dict)] if saved else []
    return found or [(n, replace(r)) for n, r in BUILT_IN]


def store(settings, items: list[tuple[str, Recipe]]) -> None:
    settings._q.setValue("compress_presets", json.dumps([[n, r.to_dict()] for n, r in items]))


class _File:
    """Un file dell'elenco: segue le impostazioni comuni oppure ha le sue."""

    def __init__(self, path: str) -> None:
        self.path, self.size = path, os.path.getsize(path)
        self.own: Recipe | None = None
        self.own_name = ""              # il preset da cui vengono le sue impostazioni, se non le ha ritoccate
        self.key = ""                   # le impostazioni con cui è stato calcolato `out`
        self.out, self.info, self.error = "", {}, ""


class CompressDialog(_Runner):
    ICON = ("gauge", "convert")
    KEEP = ((tr("non salvo niente"), "skip"), (tr("copio l'originale"), "copy"))

    def __init__(self, parent, settings, files: list[str], passwords: dict[str, str] | None = None) -> None:
        super().__init__(parent, tr("Riduci il peso"), tr("Il peso nuovo è quello vero: lo ricalcolo a ogni scelta. "
                                                          "Gli "
                         "originali non cambiano. Testo e disegni restano nitidi, si alleggeriscono solo le immagini."),
                         tr("Salva"), width=700)
        self.settings, self.passwords = settings, passwords or {}
        self.items: list[_File] = []
        self.made: list[str] = []
        self.presets = presets(settings)
        self.common, self.common_name = replace(dict(self.presets).get(DEFAULT, self.presets[0][1])), DEFAULT
        if self.common_name not in dict(self.presets):
            self.common_name = self.presets[0][0]
        self.clip: tuple[Recipe, str] | None = None
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        self.loading, self.running = False, -1

        # --- elenco
        self.list = QTreeWidget()
        self.list.setHeaderLabels([tr("File"), tr("Adesso"), tr("Dopo"), tr("Impostazioni")])
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setAccessibleName(tr("File da alleggerire: scegline uno o più per dare loro impostazioni proprie"))
        self.list.setMinimumHeight(150)
        head = self.list.header()
        head.setStretchLastSection(True)
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        head.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2):
            head.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.outer.insertWidget(2, self.list)
        self.tools = flow(button(tr("Aggiungi file…"), icon="plus", slot=self._add),
                          button(tr("Aggiungi una cartella…"), icon="folder-open", slot=self._add_folder),
                          button(tr("Togli"), icon="trash-2", slot=self._remove),
                          button(tr("Confronta prima e dopo"), icon="eye", slot=self.compare,
                                 tip=tr("Guarda una pagina del file scelto com'è e come diventa")))
        if hasattr(parent, "watch_folder"):
            self.tools.layout().addWidget(button(tr("Cartella sorvegliata…"), slot=parent.watch_folder,
                                                 tip=tr("Alleggerisce da sola i PDF che metti in una cartella")))
        self.outer.insertWidget(3, self.tools)
        self.total = label("", "muted", True)
        self.outer.insertWidget(4, self.total)

        # --- pannello: dice sempre che cosa sta regolando
        self.scope = label("", "", True)
        self.scope.setProperty("role", "strong")
        self.form.addRow(self.scope)
        self.preset = QComboBox()
        self.row(tr("Preset"), self.preset)
        self.preset_tools = flow(button(tr("Salva come…"), icon="save", slot=self._save_preset,
                                        tip=tr("Salva queste impostazioni con un nome nuovo")),
                                 button(tr("Rinomina…"), slot=self._rename_preset),
                                 button(tr("Elimina"), icon="trash-2", slot=self._delete_preset),
                                 button(tr("Ripristina i predefiniti"), icon="undo-2", slot=self._restore_presets))
        self.form.addRow(self.preset_tools)
        self.limit = QCheckBox(tr("Non superare"))
        self.limit_mb = QDoubleSpinBox()
        self.limit_mb.setRange(.05, 2000)
        self.limit_mb.setDecimals(2)
        self.limit_mb.setValue(5)
        self.limit_mb.setSuffix(" MB")
        self.limit_mb.setAccessibleName(tr("Peso massimo in megabyte"))
        line = QWidget()
        box = QHBoxLayout(line)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.limit)
        box.addWidget(self.limit_mb)
        box.addWidget(label(tr("abbasso qualità e risoluzione finché ci sta"), "small"), 1)
        self.row(tr("Peso massimo"), line, tr("Per esempio il limite degli allegati della posta"))
        line.setFocusProxy(self.limit)
        self.more = QCheckBox(tr("Mostra i parametri"))
        self.form.addRow("", self.more)
        self.params = QWidget()
        grid = QFormLayout(self.params)
        grid.setContentsMargins(0, 0, 0, 0)

        def dpi(title: str) -> QSpinBox:
            w = QSpinBox()
            w.setRange(0, 1200)
            w.setSingleStep(10)
            w.setSuffix(" ppi")
            w.setSpecialValueText(tr("non ridurre"))
            w.setAccessibleName(title)
            grid.addRow(label(title), w)
            return w
        self.color_dpi = dpi(tr("Immagini a colori"))
        self.gray_dpi = dpi(tr("Immagini in grigio"))
        self.mono_dpi = dpi(tr("Immagini in bianco e nero"))
        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(10, 100)
        self.quality.setPageStep(5)
        self.quality.setAccessibleName(tr("Qualità delle foto, da 10 a 100"))
        self.quality_text = label("")
        self.quality_text.setMinimumWidth(170)
        line = QWidget()
        box = QHBoxLayout(line)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.quality, 1)
        box.addWidget(self.quality_text)
        grid.addRow(label(tr("Qualità delle foto")), line)
        self.checks = {}
        for name, text in (("gray", tr("Tutto in scala di grigi")), ("fonts", tr(
                "Tieni dei caratteri solo le lettere usate")),
                           ("metadata", tr("Togli autore, titolo e gli altri dati del documento")),
                           ("thumbs", tr("Togli le miniature incorporate")),
                           ("unused", tr("Togli oggetti non usati e doppioni")), ("tidy",
                                                                                  tr("Riordina la struttura interna")),
                           ("deep", tr("Compressione massima di testo e caratteri (molto più lenta)"))):
            self.checks[name] = QCheckBox(text)
            grid.addRow(self.checks[name])
        self.form.addRow(self.params)
        self.per_file = flow(button(tr("Torna alle impostazioni comuni"), icon="undo-2", slot=self._follow,
                                    tip=tr("I file scelti tornano a seguire le impostazioni comuni")),
                             button(tr("Copia impostazioni"), icon="copy", slot=self._copy, tip=tr("Ctrl+Maiusc+C")),
                             button(tr("Incolla sui file scelti"), icon="clipboard-list", slot=self._paste,
                                    tip=tr("Ctrl+Maiusc+V")),
                             button(tr("Regola le impostazioni comuni"), slot=self.list.clearSelection,
                                    tip=tr("Toglie la scelta dall'elenco: Esc fa lo stesso")))
        self.form.addRow(self.per_file)
        self.advice = label("", "small", True)
        self.use_advice = button(tr("Usa il consiglio"), slot=self._take_advice)
        self.form.addRow(self.advice)
        self.form.addRow("", self.use_advice)

        # --- dove e come salvare
        saved = settings.get("compress_suffix")        # mai scelto: quello della lingua in uso
        self.suffix = self.row(tr("Aggiungi al nome"), QLineEdit(tr("_compresso") if saved is None else saved))
        self.place = QComboBox()
        self.place.addItem(tr("Accanto a ogni originale"), "same")
        self.place.addItem(tr("In una cartella che scelgo"), "folder")
        self.place.setCurrentIndex(max(0, self.place.findData(settings.get("compress_place"))))
        self.row(tr("Dove salvo"), self.place)
        self.keep = QComboBox()
        for text, key in self.KEEP:
            self.keep.addItem(text, key)
        self.keep.setCurrentIndex(max(0, self.keep.findData(settings.get("compress_keep"))))
        self.row(tr("Se non diventa più leggero"), self.keep)
        for w in (self.bar, self.state):
            self.outer.insertWidget(self.outer.count() - 1, w)

        self._fill_presets()
        self.debounce = QTimer(self, interval=500, singleShot=True, timeout=self._changed)
        self.preset.activated.connect(self._preset_chosen)
        for w in (self.color_dpi, self.gray_dpi, self.mono_dpi, self.quality):
            w.valueChanged.connect(self._edited)
        self.limit_mb.valueChanged.connect(self._edited)
        for w in (self.limit, *self.checks.values()):
            w.toggled.connect(self._edited)
        self.more.toggled.connect(self._show_params)
        self.list.itemSelectionChanged.connect(self._load)
        QShortcut(QKeySequence("Ctrl+Shift+C"), self, self._copy)
        QShortcut(QKeySequence("Ctrl+Shift+V"), self, self._paste)
        self.more.setChecked(bool(settings.get("compress_params")))
        self._show_params(self.more.isChecked())
        self.add(files)
        self._load()

    # --- file
    def add(self, paths: list[str]) -> None:
        have = {f.path for f in self.items}
        for path in paths:
            if path in have or not path.lower().endswith(".pdf") or not os.path.isfile(path):
                continue
            self.items.append(_File(path))
            row = QTreeWidgetItem([os.path.basename(path), human(self.items[-1].size), "", ""])
            row.setToolTip(0, path)
            for col in (1, 2):
                row.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.list.addTopLevelItem(row)
        self._refresh()
        self._work()

    def _add(self) -> None:
        self.add(QFileDialog.getOpenFileNames(self, tr("Aggiungi file"), str(Path.home()), "PDF (*.pdf)")[0])

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Aggiungi una cartella con le "
                                                           "sottocartelle"), str(Path.home()))
        if folder:
            self.add(BatchDialog.inside(folder, True))

    def _remove(self) -> None:
        for n in sorted(self.chosen(), reverse=True):
            if n == self.running:
                self.halt()
                self.running = -1
            elif n < self.running:
                self.running -= 1
            del self.items[n]
            self.list.takeTopLevelItem(n)
        self._refresh()
        self._work()

    def chosen(self) -> list[int]:
        return sorted(self.list.indexOfTopLevelItem(i) for i in self.list.selectedItems())

    def recipe_of(self, n: int) -> Recipe:
        return self.items[n].own or self.common

    # --- pannello
    def _fill_presets(self) -> None:
        self.preset.blockSignals(True)
        self.preset.clear()
        for name, _ in self.presets:
            self.preset.addItem(name)
        self.preset.addItem(OWN)
        self.preset.blockSignals(False)

    def _show_params(self, on: bool) -> None:
        self.form.setRowVisible(self.params, on)
        self.settings.set("compress_params", on)

    def _shown(self) -> tuple[Recipe, str]:
        """Le impostazioni che il pannello deve mostrare, e il nome del loro preset."""
        chosen = self.chosen()
        if not chosen:
            return self.common, self.common_name
        first = self.items[chosen[0]]
        return (first.own, first.own_name) if first.own else (self.common, self.common_name)

    def _load(self) -> None:
        """Mette nel pannello le impostazioni comuni o quelle dei file scelti."""
        chosen = self.chosen()
        recipe, name = self._shown()
        self.loading = True
        self.color_dpi.setValue(recipe.color_dpi)
        self.gray_dpi.setValue(recipe.gray_dpi)
        self.mono_dpi.setValue(recipe.mono_dpi)
        self.quality.setValue(recipe.quality)
        for key, box in self.checks.items():
            box.setChecked(getattr(recipe, key))
        self.limit.setChecked(bool(recipe.target))
        if recipe.target:
            self.limit_mb.setValue(recipe.target / 1_000_000)
        self.preset.setCurrentIndex(max(0, self.preset.findText(name or OWN)))
        self.loading = False
        self._words()
        followers = sum(1 for f in self.items if not f.own)
        if not chosen:
            self.scope.setText(tr("Stai regolando le impostazioni comuni: le seguono {0} file su {1}.").format(
                followers, len(self.items)) if self.items else tr("Aggiungi i PDF da alleggerire."))
        elif len(chosen) == 1:
            own = tr("ha impostazioni proprie") if self.items[chosen[0]].own else tr(
                "segue le comuni: se cambi qualcosa qui sotto avrà le sue")
            self.scope.setText(tr("Stai regolando solo «{0}», che {1}.").format(
                os.path.basename(self.items[chosen[0]].path), own))
        else:
            self.scope.setText(tr("Stai regolando i {0} file scelti: ciò che cambi qui vale solo "
                                  "per loro.").format(len(chosen)))
        self.scope.setAccessibleName(self.scope.text())
        buttons = [self.per_file.layout().itemAt(k).widget() for k in range(4)]
        buttons[0].setEnabled(any(self.items[n].own for n in chosen))
        buttons[1].setEnabled(len(chosen) <= 1 and bool(self.items))
        buttons[2].setEnabled(bool(chosen) and self.clip is not None)
        buttons[3].setEnabled(bool(chosen))
        self._show_advice()

    def _words(self) -> None:
        q = self.quality.value()
        self.quality_text.setText(f"{q}: " + (tr("senza perdita") if q >= 100 else "ottima" if q >= 85 else "buona"
                                              if q >= 70 else "media" if q >= 55 else tr("bassa, si nota")))

    def _panel(self) -> Recipe:
        return Recipe(color_dpi=self.color_dpi.value(), gray_dpi=self.gray_dpi.value(), mono_dpi=self.mono_dpi.value(),
                      quality=self.quality.value(), target=int(self.limit_mb.value() * 1_000_000)
                      if self.limit.isChecked() else 0, **{k: b.isChecked() for k, b in self.checks.items()})

    def _apply(self, recipe: Recipe, name: str) -> None:
        """Dà le impostazioni ai file scelti, o alle comuni se non ne è scelto nessuno."""
        chosen = self.chosen()
        if chosen:
            for n in chosen:
                self.items[n].own, self.items[n].own_name = replace(recipe), name
        else:
            self.common, self.common_name = replace(recipe), name
        self._refresh()
        self.debounce.start()

    def _edited(self) -> None:
        if self.loading:
            return
        self._words()
        recipe = self._panel()
        name = next((n for n, r in self.presets if replace(r, target=recipe.target) == recipe), "")
        self.loading = True
        self.preset.setCurrentIndex(max(0, self.preset.findText(name or OWN)))
        self.loading = False
        self._apply(recipe, name)

    def _preset_chosen(self, index: int) -> None:
        name = self.preset.itemText(index)
        if name == OWN:
            self.more.setChecked(True)
            return
        recipe = replace(dict(self.presets)[name], target=self._panel().target)
        self._apply(recipe, name)
        self._load()

    def _ask_name(self, title: str, start: str = "") -> str:
        name, ok = QInputDialog.getText(self, title, tr("Nome del preset"), text=start)
        name = " ".join(name.split())[:40]
        if ok and name == OWN:
            name = ""
        return name if ok else ""

    def _save_preset(self) -> None:
        name = self._ask_name(tr("Salva come preset"))
        if not name:
            return
        recipe = replace(self._panel(), target=0)
        if name in dict(self.presets) and not ask(self, tr("Esiste già"),
                                                  tr("Sostituire il preset «{0}»?").format(name), tr("Sostituisci")):
            return
        self.presets = [(n, r) for n, r in self.presets if n != name] + [(name, recipe)]
        store(self.settings, self.presets)
        self._fill_presets()
        self._apply(replace(recipe, target=self._panel().target), name)
        self._load()

    def _rename_preset(self) -> None:
        old = self.preset.currentText()
        if old == OWN:
            return
        name = self._ask_name(tr("Rinomina il preset"), old)
        if not name or name == old or name in dict(self.presets):
            return
        self.presets = [(name if n == old else n, r) for n, r in self.presets]
        store(self.settings, self.presets)
        if self.common_name == old:
            self.common_name = name
        for f in self.items:
            f.own_name = name if f.own_name == old else f.own_name
        self._fill_presets()
        self._refresh()
        self._load()

    def _delete_preset(self) -> None:
        old = self.preset.currentText()
        if old == OWN or len(self.presets) < 2:
            return
        if not ask(self, tr("Elimina il preset"), tr("«{0}» sparisce dall'elenco. I file che lo usano tengono le "
                                                     "stesse impostazioni.").format(old), tr("Elimina"), danger=True):
            return
        self.presets = [(n, r) for n, r in self.presets if n != old]
        store(self.settings, self.presets)
        if self.common_name == old:
            self.common_name = ""
        for f in self.items:
            f.own_name = "" if f.own_name == old else f.own_name
        self._fill_presets()
        self._refresh()
        self._load()

    def _restore_presets(self) -> None:
        names = {n for n, _ in BUILT_IN}
        self.presets = [(n, replace(r)) for n, r in BUILT_IN] + [(n, r) for n, r in self.presets if n not in names]
        store(self.settings, self.presets)
        self._fill_presets()
        self._load()

    # --- un file per volta
    def _follow(self) -> None:
        for n in self.chosen():
            self.items[n].own, self.items[n].own_name = None, ""
        self._refresh()
        self._load()
        self.debounce.start()

    def _copy(self) -> None:
        recipe, name = self._shown()
        self.clip = (replace(recipe), name)
        self.tell(tr("Impostazioni copiate: scegli altri file e incollale."))
        self._load()

    def _paste(self) -> None:
        if self.clip and self.chosen():
            self._apply(*self.clip)
            self._load()

    def _show_advice(self) -> None:
        chosen = self.chosen()
        said = self.items[chosen[0]].info.get("advice") if len(chosen) == 1 else None
        text = ""
        if said:
            text = tr("Consiglio: {0}").format(said['why'])
            if said.get("signed"):
                text += tr(" Attenzione: è firmato, e una copia compressa non conserva la validità della firma.")
        self.advice.setText(text)
        self.form.setRowVisible(self.advice, bool(text))
        self.form.setRowVisible(self.use_advice, bool(said) and said["preset"] in dict(self.presets)
                                and self.items[chosen[0]].own_name != said["preset"])

    def _take_advice(self) -> None:
        chosen = self.chosen()
        if len(chosen) == 1 and (said := self.items[chosen[0]].info.get("advice")):
            self._apply(replace(dict(self.presets)[said["preset"]]), said["preset"])
            self._load()

    # --- elenco e totale
    def _refresh(self) -> None:
        before = after = 0
        pending = False
        for n, f in enumerate(self.items):
            row = self.list.topLevelItem(n)
            recipe = self.recipe_of(n)
            name = (f.own_name if f.own else self.common_name) or tr("a mano")
            row.setText(3, tr("proprie: {0}, {1}").format(name,
                                                          recipe.words()) if f.own else tr("comuni: {0}").format(name))
            row.setToolTip(3, recipe.words())
            fresh = f.key == self._key(n)
            if f.error and fresh:
                row.setText(2, tr("non riesco: {0}").format(f.error))
            elif fresh and f.info:
                gain = 100 - 100 * f.info["after"] / max(f.size, 1)
                text = f"{human(f.info['after'])} (−{gain:.0f}%)" if f.info["smaller"] else tr("già leggero")
                if not f.info.get("reached", True):
                    text += tr(", oltre il limite")
                row.setText(2, text)
                before, after = before + f.size, after + f.info["after"]
            else:
                row.setText(2, tr("calcolo…"))
                pending = True
            row.setToolTip(2, tr("Il peso massimo chiesto non si raggiunge senza rovinare le immagini: questo è il "
                           "minimo sensato.") if fresh and f.info and not f.info.get("reached", True) else "")
        if not self.items:
            self.total.setText("")
        elif pending:
            self.total.setText(tr("Calcolo il peso nuovo…"))
        else:
            gain = 100 - 100 * after / max(before, 1)
            self.total.setText(tr("In tutto: da {0} a {1}, il {2:.0f}% in "
                                  "meno.").format(human(before), human(after), gain)
                               if before else "")
        self.total.setAccessibleName(self.total.text())
        ready = bool(self.items) and not pending and any(f.info.get("smaller") or self.keep.currentData() == "copy"
                                                         for f in self.items if not f.error)
        n = len(self.items)
        self.ok.setText(tr("Salva {0} file").format(n) if n > 1 else tr("Salva"))
        self.ok.setEnabled(ready)

    # --- calcolo
    def _key(self, n: int) -> str:
        return json.dumps(self.recipe_of(n).to_dict(), sort_keys=True)

    def _changed(self) -> None:
        if self.running >= 0 and self.items[self.running].key != self._key(self.running):
            self.halt()                 # stava calcolando con impostazioni ormai vecchie
            self.running = -1
        self._refresh()
        self._work()

    def _work(self) -> None:
        if self.running >= 0 or self.proc:
            return
        todo = [n for n, f in enumerate(self.items) if f.key != self._key(n)]
        if not todo:
            self.bar.hide()
            self._refresh()
            self._show_advice()
            return
        n = todo[0]
        item, key = self.items[n], self._key(n)
        self.running = n
        item.key, item.info, item.error = key, {}, ""
        stamp = hashlib.sha1(f"{item.path}|{key}".encode()).hexdigest()[:16]
        out = Path(self.tmp.name) / f"{stamp}.pdf"
        recipe = Path(self.tmp.name) / f"{stamp}.ricetta"
        recipe.write_text(key, encoding="utf-8")
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.show()

        def line(text: str) -> None:
            done, _, total = text.partition("/")
            if done.isdigit() and total.isdigit() and int(total):
                self.bar.setValue(100 * int(done) // int(total))

        def end(code: int, err: str) -> None:
            self.running = -1
            if item in self.items and item.key == key:
                try:
                    if code:
                        raise PdfError(err.splitlines()[-1][-160:] if err else "interrotto")
                    item.info = json.loads(Path(f"{out}.json").read_text(encoding="utf-8"))
                    item.out = str(out)
                except (PdfError, OSError, ValueError) as exc:
                    item.error = str(exc) or "errore"
            self._refresh()
            self._work()
        self.launch(["squeeze", item.path, str(out), str(recipe)], [self.passwords.get(item.path, "")], line, end)

    # --- confronto
    def compare(self) -> None:
        chosen = self.chosen() or ([0] if len(self.items) == 1 else [])
        if len(chosen) != 1:
            self.tell(tr("Scegli un solo file dell'elenco per confrontarlo."))
            return
        item = self.items[chosen[0]]
        if not item.out or item.key != self._key(chosen[0]):
            self.tell(tr("Un momento: sto ancora calcolando questo file."))
            return
        Compare(self, item.path, item.out, self.passwords.get(item.path, ""), item.size, item.info["after"]).exec()

    # --- salvataggio
    def check(self) -> None:
        if any(c in self.suffix.text() for c in '<>:"/\\|?*'):
            raise PdfError(tr('Nel nome non possono esserci questi segni: < > : " / \\ | ? *'))
        if self.place.currentData() == "same" and not self.suffix.text().strip():
            raise PdfError(tr("Accanto all'originale serve un'aggiunta al nome, per non confonderli."))

    def _submit(self) -> None:
        if self.made:
            self.accept()
            return
        self.error.hide()
        try:
            self.check()
            folder = None
            if self.place.currentData() == "folder":
                picked = QFileDialog.getExistingDirectory(self, tr("Dove salvo i file leggeri"),
                                                          str(Path(self.items[0].path).parent))
                if not picked:
                    return
                folder = Path(picked)
            self.save(folder)
        except PdfError as exc:
            self.error.setText(str(exc))
            self.error.show()

    def save(self, folder: Path | None) -> None:
        for key, value in (("compress_suffix", self.suffix.text().strip()),
                           ("compress_place", self.place.currentData()), ("compress_keep", self.keep.currentData())):
            self.settings.set(key, value)
        saved = skipped = 0
        for n, f in enumerate(self.items):
            row = self.list.topLevelItem(n)
            if f.error or not f.info:
                continue
            smaller = f.info["smaller"]
            if not smaller and self.keep.currentData() == "skip":
                row.setText(2, tr("già leggero: non salvato"))
                skipped += 1
                continue
            target = free_name(folder or Path(f.path).parent, Path(f.path).stem + self.suffix.text().strip(), "pdf")
            try:
                shutil.copyfile(f.out if smaller else f.path, target)
            except OSError as exc:
                row.setText(2, tr("non salvato: {0}").format(exc.strerror or exc))
                continue
            self.made.append(str(target))
            saved += 1
            row.setText(2, f"✓ {target.name}, {human(f.info['after'])}")
        self.folder = folder or Path(self.items[0].path).parent
        self.tell(tr("Salvati {0} file.").format(saved)
                  + (tr(" {0} erano già leggeri e non li ho copiati.").format(skipped) if skipped else ""))
        if saved:
            self.ok.setText(tr("Chiudi"))
            self.cancel.hide()
            for w in (self.tools, self.per_file):
                w.setEnabled(False)
            self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            self.outer.addWidget(button(tr("Apri la cartella"), icon="folder-open",
                                        slot=lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.folder)))))

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape and self.chosen():
            self.list.clearSelection()          # Esc prima torna alle impostazioni comuni, poi chiude
            return
        super().keyPressEvent(e)

    def done(self, code: int) -> None:
        self.halt()
        self.tmp.cleanup()
        super().done(code)


class Compare(QDialog):
    """La stessa pagina prima e dopo, ingrandita quanto vuoi."""

    def __init__(self, parent, before: str, after: str, password: str, size_a: int, size_b: int) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Prima e dopo"))
        self.docs = [pymupdf.open(before), pymupdf.open(after)]
        for doc in self.docs:
            if doc.needs_pass:
                doc.authenticate(password)
        whole = QVBoxLayout(self)
        top = QHBoxLayout()
        self.page = QSpinBox()
        self.page.setRange(1, len(self.docs[0]))
        self.page.setPrefix(tr("Pagina "))
        self.page.setAccessibleName(tr("Pagina da confrontare"))
        self.zoom = QComboBox()
        for text, value in ((tr("Pagina intera"), 60), (tr("Come a schermo"), 110), (tr("Ingrandita due volte"), 220),
                            (tr("Ingrandita quattro volte"), 440)):
            self.zoom.addItem(text, value)
        self.zoom.setCurrentIndex(2)
        self.zoom.setAccessibleName(tr("Ingrandimento"))
        top.addWidget(self.page)
        top.addWidget(self.zoom)
        top.addStretch(1)
        whole.addLayout(top)
        both = QHBoxLayout()
        self.views = []
        for title in (tr("Prima: {0}").format(human(size_a)), tr("Dopo: {0}").format(human(size_b))):
            column = QVBoxLayout()
            column.addWidget(label(title))
            area = QScrollArea()
            picture = QLabel()
            picture.setAccessibleName(title)
            area.setWidget(picture)
            area.setMinimumSize(380, 420)
            column.addWidget(area, 1)
            both.addLayout(column, 1)
            self.views.append((area, picture))
        whole.addLayout(both, 1)
        for bar in ("horizontalScrollBar", "verticalScrollBar"):       # le due metà scorrono insieme
            a, b = (getattr(v[0], bar)() for v in self.views)
            a.valueChanged.connect(b.setValue)
            b.valueChanged.connect(a.setValue)
        close = button(tr("Chiudi"), "primary", slot=self.accept)
        whole.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        self.page.valueChanged.connect(self.draw)
        self.zoom.currentIndexChanged.connect(self.draw)
        self.resize(900, 640)
        self.draw()

    def draw(self) -> None:
        for doc, (_, picture) in zip(self.docs, self.views, strict=True):
            page = doc[min(self.page.value(), len(doc)) - 1]
            pix = page.get_pixmap(dpi=self.zoom.currentData(), alpha=False)
            image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
            picture.setPixmap(QPixmap.fromImage(image.copy()))
            picture.adjustSize()

    def done(self, code: int) -> None:
        for doc in self.docs:
            doc.close()
        super().done(code)
