"""Modifica del contenuto già presente: righe, paragrafi e immagini.

Un PDF non conosce le parole: contiene glifi messi in un punto preciso. Per
modificare una riga si tolgono i suoi glifi e si riscrive il testo nuovo nella
stessa posizione, con lo stesso carattere se contiene tutte le lettere che
servono, altrimenti con il più simile installato nel sistema.
"""
from __future__ import annotations

import itertools
import logging
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .engine import PdfDoc, PdfError, group_lines
from .paths import MACOS, WINDOWS, run

log = logging.getLogger(__name__)
FLAGS = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP


@dataclass
class Style:
    font: str
    size: float
    color: tuple[float, float, float]
    bold: bool
    italic: bool
    serif: bool
    mono: bool
    alpha: float = 1.0


@dataclass
class Run:
    text: str
    bbox: pymupdf.Rect
    origin: tuple[float, float]
    style: Style


@dataclass
class TextTarget:
    """Una porzione modificabile: un tratto di riga, oppure un paragrafo intero."""
    page: int
    kind: str                       # "line" | "block"
    text: str
    bbox: pymupdf.Rect
    style: Style
    runs: list[Run] = field(default_factory=list)       # cosa viene riscritto
    following: list[Run] = field(default_factory=list)  # resto della riga, da far scorrere
    leading: float = 0.0
    upright: bool = True


@dataclass
class ImageTarget:
    page: int
    xref: int
    index: int                      # n-esima comparsa di questa immagine nella pagina
    bbox: pymupdf.Rect
    size: tuple[int, int]


def _style(span: dict) -> Style:
    f, name = span["flags"], span["font"].lower()
    c = span["color"]
    return Style(span["font"], span["size"], ((c >> 16 & 255) / 255, (c >> 8 & 255) / 255, (c & 255) / 255),
                 bool(f & pymupdf.TEXT_FONT_BOLD) or "bold" in name,
                 bool(f & pymupdf.TEXT_FONT_ITALIC) or "italic" in name or "oblique" in name,
                 bool(f & pymupdf.TEXT_FONT_SERIFED), bool(f & pymupdf.TEXT_FONT_MONOSPACED),
                 span.get("alpha", 255) / 255)


def _runs(line: dict) -> list[Run]:
    out: list[Run] = []
    for span in line["spans"]:
        if not span["text"]:
            continue
        style = _style(span)
        if out and (out[-1].style.font, round(out[-1].style.size, 1), out[-1].style.color) == (
                style.font, round(style.size, 1), style.color):
            out[-1].text += span["text"]
            out[-1].bbox |= pymupdf.Rect(span["bbox"])
        else:
            out.append(Run(span["text"], pymupdf.Rect(span["bbox"]), tuple(span["origin"]), style))
    return out


def text_targets(pdf: PdfDoc, i: int, kind: str) -> list[TextTarget]:
    out = []
    found = [(b, ln, _runs(ln)) for b, block in enumerate(pdf.page(i).get_text("dict", flags=FLAGS)["blocks"])
             for ln in block.get("lines", ())]
    found = [(b, ln, r) for b, ln, r in found if any(x.text.strip() for x in r)]
    groups = group_lines([(pymupdf.Rect(ln["bbox"]), r[0].style.size, b, r[0].text[:8]) for b, ln, r in found])
    for _, items in itertools.groupby(zip(groups, found, strict=True), key=lambda t: t[0]):
        lines = [(ln, r) for _, (_, ln, r) in items]
        upright = all(abs(ln["dir"][0] - 1) < .01 for ln, _ in lines)
        if kind == "line":
            for ln, runs in lines:
                ok = abs(ln["dir"][0] - 1) < .01
                for k, r in enumerate(runs):
                    if r.text.strip():
                        out.append(TextTarget(i, "line", r.text, r.bbox, r.style, [r],
                                              runs[k + 1:], upright=ok))
        else:
            runs = [r for _, rs in lines for r in rs]
            main = max(runs, key=lambda r: len(r.text)).style
            ys = sorted({round(r.origin[1], 1) for r in runs})
            gaps = [b - a for a, b in zip(ys, ys[1:], strict=False) if b - a > main.size * .5]
            text = ""
            for _, rs in lines:
                part = "".join(r.text for r in rs).strip()
                if text.endswith("-") and part[:1].islower():
                    text = text[:-1] + part
                else:
                    text = f"{text} {part}" if text else part
            box = pymupdf.Rect(runs[0].bbox)
            for r in runs:
                box |= r.bbox
            out.append(TextTarget(i, "block", text, box, main, runs, [],
                                  min(gaps) if gaps else main.size * 1.25, upright))
    return out


