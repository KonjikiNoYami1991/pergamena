"""Strumenti che producono un documento nuovo: impaginazione, grigi, PDF/A, confronto, raddrizzamento.

Ogni funzione riceve un documento PyMuPDF già aperto e non lo cambia.
"""
from __future__ import annotations

import difflib
import json
import re
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from . import paths
from .engine import PdfError
from .i18n import tr

MM = 72 / 25.4
PAPERS = ("a5", "a4", "a3", "a2", "letter", "legal")
OFFICE = (".doc", ".docx", ".docm", ".dot", ".dotx", ".rtf", ".wps", ".wpd", ".pages",
          ".xls", ".xlsx", ".xlsm", ".xlsb", ".xlt", ".xltx", ".csv", ".tsv", ".numbers",
          ".ppt", ".pptx", ".pptm", ".pot", ".potx", ".pps", ".ppsx", ".key", ".pub", ".vsd", ".vsdx",
          ".odt", ".ott", ".fodt", ".odm", ".ods", ".ots", ".fods", ".odp", ".otp", ".fodp", ".odg", ".otg", ".fodg",
          ".odf", ".sxw", ".sxc", ".sxi", ".sxd")
Progress = Callable[[int, int], None]


def quiet(_done: int, _total: int) -> None:
    pass


def clone(doc: pymupdf.Document) -> pymupdf.Document:
    return pymupdf.open("pdf", doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE))


def flat(doc: pymupdf.Document) -> pymupdf.Document:
    """Copia con commenti e moduli disegnati nella pagina e senza rotazioni."""
    out = clone(doc)
    out.bake()
    for page in out:
        if page.rotation:
            page.remove_rotation()
    return out


# ------------------------------------------------------------ impaginazione
def _paper(name: str, landscape: bool) -> tuple[float, float]:
    w, h = pymupdf.paper_size(name)
    return (h, w) if landscape else (w, h)


def _fit(w: float, h: float, box_w: float, box_h: float) -> float:
    return min(box_w / w, box_h / h)


def _put(page: pymupdf.Page, rect: pymupdf.Rect, src: pymupdf.Document, i: int, border: bool) -> None:
    size = src[i].rect
    k = _fit(size.width, size.height, rect.width, rect.height)
    w, h = size.width * k, size.height * k
    x, y = rect.x0 + (rect.width - w) / 2, rect.y0 + (rect.height - h) / 2
    box = pymupdf.Rect(x, y, x + w, y + h)
    page.show_pdf_page(box, src, i)
    if border:
        page.draw_rect(box, color=(.6, .6, .6), width=.5)


def per_sheet(doc: pymupdf.Document, count: int, paper: str, border: bool) -> pymupdf.Document:
    """2, 4, 6 o 9 pagine su ogni foglio, con l'orientamento che le lascia più grandi."""
    src, out = flat(doc), pymupdf.open()
    size, margin, gap = src[0].rect, 8 * MM, 4 * MM
    options = []
    for cols, rows in {2: ((2, 1), (1, 2)), 4: ((2, 2),), 6: ((3, 2), (2, 3)), 9: ((3, 3),)}[count]:
        for landscape in (False, True):
            w, h = _paper(paper, landscape)
            cw, ch = (w - 2 * margin - (cols - 1) * gap) / cols, (h - 2 * margin - (rows - 1) * gap) / rows
            options.append((_fit(size.width, size.height, cw, ch), cols, w, h, cw, ch))
    _, cols, w, h, cw, ch = max(options)
    for start in range(0, len(src), count):
        page = out.new_page(width=w, height=h)
        for k in range(min(count, len(src) - start)):
            x, y = margin + k % cols * (cw + gap), margin + k // cols * (ch + gap)
            _put(page, pymupdf.Rect(x, y, x + cw, y + ch), src, start + k, border)
    return out


