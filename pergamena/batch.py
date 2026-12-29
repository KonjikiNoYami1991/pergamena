"""Lavori su molti file: la stessa operazione su un gruppo di documenti, e la ricerca in una cartella."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

import pymupdf
from PySide6.QtCore import QProcess, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QSpinBox,
)

from . import create, worker
from .dialogs import FormDialog, ProtectDialog
from .engine import PdfError, atomic_write
from .i18n import tr
from .signing import free_name
from .tools import OFFICE
from .widgets import button, flow, label

IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif")
ROLE = Qt.ItemDataRole.UserRole
DONE = ROLE + 1


class _Runner(FormDialog):
    """Finestra con un elenco, un avanzamento e un processo di lavoro alla volta."""

    def __init__(self, *args, **kw) -> None:
        super().__init__(*args, **kw)
        self.proc: QProcess | None = None
        self.bar = QProgressBar()
        self.bar.setAccessibleName(tr("Avanzamento"))
        self.bar.hide()
        self.state = label("", "muted", True)
        self.state.hide()

    def tell(self, text: str) -> None:
        self.state.setText(text)
        self.state.setVisible(bool(text))
        self.state.setAccessibleName(text)

    def launch(self, args: list[str], secrets: list[str], line, end) -> None:
        cmd, proc = worker.command(*args), QProcess(self)
        self.proc, rest = proc, bytearray()

        def read() -> None:
            rest.extend(bytes(proc.readAllStandardOutput()))
            *whole, last = bytes(rest).split(b"\n")
            rest[:] = last
            for text in whole:
                line(text.decode(errors="replace").strip())

        def stop(code: int, status) -> None:
            if self.proc is not proc:
                return
            self.proc = None
            err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
            proc.deleteLater()
            end(code if status == QProcess.ExitStatus.NormalExit else -1, err)
        proc.readyReadStandardOutput.connect(read)
        proc.finished.connect(stop)
        proc.start(cmd[0], cmd[1:])
        proc.write(("".join(s + "\n" for s in secrets)).encode())
        proc.closeWriteChannel()

    def halt(self) -> None:
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.waitForFinished(3000)
            proc.deleteLater()

    def reject(self) -> None:
        self.halt()
        super().reject()

    def closeEvent(self, e) -> None:
        self.halt()
        super().closeEvent(e)


class BatchDialog(_Runner):
    """La stessa operazione su molti file: scelte una volta sola, un esito per ogni file."""
    ICON = ("files", "convert")
    DOCUMENTS = ("docx", "xlsx", "pptx", "odt", "ods", "epub")
    JOBS = ((tr("Convertire in Word"), "docx"), (tr("Convertire le tabelle in Excel"), "xlsx"),
            (tr("Convertire in PowerPoint"), "pptx"), (tr("Convertire in LibreOffice Writer (ODT)"), "odt"),
            (tr("Convertire le tabelle in LibreOffice Calc (ODS)"), "ods"), (tr("Convertire in ebook EPUB"), "epub"),
            (tr("Estrarre il testo"), "txt"),
            (tr("Trasformare in immagini PNG"), "png"), (tr("Creare PDF da Office, LibreOffice, foto o "
                                                            "testo"), "to_pdf"),
            (tr("Riconoscere il testo delle scansioni"), "ocr"), (tr("Ridurre il peso, anche file per file"),
                                                                  "compress"),
            (tr("Togliere i colori"), "gray"), (tr("Convertire in PDF/A"), "pdfa"), (tr("Proteggere con password"),
                                                                                     "lock"),
            (tr("Aggiungere una filigrana"), "mark"), (tr("Aggiungere numeri di pagina o un'intestazione"), "numbers"),
            (tr("Dividere ogni file"), "split"), (tr("Unire tutti in un solo PDF"), "merge"),
            (tr("Controllare le firme"), "verify"), (tr("Firmare con firma digitale"), "sign"), (tr("Stampare"),
                                                                                                 "print"))
    SUFFIX = {"ocr": "_ocr", "gray": "_grigio", "pdfa": "_pdfa", "lock": "_protetto",
              "mark": "_filigrana", "numbers": "_numerato"}
    NO_OUTPUT = ("verify", "print", "sign", "compress")
    LEVELS = {"ok": tr("firme valide"), "warn": tr("firme da controllare"), "bad": tr("firme NON valide"),
              "none": tr("nessuna firma")}

    def __init__(self, parent, langs: str, settings=None) -> None:
        super().__init__(parent, tr("Lavora su molti file"), tr("La stessa operazione su tutti, con le scelte fatte "
                                                                "una volta "
                         "sola. Gli originali non cambiano e nessun file viene sovrascritto."), tr("Inizia"), width=620)
        self.langs, self.settings = langs, settings
        self.folder: Path | None = None
        self.stage, self.sign_files, self.compress_files, self.rows = "ask", [], [], []
        self.job = QComboBox()
        for text, key in self.JOBS:
            self.job.addItem(text, key)
        self.row(tr("Cosa fare"), self.job)
        self.password = self.row(tr("Password"), ProtectDialog._pw())
        self.scans = QCheckBox(tr("Leggi anche il testo delle scansioni (più lento)"))
        self.form.addRow(self.scans)
        self.text = self.row(tr("Testo"), QLineEdit())
        self.corner = QComboBox()
        for name, key in ((tr("In basso al centro"), "bc"), (tr("In basso a sinistra"), "bl"),
                          (tr("In basso a destra"), "br"),
                          (tr("In alto al centro"), "tc"), (tr("In alto a sinistra"), "tl"), (tr("In alto a destra"),
                                                                                              "tr")):
            self.corner.addItem(name, key)
        self.row(tr("Posizione"), self.corner)
        self.every = QSpinBox()
        self.every.setRange(1, 9999)
        self.every.setSuffix(tr(" pagine per file"))
        self.row(tr("Dividi ogni"), self.every)
        self.name = self.row(tr("Nome del file unito"), QLineEdit(tr("Unito")))
        self.place = QComboBox()
        self.place.addItem(tr("In una cartella che scelgo"), "folder")
        self.place.addItem(tr("Accanto a ogni originale"), "same")
        self.row(tr("Dove metto i risultati"), self.place)
        self.suffix = self.row(tr("Aggiungi al nome"), QLineEdit(), tr("Per esempio _compresso: relazione.pdf diventa "
                               "relazione_compresso.pdf. Se il nome esiste già aggiungo un numero."))
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setAccessibleName(tr("File su cui lavorare, con l'esito di ognuno"))
        self.list.setWordWrap(True)
        self.list.setMinimumHeight(150)
        self.outer.insertWidget(self.outer.count() - 1, self.list)
        self.deep = QCheckBox(tr("Comprese le sottocartelle"))
        self.deep.setChecked(True)
        self.tools = flow(button(tr("Aggiungi file…"), icon="plus", slot=self._add),
                          button(tr("Aggiungi una cartella…"), icon="folder-open", slot=self._add_folder), self.deep,
                          button(tr("Togli"), icon="trash-2", slot=self._remove),
                          button(tr("Su"), icon="arrow-up", slot=lambda: self._move(-1), tip=tr("Conta quando unisci")),
                          button(tr("Giù"), icon="arrow-down", slot=lambda: self._move(1),
                                 tip=tr("Conta quando unisci")))
        self.outer.insertWidget(self.outer.count() - 1, self.tools)
        self.outer.insertWidget(self.outer.count() - 1, self.bar)
        self.outer.insertWidget(self.outer.count() - 1, self.state)
        self.extras = flow(button(tr("Apri la cartella dei risultati"), icon="folder-open", slot=self._show_folder),
                           button(tr("Salva il riepilogo…"), icon="download", slot=self._save_summary))
        self.extras.hide()
        self.outer.insertWidget(self.outer.count() - 1, self.extras)
        self.job.currentIndexChanged.connect(self._sync)
        self.place.currentIndexChanged.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        key = self.job.currentData()
        shown = {self.password: key == "lock", self.text: key in ("mark", "numbers"), self.corner: key == "numbers",
                 self.every: key == "split", self.name: key == "merge", self.place: key not in self.NO_OUTPUT,
                 self.suffix: key not in (*self.NO_OUTPUT, "merge", "split", "png")}
        for w, on in shown.items():
            self.form.setRowVisible(w, on)
        self.scans.setVisible(key in self.DOCUMENTS)
        if self.sender() is self.job or not self.text.text():
            self.text.setText({"mark": "BOZZA", "numbers": "{n} di {tot}"}.get(key, ""))
            self.suffix.setText(self.SUFFIX.get(key, ""))
        self.text.setToolTip(tr("{n} diventa il numero della pagina, {tot} il totale") if key == "numbers" else "")
        wanted = self._kinds()
        for k in range(self.list.count() - 1, -1, -1):
            if wanted and not self.list.item(k).data(ROLE).lower().endswith(wanted):
                self.list.takeItem(k)
        self._count()

    def _count(self) -> None:
        if self.stage == "ask":
            n = self.list.count()
            verbs = {"sign": tr("Vai alla firma"), "compress": tr("Scegli come ridurre"), "print": tr("Stampa"),
                     "verify": tr("Controlla")}
            verb = verbs.get(self.job.currentData(), tr("Inizia"))
            self.ok.setText(tr("{0}: {1} file").format(verb, n) if n > 1 else verb)

    def _kinds(self) -> tuple:
        key = self.job.currentData()
        if key == "sign":
            return ()
        if key == "verify":
            return (".pdf", ".p7m", ".p7s", ".xml")
        return (*OFFICE, *IMAGES, *create.TEXT) if key == "to_pdf" else (".pdf",)

    def paths(self) -> list[str]:
        return [self.list.item(k).data(ROLE) for k in range(self.list.count())]

    def add(self, paths: list[str]) -> None:
        have, wanted = set(self.paths()), self._kinds()
        for path in paths:
            if path not in have and (not wanted or path.lower().endswith(wanted)):
                item = QListWidgetItem(os.path.basename(path))
                item.setData(ROLE, path)
                item.setToolTip(path)
                self.list.addItem(item)
        self._count()

    def _add(self) -> None:
        kinds = " ".join(f"*{k}" for k in self._kinds()) or "*"
        self.add(QFileDialog.getOpenFileNames(self, tr("Aggiungi file"), str(Path.home()),
                                              tr("Documenti ({0})").format(kinds))[0])

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Aggiungi una cartella"), str(Path.home()))
        if folder:
            self.add(self.inside(folder, self.deep.isChecked()))

    @staticmethod
    def inside(folder: str, deep: bool) -> list[str]:
        """I file di una cartella, in ordine; con `deep` anche quelli delle sottocartelle non nascoste."""
        found: list[str] = []
        for here, dirs, names in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".")) if deep else []
            found += [os.path.join(here, n) for n in sorted(names, key=str.lower) if not n.startswith(".")]
            if len(found) > 20_000:
                break
        return found

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self._count()

    def _move(self, step: int) -> None:
        k = self.list.currentRow()
        if 0 <= k + step < self.list.count() and k >= 0:
            self.list.insertItem(k + step, self.list.takeItem(k))
            self.list.setCurrentRow(k + step)

    def check(self) -> None:
        key = self.job.currentData()
        if not self.list.count():
            raise PdfError(tr("Aggiungi almeno un file."))
        if key == "lock" and not self.password.text():
            raise PdfError(tr("Scrivi la password."))
        if key in ("mark", "numbers") and not self.text.text().strip():
            raise PdfError(tr("Scrivi il testo da aggiungere."))
        if key == "merge" and self.list.count() < 2:
            raise PdfError(tr("Per unire servono almeno due file."))
        if re.search(r'[<>:"/\\|?*]', self.suffix.text() + self.name.text()):
            raise PdfError(tr('Nel nome non possono esserci questi segni: < > : " / \\ | ? *'))

    def _submit(self) -> None:
        if self.stage == "done":
            self.accept()
            return
        self.error.hide()
        try:
            if self.stage == "ask":
                self.check()
                if self.job.currentData() in ("sign", "compress"):       # hanno una finestra tutta loro
                    which = "sign_files" if self.job.currentData() == "sign" else "compress_files"
                    setattr(self, which, self.paths())
                    self.accept()
                    return
                if not self._where():
                    return
            self.begin(self.folder)
        except PdfError as exc:
            self.error.setText(str(exc))
            self.error.show()

    def _where(self) -> bool:
        """Chiede una volta la cartella, o la stampante."""
        key = self.job.currentData()
        if key == "print":
            from PySide6.QtPrintSupport import QPrintDialog, QPrinter
            self.printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            return bool(QPrintDialog(self.printer, self).exec())
        if key == "verify" or self.place.currentData() == "same":
            self.folder = None
            return True
        folder = QFileDialog.getExistingDirectory(self, tr("Dove mettere i risultati"),
                                                  str(Path(self.paths()[0]).parent))
        self.folder = Path(folder) if folder else None
        return bool(folder)

    def begin(self, folder: str | Path | None = None) -> None:
        """Lavora su tutti i file non ancora riusciti."""
        self.folder = Path(folder) if folder else None
        self.key, self.scan, self.stage = self.job.currentData(), self.scans.isChecked(), "run"
        self.queue = [k for k in range(self.list.count()) if self.list.item(k).data(DONE) != "ok"]
        self.total, self.bad, self.at = len(self.queue), 0, 0
        for w in (*(self.form.itemAt(k).widget() for k in range(self.form.count())), self.tools, self.ok):
            if w:
                w.setEnabled(False)
        self.extras.hide()
        self.cancel.setText(tr("Interrompi"))
        self.cancel.show()
        self.bar.setRange(0, self.total * 100)
        self.bar.setValue(0)
        self.bar.show()
        if self.key == "merge":
            self._merge()
        else:
            self._next()

    def target(self, source: str) -> Path:
        """La cartella dove va il risultato di questo file."""
        return self.folder or Path(source).parent

    def _args(self, source: str, tmp: Path) -> tuple[list[str], str]:
        """Comando per il processo di lavoro e file prodotto."""
        stem, key = Path(source).stem, self.key
        out = tmp / f"out.{key if key in (*self.DOCUMENTS, 'txt') else 'pdf'}"
        langs = self.langs if self.scan else ""
        if key == "verify":
            listing = tmp / "come.json"
            trusted = self.settings.trusted_certs() if self.settings else []
            online = bool(self.settings.get("verify_online")) if self.settings else False
            listing.write_text(json.dumps({"trusted": trusted, "online": online}), encoding="utf-8")
        return {
            **{k: ["document", str(out), k, stem, langs, ""] for k in self.DOCUMENTS},
            "txt": ["text", str(out)],
            "png": ["images", str(tmp / "many"), stem, "150", "png", ""],
            "to_pdf": ["to_pdf", str(out)],
            "ocr": ["ocr", str(out), self.langs],
            "gray": ["new", str(out), "gray"],
            "pdfa": ["pdfa", str(out)],
            "lock": ["lock", str(out)],
            "mark": ["stamp", str(out), "mark", self.text.text(), "72", "#d92d20", "bc"],
            "numbers": ["stamp", str(out), "numbers", self.text.text(), "10", "#000000", self.corner.currentData()],
            "split": ["split", str(tmp / "many"), stem, str(self.every.value())],
            "verify": ["verify", str(tmp / "come.json")],
        }[key], str(out)

    def _next(self) -> None:
        if self.stage != "run":
            return
        if self.at >= self.total:
            self._finish()
            return
        item = self.list.item(self.queue[self.at])
        source = item.data(ROLE)
        self.list.setCurrentItem(item)
        self.tell(tr("File {0} di {1}: {2}").format(self.at + 1, self.total, os.path.basename(source)))
        if self.key == "print":
            try:
                print_file(self.printer, source)
                self._result(item, "", tr("inviato alla stampante"))
            except (PdfError, OSError, RuntimeError, ValueError) as exc:
                self._result(item, str(exc) or tr("non riesco a stamparlo"))
            return
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        tmp = Path(self.tmp.name)
        try:
            copy = tmp / f"in{Path(source).suffix.lower()}"
            copy.write_bytes(Path(source).read_bytes())
            (tmp / "many").mkdir()
        except OSError as exc:
            self._result(item, exc.strerror or str(exc))
            return
        (job, *rest), out = self._args(source, tmp)
        at = self.at

        def line(text: str) -> None:
            done, _, total = text.partition("/")
            if done.isdigit() and total.isdigit() and int(total):
                self.bar.setValue(at * 100 + 100 * int(done) // int(total))

        def end(code: int, err: str) -> None:
            if code:
                self._result(item, err.splitlines()[-1][-200:] if err else tr("operazione interrotta"))
                return
            try:
                if self.key == "verify":
                    said = json.loads((tmp / "info.json").read_text(encoding="utf-8"))
                    who = ", ".join(dict.fromkeys(said["signers"]))
                    self._result(item, "", f"{self.LEVELS[said['level']]}{' di ' + who if who else ''}. "
                                 f"{said['summary']}", mark={"ok": "✓", "none": "–"}.get(said["level"], "!"))
                    return
                many = self.key in ("png", "split")
                made = sorted((tmp / "many").iterdir()) if many else [Path(out)]
                names = []
                for p in made:
                    stem = p.stem if many else Path(source).stem + self.suffix.text().strip()
                    path = free_name(self.target(source), stem, p.suffix[1:])
                    atomic_write(path, p.read_bytes())
                    names.append(path.name)
                self._result(item, "", names[0] if len(names) == 1 else tr("{0} file").format(len(names)))
            except (OSError, PdfError, ValueError) as exc:
                self._result(item, str(exc))
        self.launch([job, str(copy), *rest], ["", self.password.text() if self.key == "lock" else ""], line, end)

    def _merge(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        paths = self.paths()
        listing = Path(self.tmp.name) / "elenco.json"
        listing.write_text(json.dumps(paths), encoding="utf-8")
        out = free_name(self.target(paths[0]), self.name.text().strip() or tr("Unito"), "pdf")
        self.tell(tr("Unisco {0} file…").format(len(paths)))
        self.bar.setRange(0, 0)

        def end(code: int, err: str) -> None:
            self.tmp.cleanup()
            self.bar.setRange(0, 1)
            error = (err.splitlines()[-1][-300:] if err else tr("operazione interrotta")) if code else ""
            for k in range(self.list.count()):
                item = self.list.item(k)
                item.setData(DONE, "bad" if error else "ok")
                item.setText(f"{'–' if error else '✓'} {os.path.basename(item.data(ROLE))}")
            self.bad = self.total if error else 0
            self.rows = [(p, tr("non unito") if error else tr("unito in {0}").format(out.name)) for p in paths]
            if error:
                self.error.setText(error)
                self.error.show()
            self._finish(tr("Uniti {0} file in {1}.").format(len(paths),
                                                             out.name) if not error else tr("Non ho unito i file."))
        self.launch(["merge", str(listing), str(out)], [""], lambda _: None, end)

    def _result(self, item, error: str, note: str = "", mark: str = "✓") -> None:
        if hasattr(self, "tmp"):
            self.tmp.cleanup()
        self.bad += bool(error)
        name = os.path.basename(item.data(ROLE))
        item.setData(DONE, "bad" if error else "ok")
        item.setText(f"✕ {name}: {error}" if error else f"{mark} {name}{': ' + note if note else ''}")
        self.rows = [r for r in self.rows if r[0] != item.data(ROLE)] + [(item.data(ROLE), error or note or "fatto")]
        self.at += 1
        self.bar.setValue(self.at * 100)
        QTimer.singleShot(0, self._next)

    def reject(self) -> None:
        if self.stage == "run":                 # interrompere lascia in vista ciò che è stato fatto
            self.halt()
            for k in self.queue[self.at:]:
                item = self.list.item(k)
                item.setText(tr("– {0}: non ancora fatto").format(os.path.basename(item.data(ROLE))))
            self.bad += self.total - self.at
            self._finish(tr("Interrotto."))
            return
        super().reject()

    def _finish(self, said: str = "") -> None:
        left = sum(1 for k in range(self.list.count()) if self.list.item(k).data(DONE) != "ok")
        good = self.list.count() - left
        self.stage = "retry" if left else "done"
        self.bar.hide()
        why = tr(", {0} no. Il motivo è accanto a ogni nome.").format(left) if left else "."
        self.tell(said if self.key == "merge" else tr("{0} Finito: {1} riusciti{2}").format(said, good, why).strip())
        self.cancel.setText(tr("Chiudi"))
        self.cancel.setVisible(bool(left))
        self.ok.setText(tr("Riprova {0} file").format(left) if left else tr("Chiudi"))
        self.ok.setEnabled(True)
        self.ok.setFocus()
        self.tools.hide()                       # l'elenco ormai corrisponde agli esiti
        self.extras.show()
        QTimer.singleShot(0, lambda: self.body.ensureWidgetVisible(self.state))
        self.extras.layout().itemAt(0).widget().setVisible(self.key not in self.NO_OUTPUT and good > 0)

    def _show_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.target(self.paths()[0]))))

    def summary(self) -> str:
        """Riepilogo in CSV: un file per riga con il suo esito."""
        def cell(text: str) -> str:
            return '"' + text.replace('"', '""') + '"'
        return "\ufeff" + "\r\n".join([tr("File;Esito"), *(f"{cell(p)};{cell(t)}" for p, t in self.rows)]) + "\r\n"

    def _save_summary(self) -> None:
        start = str(self.target(self.paths()[0]) / tr("Riepilogo.csv"))
        path, _ = QFileDialog.getSaveFileName(self, tr("Salva il riepilogo"), start, tr("Tabella CSV (*.csv)"))
        if path:
            try:
                atomic_write(path, self.summary().encode("utf-8"))
            except OSError as exc:
                self.error.setText(exc.strerror or str(exc))
                self.error.show()


def print_file(printer, path: str) -> None:
    """Stampa tutte le pagine di un PDF, ognuna adattata al foglio."""
    from PySide6.QtGui import QImage, QPainter
    doc = pymupdf.open(path)
    try:
        if doc.needs_pass:
            raise PdfError(tr("protetto da password"))
        if not doc.permissions & pymupdf.PDF_PERM_PRINT:
            raise PdfError(tr("chi l'ha creato non permette di stamparlo"))
        printer.setDocName(os.path.basename(path))
        painter = QPainter()
        if not painter.begin(printer):
            raise PdfError(tr("la stampante non risponde"))
        try:
            for n, page in enumerate(doc):
                if n:
                    printer.newPage()
                area = printer.pageRect(printer.Unit.DevicePixel)
                zoom = min(area.width() / page.rect.width, area.height() / page.rect.height,
                           min(printer.resolution(), 300) / 72)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
                scale = min(area.width() / pix.width, area.height() / pix.height)
                w, h = pix.width * scale, pix.height * scale
                painter.drawImage(QRectF((area.width() - w) / 2, (area.height() - h) / 2, w, h), image)
        finally:
            painter.end()
    finally:
        doc.close()


class FindDialog(_Runner):
    """Cerca le parole in tutti i PDF di una cartella."""
    ICON = ("folder-search", "read")
    openAt = Signal(str, int, str)

    def __init__(self, parent, folder: str) -> None:
        super().__init__(parent, tr("Cerca in una cartella"), tr("Guarda dentro tutti i PDF, anche nelle "
                                                                 "sottocartelle. "
                         "Le scansioni senza testo riconosciuto non si possono cercare."), tr("Cerca"), width=620)
        self.needle = self.row(tr("Parole"), QLineEdit())
        box = QHBoxLayout()
        self.folder = QLineEdit(folder)
        self.folder.setAccessibleName(tr("Cartella"))
        box.addWidget(self.folder, 1)
        box.addWidget(button(tr("Sfoglia…"), slot=self._browse))
        self.form.addRow(label(tr("Cartella")), box)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(220)
        self.list.setAccessibleName(tr("Risultati: Invio apre il documento alla pagina"))
        self.list.itemActivated.connect(self._open)
        self.list.itemClicked.connect(self._open)
        for w in (self.bar, self.state, self.list):
            self.outer.insertWidget(self.outer.count() - 1, w)
        self.cancel.setText(tr("Chiudi"))

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Cartella"), self.folder.text())
        if path:
            self.folder.setText(path)

    def _submit(self) -> None:
        if self.proc:
            self.halt()
            self._end(tr("Ricerca interrotta."))
            return
        root = Path(self.folder.text())
        self.error.hide()
        try:
            if not self.needle.text().strip():
                raise PdfError(tr("Scrivi cosa cercare."))
            if not root.is_dir():
                raise PdfError(tr("Questa cartella non esiste."))
            files = []
            for folder, dirs, names in os.walk(root):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                files += [os.path.join(folder, n) for n in sorted(names) if n.lower().endswith(".pdf")]
                if len(files) > 20_000:
                    raise PdfError(tr("Ci sono più di 20.000 PDF: scegli una cartella più piccola."))
            if not files:
                raise PdfError(tr("In questa cartella non ci sono PDF."))
        except PdfError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.list.clear()
        self.bar.setRange(0, len(files))
        self.bar.setValue(0)
        self.bar.show()
        self.ok.setText(tr("Interrompi"))
        self.tell(tr("Cerco in {0} PDF…").format(len(files)))
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        listing = Path(self.tmp.name) / "elenco.json"
        listing.write_text(json.dumps(files), encoding="utf-8")
        self.launch(["find", str(listing), self.needle.text(), str(listing)], [""],
                    lambda text: self._line(text, root), self._done)

    def _line(self, text: str, root: Path) -> None:
        if text.startswith("{"):
            hit = json.loads(text)
            if self.list.count() < 3000:
                item = QListWidgetItem(tr("{0}, pagina {1}\n{2}").format(os.path.relpath(hit["path"], root),
                                                                         hit["page"] + 1, hit["text"]))
                item.setData(ROLE, hit)
                self.list.addItem(item)
        elif "/" in text and text.split("/")[0].isdigit():
            self.bar.setValue(int(text.split("/")[0]))

    def _done(self, code: int, err: str) -> None:
        if code:
            self._end(err or tr("Ricerca non riuscita."))
            return
        info = json.loads((Path(self.tmp.name) / "info.json").read_text())
        text = tr("Pagine trovate: {0}.").format(info['count']) if info["count"] else tr("Nessun risultato.")
        if info["count"] > 3000:
            text += tr(" Mostro le prime 3000.")
        if info["failed"]:
            text += tr(" {0} file non si sono potuti leggere, di solito per la password.").format(len(info['failed']))
        self._end(text)

    def _end(self, text: str) -> None:
        self.tell(text)
        self.bar.hide()
        self.ok.setText(tr("Cerca"))
        self.tmp.cleanup()

    def _open(self, item) -> None:
        hit = item.data(ROLE)
        self.openAt.emit(hit["path"], hit["page"], self.needle.text())

