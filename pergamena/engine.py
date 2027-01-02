"""Documento PDF: apertura, salvataggio, annulla/ripeti e tutte le operazioni.

Convenzione: ogni coordinata scambiata con questo modulo è nello spazio NON
ruotato della pagina, lo stesso usato da MuPDF per testo, annotazioni e campi.
La rotazione riguarda solo la vista, che converte con `to_display`/`to_model`.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import warnings
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PySide6.QtCore import QBuffer, QByteArray, QObject, Signal
from PySide6.QtGui import QImage

from .i18n import tr

log = logging.getLogger(__name__)
warnings.filterwarnings("ignore", message="Annot.rect")  # evidenziazioni: usa i limiti, va bene
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

UNDO_BUDGET = 400 * 1024 * 1024
UNDO_STEPS = 50

# colori pagina: (nero diventa, bianco diventa)
PAGE_COLORS = {
    "original": None,
    "night": (0xE4E6EB, 0x1C1E24),
    "sepia": (0x3A2C1A, 0xF7EDD8),
    "contrast": (0xFFFF00, 0x000000),
}


CALCS = {"SUM": tr("Somma"), "PRD": tr("Prodotto"), "AVG": tr("Media"), "MIN": tr("Il più piccolo"),
         "MAX": tr("Il più grande")}


# solo per come si vede: il valore resta col punto, che è quello che i calcoli di ogni lettore capiscono
COMMA = 'if (event.value !== "") event.value = String(event.value).replace(".", ",");'


def plain_number(text: str) -> str:
    """«1.234,50» e «12,5» come li capisce il calcolo di un PDF; tutto il resto resta com'è."""
    found = re.fullmatch(r"\s*([-+]?)((?:\d{1,3}(?:\.\d{3})+|\d+)),(\d+)\s*", text)
    return f"{found[1]}{found[2].replace('.', '')}.{found[3]}" if found else text


class PdfError(Exception):
    """Errore da mostrare all'utente così com'è."""


class PasswordNeeded(Exception):
    pass


@dataclass
class Snapshot:
    label: str
    data: bytes
    page: int
    encryption: dict | None
    must_rewrite: bool
    modified: bool


@dataclass
class Char:
    c: str
    rect: pymupdf.Rect
    line: int
    block: int


@dataclass
class SearchHit:
    page: int
    quads: list
    text: str = ""


@dataclass
class AnnotInfo:
    page: int
    xref: int
    kind: str
    rect: pymupdf.Rect
    text: str
    author: str
    color: tuple | None
    subject: str = ""
    date: str = ""
    state: str = ""                 # Accepted, Rejected, Completed, Cancelled oppure niente
    replies: list = field(default_factory=list)

    @property
    def name(self) -> str:
        return {"Stamp": tr("Timbro"), "Firma": tr("Firma a mano")}.get(self.subject) or ANNOT_NAMES.get(self.kind,
                                                                                                         self.kind)


ANNOT_NAMES = {
    "Highlight": tr("Evidenziazione"), "Underline": tr("Sottolineatura"), "StrikeOut": tr("Barrato"),
    "Squiggly": tr("Ondulato"), "Text": tr("Nota"), "FreeText": tr("Casella di testo"), "Ink": tr("Disegno"),
    "Square": tr("Rettangolo"), "Circle": tr("Ellisse"), "Line": tr("Linea"), "Stamp": tr("Timbro"),
    "Redact": tr("Oscuramento da applicare"), "PolyLine": tr("Linea spezzata"), "Polygon": tr("Poligono"),
    "FileAttachment": tr("Allegato"), "Caret": tr("Inserimento"),
}
DRAWN = {"Ink": "InkList", "Line": "L", "PolyLine": "Vertices", "Polygon": "Vertices"}   # forme fatte di punti
MOVABLE = {"FreeText", "Square", "Circle", "Stamp", "Text", "FileAttachment", "Redact", *DRAWN}
RESIZABLE = {"FreeText", "Square", "Circle", "Stamp", "Redact", *DRAWN}


BULLET = re.compile(r"\s*(?:[•◦▪‣·*–—-]\s|\(?\w{1,3}[.)]\s)")


def group_lines(lines: list[tuple[pymupdf.Rect, float, int, str]]) -> list[int]:
    """Riunisce in paragrafi le righe (riquadro, corpo, blocco, testo).

    Molti programmi scrivono ogni riga come blocco a sé: si uniscono quelle con
    stesso margine, stesso corpo e interlinea costante, se la precedente è piena.
    """
    ids: list[int] = []
    gap = 0.0
    for k, (box, size, block, text) in enumerate(lines):
        if k:
            pbox, psize, pblock, _ = lines[k - 1]
            step = box.y1 - pbox.y1
            first = k == 1 or ids[k - 1] != ids[k - 2]
            same = (block == pblock) or (
                abs(size - psize) < .08 * size and .8 * size < step < 1.8 * size
                and (first or abs(step - gap) < .12 * size)
                and (abs(box.x0 - pbox.x0) < .4 * size or (first and 0 < pbox.x0 - box.x0 < 4 * size))
                and pbox.width > .72 * box.width and pbox.width > 12 * size
                and not BULLET.match(text))
            ids.append(ids[-1] if same else ids[-1] + 1)
            gap = step
        else:
            ids.append(0)
    return ids


IN_MEMORY = sys.platform == "win32"


def matches(text: str, needle: str, case: bool, whole: bool) -> list[tuple[int, int]]:
    """Dove compare il testo cercato; uno spazio vale anche un a capo."""
    pattern = re.sub(r"(?:\\?\s)+", lambda _m: r"\s+", re.escape(needle.strip()))
    if whole:
        pattern = rf"(?<!\w){pattern}(?!\w)"
    return [m.span() for m in re.finditer(pattern, text, 0 if case else re.IGNORECASE)] if needle.strip() else []


def _open(path: str) -> pymupdf.Document:
    """Su Windows MuPDF terrebbe il file bloccato e non si potrebbe più salvarlo: lo si legge in memoria."""
    if path.lower().endswith(".webp"):      # MuPDF non lo conosce: lo legge Qt
        image, data = QImage(path), QByteArray()
        buffer = QBuffer(data)
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        if image.isNull() or not image.save(buffer, "PNG"):
            raise ValueError("webp")
        return pymupdf.open(stream=bytes(data), filetype="png")
    if IN_MEMORY:
        return pymupdf.open(stream=Path(path).read_bytes(), filetype=Path(path).suffix.lstrip(".") or "pdf")
    return pymupdf.open(path)


def atomic_write(path: str | os.PathLike, data: bytes) -> None:
    """Scrive su file temporaneo e poi sostituisce, conservando i permessi."""
    target = Path(path).resolve()
    fd, tmp = tempfile.mkstemp(prefix=".pergamena-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if target.exists():
            shutil.copymode(target, tmp)
        else:
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(tmp, 0o666 & ~umask)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def parse_ranges(text: str, count: int) -> list[int]:
    """"1-3, 5, 8-" diventa [0, 1, 2, 4, 7, ...]; niente vuol dire tutte. Solleva PdfError se non valido."""
    if not text.strip(" ,;"):
        return list(range(count))
    pages: list[int] = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d*)\s*-\s*(\d*)|(\d+)", part)
        if not m or part == "-":
            raise PdfError(tr("Intervallo non valido: «{0}». Esempio corretto: 1-3, 5, 8-").format(part))
        if m.group(3):
            first = last = int(m.group(3))
        else:
            first, last = int(m.group(1) or 1), int(m.group(2) or count)
        if first < 1 or last > count or first > last:
            raise PdfError(tr("«{0}» è fuori dal documento, che ha {1} pagine.").format(part, count))
        pages.extend(range(first - 1, last))
    return pages