# ---------------------------------------------------------------- caratteri
class OriginalFont:
    """Il carattere già presente nel PDF, usato con i suoi codici interni.

    Quasi tutti i programmi incorporano solo le lettere usate e senza tabella
    dei caratteri: la libreria non può riscriverci. Qui si ricava la tabella
    inversa da ToUnicode e si usano soltanto lettere già viste nel documento.
    """

    def __init__(self, xref: int, codes: dict[str, str], widths: dict[str, float]) -> None:
        self.xref, self.codes, self.widths = xref, codes, widths
        self.name = f"PgF{xref}"

    def _register(self, page: pymupdf.Page) -> None:
        """Togliere il testo può scollegare il carattere dalla pagina: lo ricollega."""
        doc, holder, key = page.parent, page.xref, "Resources"
        for step in ("Resources", "Font"):
            if step == "Font":
                key = f"{key}/Font" if key else "Font"
            kind, value = doc.xref_get_key(holder, key)
            if kind == "xref":
                holder, key = int(value.split()[0]), ""
            elif kind == "null" and step == "Resources":
                raise PdfError("Questa pagina condivide le sue risorse in un modo che non so modificare.")
        doc.xref_set_key(holder, f"{key}/{self.name}" if key else self.name, f"{self.xref} 0 R")

    def covers(self, text: str) -> bool:
        return all(c.isspace() or (c in self.codes and c in self.widths) for c in text)

    def text_length(self, text: str, size: float) -> float:
        return size * sum(self.widths.get(c, .27) for c in text)

    def write(self, page: pymupdf.Page, x: float, y: float, text: str, style: Style) -> None:
        self._register(page)
        r, g, b = style.color
        out = [f"\nq BT {r:.4f} {g:.4f} {b:.4f} rg /{self.name} {style.size:.4f} Tf"]
        to_pdf = ~page.transformation_matrix
        for word in re.finditer(r"\S+", text):
            at = pymupdf.Point(x + self.text_length(text[:word.start()], style.size), y) * to_pdf
            codes = "".join(self.codes[c] for c in word.group())
            out.append(f"1 0 0 1 {at.x:.4f} {at.y:.4f} Tm <{codes}> Tj")
        out.append("ET Q\n")
        last = page.get_contents()[-1]
        page.parent.update_stream(last, page.parent.xref_stream(last) + " ".join(out).encode())


def _parse_tounicode(data: str) -> dict[str, str]:
    codes: dict[str, str] = {}

    def put(code: str, uni: str) -> None:
        try:
            char = bytes.fromhex(uni).decode("utf-16-be")
        except (ValueError, UnicodeDecodeError):
            return
        if len(char) == 1:
            codes.setdefault(char, code)

    for body in re.findall(r"beginbfchar(.*?)endbfchar", data, re.S):
        for code, uni in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", body):
            put(code, uni)
    for body in re.findall(r"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, one, many in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[(.*?)\])", body, re.S):
            first, last, digits = int(lo, 16), int(hi, 16), len(lo)
            if last - first > 65535:
                continue
            items = re.findall(r"<([0-9A-Fa-f]+)>", many) if many else None
            for k in range(last - first + 1):
                if items is None:
                    put(f"{first + k:0{digits}x}", f"{int(one, 16) + k:0{len(one)}x}")
                elif k < len(items):
                    put(f"{first + k:0{digits}x}", items[k])
    return codes


