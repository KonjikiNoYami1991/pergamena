"""Caratteri, testo nuovo e immagini del contenuto della pagina.

Per riscrivere un testo si usa il carattere che è già nel PDF se contiene tutte
le lettere che servono, altrimenti il più simile installato nel sistema.
Il paragrafo che va a capo da solo è in reflow.py.
"""
from __future__ import annotations

import logging
import re
import zlib
from dataclasses import dataclass

import pymupdf

from . import fontmatch
from .engine import PdfDoc, PdfError
from .i18n import tr

log = logging.getLogger(__name__)
FLAGS = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP


@dataclass(frozen=True)
class Style:
    font: str
    size: float
    color: tuple[float, float, float]
    bold: bool
    italic: bool
    serif: bool
    mono: bool
    alpha: float = 1.0
    underline: bool = False
    strike: bool = False
    link: str = ""
    rise: float = 0                     # apici (negativo) e pedici, rispetto alla riga


@dataclass
class ImageTarget:
    page: int
    xref: int
    index: int                      # n-esima comparsa di questa immagine nella pagina
    bbox: pymupdf.Rect
    size: tuple[int, int]


def style_of(span: dict) -> Style:
    f, name = span["flags"], span["font"].lower()
    c = span["color"]
    return Style(span["font"], round(span["size"], 3), ((c >> 16 & 255) / 255, (c >> 8 & 255) / 255, (c & 255) / 255),
                 bool(f & pymupdf.TEXT_FONT_BOLD) or "bold" in name,
                 bool(f & pymupdf.TEXT_FONT_ITALIC) or "italic" in name or "oblique" in name,
                 bool(f & pymupdf.TEXT_FONT_SERIFED), bool(f & pymupdf.TEXT_FONT_MONOSPACED),
                 span.get("alpha", 255) / 255)


def add_resource(page: pymupdf.Page, group: str, name: str, xref: int) -> None:
    """Aggiunge un oggetto alle risorse della pagina, anche se sono condivise o indirette."""
    doc, holder, key = page.parent, page.xref, "Resources"
    for step in ("Resources", group):
        if step == group:
            key = f"{key}/{group}" if key else group
        kind, value = doc.xref_get_key(holder, key)
        if kind == "xref":
            holder, key = int(value.split()[0]), ""
        elif kind == "null" and step == "Resources":
            doc.xref_set_key(page.xref, "Resources", _inherited(doc, page.xref))
            return add_resource(page, group, name, xref)
    doc.xref_set_key(holder, f"{key}/{name}" if key else name, f"{xref} 0 R")
    return None


def _inherited(doc: pymupdf.Document, xref: int) -> str:
    """Le risorse che la pagina eredita dal nodo sopra di lei, da scrivere nella pagina stessa."""
    for _ in range(40):
        kind, value = doc.xref_get_key(xref, "Parent")
        if kind != "xref":
            break
        xref = int(value.split()[0])
        kind, value = doc.xref_get_key(xref, "Resources")
        if kind != "null":
            return value
    return "<<>>"


def append_content(page: pymupdf.Page, text: str) -> None:
    last = page.get_contents()[-1]
    page.parent.update_stream(last, page.parent.xref_stream(last) + text.encode())


# ---------------------------------------------------------------- caratteri
class OriginalFont:
    """Il carattere già presente nel PDF, usato con i suoi codici interni.

    Quasi tutti i programmi incorporano solo le lettere usate e senza tabella
    dei caratteri: la libreria non può riscriverci. Qui si ricava la tabella
    inversa da ToUnicode e si usano soltanto lettere già viste nel documento.
    """

    def __init__(self, xref: int, codes: dict[str, str], widths: dict[str, float]) -> None:
        self.xref, self.codes, self.widths = xref, codes, widths
        self.longest = max((len(c) for c in codes if c in widths), default=1)
        self.name = f"PgF{xref}"

    def register(self, page: pymupdf.Page) -> None:
        """Togliere il testo può scollegare il carattere dalla pagina: lo ricollega."""
        add_resource(page, "Font", self.name, self.xref)

    def split(self, text: str) -> list[str] | None:
        """Il testo nei pezzi che il carattere sa disegnare: lettere e legature come «fi»."""
        out, at = [], 0
        while at < len(text):
            piece = next((text[at:at + n] for n in range(min(self.longest, len(text) - at), 0, -1)
                          if text[at:at + n] in self.codes and text[at:at + n] in self.widths), None)
            if piece is None:
                if not text[at].isspace():
                    return None
                piece = text[at]
            out.append(piece)
            at += len(piece)
        return out

    def covers(self, text: str) -> bool:
        return self.split(text) is not None

    def text_length(self, text: str, size: float) -> float:
        return size * sum(self.widths.get(c, .27) for c in self.split(text) or text)

    def encode(self, text: str) -> str:
        return "".join(self.codes[c] for c in self.split(text) or ())