class PdfDoc(QObject):
    pagesChanged = Signal(object)      # insieme di indici, oppure None = struttura cambiata
    stateChanged = Signal()            # modificato / annulla / titolo

    def __init__(self) -> None:
        super().__init__()
        self.doc: pymupdf.Document | None = None
        self.path: str | None = None
        self.title_hint = ""
        self.password = ""
        self.modified = False
        self.converted = False
        self.repaired = False
        self.must_rewrite = False       # dopo un oscuramento mai salvare in coda
        self.encryption: dict | None = None  # protezione da applicare al salvataggio
        self.signed = False
        self._undo: list[Snapshot] = []
        self._redo: list[Snapshot] = []
        self._chars: dict[int, list[Char]] = {}
        self._depth = 0

    # ------------------------------------------------------------ apertura
    @classmethod
    def open(cls, path: str, password: str = "") -> PdfDoc:
        self = cls()
        real = str(Path(path).resolve())
        if not os.path.isfile(real):
            raise PdfError(tr("Il file non esiste più o non è raggiungibile:\n{0}").format(path))
        if os.path.getsize(real) == 0:
            raise PdfError(tr("Il file è vuoto (0 byte)."))
        try:
            doc = _open(real)
        except Exception as exc:
            log.warning("apertura fallita: %s", exc)
            raise PdfError(tr("Il file è danneggiato oppure non è un formato supportato.")) from exc
        if doc.needs_pass and not doc.authenticate(password):
            doc.close()
            raise PasswordNeeded
        self.title_hint = os.path.basename(path)
        if doc.is_pdf:
            self.repaired = bool(doc.is_repaired)
            self.path = real
            self.password = password
        else:
            try:
                data = doc.convert_to_pdf()
            except Exception as exc:
                raise PdfError(tr("Non riesco a convertire questo file in PDF.")) from exc
            doc = pymupdf.open("pdf", data)
            self.title_hint = Path(path).stem + ".pdf"
            self.converted = self.modified = True
        if doc.page_count == 0:
            raise PdfError(tr("Il documento non contiene pagine leggibili."))
        self._set(doc)
        return self

    @classmethod
    def from_bytes(cls, data: bytes, title: str, modified: bool = True, password: str = "") -> PdfDoc:
        self = cls()
        self.title_hint = title
        self.modified = modified
        doc = pymupdf.open("pdf", data)
        if doc.needs_pass:
            if not doc.authenticate(password or ""):
                raise PdfError(tr("La password non apre questo documento."))
            self.password = password
        self._set(doc)
        return self

    def _set(self, doc: pymupdf.Document) -> None:
        old, self.doc = self.doc, doc
        self._chars.clear()
        self.signed = bool(self._signature_fields())
        if old is not None and old is not doc:
            old.close()

    def close(self) -> None:
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        self._undo.clear()
        self._redo.clear()

    @property
    def count(self) -> int:
        return self.doc.page_count if self.doc else 0

    @property
    def title(self) -> str:
        return os.path.basename(self.path) if self.path else self.title_hint

    def page(self, i: int) -> pymupdf.Page:
        return self.doc[i]

    def size(self, i: int) -> tuple[float, float]:
        r = self.doc[i].rect
        return r.width, r.height

    def allowed(self, flag: int) -> bool:
        return bool(self.doc.permissions & flag)

    def require(self, flag: int, what: str) -> None:
        if not self.allowed(flag):
            raise PdfError(tr("La protezione di questo documento non consente di {0}. Serve la password del "
                              "proprietario.").format(what))

    # ------------------------------------------------------------ annulla
    def _dump(self) -> bytes:
        return self.doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP)

    def snapshot(self, label: str, page: int) -> Snapshot:
        return Snapshot(label, self._dump(), page, self.encryption, self.must_rewrite, self.modified)

    def rollback(self, snap: Snapshot) -> None:
        doc = pymupdf.open("pdf", snap.data)
        if doc.needs_pass:
            doc.authenticate(self.password)
        self.encryption, self.must_rewrite = snap.encryption, snap.must_rewrite
        self.modified = snap.modified
        self._set(doc)

    @contextlib.contextmanager
    def edit(self, label: str, pages: Iterable[int] | None, at: int | None = None,
             need: int = pymupdf.PDF_PERM_MODIFY) -> Iterator[None]:
        """Raggruppa una modifica annullabile. Se fallisce, il documento torna com'era."""
        if self._depth:
            yield
            return
        self.require(need, "modificarlo")
        pages = None if pages is None else set(pages)
        snap = self.snapshot(label, at if at is not None else min(pages) if pages else 0)
        self._depth += 1
        try:
            yield
        except BaseException:
            self.rollback(snap)
            self.pagesChanged.emit(None)
            raise
        finally:
            self._depth -= 1
        self._undo.append(snap)
        self._redo.clear()
        while len(self._undo) > UNDO_STEPS or (
                len(self._undo) > 1 and sum(len(s.data) for s in self._undo) > UNDO_BUDGET):
            self._undo.pop(0)
        self._touched(pages)

    def _touched(self, pages: set[int] | None) -> None:
        self.modified = True
        if pages is None:
            self._chars.clear()
        else:
            for p in pages:
                self._chars.pop(p, None)
        self.pagesChanged.emit(pages)
        self.stateChanged.emit()

    def undo_label(self) -> str:
        return self._undo[-1].label if self._undo else ""

    def redo_label(self) -> str:
        return self._redo[-1].label if self._redo else ""

    def _swap(self, src: list[Snapshot], dst: list[Snapshot]) -> int | None:
        if not src:
            return None
        snap = src.pop()
        dst.append(self.snapshot(snap.label, snap.page))
        self.rollback(snap)
        self.pagesChanged.emit(None)
        self.stateChanged.emit()
        return min(snap.page, self.count - 1)

    def undo(self) -> int | None:
        return self._swap(self._undo, self._redo)

    def redo(self) -> int | None:
        return self._swap(self._redo, self._undo)

    # ------------------------------------------------------------ salvataggio
    def can_append(self) -> bool:
        """Vero se si può salvare in coda, senza riscrivere i byte già firmati."""
        return bool(self.path and not self.must_rewrite and self.encryption is None
                    and self.doc.can_save_incrementally())

    def breaks_signature(self) -> bool:
        return self.signed and not self.can_append()

    def export_bytes(self, *, garbage: int = 2) -> bytes:
        kw: dict = {"garbage": garbage, "deflate": 1}
        if self.encryption is None:
            kw["encryption"] = pymupdf.PDF_ENCRYPT_KEEP
        elif not self.encryption:
            kw["encryption"] = pymupdf.PDF_ENCRYPT_NONE
        else:
            kw.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, **self.encryption)
        return self.doc.tobytes(**kw)

    def _appended(self) -> bytes:
        """Il file originale, byte per byte, seguito dalle sole modifiche."""
        m = pymupdf.mupdf
        options = m.PdfWriteOptions()
        options.do_incremental = 1
        buffer = m.FzBuffer(1024)
        out = m.FzOutput(buffer)
        m.pdf_write_document(m.pdf_document_from_fz_document(self.doc.this), out, options)
        out.fz_close_output()
        return m.fz_buffer_extract_copy(buffer)

    def save(self, path: str | None = None) -> None:
        target = str(Path(path).resolve()) if path else self.path
        if not target:
            raise PdfError(tr("Scegli prima dove salvare il documento."))
        try:
            if target == self.path and self.signed and self.can_append():
                atomic_write(target, self._appended())
            else:
                atomic_write(target, self.export_bytes())
        except OSError as exc:
            raise PdfError(tr("Non riesco a salvare in:\n{0}\n{1}. "
                              "Controlla permessi e spazio libero.").format(target, exc.strerror or exc)) from exc
        except PdfError:
            raise
        except Exception as exc:
            log.exception("salvataggio fallito")
            raise PdfError(tr("Salvataggio non riuscito: {0}").format(exc)) from exc
        password = self.password
        if self.encryption is not None:
            password = self.encryption.get("owner_pw", "") if self.encryption else ""
        doc = _open(target)
        if doc.needs_pass:
            doc.authenticate(password)
        # gli stati di annulla precedenti a un oscuramento contengono i dati
        # rimossi: restano solo in memoria e spariscono qui
        if self.must_rewrite or self.encryption is not None:
            self._undo.clear()
            self._redo.clear()
        self.path, self.password = target, password
        self.encryption, self.must_rewrite = None, False
        self.modified = self.converted = False
        self._set(doc)
        for snap in (*self._undo, *self._redo):
            snap.modified = True
        self.stateChanged.emit()

    # ------------------------------------------------------------ lettura
    def to_model(self, i: int, x: float, y: float) -> pymupdf.Point:
        return pymupdf.Point(x, y) * self.doc[i].derotation_matrix

    def to_display(self, i: int, rect) -> pymupdf.Rect:
        return pymupdf.Rect(rect) * self.doc[i].rotation_matrix

    def render(self, i: int, scale: float, clip: pymupdf.Rect | None = None,
               colors: str = "original") -> QImage:
        """Disegna una pagina; `clip` è in coordinate mostrate a schermo."""
        try:
            pix = self.doc[i].get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False)
        except Exception:
            log.exception("disegno pagina %d fallito", i + 1)
            w, h = self.size(i)
            img = QImage(max(1, int(w * scale)), max(1, int(h * scale)), QImage.Format.Format_RGB888)
            img.fill(0xFFFFFFFF)
            return img
        tint = PAGE_COLORS.get(colors)
        if tint:
            pix.tint_with(*tint)
        return QImage(pix.samples, pix.width, pix.height, pix.stride,
                      QImage.Format.Format_RGB888).copy()

    def chars(self, i: int) -> list[Char]:
        if i not in self._chars:
            out: list[Char] = []
            flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
            try:
                blocks = self.doc[i].get_text("rawdict", flags=flags)["blocks"]
            except Exception:
                log.exception("testo pagina %d illeggibile", i + 1)
                blocks = []
            lines = [(b, ln) for b, block in enumerate(blocks) for ln in block.get("lines", ()) if ln["spans"]]
            groups = group_lines([(pymupdf.Rect(ln["bbox"]), ln["spans"][0]["size"], b,
                                   "".join(c["c"] for c in ln["spans"][0]["chars"][:8])) for b, ln in lines])
            for n, ((_, line), group) in enumerate(zip(lines, groups, strict=True)):
                for span in line["spans"]:
                    for ch in span["chars"]:
                        out.append(Char(ch["c"], pymupdf.Rect(ch["bbox"]), n, group))
            if len(self._chars) > 40:
                self._chars.pop(next(iter(self._chars)))
            self._chars[i] = out
        return self._chars[i]

    @staticmethod
    def chars_text(chars: list[Char]) -> str:
        out, prev = [], None
        for ch in chars:
            if prev is not None and ch.line != prev.line:
                out.append("\n")
            out.append(ch.c)
            prev = ch
        return "".join(out)

    @staticmethod
    def line_rects(chars: list[Char]) -> list[pymupdf.Rect]:
        rects: dict[int, pymupdf.Rect] = {}
        for ch in chars:
            if ch.line in rects:
                rects[ch.line] |= ch.rect
            else:
                rects[ch.line] = pymupdf.Rect(ch.rect)
        return [r for r in rects.values() if r.width > 0 and r.height > 0]

    def reading_text(self, i: int) -> list[tuple[str, list[pymupdf.Rect]]]:
        """Paragrafi in ordine di lettura, con i rettangoli delle loro righe."""
        out = []
        by_block: dict[int, list[Char]] = {}
        for ch in self.chars(i):
            by_block.setdefault(ch.block, []).append(ch)
        for chars in by_block.values():
            lines = [ln.strip() for ln in self.chars_text(chars).split("\n")]
            text = ""
            for ln in lines:
                if not ln:
                    continue
                if text.endswith("-") and len(text) > 1 and text[-2].isalpha() and ln[0].islower():
                    text = text[:-1] + ln
                else:
                    text = f"{text} {ln}" if text else ln
            if text:
                out.append((text, self.line_rects(chars)))
        return out

    def has_text(self, i: int) -> bool:
        return any(not ch.c.isspace() for ch in self.chars(i))

    def search(self, i: int, needle: str, *, case: bool = False, fuzzy: bool = False,
               whole: bool = False) -> list[SearchHit]:
        page = self.doc[i]
        if fuzzy:
            found = page.search_for_fuzzy(needle, max_edits=max(1, len(needle) // 5))
            return [SearchHit(i, list(f["quads"]), f["text"]) for f in found]
        if case or whole:
            return self._search_exact(i, needle, case, whole)
        quads = page.search_for(needle, quads=True)
        context = self.chars(i) if quads else []
        return [SearchHit(i, [q], self._context(context, q.rect)) for q in quads]

    def _search_exact(self, i: int, needle: str, case: bool, whole: bool) -> list[SearchHit]:
        chars = self.chars(i)
        hits = []
        for start, end in matches("".join(c.c for c in chars), needle, case, whole):
            part = chars[start:end]
            rects = self.line_rects(part)
            if rects:
                hits.append(SearchHit(i, [r.quad for r in rects], self._context(chars, rects[0])))
        return hits

    @staticmethod
    def _context(chars: list[Char], rect: pymupdf.Rect) -> str:
        mid = (rect.tl + rect.br) / 2
        line = next((c.line for c in chars if c.rect.y0 <= mid.y <= c.rect.y1
                     and c.rect.x0 <= mid.x <= c.rect.x1), None)
        if line is None:
            return ""
        same = [c for c in chars if c.line == line]
        first = next((k for k, c in enumerate(same) if c.rect.x1 > rect.x0), 0)
        start = max(0, first - 25)
        text = "".join(c.c for c in same[start:first + 60]).strip()
        return ("…" if start else "") + text

    def links(self, i: int) -> list[dict]:
        """Collegamenti; il rettangolo «from» è già nello spazio mostrato."""
        try:
            return self.doc[i].get_links()
        except Exception:
            log.exception("collegamenti illeggibili")
            return []

    # ------------------------------------------------------------ annotazioni
    def annots(self, i: int) -> list[AnnotInfo]:
        out: list[AnnotInfo] = []
        answers = []
        page = self.doc[i]
        for a in page.annots() or ():
            kind = a.type[1]
            if kind in ("Popup", "Link", "Widget"):
                continue
            info, colors = a.info, a.colors
            color = colors.get("stroke") or colors.get("fill")
            item = AnnotInfo(i, a.xref, kind, pymupdf.Rect(a.rect), info.get("content", ""), info.get("title", ""),
                             tuple(color) if color else None, info.get("subject", ""),
                             info.get("modDate") or info.get("creationDate") or "")
            if a.irt_xref and self.doc.xref_get_key(a.xref, "RT")[1] != "/Group":
                answers.append((a.irt_xref, item))
            else:
                out.append(item)
        self._thread(out, answers)
        return out

    def _thread(self, out: list[AnnotInfo], answers: list) -> None:
        """Mette risposte e stati sotto il commento a cui si riferiscono, anche se sono risposte a risposte."""
        parent = {item.xref: to for to, item in answers}
        by_xref = {a.xref: a for a in out}
        for to, item in sorted(answers, key=lambda v: v[1].date):
            for _ in range(20):
                if to in by_xref or to not in parent:
                    break
                to = parent[to]
            root = by_xref.get(to)
            if root is None:
                out.append(item)
            elif self.doc.xref_get_key(item.xref, "StateModel")[1] == "Review":
                state = self.doc.xref_get_key(item.xref, "State")[1]
                root.state = "" if state == "None" else state
            elif self.doc.xref_get_key(item.xref, "State")[0] == "null":
                root.replies.append(item)

    def annot_at(self, i: int, p: pymupdf.Point) -> AnnotInfo | None:
        best = None
        for a in self.annots(i):
            r = a.rect + (-3, -3, 3, 3)
            if p in r and (best is None or r.get_area() <= best.rect.get_area()):
                best = a
        return best

    def _finish(self, page, annot, text: str = "", author: str = "", opacity: float = 1.0, **kw) -> int:
        annot.set_info(content=text, title=author)
        if opacity < 1:
            annot.set_opacity(opacity)
        annot.update(**kw)
        return annot.xref

    def add_markup(self, i: int, kind: str, rects: list, color: tuple, author: str = "",
                   text: str = "") -> int:
        labels = {"highlight": tr("Evidenzia"), "underline": tr("Sottolinea"),
                  "strikeout": tr("Barra il testo"), "squiggly": tr("Sottolineatura ondulata")}
        with self.edit(labels[kind], {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            page = self.doc[i]
            annot = getattr(page, f"add_{kind}_annot")([pymupdf.Rect(r).quad for r in rects])
            annot.set_colors(stroke=color)
            return self._finish(page, annot, text, author)

    def add_shape(self, i: int, kind: str, a: tuple, b: tuple, color: tuple, width: float = 2,
                  author: str = "") -> int:
        with self.edit(tr("Aggiungi forma"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            page = self.doc[i]
            if kind in ("line", "arrow"):
                annot = page.add_line_annot(a, b)
                if kind == "arrow":
                    annot.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_OPEN_ARROW)
            else:
                rect = pymupdf.Rect(a, b).normalize()
                annot = (page.add_circle_annot if kind == "circle" else page.add_rect_annot)(rect)
            annot.set_colors(stroke=color)
            annot.set_border(width=width)
            return self._finish(page, annot, "", author)

    def add_ink(self, i: int, strokes: list[list[tuple]], color: tuple, width: float = 2,
                author: str = "") -> int:
        with self.edit(tr("Disegno a mano"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            page = self.doc[i]
            annot = page.add_ink_annot(strokes)
            annot.set_colors(stroke=color)
            annot.set_border(width=width)
            return self._finish(page, annot, "", author)

    def add_note(self, i: int, p: tuple, text: str, color: tuple, author: str = "") -> int:
        with self.edit(tr("Aggiungi nota"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            page = self.doc[i]
            annot = page.add_text_annot(p, text, icon="Note")
            annot.set_colors(stroke=color)
            return self._finish(page, annot, text, author)

    def add_freetext(self, i: int, rect, text: str, color: tuple, size: float = 12,
                     author: str = "") -> int:
        with self.edit(tr("Aggiungi casella di testo"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            page = self.doc[i]
            annot = page.add_freetext_annot(pymupdf.Rect(rect), text, fontsize=size,
                                            text_color=color, rotate=page.rotation)
            annot.set_info(content=text, title=author)
            return annot.xref

    def add_stamp(self, i: int, rect, text: str, color: tuple, author: str = "") -> int:
        """Timbro con testo libero: una casella di testo con bordo, in grassetto."""
        with self.edit(tr("Aggiungi timbro"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            page = self.doc[i]
            r = pymupdf.Rect(rect)
            font = pymupdf.Font("hebo")
            horizontal = page.rotation % 180 == 0
            width, height = (r.width, r.height) if horizontal else (r.height, r.width)
            size = max(5, min(height * .62, (width - 10) / max(font.text_length(text, 1), .1)))
            # la casella aderisce al testo, così il timbro resta centrato nell'area
            slack = max(0, (height - size * 1.5) / 2)
            r += (0, slack, 0, -slack) if horizontal else (slack, 0, -slack, 0)
            annot = page.add_freetext_annot(r, text, fontsize=size, fontname="hebo",
                                            text_color=color, border_width=2,
                                            align=pymupdf.TEXT_ALIGN_CENTER, rotate=page.rotation)
            annot.set_info(content=text, title=author, subject="Stamp")
            return annot.xref

    def _annot(self, i: int, xref: int):
        page = self.doc[i]
        annot = page.load_annot(xref)
        if annot is None:
            raise PdfError(tr("Questa annotazione non esiste più."))
        return page, annot

    def delete_annot(self, i: int, xref: int) -> None:
        with self.edit(tr("Elimina annotazione"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            page, annot = self._annot(i, xref)
            page.delete_annot(annot)

    def set_annot_text(self, i: int, xref: int, text: str) -> None:
        with self.edit(tr("Modifica commento"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            _page, annot = self._annot(i, xref)
            annot.set_info(content=text)
            annot.update()

    def set_annot_color(self, i: int, xref: int, color: tuple) -> None:
        with self.edit(tr("Cambia colore"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            _page, annot = self._annot(i, xref)
            if annot.type[1] == "FreeText":
                annot.update(text_color=color)
            else:
                annot.set_colors(stroke=color)
                annot.update()
                self._relabel(i, xref)

    def _relabel(self, i: int, xref: int) -> None:
        from . import marks
        if marks.is_measure(self, xref):
            marks.refresh_measure(self, i, xref)

    def set_annot_rect(self, i: int, xref: int, rect) -> None:
        with self.edit(tr("Sposta annotazione"), {i}, need=pymupdf.PDF_PERM_ANNOTATE):
            _page, annot = self._annot(i, xref)
            if annot.type[1] not in MOVABLE:
                raise PdfError(tr("Questo tipo di annotazione resta legato al testo: "
                               "eliminala e ricreala nel punto giusto."))
            key = DRAWN.get(annot.type[1])
            if key:
                self._place_drawing(_page, annot, key, pymupdf.Rect(rect))
                self._relabel(i, xref)
                return
            annot.set_rect(pymupdf.Rect(rect))
            if annot.info.get("subject") != "Firma":        # il suo aspetto è disegnato da noi
                annot.update()

    def _place_drawing(self, page, annot, key: str, rect: pymupdf.Rect) -> None:
        """Linee e disegni non hanno un riquadro da spostare: si spostano i loro punti."""
        to_pdf = ~page.transformation_matrix
        old, new = (pymupdf.Rect(annot.rect) * to_pdf).normalize(), (rect * to_pdf).normalize()
        sx = new.width / old.width if old.width > 1 and abs(new.width - old.width) > .01 else 1
        sy = new.height / old.height if old.height > 1 and abs(new.height - old.height) > .01 else 1
        n = 0

        def moved(m) -> str:
            nonlocal n
            v, n = float(m[0]), n + 1
            return f"{new.x0 + (v - old.x0) * sx:.3f}" if n % 2 else f"{new.y0 + (v - old.y0) * sy:.3f}"
        text = re.sub(r"-?\d*\.?\d+", moved, self.doc.xref_get_key(annot.xref, key)[1])
        self.doc.xref_set_key(annot.xref, key, text)
        annot.update()

    # ------------------------------------------------------------ oscuramento
    def add_redaction(self, i: int, rects: list) -> None:
        with self.edit(tr("Segna da oscurare"), {i}):
            page = self.doc[i]
            for r in rects:
                page.add_redact_annot(pymupdf.Rect(r), fill=(0, 0, 0))

    def redaction_count(self) -> int:
        return sum(1 for i in range(self.count) for a in self.annots(i) if a.kind == "Redact")

    def apply_redactions(self, scrub: bool = True) -> int:
        """Rimuove davvero testo, immagini e grafica sotto i riquadri neri."""
        pages = {i for i in range(self.count) if any(a.kind == "Redact" for a in self.annots(i))}
        if not pages:
            raise PdfError(tr("Non c'è ancora nulla da oscurare: segna prima le zone."))
        total = self.redaction_count()
        with self.edit(tr("Applica oscuramento"), None, at=min(pages)):
            for i in pages:
                page = self.doc[i]
                areas = [pymupdf.Rect(a.rect) for a in page.annots() if a.type[1] == "Redact"]
                # commenti e campi sopra la zona possono ripetere il dato nascosto
                for a in list(page.annots()):
                    if a.type[1] != "Redact" and any(pymupdf.Rect(a.rect).intersects(r) for r in areas):
                        page.delete_annot(a)
                for w in list(page.widgets()):
                    if any(pymupdf.Rect(w.rect).intersects(r) for r in areas):
                        page.delete_widget(w)
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                                      graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                                      text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            if scrub:
                self.doc.set_metadata({})
                self.doc.del_xml_metadata()
            self.must_rewrite = True
        return total

    def scrub(self) -> None:
        with self.edit(tr("Rimuovi dati nascosti"), None):
            self.doc.scrub(attached_files=True, embedded_files=True, hidden_text=False,
                           javascript=True, metadata=True, redactions=False, remove_links=False,
                           reset_fields=False, reset_responses=True, thumbnails=True,
                           xml_metadata=True)
            self.must_rewrite = True

    # ------------------------------------------------------------ pagine
    def rotate(self, pages: list[int], by: int) -> None:
        with self.edit(tr("Ruota pagine"), None, at=min(pages)):
            for i in pages:
                self.doc[i].set_rotation((self.doc[i].rotation + by) % 360)

    def delete_pages(self, pages: list[int]) -> None:
        if len(set(pages)) >= self.count:
            raise PdfError(tr("Un PDF deve avere almeno una pagina: non posso eliminarle tutte."))
        with self.edit(tr("Elimina pagine"), None, at=min(pages)):
            self.doc.delete_pages(sorted(set(pages)))

    def move_pages(self, pages: list[int], dest: int) -> int:
        """Sposta le pagine prima dell'indice `dest`; restituisce la nuova posizione."""
        chosen = sorted(set(pages))
        rest = [i for i in range(self.count) if i not in chosen]
        at = sum(1 for i in rest if i < dest)
        order = rest[:at] + chosen + rest[at:]
        if order == list(range(self.count)):
            return at
        with self.edit(tr("Sposta pagine"), None, at=at):
            # move_page conserva segnalibri e collegamenti, select() no
            current = list(range(self.count))
            for target, original in enumerate(order):
                pos = current.index(original)
                if pos != target:
                    self.doc.move_page(pos, target)
                    current.insert(target, current.pop(pos))
        return at

    def duplicate_pages(self, pages: list[int]) -> None:
        with self.edit(tr("Duplica pagine"), None, at=min(pages)):
            for i in sorted(set(pages), reverse=True):
                self.doc.fullcopy_page(i, i + 1 if i + 1 < self.count else -1)

    def insert_blank(self, at: int, like: int) -> None:
        w, h = self.size(like)
        with self.edit(tr("Inserisci pagina vuota"), None, at=at):
            self.doc.new_page(pno=at if at < self.count else -1, width=w, height=h)

    def insert_files(self, paths: list[str], at: int) -> int:
        added = 0
        with self.edit(tr("Inserisci da file"), None, at=at):
            for path in paths:
                src = PdfDoc.open(path)
                try:
                    where = at + added
                    self.doc.insert_pdf(src.doc, start_at=where if where < self.count else -1)
                    added += src.count
                finally:
                    src.close()
        return added

    def extract(self, pages: list[int]) -> bytes:
        self.require(pymupdf.PDF_PERM_COPY, tr("estrarre pagine"))
        out = pymupdf.open()
        try:
            start = 0
            while start < len(pages):
                end = start
                while end + 1 < len(pages) and pages[end + 1] == pages[end] + 1:
                    end += 1
                out.insert_pdf(self.doc, from_page=pages[start], to_page=pages[end])
                start = end + 1
            return out.tobytes(garbage=2, deflate=1)
        finally:
            out.close()

    def split(self, folder: str, parts: list[tuple[list[int], str]]) -> list[str]:
        """Un file per ogni parte: pagine e, se c'è, un nome."""
        stem, digits, written = Path(self.title).stem, len(str(self.count)), []
        for n, (pages, title) in enumerate(parts):
            clean = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title).split())[:80].rstrip(" .")
            if clean:
                name = f"{stem}_{n + 1:0{len(str(len(parts)))}d} {clean}"
            else:
                name = f"{stem}_{pages[0] + 1:0{digits}d}"
                if len(pages) > 1:
                    name += f"-{pages[-1] + 1:0{digits}d}"
            target, k = Path(folder) / f"{name}.pdf", 2
            while target.exists():
                target = Path(folder) / f"{name} ({k}).pdf"
                k += 1
            atomic_write(target, self.extract(pages))
            written.append(str(target))
        return written

    def parts_every(self, every: int) -> list[tuple[list[int], str]]:
        return [(list(range(a, min(a + every, self.count))), "") for a in range(0, self.count, every)]

    def parts_bookmarks(self) -> list[tuple[list[int], str]]:
        starts: dict[int, str] = {}
        for level, title, page in self.toc():
            if level == 1 and page >= 0:
                starts.setdefault(page, title)
        if not starts:
            raise PdfError(tr("I segnalibri di questo documento non portano a nessuna pagina."))
        starts.setdefault(0, tr("Inizio"))
        order = sorted(starts)
        return [(list(range(a, b)), starts[a]) for a, b in zip(order, [*order[1:], self.count], strict=True)]

    def is_blank(self, i: int) -> bool:
        """Pagina senza segni: tollera la polvere delle scansioni."""
        if self.has_text(i):
            return False
        pix = self.doc[i].get_pixmap(dpi=36, colorspace=pymupdf.csGRAY)
        light = sum(v > 200 for v in pix.samples)
        return light > .997 * len(pix.samples)

    def parts_blank(self) -> list[tuple[list[int], str]]:
        out: list[list[int]] = [[]]
        for i in range(self.count):
            if self.is_blank(i):
                out.append([])
            else:
                out[-1].append(i)
        parts = [(p, "") for p in out if p]
        if len(parts) < 2:
            raise PdfError(tr("Non ci sono pagine vuote che separano i documenti."))
        return parts

    def parts_size(self, limit: int) -> list[tuple[list[int], str]]:
        """Il maggior numero di pagine che sta sotto `limit` byte. Una pagina sola troppo pesante resta sola."""
        parts, first = [], 0
        while first < self.count:
            low, high = 1, self.count - first
            while low < high:
                middle = (low + high + 1) // 2
                if len(self.extract(list(range(first, first + middle)))) <= limit:
                    low = middle
                else:
                    high = middle - 1
            parts.append((list(range(first, first + low)), ""))
            first += low
        return parts

    def crop(self, pages: list[int], margins: tuple[float, float, float, float]) -> None:
        """Ritaglia i margini (sinistra, alto, destra, basso) in punti, come si vedono."""
        left, top, right, bottom = margins
        with self.edit(tr("Ritaglia margini"), None, at=min(pages)):
            for i in pages:
                page = self.doc[i]
                r = page.rect
                shown = pymupdf.Rect(left, top, r.width - right, r.height - bottom)
                if shown.width < 20 or shown.height < 20:
                    raise PdfError(tr("Con questi margini la pagina {0} sparirebbe.").format(i + 1))
                inner = shown * page.derotation_matrix
                origin = page.cropbox.tl
                box = pymupdf.Rect(inner) + (origin.x, origin.y, origin.x, origin.y)
                page.set_cropbox(box & page.mediabox if page.mediabox.y0 == 0 else box)

    def stamp_pages(self, pages: list[int], template: str, *, watermark: bool, size: float,
                    color: tuple, opacity: float = 1.0, place: str = "bc", first: int | None = None) -> None:
        """Filigrana in diagonale, oppure testo in alto o in basso (t/b) a sinistra, al centro o a destra (l/c/r).

        «first» è il numero scritto sulla prima delle pagine scelte; None usa quello vero.
        """
        with self.edit(tr("Filigrana") if watermark else tr("Numeri di pagina"), None, at=min(pages)):
            font = pymupdf.Font("hebo" if watermark else "helv")
            for k, i in enumerate(sorted(pages)):
                n, tot = (i + 1, self.count) if first is None else (first + k, first + len(pages) - 1)
                text = template.replace("{n}", str(n)).replace("{tot}", str(tot))
                page = self.doc[i]
                rotation = page.rotation
                shown_w, shown_h = page.rect.width, page.rect.height
                back = pymupdf.Matrix(page.derotation_matrix)
                page.set_rotation(0)
                writer = pymupdf.TextWriter(page.rect)
                length = font.text_length(text, size)
                if watermark:
                    mid = pymupdf.Point(shown_w / 2, shown_h / 2) * back
                    writer.append((mid.x - length / 2, mid.y + size * .35), text, font, size)
                    turn = pymupdf.Matrix(45 + rotation)
                else:
                    x = {"l": 28 + length / 2, "c": shown_w / 2, "r": shown_w - 28 - length / 2}[place[1]]
                    mid = pymupdf.Point(x, shown_h - 24 if place[0] == "b" else 18 + size * .75) * back
                    writer.append((mid.x - length / 2, mid.y), text, font, size)
                    turn = pymupdf.Matrix(rotation)
                writer.write_text(page, color=color, opacity=opacity, morph=(mid, turn))
                page.set_rotation(rotation)

    # ------------------------------------------------------------ segnalibri, proprietà
    def toc(self) -> list[tuple[int, str, int]]:
        return [(lv, title or tr("Senza titolo"), page - 1) for lv, title, page, *_ in self.doc.get_toc()]

    def add_bookmark(self, title: str, page: int) -> None:
        with self.edit(tr("Aggiungi segnalibro"), None, at=page):
            toc = self.doc.get_toc(simple=False)
            pos = next((k for k, e in enumerate(toc) if e[0] == 1 and e[2] > page + 1), len(toc))
            toc.insert(pos, [1, title, page + 1])
            self.doc.set_toc(toc)

    @staticmethod
    def _branch(toc: list, index: int) -> int:
        """Primo segnalibro dopo `index` e tutti i suoi figli."""
        end = index + 1
        while end < len(toc) and toc[end][0] > toc[index][0]:
            end += 1
        return end

    def delete_bookmark(self, index: int) -> None:
        with self.edit(tr("Elimina segnalibro"), None):
            toc = self.doc.get_toc(simple=False)
            del toc[index:self._branch(toc, index)]
            self.doc.set_toc(toc)

    def edit_bookmark(self, index: int, *, title: str = "", page: int | None = None) -> None:
        with self.edit(tr("Modifica segnalibro"), None, at=page):
            toc = self.doc.get_toc(simple=False)
            if title:
                toc[index][1] = title
            if page is not None:
                toc[index] = [*toc[index][:2], page + 1]
            self.doc.set_toc(toc)

    def move_bookmark(self, index: int, step: int) -> int:
        """Scambia il segnalibro, figli compresi, col vicino dello stesso livello. Restituisce il nuovo indice."""
        toc = self.doc.get_toc(simple=False)
        end, level = self._branch(toc, index), toc[index][0]
        if step < 0:
            at = next((k for k in range(index - 1, -1, -1) if toc[k][0] <= level), -1)
            if at < 0 or toc[at][0] < level:
                return index
        else:
            if end >= len(toc) or toc[end][0] < level:
                return index
            at = index + self._branch(toc, end) - end
        with self.edit(tr("Sposta segnalibro"), None):
            part = toc[index:end]
            del toc[index:end]
            toc[at:at] = part
            self.doc.set_toc(toc)
        return at

    def nest_bookmark(self, index: int, by: int) -> bool:
        """`by` 1 lo mette sotto il precedente, -1 lo riporta fuori di un livello."""
        toc = self.doc.get_toc(simple=False)
        level = toc[index][0]
        if by > 0 and (index == 0 or toc[index - 1][0] < level) or by < 0 and level == 1:
            return False
        with self.edit(tr("Sposta segnalibro"), None):
            for k in range(index, self._branch(toc, index)):
                toc[k][0] += by
            self.doc.set_toc(toc)
        return True

    def replace_bookmarks(self, toc: list) -> None:
        with self.edit(tr("Crea segnalibri dai titoli"), None):
            self.doc.set_toc(toc)

    def metadata(self) -> dict:
        return dict(self.doc.metadata or {})

    def set_metadata(self, data: dict, language: str = "") -> None:
        with self.edit(tr("Modifica proprietà"), None):
            keep = {k: v for k, v in self.metadata().items() if k not in ("format", "encryption") and v}
            keep.update(data)
            self.doc.set_metadata(keep)
            if language:
                self.doc.xref_set_key(self.doc.pdf_catalog(), "Lang", pymupdf.get_pdf_str(language))

    def language(self) -> str:
        kind, value = self.doc.xref_get_key(self.doc.pdf_catalog(), "Lang")
        return value if kind == "string" else ""

    def is_tagged(self) -> bool:
        cat = self.doc.pdf_catalog()
        return (self.doc.xref_get_key(cat, "StructTreeRoot")[0] != "null"
                and "true" in self.doc.xref_get_key(cat, "MarkInfo")[1])

    def attachments(self) -> list[dict]:
        return [dict(self.doc.embfile_info(k), index=k) for k in range(self.doc.embfile_count())]

    def attachment_data(self, index: int) -> bytes:
        return self.doc.embfile_get(index)

    def add_attachment(self, path: str) -> None:
        data = Path(path).read_bytes()
        name = os.path.basename(path)
        if name in self.doc.embfile_names():
            raise PdfError(tr("C'è già un allegato chiamato «{0}».").format(name))
        with self.edit(tr("Aggiungi allegato"), None):
            self.doc.embfile_add(name, data, filename=name, ufilename=name)

    def delete_attachment(self, index: int) -> None:
        with self.edit(tr("Elimina allegato"), None):
            self.doc.embfile_del(self.doc.embfile_names()[index])

    def protect(self, user_pw: str, owner_pw: str, permissions: int) -> None:
        with self.edit(tr("Imposta protezione"), set()):
            self.encryption = {"user_pw": user_pw, "owner_pw": owner_pw, "permissions": permissions}

    def unprotect(self) -> None:
        self.require(pymupdf.PDF_PERM_MODIFY, tr("togliere la protezione"))
        with self.edit(tr("Rimuovi protezione"), set()):
            self.encryption = {}

    # ------------------------------------------------------------ moduli
    def _signature_fields(self) -> list[str]:
        """Nomi dei campi firma già firmati (hanno un valore /V)."""
        out = []
        doc = self.doc
        if not doc.is_pdf or doc.get_sigflags() < 1:
            return out
        for i in range(doc.page_count):
            for w in doc[i].widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
                if doc.xref_get_key(w.xref, "V")[0] != "null":
                    out.append(w.field_name or "")
        return out

    def widget_at(self, i: int, p: pymupdf.Point):
        page = self.doc[i]
        for w in page.widgets():
            if p in w.rect:
                w._keep = page
                return w
        return None

    def widgets(self, i: int) -> list:
        page = self.doc[i]
        out = list(page.widgets())
        for w in out:
            w._keep = page
        return out

    def is_xfa(self) -> bool:
        kind, value = self.doc.xref_get_key(self.doc.pdf_catalog(), "AcroForm/XFA")
        return kind not in ("null", "") and value != "null"

    def set_field(self, i: int, xref: int, value) -> None:
        need = pymupdf.PDF_PERM_FORM
        if not self.allowed(need) and self.allowed(pymupdf.PDF_PERM_ANNOTATE):
            need = pymupdf.PDF_PERM_ANNOTATE
        with self.edit(tr("Compila modulo"), range(self.count), at=i, need=need):
            widget = next((w for w in self.widgets(i) if w.xref == xref), None)
            if widget is None:
                raise PdfError(tr("Questo campo non esiste più."))
            if isinstance(value, str) and self._is_number(widget):
                value = plain_number(value)
            widget.field_value = value
            widget.update()
            self._recalculate(self._owner(xref))

    # ---- calcoli: gli stessi che Acrobat chiama «semplici», scritti come li scrive lui
    def _owner(self, xref: int) -> int:
        """Il campo vero: nome, valore e azioni stanno lì, e a volte è il genitore del riquadro."""
        for _ in range(8):
            if self.doc.xref_get_key(xref, "T")[0] != "null":
                break
            kind, value = self.doc.xref_get_key(xref, "Parent")
            if kind != "xref":
                break
            xref = int(value.split()[0])
        return xref

    def _script(self, xref: int, which: str) -> str:
        kind, value = self.doc.xref_get_key(xref, f"AA/{which}/JS")
        if kind == "xref":
            try:
                return self.doc.xref_stream(int(value.split()[0])).decode("latin-1")
            except Exception:
                return ""
        return value if kind == "string" else ""

    def _order(self) -> list[int]:
        kind, value = self.doc.xref_get_key(self.doc.pdf_catalog(), "AcroForm/CO")
        return [int(x) for x in re.findall(r"(\d+) 0 R", value)] if kind == "array" else []

    def _recalculate(self, also: int = 0) -> None:
        """Rifà i calcoli e ridisegna i campi calcolati, col loro formato.

        `recalculate_form` di PyMuPDF si ferma quando il campo e il suo riquadro sono due oggetti diversi."""
        order = set(self._order())
        if not order:
            return
        m, doc = pymupdf.mupdf, self.doc
        try:
            pdf = m.pdf_document_from_fz_document(doc.this)
            m.pdf_enable_js(pdf)
            if not m.pdf_js_supported(pdf):
                return
            m.pdf_calculate_form(pdf)
            for page in doc:
                widget = m.pdf_first_widget(m.pdf_page_from_fz_page(page.this))
                while widget.m_internal:
                    own = self._owner(m.pdf_to_num(m.pdf_annot_obj(widget)))
                    if own in order or own == also and self._script(own, "F"):
                        m.pdf_dirty_annot(widget)
                        m.pdf_update_annot(widget)
                    widget = m.pdf_next_widget(widget)
            pdf.m_internal.resynth_required = 0
        except Exception:
            log.info("ricalcolo del modulo non riuscito", exc_info=True)

    def calculation(self, xref: int) -> tuple[str, list[str], int] | None:
        """(operazione, campi, decimali) se il calcolo è di quelli semplici; None se non c'è o è scritto a mano."""
        own = self._owner(xref)
        found = re.fullmatch(r'\s*AFSimple_Calculate\("(\w+)",\s*new Array\s*\((.*)\)\);?\s*',
                             self._script(own, "C"), re.S)
        if not found or found[1] not in CALCS:
            return None
        digits = re.match(r"\s*AFNumber_Format\((\d+)", self._script(own, "F"))
        return found[1], re.findall(r'"((?:[^"\\]|\\.)*)"', found[2]), int(digits[1]) if digits else 2

    def has_script(self, xref: int) -> bool:
        return bool(self._script(self._owner(xref), "C"))

    def _is_number(self, widget) -> bool:
        """Chi entra in un calcolo o ha un formato numerico: lì «12,5» va letto come numero."""
        own = self._owner(widget.xref)
        if "AFNumber" in self._script(own, "F") or "AFNumber" in self._script(own, "K"):
            return True
        quoted = json.dumps(widget.field_name or "", ensure_ascii=False)
        return any(quoted in self._script(x, "C") for x in self._order())

    def typed(self, widget) -> str:
        """Il valore come lo si scrive: nei campi numerici con la virgola."""
        text = str(widget.field_value or "")
        if re.fullmatch(r"[-+]?\d+\.\d+", text) and self._is_number(widget):
            return text.replace(".", ",")
        return text

    def set_calculation(self, i: int, xref: int, op: str | None, names: list[str], digits: int = 2) -> None:
        if op is not None and op not in CALCS:
            raise PdfError(tr("Operazione non prevista."))
        if op and not names:
            raise PdfError(tr("Scegli almeno un campo da cui prendere i numeri."))
        with self.edit(tr("Calcolo del campo"), range(self.count), at=i, need=pymupdf.PDF_PERM_MODIFY):
            widget = next((w for w in self.widgets(i) if w.xref == xref), None)
            if widget is None:
                raise PdfError(tr("Questo campo non esiste più."))
            if op and widget.field_name in names:
                raise PdfError(tr("Un campo non può calcolarsi da sé stesso."))
            own, doc = self._owner(xref), self.doc
            order = [x for x in self._order() if x != own]
            kind, flags = doc.xref_get_key(own, "Ff")
            flags = int(flags) if kind == "int" else 0
            if op:
                def js(text: str) -> str:
                    return "<</S/JavaScript/JS" + pymupdf.get_pdf_str(text) + ">>"
                # 3 = virgola per i decimali e nessun separatore delle migliaia, come si scrive in Italia
                style = f'({int(digits)}, 3, 0, 0, "", true);'
                listed = ", ".join(json.dumps(n, ensure_ascii=False) for n in names)
                doc.xref_set_key(own, "AA", "<</C" + js(f'AFSimple_Calculate("{op}", new Array({listed}));')
                                 + "/F" + js("AFNumber_Format" + style)
                                 + "/K" + js("AFNumber_Keystroke" + style) + ">>")
                doc.xref_set_key(own, "Ff", str(flags | pymupdf.PDF_FIELD_IS_READ_ONLY))
                order.append(own)
                for k in range(self.count):
                    for other in self.widgets(k):
                        source = self._owner(other.xref)
                        if other.field_name in names and doc.xref_get_key(source, "AA")[0] == "null":
                            doc.xref_set_key(source, "AA", "<</F" + js(COMMA) + ">>")
            else:
                doc.xref_set_key(own, "AA", "null")
                doc.xref_set_key(own, "Ff", str(flags & ~pymupdf.PDF_FIELD_IS_READ_ONLY))
            if doc.xref_get_key(doc.pdf_catalog(), "AcroForm")[0] != "null":
                doc.xref_set_key(doc.pdf_catalog(), "AcroForm/CO",
                                 "[" + " ".join(f"{x} 0 R" for x in order) + "]" if order else "null")
            self._recalculate()

    def add_field(self, i: int, kind: str, rect, name: str, choices: list[str] | None = None) -> None:
        self.add_fields([(i, kind, rect, name)], tr("Aggiungi campo"), choices)

    def add_fields(self, fields: list[tuple], label: str, choices: list[str] | None = None) -> None:
        """Campi nuovi come (pagina, tipo, riquadro, nome): i nomi doppi ricevono un numero."""
        used = {w.field_name for k in range(self.count) for w in self.doc[k].widgets()}
        with self.edit(label, {f[0] for f in fields}):
            for field_ in fields:
                self._put_field(*field_, used, choices)

    def _put_field(self, i: int, kind: str, rect, name: str, used: set, choices: list[str] | None) -> None:
        page = self.doc[i]
        base, n = name, 2
        while name in used:
            name = f"{base}_{n}"
            n += 1
        used.add(name)
        w = pymupdf.Widget()
        w.field_name = w.field_label = name
        w.rect = pymupdf.Rect(rect).normalize()
        w.border_color, w.border_width = (.45, .48, .55), 1
        w.text_fontsize = 0 if kind != "text" else max(8, min(14, w.rect.height * .6))
        if kind == "check":
            w.field_type, w.field_value = pymupdf.PDF_WIDGET_TYPE_CHECKBOX, False
        elif kind == "combo":
            w.field_type = pymupdf.PDF_WIDGET_TYPE_COMBOBOX
            w.choice_values = choices or [tr("Opzione 1")]
            w.field_value = w.choice_values[0]
            w.text_fontsize = max(8, min(14, w.rect.height * .6))
        else:
            w.field_type, w.field_value = pymupdf.PDF_WIDGET_TYPE_TEXT, ""
            if w.rect.height > 40:
                w.field_flags = pymupdf.PDF_TX_FIELD_IS_MULTILINE
                w.text_fontsize = 11
        page.add_widget(w)

    def delete_field(self, i: int, xref: int) -> None:
        with self.edit(tr("Elimina campo"), {i}):
            page = self.doc[i]
            for w in page.widgets():
                if w.xref == xref:
                    page.delete_widget(w)
                    return

    def flatten(self) -> None:
        """Rende definitivi moduli e annotazioni: diventano parte della pagina."""
        with self.edit(tr("Appiattisci"), None):
            if self.redaction_count():
                raise PdfError(tr("Ci sono zone da oscurare non ancora applicate: "
                               "applicale o eliminale prima di appiattire."))
            self.doc.bake()

    def overlay(self, path: str, pages: list[int], *, under: bool, repeat: bool) -> None:
        """Sovrappone (o mette sotto) le pagine di un altro PDF, come una carta intestata."""
        other = PdfDoc.open(path)
        try:
            other.doc.bake()
            for p in other.doc:
                if p.rotation:
                    p.remove_rotation()
            with self.edit(tr("Sovrapponi PDF"), None, at=min(pages)):
                for k, i in enumerate(sorted(pages)):
                    n = min(k, other.count - 1) if repeat else k
                    if n >= other.count:
                        break
                    page = self.doc[i]
                    turn, shown = page.rotation, pymupdf.Rect(page.rect)
                    box = (shown * page.derotation_matrix).normalize()
                    page.set_rotation(0)
                    page.show_pdf_page(box, other.doc, n, overlay=not under, rotate=turn)
                    page.set_rotation(turn)
        finally:
            other.close()

    # ------------------------------------------------------------ esportazione
    def text(self) -> str:
        self.require(pymupdf.PDF_PERM_COPY, tr("copiare il testo"))
        parts = []
        for i in range(self.count):
            parts.append("\n\n".join(t for t, _ in self.reading_text(i)))
        return "\n\n\f".join(parts)

    def accessibility_report(self) -> list[tuple[str, str, str]]:
        """Controlli essenziali: (esito ok/warn/bad, titolo, spiegazione)."""
        out = []
        tagged = self.is_tagged()
        out.append(("ok", tr("Struttura"), tr("Il documento contiene i tag di struttura.")) if tagged else
                   ("bad", tr("Struttura"), tr("Mancano i tag: gli screen reader non distinguono titoli, "
                    "elenchi e tabelle. Vanno creati dal programma che ha generato il PDF.")))
        lang = self.language()
        out.append(("ok", tr("Lingua"), tr("Lingua dichiarata: {0}.").format(lang)) if lang else
                   ("bad", tr("Lingua"), tr("Lingua non dichiarata: la sintesi vocale può usare la pronuncia "
                    "sbagliata. Impostala in Proprietà.")))
        title = (self.metadata().get("title") or "").strip()
        out.append(("ok", tr("Titolo"), tr("Titolo: {0}.").format(title)) if title else
                   ("warn", tr("Titolo"), tr("Manca il titolo: verrà letto il nome del file. "
                    "Impostalo in Proprietà.")))
        scans = [i + 1 for i in range(self.count) if not self.has_text(i) and self.doc[i].get_images()]
        out.append(("ok", tr("Testo leggibile"), tr("Nessuna pagina è una semplice immagine.")) if not scans else
                   ("bad", tr("Testo leggibile"), tr("{0} pagine sono solo immagini (la prima è la {1}). Usa Riconosci "
                                                     "testo (OCR).").format(len(scans), scans[0])))
        if self.count > 9:
            out.append(("ok", tr("Segnalibri"), tr("Ci sono i segnalibri per orientarsi."))
                       if self.doc.get_toc() else
                       ("warn", tr("Segnalibri"), tr("Documento lungo senza segnalibri.")))
        unnamed = sum(1 for i in range(self.count) for w in self.widgets(i) if not w.field_label)
        if unnamed:
            out.append(("warn", tr("Campi dei moduli"),
                        tr("{0} campi non hanno una descrizione per gli screen reader.").format(unnamed)))
        return out


def merge_files(paths: list[str]) -> bytes:
    out = pymupdf.open()
    try:
        toc = []
        for path in paths:
            try:
                src = PdfDoc.open(path)
            except PasswordNeeded as exc:
                raise PdfError(tr("«{0}» è protetto da password: aprilo e "
                                  "togli la protezione prima di unirlo.").format(os.path.basename(path))) from exc
            try:
                src.require(pymupdf.PDF_PERM_ASSEMBLE, tr("unirlo ad altri"))
                start = out.page_count
                out.insert_pdf(src.doc)
                toc.append([1, Path(path).stem, start + 1])
                toc += [[lv + 1, title, page + start + 1] for lv, title, page in src.toc() if page >= 0]
            finally:
                src.close()
        out.set_toc(toc)
        return out.tobytes(garbage=2, deflate=1)
    finally:
        out.close()