def booklet_order(count: int) -> list[tuple[int, int]]:
    """Coppie (sinistra, destra) per ogni facciata; gli indici oltre la fine sono pagine bianche."""
    total = (count + 3) // 4 * 4
    out = []
    for s in range(total // 4):
        out += [(total - 1 - 2 * s, 2 * s), (2 * s + 1, total - 2 - 2 * s)]
    return out


def booklet(doc: pymupdf.Document, paper: str) -> pymupdf.Document:
    src, out = flat(doc), pymupdf.open()
    w, h = _paper(paper, True)
    margin = 6 * MM
    for pair in booklet_order(len(src)):
        page = out.new_page(width=w, height=h)
        for side, i in enumerate(pair):
            if i < len(src):
                x = side * w / 2
                _put(page, pymupdf.Rect(x + margin, margin, x + w / 2 - margin, h - margin), src, i, False)
    return out


def poster(doc: pymupdf.Document, across: int, paper: str) -> pymupdf.Document:
    """Ogni pagina su across × across fogli, con 10 mm ripetuti per incollarli."""
    src, out = flat(doc), pymupdf.open()
    margin, lap = 8 * MM, 10 * MM
    for i, original in enumerate(src):
        size = original.rect
        w, h = _paper(paper, size.width > size.height)
        uw, uh = w - 2 * margin, h - 2 * margin
        k = _fit(size.width, size.height, across * uw - (across - 1) * lap, across * uh - (across - 1) * lap)
        for row in range(across):
            for col in range(across):
                page = out.new_page(width=w, height=h)
                clip = pymupdf.Rect(col * (uw - lap), row * (uh - lap), col * (uw - lap) + uw, row * (uh - lap) + uh)
                clip = clip / k & pymupdf.Rect(0, 0, size.width, size.height)
                if clip.is_empty or clip.width < 1 or clip.height < 1:
                    continue
                target = pymupdf.Rect(margin, margin, margin + clip.width * k, margin + clip.height * k)
                page.show_pdf_page(target, src, i, clip=clip)
                page.insert_text((margin, h - 3 * MM), tr("Pagina {0}: riga {1}, colonna {2}").format(i + 1, row + 1,
                                                                                                      col + 1),
                                 fontsize=6, color=(.4, .4, .4))
    return out


def halves(doc: pymupdf.Document) -> pymupdf.Document:
    """Separa le pagine doppie (più larghe che alte), come nelle scansioni dei libri."""
    src, out = flat(doc), pymupdf.open()
    if not any(p.rect.width > p.rect.height for p in src):
        raise PdfError(tr("Non ci sono pagine doppie: divido solo quelle più larghe che alte."))
    for i, page in enumerate(src):
        r = page.rect
        wide = r.width > r.height
        parts = [(0, r.width / 2), (r.width / 2, r.width)] if wide else [(0, r.width)]
        for x0, x1 in parts:
            new = out.new_page(width=x1 - x0, height=r.height)
            new.show_pdf_page(new.rect, src, i, clip=pymupdf.Rect(x0, 0, x1, r.height))
    return out


def resize(doc: pymupdf.Document, paper: str) -> pymupdf.Document:
    src, out = flat(doc), pymupdf.open()
    for i, page in enumerate(src):
        w, h = _paper(paper, page.rect.width > page.rect.height)
        _put(out.new_page(width=w, height=h), pymupdf.Rect(0, 0, w, h), src, i, False)
    out.set_toc(doc.get_toc())
    return out


LAYOUTS = (
    ("2up", tr("2 pagine per foglio")), ("4up", tr("4 pagine per foglio")), ("6up", tr("6 pagine per foglio")),
    ("9up", tr("9 pagine per foglio")), ("booklet", tr("Opuscolo da piegare a metà")),
    ("poster2", tr("Poster su 2 × 2 fogli")), ("poster3", tr("Poster su 3 × 3 fogli")),
    ("halves", tr("Dividi a metà le pagine doppie")), ("resize", tr("Cambia formato della carta")))


def layout(doc: pymupdf.Document, kind: str, paper: str, border: bool) -> pymupdf.Document:
    if kind.endswith("up"):
        return per_sheet(doc, int(kind[0]), paper, border)
    if kind == "booklet":
        return booklet(doc, paper)
    if kind.startswith("poster"):
        return poster(doc, int(kind[-1]), paper)
    return halves(doc) if kind == "halves" else resize(doc, paper)


# ------------------------------------------------------------ colori e immagini
def gray(doc: pymupdf.Document, progress: Progress = quiet) -> pymupdf.Document:
    """Scala di grigi vera: testo e disegni restano vettoriali."""
    out = clone(doc)
    for i, page in enumerate(out):
        page.recolor(1)
        progress(i + 1, len(out))
    return out


def raster(doc: pymupdf.Document, dpi: int, progress: Progress = quiet) -> pymupdf.Document:
    """Ogni pagina diventa una fotografia: niente testo da copiare o modificare."""
    out = pymupdf.open()
    for i, page in enumerate(doc):
        r = page.rect
        data = page.get_pixmap(dpi=dpi, alpha=False).tobytes("jpg", jpg_quality=88)
        out.new_page(width=r.width, height=r.height).insert_image(pymupdf.Rect(0, 0, r.width, r.height), stream=data)
        progress(i + 1, len(doc))
    return out


def save_images(doc: pymupdf.Document, folder: Path, stem: str, progress: Progress = quiet) -> int:
    """Estrae le immagini nel formato originale quando si può, una volta sola ciascuna."""
    seen, n = set(), 0
    for i, page in enumerate(doc):
        for xref, mask, w, h, *_ in page.get_images(full=True):
            if xref in seen or min(w, h) < 16:
                continue
            seen.add(xref)
            info = doc.extract_image(xref)
            data, ext = info["image"], info["ext"]
            if mask or ext not in ("png", "jpeg", "jpg"):
                pix = pymupdf.Pixmap(doc, xref)
                if pix.colorspace is None or pix.colorspace.n > 3:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                if mask:
                    alpha = pymupdf.Pixmap(doc, mask)
                    if (alpha.width, alpha.height) == (pix.width, pix.height):
                        pix = pymupdf.Pixmap(pymupdf.Pixmap(pix, 0) if pix.alpha else pix, alpha)
                data, ext = pix.tobytes("png"), "png"
            n += 1
            target = folder / f"{stem}_pagina{i + 1}_{n}.{'jpg' if ext == 'jpeg' else ext}"
            k = 2
            while target.exists():
                target = folder / f"{stem}_pagina{i + 1}_{n} ({k}).{'jpg' if ext == 'jpeg' else ext}"
                k += 1
            target.write_bytes(data)
        progress(i + 1, len(doc))
    return n


def qr_png(text: str) -> bytes:
    m = pymupdf.mupdf
    try:
        pix = m.fz_new_barcode_pixmap(m.fz_barcode_type_from_string("qrcode"), text, 600, 2, 1, 0)
    except Exception as exc:
        raise PdfError(tr("Il testo è troppo lungo per un codice QR.")) from exc
    return pymupdf.Pixmap("raw", pix).tobytes("png")


def _turned(image, angle: float):
    """Ruota attorno al centro, sfondo bianco, stesse dimensioni."""
    from PySide6.QtGui import QImage, QPainter
    out = QImage(image.size(), QImage.Format.Format_RGB32)
    out.fill(0xffffffff)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.translate(image.width() / 2, image.height() / 2)
    painter.rotate(angle)
    painter.drawImage(-image.width() / 2, -image.height() / 2, image)
    painter.end()
    return out


def skew(image) -> float:
    """Gradi da ruotare perché le righe di testo diventino orizzontali (0 se non è chiaro).

    Con le righe dritte, la media di ogni riga di pixel alterna nero e bianco: si cerca
    l'angolo dove il contrasto tra righe vicine è massimo.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    small = image.scaledToWidth(600, Qt.TransformationMode.SmoothTransformation)
    side = small.width() // 6

    def score(angle: float) -> int:
        turned = _turned(small, angle).copy(side, side, small.width() - 2 * side, max(1, small.height() - 2 * side))
        column = turned.convertToFormat(QImage.Format.Format_Grayscale8).scaled(
            1, turned.height(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        rows = [column.constScanLine(y)[0] for y in range(column.height())]
        return sum((v - w) ** 2 for v, w in zip(rows, rows[1:], strict=False))

    flat_score = score(0)
    best = max((a / 2 for a in range(-20, 21)), key=score)
    best = max((best + a / 10 for a in range(-5, 6)), key=score)
    return best if abs(best) >= .2 and score(best) > 1.3 * flat_score else 0


def deskew(doc: pymupdf.Document, progress: Progress = quiet) -> tuple[pymupdf.Document, int]:
    """Raddrizza fino a 10 gradi le pagine che sono una sola scansione. Le altre non si toccano."""
    from PySide6.QtCore import QBuffer, QByteArray
    from PySide6.QtGui import QImage
    out, fixed = clone(doc), 0
    for i in range(len(out)):
        page = out[i]
        images = page.get_images(full=True)
        if len(images) == 1 and not page.get_text().strip():
            dpi = max(100, min(300, round(images[0][2] / page.mediabox.width * 72)))
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
            if angle := skew(image):
                data = QByteArray()
                buffer = QBuffer(data)
                buffer.open(QBuffer.OpenModeFlag.WriteOnly)
                _turned(image, angle).save(buffer, "JPEG", 88)
                size = page.rect
                out.delete_page(i)
                new = out.new_page(i, width=size.width, height=size.height)
                new.insert_image(new.rect, stream=bytes(data))
                fixed += 1
        progress(i + 1, len(out))
    return out, fixed


# ------------------------------------------------------------ programmi esterni
def find_office() -> str | None:
    return paths.find("soffice")


def install_hint(name: str, program: str) -> str:
    return tr("Questa funzione usa {0}, che non è installato.\n\n{1}").format(name, paths.install_hint(program))


def office_to_pdf(source: Path, folder: Path) -> Path:
    """Da documento di Office o LibreOffice a PDF, con segnalibri, collegamenti e struttura per gli screen reader."""
    options = {"UseTaggedPDF": True, "ExportBookmarks": True, "ReduceImageResolution": False, "Quality": 95}
    kinds = {bool: "boolean", int: "long"}
    text = json.dumps({k: {"type": kinds[type(v)], "value": str(v).lower()} for k, v in options.items()},
                      separators=(",", ":"))
    return office_convert(source, folder, f"pdf:{_module(source)}_pdf_Export:{text}")


def _module(source: Path) -> str:
    kind = source.suffix.lower()
    if kind in (".xls", ".xlsx", ".xlsm", ".xlsb", ".xlt", ".xltx", ".csv", ".tsv", ".numbers", ".ods", ".ots", ".fods",
                ".sxc"):
        return "calc"
    if kind in (".ppt", ".pptx", ".pptm", ".pot", ".potx", ".pps", ".ppsx", ".key", ".odp", ".otp", ".fodp", ".sxi"):
        return "impress"
    if kind in (".odg", ".otg", ".fodg", ".pub", ".vsd", ".vsdx", ".sxd"):
        return "draw"
    return "math" if kind == ".odf" else "writer"


def _table_text(source: Path) -> list[str]:
    """Come leggere un CSV: LibreOffice da solo presume la virgola, in Italia di solito c'è il punto e virgola."""
    data = source.read_bytes()[:200_000]
    try:
        text, code = data.decode("utf-8-sig"), 76
    except UnicodeDecodeError as exc:
        cut = exc.start > len(data) - 4                 # solo l'ultimo carattere tagliato a metà
        text, code = data.decode("utf-8" if cut else "cp1252", "ignore"), 76 if cut else 1
    lines = [ln for ln in text.splitlines()[:20] if ln.strip()]
    sign = max("\t;,|", key=lambda c: min((ln.count(c) for ln in lines), default=0))
    language = 1040 if sign != "," else 1033            # con il punto e virgola i decimali hanno la virgola
    return [f"--infilter=Text - txt - csv (StarCalc):{ord(sign)},34,{code},1,,{language},false,true"]


def office_convert(source: Path, folder: Path, kind: str) -> Path:
    """Converte con LibreOffice, con un profilo a parte: funziona anche se è già aperto."""
    program = find_office()
    if not program:
        raise PdfError(tr("LibreOffice non è installato."))
    with tempfile.TemporaryDirectory(prefix="pergamena-lo-", ignore_cleanup_errors=True) as profile:
        res = paths.run([program, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
                         *(_table_text(source) if source.suffix.lower() in (".csv", ".tsv") else ()),
                         "--convert-to", kind, "--outdir", str(folder), str(source)], timeout=600)
    out = folder / f"{source.stem}.{kind.partition(':')[0]}"
    if not out.exists():
        detail = res.stderr.decode(errors="replace").strip()[-200:]
        raise PdfError(tr("LibreOffice non è riuscito a convertire il file. {0}").format(detail))
    return out


PDFA_DEF = ("""%!
[/_objdef {{icc}} /type /stream /OBJ pdfmark
[{{icc}} << /N 3 >> /PUT pdfmark
[{{icc}} ({icc}) (r) file /PUT pdfmark
[/_objdef {{intent}} /type /dict /OBJ pdfmark
[{{intent}} << /Type /OutputIntent /S /GTS_PDFA1 /DestOutputProfile {{icc}}
  /OutputConditionIdentifier (sRGB) >> /PUT pdfmark
[{{Catalog}} << /OutputIntents [ {{intent}} ] >> /PUT pdfmark
""")


def to_pdfa(source: Path, out: Path, work: Path) -> None:
    """PDF/A-2b con Ghostscript e profilo sRGB."""
    from PySide6.QtGui import QColorSpace
    program = paths.find("gs")
    if not program:
        raise PdfError(tr("Ghostscript non è installato."))
    icc, setup = work / "srgb.icc", work / "pdfa.ps"
    icc.write_bytes(bytes(QColorSpace(QColorSpace.NamedColorSpace.SRgb).iccProfile()))
    setup.write_text(PDFA_DEF.format(icc=icc.name), encoding="ascii")     # il percorso può avere accenti
    res = paths.run([program, "-dPDFA=2", "-dBATCH", "-dNOPAUSE", "-dQUIET", "-dSAFER",
                     f"--permit-file-read={icc.name}", "-sDEVICE=pdfwrite",
                     "-sColorConversionStrategy=RGB", "-dPDFACompatibilityPolicy=1",
                     f"-sOutputFile={out}", setup.name, str(source)], timeout=1800, cwd=work)
    if res.returncode or not out.exists():
        detail = (res.stderr or res.stdout).decode(errors="replace").strip()[-250:]
        raise PdfError(tr("Ghostscript non è riuscito a creare il PDF/A. {0}").format(detail))


# ------------------------------------------------------------ confronto
@dataclass
class Word:
    page: int
    rect: pymupdf.Rect
    text: str


@dataclass
class Change:
    old: list[Word] = field(default_factory=list)
    new: list[Word] = field(default_factory=list)


def _lines(doc: pymupdf.Document, visual: bool) -> list[list[Word]]:
    out: list[list[Word]] = []
    for i, page in enumerate(doc):
        last = None
        for x0, y0, x1, y1, text, block, line, _ in page.get_text("words"):
            if (block, line) != last:
                out.append([])
                last = (block, line)
            out[-1].append(Word(i, pymupdf.Rect(x0, y0, x1, y1), text))
    if visual:
        out.sort(key=lambda ln: (ln[0].page, round(ln[0].rect.y1 / 3), ln[0].rect.x0))
    return out


def _diff(a: list, b: list) -> Iterator[tuple[int, int, int, int]]:
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            yield i1, i2, j1, j2


def text_changes(old: pymupdf.Document, new: pymupdf.Document) -> list[Change]:
    """Confronta nell'ordine del file e in quello visivo, e tiene il risultato più semplice.

    Il testo corretto con un editor finisce spesso in fondo al file, pur restando al suo posto.
    """
    tries = [_text_changes(_lines(old, v), _lines(new, v)) for v in (False, True)]
    return min(tries, key=lambda cs: (sum(len(c.old) + len(c.new) for c in cs), -len(cs)))


def _text_changes(a: list[list[Word]], b: list[list[Word]]) -> list[Change]:
    """Prima le righe, poi le parole dentro le righe diverse: un a capo spostato non conta."""
    out = []
    for i1, i2, j1, j2 in _diff([" ".join(w.text for w in ln) for ln in a], [" ".join(w.text for w in ln) for ln in b]):
        wa, wb = [w for ln in a[i1:i2] for w in ln], [w for ln in b[j1:j2] for w in ln]
        for p1, p2, q1, q2 in _diff([w.text for w in wa], [w.text for w in wb]):
            out.append(Change(wa[p1:p2], wb[q1:q2]))
    return out


def pair_pages(old: pymupdf.Document, new: pymupdf.Document) -> list[tuple[int | None, int | None]]:
    """Accoppia le pagine simili, così una pagina aggiunta non sfasa tutte le altre."""
    a = [Counter(p.get_text().split()) for p in old]
    b = [Counter(p.get_text().split()) for p in new]
    n, m = len(a), len(b)

    def like(i: int, j: int) -> float:
        if not a[i] and not b[j]:
            return .5
        if abs(i - j) > 60 + abs(n - m):
            return 0
        return 2 * (a[i] & b[j]).total() / max(1, a[i].total() + b[j].total())

    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n):
        for j in range(m):
            s = like(i, j)
            best[i + 1][j + 1] = max(best[i][j] + s if s > .15 else 0, best[i][j + 1], best[i + 1][j])
    i, j, out = n, m, []
    while i or j:
        s = like(i - 1, j - 1) if i and j else 0
        if s > .15 and abs(best[i][j] - best[i - 1][j - 1] - s) < 1e-9:
            i, j = i - 1, j - 1
            out.append((i, j))
        elif j and (not i or best[i][j] == best[i][j - 1]):
            j -= 1
            out.append((None, j))
        else:
            i -= 1
            out.append((i, None))
    return out[::-1]


