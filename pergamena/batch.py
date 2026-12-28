"""Lavori su molti file: la stessa operazione su un gruppo di documenti, e la ricerca in una cartella."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QUrl, Signal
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
)

from . import create, worker
from .dialogs import FormDialog, ProtectDialog
from .engine import PdfError, atomic_write
from .tools import OFFICE
from .widgets import button, flow, label

IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif")
ROLE = Qt.ItemDataRole.UserRole


def free_name(folder: Path, stem: str, suffix: str) -> Path:
    """Un nome che non sovrascrive niente."""
    out, n = folder / f"{stem}.{suffix}", 2
    while out.exists():
        out = folder / f"{stem} ({n}).{suffix}"
        n += 1
    return out


class _Runner(FormDialog):
    """Finestra con un elenco, un avanzamento e un processo di lavoro alla volta."""

    def __init__(self, *args, **kw) -> None:
        super().__init__(*args, **kw)
        self.proc: QProcess | None = None
        self.bar = QProgressBar()
        self.bar.setAccessibleName("Avanzamento")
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
    ICON = ("files", "convert")
    DOCUMENTS = ("docx", "xlsx", "pptx", "odt", "ods", "epub")
    JOBS = (("Convertire in Word", "docx"), ("Convertire le tabelle in Excel", "xlsx"),
            ("Convertire in PowerPoint", "pptx"), ("Convertire in LibreOffice Writer (ODT)", "odt"),
            ("Convertire le tabelle in LibreOffice Calc (ODS)", "ods"), ("Convertire in ebook EPUB", "epub"),
            ("Estrarre il testo", "txt"),
            ("Trasformare in immagini PNG", "png"), ("Creare PDF da Office, LibreOffice, foto o testo", "to_pdf"),
            ("Riconoscere il testo delle scansioni", "ocr"), ("Ridurre il peso", "compress"),
            ("Togliere i colori", "gray"), ("Convertire in PDF/A", "pdfa"), ("Proteggere con password", "lock"))

    def __init__(self, parent, langs: str) -> None:
        super().__init__(parent, "Lavora su molti file", "La stessa operazione su tutti. Gli originali non cambiano: "
                         "i risultati vanno nella cartella che scegli.", "Inizia", width=600)
        self.langs = langs
        self.job = QComboBox()
        for text, key in self.JOBS:
            self.job.addItem(text, key)
        self.row("Cosa fare", self.job)
        self.password = self.row("Password", ProtectDialog._pw())
        self.scans = QCheckBox("Leggi anche il testo delle scansioni (più lento)")
        self.form.addRow(self.scans)
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setAccessibleName("File su cui lavorare")
        self.list.setMinimumHeight(150)
        self.outer.insertWidget(self.outer.count() - 1, self.list)
        self.tools = flow(button("Aggiungi file…", icon="plus", slot=self._add),
                          button("Aggiungi una cartella…", icon="folder-open", slot=self._add_folder),
                          button("Togli", icon="trash-2", slot=self._remove))
        self.outer.insertWidget(self.outer.count() - 1, self.tools)
        self.outer.insertWidget(self.outer.count() - 1, self.bar)
        self.outer.insertWidget(self.outer.count() - 1, self.state)
        self.job.currentIndexChanged.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        key = self.job.currentData()
        self.form.setRowVisible(self.password, key == "lock")
        self.scans.setVisible(key in self.DOCUMENTS)
        wanted = self._kinds()
        for k in range(self.list.count() - 1, -1, -1):
            if not self.list.item(k).data(ROLE).lower().endswith(wanted):
                self.list.takeItem(k)

    def _kinds(self) -> tuple:
        return (*OFFICE, *IMAGES, *create.TEXT) if self.job.currentData() == "to_pdf" else (".pdf",)

    def add(self, paths: list[str]) -> None:
        have = {self.list.item(k).data(ROLE) for k in range(self.list.count())}
        for path in paths:
            if path not in have and path.lower().endswith(self._kinds()):
                item = QListWidgetItem(os.path.basename(path))
                item.setData(ROLE, path)
                item.setToolTip(path)
                self.list.addItem(item)

    def _add(self) -> None:
        kinds = " ".join(f"*{k}" for k in self._kinds())
        self.add(QFileDialog.getOpenFileNames(self, "Aggiungi file", str(Path.home()), f"Documenti ({kinds})")[0])

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Aggiungi una cartella", str(Path.home()))
        if folder:
            self.add([str(p) for p in sorted(Path(folder).iterdir()) if p.is_file()])

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def check(self) -> None:
        if not self.list.count():
            raise PdfError("Aggiungi almeno un file.")
        if self.job.currentData() == "lock" and not self.password.text():
            raise PdfError("Scrivi la password.")

    def _submit(self) -> None:
        if self.ok.text() == "Chiudi":
            self.accept()
            return
        try:
            self.check()
        except PdfError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.error.hide()
        folder = QFileDialog.getExistingDirectory(self, "Dove mettere i risultati", str(Path.home()))
        if folder:
            self.begin(folder)

    def begin(self, folder: str) -> None:
        self.folder, self.at, self.bad = Path(folder), 0, 0
        self.key, self.scan = self.job.currentData(), self.scans.isChecked()
        for w in (self.job, self.password, self.scans, self.tools, self.ok):
            w.setEnabled(False)
        self.cancel.setText("Interrompi")
        self.bar.setRange(0, self.list.count() * 100)
        self.bar.show()
        self._next()

    def _args(self, source: str, tmp: Path) -> tuple[list[str], str]:
        """Comando per il processo di lavoro e file prodotto."""
        stem, key = Path(source).stem, self.key
        out = tmp / f"out.{key if key in (*self.DOCUMENTS, 'txt') else 'pdf'}"
        langs = self.langs if self.scan else ""
        return {
            **{k: ["document", str(out), k, stem, langs, ""] for k in self.DOCUMENTS},
            "txt": ["text", str(out)],
            "png": ["images", str(tmp / "png"), stem, "150", "png", ""],
            "to_pdf": ["to_pdf", str(out)],
            "ocr": ["ocr", str(out), self.langs],
            "compress": ["compress", str(out), "150", "75"],
            "gray": ["new", str(out), "gray"],
            "pdfa": ["pdfa", str(out)],
            "lock": ["lock", str(out)],
        }[key], str(out)

    def _next(self) -> None:
        if self.at >= self.list.count():
            self._finish()
            return
        item = self.list.item(self.at)
        source = item.data(ROLE)
        self.list.setCurrentItem(item)
        self.tell(f"File {self.at + 1} di {self.list.count()}: {os.path.basename(source)}")
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        tmp = Path(self.tmp.name)
        try:
            copy = tmp / f"in{Path(source).suffix.lower()}"
            copy.write_bytes(Path(source).read_bytes())
            (tmp / "png").mkdir()
        except OSError as exc:
            self._result(item, exc.strerror or str(exc))
            return
        (job, *rest), out = self._args(source, tmp)

        def line(text: str) -> None:
            done, _, total = text.partition("/")
            if done.isdigit() and total.isdigit() and int(total):
                self.bar.setValue(self.at * 100 + 100 * int(done) // int(total))

        def end(code: int, err: str) -> None:
            if code:
                self._result(item, err.splitlines()[-1][-200:] if err else "operazione interrotta")
                return
            try:
                made = sorted((tmp / "png").iterdir()) if self.key == "png" else [Path(out)]
                for p in made:
                    stem = p.stem if self.key == "png" else Path(source).stem
                    atomic_write(free_name(self.folder, stem, p.suffix[1:]), p.read_bytes())
                self._result(item, "")
            except (OSError, PdfError) as exc:
                self._result(item, str(exc))
        self.launch([job, str(copy), *rest], ["", self.password.text() if self.key == "lock" else ""], line, end)

    def _result(self, item, error: str) -> None:
        self.tmp.cleanup()
        self.bad += bool(error)
        name = os.path.basename(item.data(ROLE))
        item.setText(f"✕ {name}: {error}" if error else f"✓ {name}")
        self.at += 1
        self.bar.setValue(self.at * 100)
        self._next()

    def _finish(self) -> None:
        good = self.at - self.bad
        why = f", {self.bad} no. Il motivo è accanto a ogni nome." if self.bad else "."
        self.tell(f"Finito: {good} riusciti{why}")
        self.cancel.hide()
        self.ok.setText("Chiudi")
        self.ok.setEnabled(True)
        self.ok.setFocus()
        self.outer.addWidget(button("Apri la cartella dei risultati", icon="folder-open",
                                    slot=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))))


class FindDialog(_Runner):
    """Cerca le parole in tutti i PDF di una cartella."""
    ICON = ("folder-search", "read")
    openAt = Signal(str, int, str)

    def __init__(self, parent, folder: str) -> None:
        super().__init__(parent, "Cerca in una cartella", "Guarda dentro tutti i PDF, anche nelle sottocartelle. "
                         "Le scansioni senza testo riconosciuto non si possono cercare.", "Cerca", width=620)
        self.needle = self.row("Parole", QLineEdit())
        box = QHBoxLayout()
        self.folder = QLineEdit(folder)
        self.folder.setAccessibleName("Cartella")
        box.addWidget(self.folder, 1)
        box.addWidget(button("Sfoglia…", slot=self._browse))
        self.form.addRow(label("Cartella"), box)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(220)
        self.list.setAccessibleName("Risultati: Invio apre il documento alla pagina")
        self.list.itemActivated.connect(self._open)
        self.list.itemClicked.connect(self._open)
        for w in (self.bar, self.state, self.list):
            self.outer.insertWidget(self.outer.count() - 1, w)
        self.cancel.setText("Chiudi")

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Cartella", self.folder.text())
        if path:
            self.folder.setText(path)

    def _submit(self) -> None:
        if self.proc:
            self.halt()
            self._end("Ricerca interrotta.")
            return
        root = Path(self.folder.text())
        self.error.hide()
        try:
            if not self.needle.text().strip():
                raise PdfError("Scrivi cosa cercare.")
            if not root.is_dir():
                raise PdfError("Questa cartella non esiste.")
            files = []
            for folder, dirs, names in os.walk(root):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                files += [os.path.join(folder, n) for n in sorted(names) if n.lower().endswith(".pdf")]
                if len(files) > 20_000:
                    raise PdfError("Ci sono più di 20.000 PDF: scegli una cartella più piccola.")
            if not files:
                raise PdfError("In questa cartella non ci sono PDF.")
        except PdfError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.list.clear()
        self.bar.setRange(0, len(files))
        self.bar.setValue(0)
        self.bar.show()
        self.ok.setText("Interrompi")
        self.tell(f"Cerco in {len(files)} PDF…")
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        listing = Path(self.tmp.name) / "elenco.json"
        listing.write_text(json.dumps(files), encoding="utf-8")
        self.launch(["find", str(listing), self.needle.text(), str(listing)], [""],
                    lambda text: self._line(text, root), self._done)

    def _line(self, text: str, root: Path) -> None:
        if text.startswith("{"):
            hit = json.loads(text)
            if self.list.count() < 3000:
                item = QListWidgetItem(f"{os.path.relpath(hit['path'], root)}, pagina {hit['page'] + 1}\n{hit['text']}")
                item.setData(ROLE, hit)
                self.list.addItem(item)
        elif "/" in text and text.split("/")[0].isdigit():
            self.bar.setValue(int(text.split("/")[0]))

    def _done(self, code: int, err: str) -> None:
        if code:
            self._end(err or "Ricerca non riuscita.")
            return
        info = json.loads((Path(self.tmp.name) / "info.json").read_text())
        text = f"Pagine trovate: {info['count']}." if info["count"] else "Nessun risultato."
        if info["count"] > 3000:
            text += " Mostro le prime 3000."
        if info["failed"]:
            text += f" {len(info['failed'])} file non si sono potuti leggere, di solito per la password."
        self._end(text)

    def _end(self, text: str) -> None:
        self.tell(text)
        self.bar.hide()
        self.ok.setText("Cerca")
        self.tmp.cleanup()

    def _open(self, item) -> None:
        hit = item.data(ROLE)
        self.openAt.emit(hit["path"], hit["page"], self.needle.text())

