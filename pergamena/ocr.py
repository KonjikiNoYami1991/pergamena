"""OCR con Tesseract: aggiunge un livello di testo invisibile alle scansioni."""
from __future__ import annotations

import logging
import shutil
import subprocess

import pymupdf
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from .engine import PdfDoc, PdfError
from .paths import child_env, run

log = logging.getLogger(__name__)
DPI = 300


def available() -> bool:
    return shutil.which("tesseract") is not None


def languages() -> list[str]:
    if not available():
        return []
    try:
        res = run(["tesseract", "--list-langs"], timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    names = (res.stdout or res.stderr).decode(errors="replace").splitlines()[1:]
    return [n.strip() for n in names if n.strip() and n.strip() != "osd"]


def install_hint() -> str:
    return ("Il riconoscimento del testo usa Tesseract, che non è installato.\n\n"
            "Debian/Ubuntu:  sudo apt install tesseract-ocr tesseract-ocr-ita\n"
            "Fedora:  sudo dnf install tesseract tesseract-langpack-ita\n"
            "Arch:  sudo pacman -S tesseract tesseract-data-ita tesseract-data-eng")


class _Signals(QObject):
    done = Signal(int, bytes, str)


class _Job(QRunnable):
    def __init__(self, job: OcrJob, index: int, png: bytes) -> None:
        super().__init__()
        self.job, self.index, self.png = job, index, png

    def run(self) -> None:
        if self.job.cancelled:
            self.job.signals.done.emit(self.index, b"", "")
            return
        cmd = ["tesseract", "stdin", "stdout", "-l", self.job.langs, "--dpi", str(DPI),
               "-c", "textonly_pdf=1", "pdf"]
        env = child_env()
        env["OMP_THREAD_LIMIT"] = "1"   # una pagina per processo rende di più
        try:
            res = subprocess.run(cmd, input=self.png, capture_output=True, timeout=300,
                                 env=env, check=False)
            err = "" if res.returncode == 0 else res.stderr.decode(errors="replace")[-300:]
            self.job.signals.done.emit(self.index, res.stdout if not err else b"", err)
        except (OSError, subprocess.SubprocessError) as exc:
            self.job.signals.done.emit(self.index, b"", str(exc))


class OcrJob(QObject):
    """Una lettura OCR di più pagine, senza bloccare la finestra."""
    progress = Signal(int, int)
    finished = Signal(int, str)     # pagine riconosciute, errore

    def __init__(self, pdf: PdfDoc, pages: list[int], langs: str, parent=None) -> None:
        super().__init__(parent)
        self.pdf, self.pages, self.langs = pdf, list(pages), langs
        self.results: dict[int, bytes] = {}
        self.cancelled = False
        self.error = ""
        self._queue = list(pages)
        self._running = self._completed = 0
        self.signals = _Signals(self)
        self.signals.done.connect(self._done)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, min(4, QThreadPool.globalInstance().maxThreadCount())))

    def start(self) -> None:
        pdf = self.pdf
        pdf.require(pymupdf.PDF_PERM_MODIFY, "modificarlo")
        self._feed()

    def _feed(self) -> None:
        # le pagine si disegnano poche alla volta: a 300 dpi pesano parecchio
        while self._queue and self._running < self.pool.maxThreadCount() and not self.cancelled:
            i = self._queue.pop(0)
            pix = self.pdf.page(i).get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False)
            self._running += 1
            self.pool.start(_Job(self, i, pix.tobytes("png")))
        if not self._running:
            self._finish()

    def _done(self, i: int, data: bytes, err: str) -> None:
        self._running -= 1
        self._completed += 1
        if data:
            self.results[i] = data
        elif err and not self.error:
            self.error = err
            log.warning("OCR pagina %d: %s", i + 1, err)
        self.progress.emit(self._completed, len(self.pages))
        self._feed()

    def cancel(self) -> None:
        self.cancelled = True

    def _finish(self) -> None:
        if self.cancelled or not self.results:
            self.finished.emit(0, "" if self.cancelled else self.error)
            return
        try:
            apply(self.pdf, self.results)
        except Exception as exc:
            log.exception("OCR non applicato")
            self.finished.emit(0, str(exc))
            return
        self.finished.emit(len(self.results), self.error)


def apply(pdf: PdfDoc, results: dict[int, bytes]) -> None:
    if max(results) >= pdf.count:
        raise PdfError("Il documento è cambiato durante il riconoscimento: riprova.")
    with pdf.edit("Riconosci testo (OCR)", None, at=min(results)):
        for i, data in results.items():
            page = pdf.page(i)
            layer = pymupdf.open("pdf", data)
            rotation = page.rotation
            area = pymupdf.Rect(0, 0, page.rect.width, page.rect.height) * page.derotation_matrix
            page.set_rotation(0)
            page.show_pdf_page(area, layer, 0, rotate=rotation, keep_proportion=False)
            page.set_rotation(rotation)
            layer.close()