def _seen_widths(pdf: PdfDoc, i: int, name: str, text: str) -> dict[str, float]:
    """Larghezza relativa delle lettere già scritte con questo carattere."""
    widths: dict[str, float] = {}
    order = [i] + [k for k in range(max(0, i - 10), min(pdf.count, i + 11)) if k != i]
    for k in order:
        for block in pdf.page(k).get_text("rawdict", flags=FLAGS)["blocks"]:
            for line in block.get("lines", ()):
                if abs(line["dir"][0] - 1) > .01:
                    continue
                for span in line["spans"]:
                    if span["font"].split("+")[-1] == name:
                        for ch in span["chars"]:
                            w = (ch["bbox"][2] - ch["bbox"][0]) / span["size"]
                            if w > 0:
                                widths.setdefault(ch["c"], w)
        if all(c.isspace() or c in widths for c in text):
            break
    return widths


def _original_font(pdf: PdfDoc, i: int, style: Style, text: str) -> OriginalFont | None:
    if style.alpha < 1:
        return None
    wanted = style.font.split("+")[-1]
    fonts = [f for f in pdf.page(i).get_fonts(full=True)
             if f[3].split("+")[-1] == wanted and f[6] == 0 and f[2] != "Type3"]
    widths = _seen_widths(pdf, i, wanted, text) if fonts else {}
    for f in fonts:
        kind, value = pdf.doc.xref_get_key(f[0], "ToUnicode")
        if kind == "xref":
            data = pdf.doc.xref_stream(int(value.split()[0])) or b""
            codes = _parse_tounicode(data.decode("latin-1"))
        elif f[2] in ("TrueType", "Type1") and f[5] == "WinAnsiEncoding" and len(fonts) == 1:
            codes = {}
            for c in widths:
                try:
                    codes[c] = c.encode("cp1252").hex()
                except UnicodeEncodeError:
                    continue
        else:
            continue
        font = OriginalFont(f[0], codes, widths)
        if font.covers(text):
            return font
    return None


def _has_all(font: pymupdf.Font, text: str) -> bool:
    for c in set(text):
        if c.isspace():
            continue
        if not font.has_glyph(ord(c)):
            return False
        # nei sottoinsiemi il glifo può esistere ma essere vuoto
        if font.glyph_bbox(ord(c)).is_empty:
            return False
    return True


def _embedded_font(pdf: PdfDoc, i: int, style: Style, text: str) -> pymupdf.Font | None:
    wanted = style.font.split("+")[-1]
    for f in pdf.page(i).get_fonts(full=True):
        if f[3].split("+")[-1] != wanted or f[1] in ("n/a", "", "t3"):
            continue
        try:
            data = pdf.doc.extract_font(f[0])[3]
            font = pymupdf.Font(fontbuffer=data) if data else None
        except Exception:
            log.info("carattere %s non riutilizzabile", wanted, exc_info=True)
            continue
        if font and _has_all(font, text):
            return font
    return None


# dove manca fontconfig: famiglia, file di Windows, nome su macOS
_FAMILIES = (("arial", "arial", "Arial"), ("helvetica", "arial", "Arial"), ("calibri", "calibri", ""),
             ("cambria", "cambria", ""), ("verdana", "verdana", "Verdana"), ("georgia", "georgia", "Georgia"),
             ("trebuchet", "trebuc", "Trebuchet MS"), ("tahoma", "tahoma", "Tahoma"), ("segoe", "segoeui", ""),
             ("courier", "cour", "Courier New"), ("consolas", "consola", ""), ("times", "times", "Times New Roman"))