def _parse_tounicode(data: str) -> dict[str, str]:
    codes: dict[str, str] = {}

    def put(code: str, uni: str) -> None:
        try:
            char = bytes.fromhex(uni).decode("utf-16-be")
        except (ValueError, UnicodeDecodeError):
            return
        if 0 < len(char) < 5:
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


def clusters(chars: list[tuple[str, float, float]]) -> list[tuple[str, float, float]]:
    """Una legatura arriva come più lettere: la prima larga quanto il segno, le altre larghe zero."""
    out: list[tuple[str, float, float]] = []
    for c, x0, x1 in chars:
        if out and x1 - x0 < .01 and not c.isspace() and not out[-1][0].isspace():
            out[-1] = (out[-1][0] + c, out[-1][1], out[-1][2])
        else:
            out.append((c, x0, x1))
    return out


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
                        for part, x0, x1 in clusters([(c["c"], c["bbox"][0], c["bbox"][2]) for c in span["chars"]]):
                            if x1 > x0:
                                widths.setdefault(part, (x1 - x0) / span["size"])
        if all(c.isspace() or c in widths for c in text):
            break
    return widths


BASE14 = (("cour", ("cour", "cobo", "coit", "cobi")), ("times", ("tiro", "tibo", "tiit", "tibi")),
          ("helvetica|arial", ("helv", "hebo", "heit", "hebi")))


def _simple_font(doc: pymupdf.Document, font: tuple, codes: dict[str, str], widths: dict[str, float],
                 whole: bool) -> None:
    """Completa codici e larghezze di un carattere a un byte con ciò che dichiara il PDF.

    `whole`: il carattere non è un sottoinsieme, quindi ha tutte le lettere della sua codifica."""
    if whole:
        for k in range(32, 256):
            c = bytes([k]).decode("cp1252", "ignore")
            if c and c.isprintable():
                codes.setdefault(c, f"{k:02x}")
    kind, value = doc.xref_get_key(font[0], "Widths")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]))
    first = doc.xref_get_key(font[0], "FirstChar")[1]
    if kind in ("xref", "array") and first.isdigit():
        table = [float(v) for v in re.findall(r"-?[\d.]+", value)]
        for c, code in codes.items():
            k = int(code, 16) - int(first)
            if len(code) == 2 and 0 <= k < len(table) and table[k] > 0:
                widths.setdefault(c, table[k] / 1000)
        return
    low = font[3].lower()
    names = next((v for k, v in BASE14 if re.match(k, low)), None)
    if names and whole:
        metric = pymupdf.Font(names[("bold" in low) + 2 * bool(re.search("italic|oblique", low))])
        for c in codes:
            if len(c) == 1 and metric.has_glyph(ord(c)):
                widths.setdefault(c, metric.glyph_advance(ord(c)))


def _original_font(pdf: PdfDoc, i: int, style: Style, text: str) -> OriginalFont | None:
    if style.alpha < 1:
        return None
    wanted = style.font.split("+")[-1]
    fonts = [f for f in pdf.page(i).get_fonts(full=True)
             if f[3].split("+")[-1] == wanted and f[2] != "Type3"]
    widths = _seen_widths(pdf, i, wanted, text) if fonts else {}
    for f in fonts:
        kind, value = pdf.doc.xref_get_key(f[0], "ToUnicode")
        if kind == "xref":
            data = pdf.doc.xref_stream(int(value.split()[0])) or b""
            codes = _parse_tounicode(data.decode("latin-1"))
            if f[2] in ("TrueType", "Type1"):
                _simple_font(pdf.doc, f, codes, widths, False)
        elif f[2] in ("TrueType", "Type1") and f[5] == "WinAnsiEncoding" and len(fonts) == 1:
            codes = {}
            for c in widths:
                try:
                    codes[c] = c.encode("cp1252").hex()
                except UnicodeEncodeError:
                    continue
            _simple_font(pdf.doc, f, codes, widths, "+" not in f[3])
        else:
            continue
        font = OriginalFont(f[0], codes, widths)
        if font.covers(text):
            return font
    return None