def _graphic_change(a: pymupdf.Page, b: pymupdf.Page) -> pymupdf.Rect | None:
    """Riquadro delle differenze visibili tra due pagine con lo stesso testo."""
    from PySide6.QtGui import QImage
    if abs(a.rect.width - b.rect.width) > 1 or abs(a.rect.height - b.rect.height) > 1:
        return b.rect
    grays = [p.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY, alpha=False) for p in (a, b)]
    if grays[0].samples == grays[1].samples:
        return None
    w, h = grays[0].width, grays[0].height
    images = [QImage(p.samples, w, h, p.stride, QImage.Format.Format_Grayscale8) for p in grays]
    box = None
    for y in range(h):
        ra, rb = bytes(images[0].constScanLine(y))[:w], bytes(images[1].constScanLine(y))[:w]
        if ra != rb:
            xs = [x for x in range(w) if abs(ra[x] - rb[x]) > 24]
            if xs:
                row = pymupdf.Rect(xs[0], y, xs[-1] + 1, y + 1)
                box = row if box is None else box | row
    return None if box is None else box * 2


def compare(old_doc: pymupdf.Document, new_doc: pymupdf.Document, names: tuple[str, str],
            progress: Progress = quiet) -> tuple[pymupdf.Document, int]:
    """Documento con riepilogo iniziale e pagine affiancate: a sinistra prima, a destra dopo."""
    old, new = flat(old_doc), flat(new_doc)
    changes, pairs = text_changes(old, new), pair_pages(old, new)
    red, green, blue = (.75, .1, .1), (.05, .42, .2), (.1, .3, .75)
    notes: list[str] = []
    for c in changes:
        a, b = (re.sub(r"\s+", " ", " ".join(w.text for w in ws))[:160] for ws in (c.old, c.new))
        where = (tr("Pagina {0}").format(c.new[0].page + 1) if c.new
                 else tr("Pagina {0} (prima)").format(c.old[0].page + 1))
        what = (tr("«{0}» diventa «{1}»").format(a, b) if a and b
                else tr("tolto «{0}»").format(a) if a else tr("aggiunto «{0}»").format(b))
        notes.append(f"{where}: {what}")
        for doc, words, color in ((old, c.old, red), (new, c.new, green)):
            rows: dict[tuple, pymupdf.Rect] = {}
            for w in words:
                key = (w.page, round(w.rect.y1))
                rows[key] = rows[key] | w.rect if key in rows else pymupdf.Rect(w.rect)
            for (page, _), r in rows.items():
                doc[page].draw_rect(r, color=color, fill=color, fill_opacity=.16, width=.7)
                if color is red:
                    mid = (r.y0 + r.y1) / 2
                    doc[page].draw_line((r.x0, mid), (r.x1, mid), color=color, width=.8)
    touched_old = {w.page for c in changes for w in c.old}
    touched_new = {w.page for c in changes for w in c.new}
    for n, (i, j) in enumerate(pairs):
        if i is None or j is None:
            notes.append(tr("Pagina {0}: aggiunta").format(j + 1) if i is None
                         else tr("Pagina {0} (prima): tolta").format(i + 1))
        elif i not in touched_old and j not in touched_new and (box := _graphic_change(old[i], new[j])):
            notes.append(tr("Pagina {0}: cambia la grafica, il testo è uguale").format(j + 1))
            new[j].draw_rect(box + (-3, -3, 3, 3), color=blue, width=1.5)
        progress(n + 1, len(pairs))

    out = pymupdf.open()
    head = 26
    for i, j in pairs:
        ra = old[i].rect if i is not None else new[j].rect
        rb = new[j].rect if j is not None else ra
        page = out.new_page(width=ra.width + rb.width + 12, height=max(ra.height, rb.height) + head)
        for doc, k, r, x, title, color in ((old, i, ra, 0, tr("Prima"), red),
                                           (new, j, rb, ra.width + 12, tr("Dopo"), green)):
            caption = (tr("{0}, pagina {1}").format(title, k + 1) if k is not None
                       else tr("{0}: nessuna pagina").format(title))
            page.insert_text((x + 10, 17), caption, fontsize=11, fontname="hebo", color=color)
            if k is not None:
                page.show_pdf_page(pymupdf.Rect(x, head, x + r.width, head + r.height), doc, k)
        page.draw_line((ra.width + 6, 0), (ra.width + 6, page.rect.height), color=(.6, .6, .6), width=1)
    _summary(out, notes, names)
    return out, len(notes)


