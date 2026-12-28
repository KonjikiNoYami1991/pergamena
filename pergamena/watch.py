"""Cartella sorvegliata: ogni PDF che ci arriva viene alleggerito, e la copia va in una sottocartella.

È spenta finché non la accendi, si vede sempre quando è accesa e non tocca mai gli originali.
Lavora solo mentre Pergamena è aperta.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QWidget

from . import worker
from .compress import presets
from .dialogs import FormDialog
from .engine import PdfError
from .squeeze import human
from .widgets import button, label

OUT = "Alleggeriti"


class Watcher(QObject):
    """Guarda la cartella ogni pochi secondi e comprime un file alla volta."""
    changed = Signal()                  # accesa, spenta o cartella cambiata
    made = Signal(str, int, int)        # nome, peso prima, peso dopo
    failed = Signal(str, str)           # nome, motivo

    def __init__(self, settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.sizes: dict[str, int] = {}
        self.bad: set[tuple[str, int]] = set()      # file che non si lasciano comprimere: non si riprovano
        self.proc: QProcess | None = None
        self.count = 0
        self.timer = QTimer(self, interval=4000, timeout=self.scan)
        if self.active:
            self.timer.start()

    @property
    def folder(self) -> str:
        return self.settings.get("watch_folder")

    @property
    def active(self) -> bool:
        return bool(self.settings.get("watch_on")) and os.path.isdir(self.folder)

    def start(self, folder: str, preset: str) -> None:
        if not os.path.isdir(folder):
            raise PdfError("Questa cartella non esiste.")
        self.settings.set("watch_folder", folder)
        self.settings.set("watch_preset", preset)
        self.settings.set("watch_on", True)
        self.sizes.clear()
        self.bad.clear()
        self.timer.start()
        self.changed.emit()

    def stop(self) -> None:
        self.settings.set("watch_on", False)
        self.timer.stop()
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.waitForFinished(3000)
            proc.deleteLater()
        self.changed.emit()

    def waiting(self) -> list[Path]:
        """I PDF della cartella che non hanno ancora la loro copia leggera e hanno finito di arrivare."""
        root = Path(self.folder)
        ready = []
        try:
            files = sorted(p for p in root.iterdir() if p.suffix.lower() == ".pdf" and p.is_file()
                           and not p.name.startswith((".", "~")))
        except OSError:
            return []
        for p in files:
            try:
                size = p.stat().st_size
            except OSError:
                continue
            steady = self.sizes.get(str(p)) == size and size > 0
            self.sizes[str(p)] = size
            if steady and not (root / OUT / p.name).exists() and (str(p), size) not in self.bad:
                ready.append(p)
        return ready

    def scan(self) -> None:
        if self.proc or not self.active:
            if not self.active and self.timer.isActive():       # la cartella è sparita: mi fermo e lo dico
                self.stop()
            return
        ready = self.waiting()
        if not ready:
            return
        source = ready[0]
        recipe = dict(presets(self.settings)).get(self.settings.get("watch_preset")) or presets(self.settings)[0][1]
        tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        out, listing = Path(tmp.name) / "out.pdf", Path(tmp.name) / "ricetta.json"
        listing.write_text(json.dumps(recipe.to_dict()), encoding="utf-8")
        size = source.stat().st_size
        cmd, proc = worker.command("squeeze", str(source), str(out), str(listing)), QProcess(self)
        self.proc = proc

        def end(code: int, status) -> None:
            if self.proc is not proc:
                tmp.cleanup()
                return
            self.proc = None
            err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
            proc.deleteLater()
            try:
                if code or status != QProcess.ExitStatus.NormalExit:
                    raise PdfError(err.splitlines()[-1][-160:] if err else "non riesco a leggerlo")
                said = json.loads(Path(f"{out}.json").read_text(encoding="utf-8"))
                target = Path(self.folder) / OUT / source.name
                target.parent.mkdir(exist_ok=True)
                if target.exists():                             # nel frattempo è comparso: non lo sovrascrivo
                    return
                part = target.with_name(f".{target.name}.parte")
                shutil.copyfile(out if said["smaller"] else source, part)
                os.replace(part, target)
                self.count += 1
                self.made.emit(source.name, size, said["after"])
            except (PdfError, OSError, ValueError, KeyError) as exc:
                self.bad.add((str(source), size))
                self.failed.emit(source.name, str(exc))
            finally:
                tmp.cleanup()
        proc.finished.connect(end)
        proc.start(cmd[0], cmd[1:])
        proc.write(b"\n")
        proc.closeWriteChannel()


class WatchDialog(FormDialog):
    ICON = ("eye", "convert")

    def __init__(self, parent, watcher: Watcher) -> None:
        super().__init__(parent, "Cartella sorvegliata", "Ogni PDF che metti in questa cartella viene alleggerito da "
                         f"solo. La copia leggera va nella sottocartella «{OUT}» con lo stesso nome; l'originale resta "
                         "dov'è e non viene toccato. Funziona solo mentre Pergamena è aperta, e finché è accesa lo "
                         "vedi nella barra in basso.", "Applica", width=560)
        self.watcher = watcher
        self.on = QCheckBox("Sorveglia questa cartella")
        self.on.setChecked(watcher.active)
        self.form.addRow(self.on)
        line = QWidget()
        box = QHBoxLayout(line)
        box.setContentsMargins(0, 0, 0, 0)
        self.folder = QLineEdit(watcher.folder)
        self.folder.setAccessibleName("Cartella da sorvegliare")
        box.addWidget(self.folder, 1)
        box.addWidget(button("Sfoglia…", slot=self._browse))
        self.form.addRow(label("Cartella"), line)
        self.preset = QComboBox()
        for name, recipe in presets(watcher.settings):
            self.preset.addItem(name)
            self.preset.setItemData(self.preset.count() - 1, recipe.words(), 3)       # 3 = suggerimento
        self.preset.setCurrentIndex(max(0, self.preset.findText(watcher.settings.get("watch_preset"))))
        self.row("Preset", self.preset, "Sono gli stessi di «Riduci il peso»: lì li puoi cambiare o crearne di nuovi")
        self.note("I PDF già presenti nella cartella vengono alleggeriti anche loro. Se una copia non verrebbe più "
                  "leggera, nella sottocartella finisce una copia identica all'originale.")
        if watcher.count:
            self.note(f"Da quando è accesa: {watcher.count} file alleggeriti.")

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Cartella da sorvegliare", self.folder.text() or str(Path.home()))
        if path:
            self.folder.setText(path)
            self.on.setChecked(True)

    def check(self) -> None:
        if self.on.isChecked() and not os.path.isdir(self.folder.text().strip()):
            raise PdfError("Scegli una cartella che esiste.")

    def apply(self) -> None:
        if self.on.isChecked():
            self.watcher.start(self.folder.text().strip(), self.preset.currentText())
        else:
            self.watcher.stop()


def summary(name: str, before: int, after: int) -> str:
    if after >= before * .99:
        return f"Cartella sorvegliata: «{name}» era già leggero, ne ho fatto una copia identica."
    return f"Cartella sorvegliata: «{name}» da {human(before)} a {human(after)}."