_INK: dict[tuple, bool] = {}


def _inked(font: pymupdf.Font, chars: set[str], key: tuple) -> bool:
    """Vero se ogni lettera lascia davvero un segno: si disegnano in fila e si guarda casella per casella.

    Serve per i caratteri OpenType incorporati solo in parte da chi conserva i numeri dei segni (Chrome, MuPDF):
    le lettere non usate esistono ancora, ma vuote, e la libreria non lo dice."""
    todo = sorted(c for c in chars if (key, c) not in _INK)
    if todo:
        cell = 40
        doc = pymupdf.open()
        try:
            page = doc.new_page(width=cell * len(todo), height=cell)
            writer = pymupdf.TextWriter(page.rect)
            for k, c in enumerate(todo):
                writer.append((cell * k + 12, 28), c, font=font, fontsize=16)
            writer.write_text(page)
            pix = page.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False)
            rows = [pix.samples[y * pix.stride:y * pix.stride + pix.width] for y in range(pix.height)]
            for k, c in enumerate(todo):
                _INK[key, c] = any(min(row[cell * k:cell * (k + 1)]) < 200 for row in rows)
        except Exception:               # nel dubbio la lettera non c'è: si userà un altro carattere
            log.info("prova di disegno non riuscita", exc_info=True)
            for c in todo:
                _INK[key, c] = False
        finally:
            doc.close()
    return all(_INK[key, c] for c in chars)


def _has_all(font: pymupdf.Font, text: str, key: tuple | None = None) -> bool:
    """`key` distingue un carattere preso dal documento: solo per quelli si controlla anche il disegno."""
    chars = {c for c in text if not c.isspace()}
    boxes = set()
    for c in chars:
        if not font.has_glyph(ord(c)):
            return False
        # nei sottoinsiemi il glifo può esistere ma essere vuoto
        box = font.glyph_bbox(ord(c))
        if box.is_empty:
            return False
        boxes.add(tuple(box))
    if key is not None and chars and (len(boxes) == 1 and len(chars) > 1 or len(chars) == 1):
        return _inked(font, chars, key)     # caselle tutte uguali: è quella del carattere intero, non dice nulla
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
        if font and _has_all(font, text, (len(data), zlib.crc32(data))):
            return font
    return None


@dataclass
class Picked:
    """Il carattere scelto per scrivere e quanto somiglia a quello del documento."""
    font: pymupdf.Font | OriginalFont
    same: bool                      # è proprio quello del documento
    level: str = ""                 # altrimenti fontmatch.FAMILY, METRIC o SIMILAR
    name: str = ""                  # il carattere usato, da mostrare
    wanted: str = ""                # la famiglia che il documento chiedeva


def family_shown(name: str) -> str:
    """Il nome di famiglia da mostrare: «ABCDEF+TimesNewRomanPS-BoldMT» diventa «Times New Roman»."""
    base = re.split(r"[-,]", name.split("+")[-1])[0]
    base = re.sub(r"(PSMT|PS|MT)$", "", base)
    base = re.sub(r"(?i)[ ]?(bold|italic|oblique|regular|semibold|light|medium|black)+$", "", base).strip() or base
    return base if " " in base else re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", base).strip()