def _summary(out: pymupdf.Document, notes: list[str], names: tuple[str, str]) -> None:
    font, bold = pymupdf.Font("helv"), pymupdf.Font("hebo")
    width, height, left = 595, 842, 50
    rows = [(tr("Confronto tra due versioni"), bold, 20), (tr("Prima: {0}").format(names[0]), font, 10.5),
            (tr("Dopo: {0}").format(names[1]), font, 10.5), ("", font, 6),
            (tr("{0} differenze").format(len(notes)) if len(notes) != 1 else tr("1 differenza"), bold, 13)]
    if notes:
        rows.append((tr("Nelle pagine che seguono: rosso barrato = tolto, verde = aggiunto, "
                     "riquadro blu = grafica diversa."), font, 9.5))
    rows += [("", font, 4)] + [(n, font, 10.5) for n in (notes or [tr("I due documenti sono uguali.")])]
    y, writer, pages = height, None, []
    for text, f, size in rows:
        line, wrapped = "", []
        for word in text.split(" "):
            while f.text_length(word, size) > width - 2 * left:
                word, rest = word[:60], word[60:]
                wrapped += [line] if line else []
                wrapped.append(word)
                line, word = "", rest
            if line and f.text_length(f"{line} {word}", size) > width - 2 * left:
                wrapped.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        wrapped.append(line)
        for part in wrapped:
            y += size * 1.4
            if y > height - 50:
                writer = pymupdf.TextWriter(pymupdf.Rect(0, 0, width, height))
                pages.append(writer)
                y = 60 + size
            if part:
                writer.append((left, y), part, f, size)
        y += 4
    for k, w in enumerate(pages):
        w.write_text(out.new_page(k, width=width, height=height))
