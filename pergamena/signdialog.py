"""Finestra di firma digitale con un certificato in un file: quali file, come si vede, e l'esito di ognuno."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QWidget,
)

from .batch import ROLE, _Runner
from .dialogs import FilePick, ProtectDialog
from .engine import PdfError
from .i18n import tr
from .widgets import button, flow


class SignDialog(_Runner):
    ICON = ("signature", "sign")
    PLACES = ((tr("In basso a destra"), (1, 1)), (tr("In basso a sinistra"), (0, 1)), (tr("In alto a destra"), (1, 0)),
              (tr("In alto a sinistra"), (0, 0)), (tr("Firma invisibile"), None))

    def __init__(self, parent, settings, files: list[str], *, page: int = 0, hand=None,
                 passwords: dict[str, str] | None = None) -> None:
        super().__init__(parent, tr("Firma digitale"), tr("Con un certificato in un file .p12 o .pfx. Gli originali "
                                                          "non "
                         "cambiano e la password serve solo per questa firma: non viene salvata."), tr("Firma"),
                         width=620)
        self.settings, self.hand_maker, self.passwords = settings, hand, passwords or {}
        self.made: list[str] = []
        self.failed: list[int] = []
        self.folder, self.current, self.stage = "", page, "ask"
        get = settings.get

        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setAccessibleName(tr("File da firmare"))
        self.list.setWordWrap(True)
        self.files = QWidget()
        column = QHBoxLayout(self.files)
        column.setContentsMargins(0, 0, 0, 0)
        self.tools = flow(button(tr("Aggiungi file…"), icon="plus", slot=self._add),
                          button(tr("Aggiungi una cartella…"), icon="folder-open", slot=self._add_folder),
                          button(tr("Togli"), icon="trash-2", slot=self._remove))
        self.outer.insertWidget(2, self.list)
        self.outer.insertWidget(3, self.tools)

        # certificato
        self.file = FilePick(tr("File del certificato"), tr("Certificati (*.p12 *.pfx);;Tutti i file (*)"))
        self.row(tr("File del certificato"), self.file)
        self.pin = self.row(tr("Password del certificato"), ProtectDialog._pw())

        self.format = QComboBox()
        self.format.addItem(tr("PDF firmato (PAdES): si apre ovunque"), "pdf")
        self.format.addItem(tr("Busta .p7m (CAdES): per qualsiasi file"), "p7m")
        self.row(tr("Risultato"), self.format)
        self.place = QComboBox()
        for name, _ in self.PLACES:
            self.place.addItem(name)
        self.row(tr("Riquadro della firma"), self.place)
        self.where = QWidget()
        line = QHBoxLayout(self.where)
        line.setContentsMargins(0, 0, 0, 0)
        self.page = QComboBox()
        for text, key in ((tr("Ultima"), "last"), (tr("Prima"), "first"), (tr("Numero"), "number")):
            self.page.addItem(text, key)
        self.page.setAccessibleName(tr("Pagina del riquadro"))
        self.number = QSpinBox()
        self.number.setRange(1, 99999)
        self.number.setValue(page + 1)
        self.number.setAccessibleName(tr("Numero della pagina"))
        line.addWidget(self.page, 1)
        line.addWidget(self.number)
        self.where.setFocusProxy(self.page)
        self.row(tr("Pagina"), self.where)
        self.where.setAccessibleName("")
        self.hand = QCheckBox(tr("Metti nel riquadro la mia firma a mano"))
        self.form.addRow("", self.hand)
        self.more = QCheckBox(tr("Motivo, luogo, marca temporale e lungo termine"))
        self.form.addRow("", self.more)
        self.reason = self.row(tr("Motivo"), QLineEdit())
        self.location = self.row(tr("Luogo"), QLineEdit())
        self.tsa = self.row(tr("Marca temporale"), QLineEdit(get("tsa_url")),
                            tr("Indirizzo di un servizio RFC 3161: attesta data e ora della firma"))
        self.tsa.setPlaceholderText(tr("Indirizzo del servizio, se ne hai uno"))
        self.tsa_user = self.row(tr("Utente della marca (se richiesto)"), QLineEdit(get("tsa_user")))
        self.tsa_password = self.row(tr("Password della marca"), ProtectDialog._pw())
        self.ltv = QCheckBox(tr("Valida a lungo termine: aggiunge i controlli sul certificato (serve la rete)"))
        self.form.addRow("", self.ltv)
        self.more.setChecked(bool(get("tsa_url")))
        for w in (self.bar, self.state):
            self.outer.insertWidget(self.outer.count() - 1, w)

        self.format.setCurrentIndex(max(0, self.format.findData(get("sign_format"))))
        self.page.setCurrentIndex(2 if len(files) == 1 else 0)     # molti file: ognuno ha la sua ultima pagina
        for box in (self.format, self.page, self.place):
            box.currentIndexChanged.connect(self._sync)
        self.more.toggled.connect(self._sync)
        self.add(files)
        self._sync()

    # --- cosa si vede
    def _sync(self) -> None:
        pdf = self.format.currentData() == "pdf"
        framed = pdf and self.PLACES[self.place.currentIndex()][1] is not None
        more = self.more.isChecked()
        shown = {self.place: pdf, self.where: framed, self.hand: framed and self.hand_maker is not None,
                 self.reason: more and pdf, self.location: more and pdf, self.tsa: more, self.tsa_user: more,
                 self.tsa_password: more, self.ltv: more and pdf}
        for w, visible in shown.items():
            self.form.setRowVisible(w, visible)
        self.number.setVisible(self.page.currentData() == "number")
        self._count()

    def _count(self) -> None:
        if self.stage != "ask":
            return
        n = self.list.count()
        self.ok.setText(tr("Firma {0} file").format(n) if n > 1 else tr("Firma"))
        self.list.setFixedHeight(min(190, 16 + 30 * max(1, n)))

    # --- file
    def add(self, paths: list[str]) -> None:
        have = {self.list.item(k).data(ROLE) for k in range(self.list.count())}
        for path in paths:
            if path not in have:
                item = QListWidgetItem(os.path.basename(path))
                item.setData(ROLE, path)
                item.setToolTip(path)
                self.list.addItem(item)
        self._count()

    def _add(self) -> None:
        kinds = tr("PDF (*.pdf);;Tutti i file (*)") if self.format.currentData() == "pdf" else tr("Tutti i file (*)")
        self.add(QFileDialog.getOpenFileNames(self, tr("Aggiungi file"), str(Path.home()), kinds)[0])

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Aggiungi i PDF di una cartella"), str(Path.home()))
        if folder:
            self.add([str(p) for p in sorted(Path(folder).iterdir()) if p.suffix.lower() == ".pdf" and p.is_file()])

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self._count()

    # --- firma
    def check(self) -> None:
        pdf = self.format.currentData() == "pdf"
        paths = [self.list.item(k).data(ROLE) for k in range(self.list.count())]
        if not paths:
            raise PdfError(tr("Aggiungi almeno un file da firmare."))
        if pdf and any(not p.lower().endswith(".pdf") for p in paths):
            raise PdfError(tr("Solo i PDF possono diventare PDF firmati. Per gli altri file scegli la busta .p7m."))
        if not os.path.isfile(self.file.edit.text()):
            raise PdfError(tr("Scegli il file del certificato (.p12 o .pfx)."))
        tsa = self.tsa.text().strip() if self.more.isChecked() else ""
        if self.more.isChecked():
            if tsa and not tsa.lower().startswith(("http://", "https://")):
                raise PdfError(tr("L'indirizzo della marca temporale deve iniziare con http:// o https://."))
            if pdf and self.ltv.isChecked() and not tsa:
                raise PdfError(tr("Per la validità a lungo termine serve una marca temporale: scrivi l'indirizzo."))

    def _submit(self) -> None:
        if self.stage == "done":
            self.accept()
            return
        try:
            self.check()
            self._begin()
        except PdfError as exc:
            self._wrong(str(exc))

    def _wrong(self, text: str) -> None:
        self.error.setText(text)
        self.error.show()
        self.body.ensureWidgetVisible(self.error)

    def _begin(self) -> None:
        self.error.hide()
        paths = [self.list.item(k).data(ROLE) for k in range(self.list.count())]
        out = ""
        if not self.folder:
            if len(paths) == 1:
                out = self.ask_out(paths[0])
            else:
                self.folder = QFileDialog.getExistingDirectory(self, tr("Dove mettere i file firmati"),
                                                               str(Path(paths[0]).parent))
            if not out and not self.folder:
                return
        self.todo = self.failed or list(range(len(paths)))
        self._remember()
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        page = self.page.currentData()
        corner = self.PLACES[self.place.currentIndex()][1]
        more = self.more.isChecked()
        picture = ""
        if corner and self.hand_maker and self.hand.isChecked():
            picture = str(Path(self.tmp.name) / "firma.pdf")
            self.hand_maker(picture)
        fmt = self.format.currentData()
        job = {"kind": "p12", "p12": self.file.edit.text(), "format": fmt, "folder": self.folder,
               "files": [{"src": paths[n], **({"out": out} if out else {})} for n in self.todo],
               "page": self.number.value() - 1 if page == "number" else page, "corner": corner, "picture": picture,
               "reason": self.reason.text() if more else "", "location": self.location.text() if more else "",
               "tsa": self.tsa.text().strip() if more else "", "tsa_user": self.tsa_user.text().strip() if more else "",
               "ltv": more and fmt == "pdf" and self.ltv.isChecked(), "trusted": self.settings.trusted_certs()}
        listing = Path(self.tmp.name) / "firma.json"
        listing.write_text(json.dumps(job), encoding="utf-8")
        secret = {"pin": self.pin.text(), "tsa": self.tsa_password.text() if more else "", "pdfs": self.passwords}
        self.pin.clear()
        self._busy(True)
        self.bar.setRange(0, len(self.todo))
        self.bar.setValue(0)
        self.bar.show()
        self.tell(tr("Firmo…") if len(self.todo) == 1 else tr("Firmo {0} file…").format(len(self.todo)))
        self.seen: dict[int, dict] = {}
        self.launch(["sign", str(listing)], [json.dumps(secret)], self._line, self._end)

    def ask_out(self, source: str) -> str:
        """Dove salvare quando il file è uno solo."""
        p7m = self.format.currentData() == "p7m"
        name = f"{Path(source).name}.p7m" if p7m else f"{Path(source).stem}_firmato.pdf"
        out, _ = QFileDialog.getSaveFileName(self, tr("Salva copia firmata"), str(Path(source).parent / name),
                                             tr("Busta firmata (*.p7m)") if p7m else "PDF (*.pdf)")
        if out and Path(out).resolve() == Path(source).resolve():
            raise PdfError(tr("Scegli un nome diverso dall'originale."))
        return out

    def _remember(self) -> None:
        for key, value in (("sign_format", self.format.currentData()), ("tsa_url", self.tsa.text().strip()),
                           ("tsa_user", self.tsa_user.text().strip())):
            self.settings.set(key, value)

    def _busy(self, on: bool) -> None:
        for k in range(self.form.count()):
            w = self.form.itemAt(k).widget()
            if w:
                w.setEnabled(not on)
        self.tools.setEnabled(not on)
        self.ok.setEnabled(not on)
        self.cancel.setText(tr("Interrompi") if on else tr("Annulla") if not self.made else tr("Chiudi"))

    def _line(self, text: str) -> None:
        if not text.startswith("{"):
            return
        said = json.loads(text)
        n = self.todo[said["n"]]
        self.seen[n] = said
        self._mark(n, said)
        self.bar.setValue(len(self.seen))
        if "out" in said:
            self.made.append(said["out"])
        self.tell(tr("Fatti {0} di {1}.").format(len(self.seen), len(self.todo)))

    def _mark(self, n: int, said: dict) -> None:
        item = self.list.item(n)
        name = os.path.basename(item.data(ROLE))
        if "error" in said:
            item.setText(f"✕ {name}: {said['error']}")
        else:
            note = f"! {name}: {said['note']}" if said['note'] else tr("✓ {0}: firmato da {1}").format(name,
                                                                                                       said['who'])
            item.setText(note)

    def _end(self, code: int, err: str) -> None:
        self.tmp.cleanup()
        self._busy(False)
        self.bar.hide()
        self.failed = [n for n in self.todo if "out" not in self.seen.get(n, {})]
        for n in self.failed:
            if n not in self.seen:
                name = os.path.basename(self.list.item(n).data(ROLE))
                self.list.item(n).setText(tr("– {0}: non ancora firmato").format(name))
        if code:
            self._wrong(err.splitlines()[-1] if code == 3 and err else tr("La firma si è interrotta."))
        if self.list.count() == 1 and self.made:
            self.accept()
            return
        self.list.setFixedHeight(190)
        done, total = self.list.count() - len(self.failed), self.list.count()
        if self.made:
            self.outer.removeWidget(self.tools)
            self.tools.hide()
        if not self.failed:
            self.stage = "done"
            self.tell(tr("Firmati tutti i {0} file.").format(total))
            self.ok.setText(tr("Chiudi"))
            self.cancel.hide()
            for k in range(self.form.rowCount()):
                self.form.setRowVisible(k, False)
        else:
            if total > 1:
                self.tell(tr("Firmati {0} file su {1}. Il motivo degli altri è accanto al nome.").format(done, total))
                self.ok.setText(tr("Riprova {0} file").format(len(self.failed)))
                self.tools.setEnabled(False)            # l'elenco ormai corrisponde agli esiti
            else:
                self.tell("")
                if not code:
                    self._wrong(self.seen[0]["error"] if self.seen else tr("La firma non è riuscita."))
                self.failed = []
        if self.made and not hasattr(self, "opener"):
            self.opener = button(tr("Apri la cartella dei file firmati"), icon="folder-open",
                                 slot=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder)))
            self.outer.addWidget(self.opener)