def pick(pdf: PdfDoc, i: int, style: Style, text: str, *, keep: bool = True) -> Picked:
    """Prima il carattere del documento; se non ha tutte le lettere, il più vicino fra quelli del computer."""
    if keep:
        font = _original_font(pdf, i, style, text) or _embedded_font(pdf, i, style, text)
        if font:
            return Picked(font, True)
    wanted = style.font.split("+")[-1]
    try:
        widths = _seen_widths(pdf, i, wanted, "")
    except Exception:       # le misure servono solo a scegliere meglio
        widths = {}
    found = fontmatch.find(style.font, text, bold=style.bold, italic=style.italic, widths=widths, mono=style.mono,
                           serif=style.serif)
    shown = family_shown(style.font)
    if found:
        return Picked(found.font, False, found.level, found.name, shown)
    family = "co" if style.mono else "ti" if style.serif else "he"
    variant = ("bi" if style.italic else "bo") if style.bold else ("it" if style.italic else
                                                                  {"co": "ur", "ti": "ro", "he": "lv"}[family])
    font = pymupdf.Font(family + variant)
    if not _has_all(font, text):
        bad = "".join(sorted({c for c in text if not c.isspace() and not font.has_glyph(ord(c))}))
        raise PdfError(tr("Nessun carattere disponibile contiene: {0}. Installa un carattere che li supporta, per "
                          "esempio Noto.").format(bad or tr('alcuni simboli')))
    return Picked(font, False, fontmatch.SIMILAR, font.name, shown)


def pick_font(pdf: PdfDoc, i: int, style: Style, text: str, *, keep: bool = True) -> tuple[
        pymupdf.Font | OriginalFont, bool]:
    """Restituisce (carattere, vero se è quello originale del documento)."""
    got = pick(pdf, i, style, text, keep=keep)
    return got.font, got.same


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


DRAW = re.compile(rb"/([^\s/<>\[\]()]+)\s+Do\b")


def _names(doc: pymupdf.Document, holder: int) -> dict[bytes, int]:
    """Nome e numero degli oggetti che una pagina o un modulo può disegnare."""
    kind, value = doc.xref_get_key(holder, "Resources")
    if kind == "null":
        value = _inherited(doc, holder)
        kind = "xref" if value.endswith(" R") else "dict"
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    m = re.search(r"/XObject\s*(?:(\d+) 0 R|<<(.*?)>>)", value, re.S)
    if not m:
        return {}
    body = doc.xref_object(int(m[1]), compressed=True) if m[1] else m[2]
    return {name.encode(): int(xref) for name, xref in re.findall(r"/([^\s/<>\[\]()]+)\s*(\d+) 0 R", body)}


def _find_draw(doc: pymupdf.Document, holder: int, streams: list[int], target: ImageTarget, seen: list[int],
               depth: int = 0) -> list[tuple[int, int, re.Match]] | None:
    """Percorso fino all'n-esima comparsa dell'immagine: (contenitore, flusso, comando) per ogni livello."""
    names = _names(doc, holder)
    for stream in streams:
        for m in DRAW.finditer(doc.xref_stream(stream) or b""):
            xref = names.get(m[1])
            if xref is None:
                continue
            if xref == target.xref:
                if seen[0] == target.index:
                    return [(holder, stream, m)]
                seen[0] += 1
            elif depth < 8 and doc.xref_get_key(xref, "Subtype")[1] == "/Form":
                inner = _find_draw(doc, xref, [xref], target, seen, depth + 1)
                if inner:
                    return [(holder, stream, m), *inner]
    return None


def _drop_draw(pdf: PdfDoc, page: pymupdf.Page, target: ImageTarget) -> None:
    """Toglie una sola comparsa dell'immagine, anche dentro moduli usati più volte: quelli si duplicano."""
    doc = pdf.doc
    path = _find_draw(doc, page.xref, page.get_contents(), target, [0])
    if not path:
        raise PdfError(tr("Non trovo questa immagine fra i comandi della pagina, quindi non posso toccarla."))

    def patch(stream: int, m: re.Match, new: bytes) -> None:
        data = doc.xref_stream(stream)
        doc.update_stream(stream, data[:m.start()] + new + data[m.end():])

    stream, m = path[0][1:]
    if len(path) == 1:
        patch(stream, m, b" " * (m.end() - m.start()))
        return
    copies = []
    for xref in [step[0] for step in path[1:]]:         # ogni modulo del percorso diventa una copia privata
        new = doc.get_new_xref()
        doc.update_object(new, doc.xref_object(xref))
        doc.update_stream(new, doc.xref_stream(xref))
        copies.append(new)
    patch(stream, m, f"/PgX{copies[0]} Do".encode())
    add_resource(page, "XObject", f"PgX{copies[0]}", copies[0])
    for level, holder in enumerate(copies):
        m = path[level + 1][2]
        if level + 1 == len(copies):
            patch(holder, m, b" " * (m.end() - m.start()))
        else:
            name = f"PgX{copies[level + 1]}"
            patch(holder, m, f"/{name} Do".encode())
            _form_resource(doc, holder, name, copies[level + 1])