_FONT_DIRS = (Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts",) if WINDOWS else (
    Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"))


def _font_files(name: str, style: Style) -> list[Path]:
    """Caratteri di Windows o macOS: prima la stessa famiglia, poi una generica."""
    generic = "courier" if style.mono else "times" if style.serif else "arial"
    chosen = [f for f in _FAMILIES if name.lower().startswith(f[0])] + [f for f in _FAMILIES if f[0] == generic]
    variant = 2 * style.italic + style.bold
    out = []
    for _, win, mac in chosen:
        if WINDOWS:
            suffixes = (("", "bd", "i", "bi"), ("", "b", "i", "z"), ("", "bd", "it", "bi"))
            files = [win + s[variant] + ".ttf" for s in suffixes]
        else:
            files = [mac + ("", " Bold", " Italic", " Bold Italic")[variant] + ".ttf"] if mac else []
        out += [d / f for f in files for d in _FONT_DIRS if (d / f).is_file()]
    return out


def _system_font(style: Style, text: str) -> pymupdf.Font | None:
    name = re.split(r"[-,]", style.font.split("+")[-1])[0]
    name = re.sub(r"(PSMT|PS|MT)$", "", name)
    name = name.replace(":", " ").strip() or "sans"   # fontconfig ignora spazi e maiuscole
    if WINDOWS or MACOS:
        for path in _font_files(name, style):
            font = pymupdf.Font(fontfile=str(path))
            if _has_all(font, text):
                return font
        return None
    if not shutil.which("fc-match"):
        return None
    generic = "monospace" if style.mono else "serif" if style.serif and "sans" not in name.lower() else "sans-serif"
    query = f"{name},{generic}" + (":bold" if style.bold else "") + (":italic" if style.italic else "")
    try:
        res = run(["fc-match", "-f", "%{file}", query], timeout=5)
        path = res.stdout.decode(errors="replace")
        if res.returncode == 0 and path.lower().endswith((".ttf", ".otf")):
            font = pymupdf.Font(fontfile=path)
            if _has_all(font, text):
                return font
    except Exception:
        log.info("fc-match non utilizzabile", exc_info=True)
    return None


def pick_font(pdf: PdfDoc, i: int, style: Style, text: str, *, keep: bool = True) -> tuple[
        pymupdf.Font | OriginalFont, bool]:
    """Restituisce (carattere, vero se è quello originale del documento)."""
    if keep:
        font = _original_font(pdf, i, style, text) or _embedded_font(pdf, i, style, text)
        if font:
            return font, True
    font = _system_font(style, text)
    if font:
        return font, False
    family = "co" if style.mono else "ti" if style.serif else "he"
    variant = ("bi" if style.italic else "bo") if style.bold else ("it" if style.italic else
                                                                  {"co": "ur", "ti": "ro", "he": "lv"}[family])
    font = pymupdf.Font(family + variant)
    if not _has_all(font, text):
        bad = "".join(sorted({c for c in text if not c.isspace() and not font.has_glyph(ord(c))}))
        raise PdfError(f"Nessun carattere disponibile contiene: {bad or 'alcuni simboli'}. "
                       "Installa un carattere che li supporta, per esempio Noto.")
    return font, False


# ---------------------------------------------------------------- testo
def _remove(page: pymupdf.Page, runs: list[Run]) -> None:
    """Toglie solo i glifi dei tratti indicati, lasciando sfondi e righe vicine."""
    marks = [pymupdf.Rect(a.rect) for a in page.annots() if a.type[1] == "Redact"]
    for a in [a for a in page.annots() if a.type[1] == "Redact"]:
        page.delete_annot(a)
    links = page.get_links()
    for r in runs:
        y = r.origin[1]
        s = r.style.size
        # fascia sottile a metà altezza: non tocca le righe sopra e sotto
        band = pymupdf.Rect(r.bbox.x0 + .3, y - s * .32, r.bbox.x1 - .3, y - s * .12)
        if band.width > 0:
            page.add_redact_annot(band, fill=False, cross_out=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    left = {tuple(round(v) for v in ln["from"]) for ln in page.get_links()}
    for ln in links:
        if tuple(round(v) for v in ln["from"]) not in left:
            page.insert_link(ln)
    for m in marks:
        page.add_redact_annot(m, fill=(0, 0, 0))


def _write(page: pymupdf.Page, x: float, y: float, text: str, font: pymupdf.Font | OriginalFont,
           style: Style) -> float:
    if not text.strip():
        return font.text_length(text, style.size)
    if isinstance(font, OriginalFont):
        font.write(page, x, y, text, style)
        return font.text_length(text, style.size)
    writer = pymupdf.TextWriter(page.rect, opacity=style.alpha)
    writer.append((x, y), text, font, style.size)
    writer.write_text(page, color=style.color)
    return font.text_length(text, style.size)


def _wrap(text: str, font: pymupdf.Font | OriginalFont, size: float, width: float) -> list[str]:
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            trial = f"{line} {word}" if line else word
            if line and font.text_length(trial, size) > width:
                out.append(line)
                line = word
            else:
                line = trial
        out.append(line)
    return out


def replace_text(pdf: PdfDoc, target: TextTarget, text: str, *, size: float | None = None,
                 color: tuple | None = None, bold: bool | None = None, italic: bool | None = None) -> dict:
    """Riscrive il tratto. Restituisce avvisi: font sostituito, testo che deborda."""
    if not target.upright:
        raise PdfError("Questo testo è scritto in obliquo o in verticale: per ora non so modificarlo.")
    old = target.style
    style = Style(old.font, size or old.size, color or old.color,
                  old.bold if bold is None else bold, old.italic if italic is None else italic,
                  old.serif, old.mono, old.alpha)
    keep = style.bold == old.bold and style.italic == old.italic
    if not keep:
        style.font = re.sub(r"(?i)[-,]?(bold|italic|oblique|regular|roman)+", "", old.font.split("+")[-1])
    text = text.replace("\r", "").replace("\t", "    ")
    if target.kind == "line":
        text = text.replace("\n", " ")
    report = {"font": "", "overflow": False}
    i = target.page
    with pdf.edit("Modifica testo" if text.strip() else "Elimina testo", {i}):
        page = pdf.page(i)
        # il carattere va estratto prima di togliere il testo che lo usa
        font, original = pick_font(pdf, i, style, text, keep=keep) if text.strip() else (None, True)
        follow = [(r, *pick_font(pdf, i, r.style, r.text)) for r in target.following if r.text.strip()]
        if not original:
            report["font"] = font.name
        rotation = page.rotation
        page.set_rotation(0)
        page.wrap_contents()     # stato grafico pulito per ciò che si aggiunge in coda
        try:
            if target.kind == "line":
                run0 = target.runs[0]
                old_end = run0.bbox.x1
                new_width = font.text_length(text, style.size) if font else 0
                shift = run0.origin[0] + new_width - old_end
                move = [f for f in follow] if abs(shift) > .3 else []
                _remove(page, [run0] + [r for r, _, _ in move])
                if font:
                    _write(page, run0.origin[0], run0.origin[1], text, font, style)
                end = run0.origin[0] + new_width
                for r, f, same in move:
                    _write(page, r.origin[0] + shift, r.origin[1], r.text, f, r.style)
                    end = r.bbox.x1 + shift
                    if not same and not report["font"]:
                        report["font"] = f.name
                report["overflow"] = end > page.rect.width
            else:
                _remove(page, target.runs)
                if font:
                    x, y = target.bbox.x0, target.runs[0].origin[1]
                    leading = target.leading * style.size / old.size
                    lines = _wrap(text, font, style.size, max(target.bbox.width + 1, style.size * 3))
                    for k, line in enumerate(lines):
                        _write(page, x, y + k * leading, line, font, style)
                    report["overflow"] = (y + (len(lines) - 1) * leading
                                          > max(r.origin[1] for r in target.runs) + 1)
        finally:
            page.set_rotation(rotation)
    return report


def add_text(pdf: PdfDoc, i: int, p: tuple[float, float], text: str, size: float, color: tuple,
             bold: bool = False, italic: bool = False) -> None:
    """Scrive testo nuovo come contenuto vero della pagina, non come commento."""
    style = Style("Helvetica", size, color, bold, italic, False, False)
    if not text.strip():
        return
    with pdf.edit("Aggiungi testo", {i}):
        font, _ = pick_font(pdf, i, style, text, keep=False)
        page = pdf.page(i)
        rotation = page.rotation
        page.set_rotation(0)
        try:
            writer = pymupdf.TextWriter(page.rect)
            for k, line in enumerate(text.split("\n")):
                if line.strip():
                    writer.append((p[0], p[1] + k * size * 1.25), line, font, size)
            writer.write_text(page, color=color, morph=(pymupdf.Point(p), pymupdf.Matrix(rotation)))
        finally:
            page.set_rotation(rotation)


# ---------------------------------------------------------------- immagini
def image_targets(pdf: PdfDoc, i: int) -> list[ImageTarget]:
    seen: dict[int, int] = {}
    out = []
    for info in pdf.page(i).get_image_info(xrefs=True):
        xref = info["xref"]
        n = seen.get(xref, 0)
        seen[xref] = n + 1
        if xref:
            out.append(ImageTarget(i, xref, n, pymupdf.Rect(info["bbox"]), (info["width"], info["height"])))
    return out


def _drop_draw(pdf: PdfDoc, page: pymupdf.Page, target: ImageTarget) -> bytes:
    """Toglie una sola comparsa dell'immagine dal contenuto; restituisce il suo nome."""
    names = [img[7].encode() for img in page.get_images(full=True)
             if img[0] == target.xref and img[9] == 0]
    if not names:
        raise PdfError("Questa immagine fa parte di un blocco composto e non è modificabile da qui.")
    pattern = re.compile(rb"/(" + b"|".join(re.escape(n) for n in names) + rb")\s+Do\b")
    seen = 0
    for xref in page.get_contents():
        data = pdf.doc.xref_stream(xref)
        for m in pattern.finditer(data):
            if seen == target.index:
                pdf.doc.update_stream(xref, data[:m.start()] + b" " * (m.end() - m.start()) + data[m.end():])
                return m.group(1)
            seen += 1
    raise PdfError("Non trovo più questa immagine nella pagina.")


def delete_image(pdf: PdfDoc, target: ImageTarget) -> None:
    with pdf.edit("Elimina immagine", {target.page}):
        _drop_draw(pdf, pdf.page(target.page), target)


def place_image(pdf: PdfDoc, target: ImageTarget, rect) -> None:
    """Sposta o ridimensiona senza ricomprimere: riusa la stessa immagine."""
    new = pymupdf.Rect(rect).normalize()
    if new.width < 2 or new.height < 2:
        raise PdfError("L'immagine sarebbe troppo piccola.")
    with pdf.edit("Sposta immagine", {target.page}):
        page = pdf.page(target.page)
        infos = [x for x in page.get_image_info(xrefs=True) if x["xref"] == target.xref]
        shape = pymupdf.Matrix(infos[target.index]["transform"])
        rotation = page.rotation
        page.set_rotation(0)
        page.wrap_contents()
        name = _drop_draw(pdf, page, target)
        old = target.bbox
        sx, sy = new.width / old.width, new.height / old.height
        # quadrato unitario PDF (y in su) -> pagina MuPDF (y in giù) -> nuova area -> PDF
        ctm = (pymupdf.Matrix(1, 0, 0, -1, 0, 1) * shape
               * pymupdf.Matrix(sx, 0, 0, sy, new.x0 - old.x0 * sx, new.y0 - old.y0 * sy)
               * ~page.transformation_matrix)
        cmd = b"\nq " + " ".join(f"{v:.5f}" for v in ctm).encode() + b" cm /" + name + b" Do Q\n"
        last = page.get_contents()[-1]
        pdf.doc.update_stream(last, pdf.doc.xref_stream(last) + cmd)
        page.set_rotation(rotation)


def replace_image(pdf: PdfDoc, target: ImageTarget, path: str) -> None:
    with pdf.edit("Sostituisci immagine", {target.page}):
        page = pdf.page(target.page)
        _drop_draw(pdf, page, target)
        insert_image(pdf, target.page, target.bbox, path)


def insert_image(pdf: PdfDoc, i: int, rect, path: str) -> None:
    with pdf.edit("Inserisci immagine", {i}):
        page = pdf.page(i)
        try:
            page.insert_image(pymupdf.Rect(rect).normalize(), filename=path, rotate=-page.rotation % 360)
        except Exception as exc:
            raise PdfError("Non riesco a leggere questa immagine. Prova con PNG o JPEG.") from exc


def insert_qr(pdf: PdfDoc, i: int, rect, text: str) -> None:
    """Codice QR quadrato, al centro del riquadro disegnato."""
    from .tools import qr_png
    data = qr_png(text)
    r = pymupdf.Rect(rect).normalize()
    side, mid = min(r.width, r.height) / 2, (r.tl + r.br) / 2
    page = pdf.page(i)
    with pdf.edit("Codice QR", {i}):
        page.insert_image((mid.x - side, mid.y - side, mid.x + side, mid.y + side), stream=data,
                          rotate=-page.rotation % 360)


def image_bytes(pdf: PdfDoc, target: ImageTarget) -> tuple[bytes, str]:
    pdf.require(pymupdf.PDF_PERM_COPY, "estrarre immagini")
    data = pdf.doc.extract_image(target.xref)
    return data["image"], data["ext"]