def _form_resource(doc: pymupdf.Document, holder: int, name: str, xref: int) -> None:
    key = "Resources"
    for step in ("Resources", "XObject"):
        if step == "XObject":
            key = f"{key}/XObject" if key else "XObject"
        kind, value = doc.xref_get_key(holder, key)
        if kind == "xref":
            holder, key = int(value.split()[0]), ""
    doc.xref_set_key(holder, f"{key}/{name}" if key else name, f"{xref} 0 R")


def delete_image(pdf: PdfDoc, target: ImageTarget) -> None:
    with pdf.edit(tr("Elimina immagine"), {target.page}):
        _drop_draw(pdf, pdf.page(target.page), target)


def place_image(pdf: PdfDoc, target: ImageTarget, rect) -> None:
    """Sposta o ridimensiona senza ricomprimere: riusa la stessa immagine."""
    new = pymupdf.Rect(rect).normalize()
    if new.width < 2 or new.height < 2:
        raise PdfError(tr("L'immagine sarebbe troppo piccola."))
    with pdf.edit(tr("Sposta immagine"), {target.page}):
        page = pdf.page(target.page)
        infos = [x for x in page.get_image_info(xrefs=True) if x["xref"] == target.xref]
        shape = pymupdf.Matrix(infos[target.index]["transform"])
        rotation = page.rotation
        page.set_rotation(0)
        page.wrap_contents()
        _drop_draw(pdf, page, target)
        name = f"PgI{target.xref}"
        add_resource(page, "XObject", name, target.xref)
        old = target.bbox
        sx, sy = new.width / old.width, new.height / old.height
        # quadrato unitario PDF (y in su) -> pagina MuPDF (y in giù) -> nuova area -> PDF
        ctm = (pymupdf.Matrix(1, 0, 0, -1, 0, 1) * shape
               * pymupdf.Matrix(sx, 0, 0, sy, new.x0 - old.x0 * sx, new.y0 - old.y0 * sy)
               * ~page.transformation_matrix)
        cmd = b"\nq " + " ".join(f"{v:.5f}" for v in ctm).encode() + f" cm /{name} Do Q\n".encode()
        last = page.get_contents()[-1]
        pdf.doc.update_stream(last, pdf.doc.xref_stream(last) + cmd)
        page.set_rotation(rotation)


def replace_image(pdf: PdfDoc, target: ImageTarget, path: str) -> None:
    with pdf.edit(tr("Sostituisci immagine"), {target.page}):
        page = pdf.page(target.page)
        _drop_draw(pdf, page, target)
        insert_image(pdf, target.page, target.bbox, path)


def insert_image(pdf: PdfDoc, i: int, rect, path: str) -> None:
    with pdf.edit(tr("Inserisci immagine"), {i}):
        page = pdf.page(i)
        try:
            page.insert_image(pymupdf.Rect(rect).normalize(), filename=path, rotate=-page.rotation % 360)
        except Exception as exc:
            raise PdfError(tr("Non riesco a leggere questa immagine. Prova con PNG o JPEG.")) from exc


def insert_qr(pdf: PdfDoc, i: int, rect, text: str) -> None:
    """Codice QR quadrato, al centro del riquadro disegnato."""
    from .tools import qr_png
    data = qr_png(text)
    r = pymupdf.Rect(rect).normalize()
    side, mid = min(r.width, r.height) / 2, (r.tl + r.br) / 2
    page = pdf.page(i)
    with pdf.edit(tr("Codice QR"), {i}):
        page.insert_image((mid.x - side, mid.y - side, mid.x + side, mid.y + side), stream=data,
                          rotate=-page.rotation % 360)


def image_bytes(pdf: PdfDoc, target: ImageTarget) -> tuple[bytes, str]:
    pdf.require(pymupdf.PDF_PERM_COPY, tr("estrarre immagini"))
    data = pdf.doc.extract_image(target.xref)
    return data["image"], data["ext"]
