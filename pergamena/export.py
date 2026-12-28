"""Conversioni in Excel, HTML, EPUB, Markdown e OpenDocument. Word è in word.py, PowerPoint in slides.py.

Partono tutte dalla lettura della pagina fatta in layout.py: paragrafi, titoli, elenchi, tabelle e colonne.
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import re
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import pymupdf

from . import tools
from .engine import PdfError
from .i18n import tr
from .layout import Cell, Columns, Layout, Look, Para, Picture, Span, Table, image_kind, walk
from .tools import Progress, quiet

_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def recognise(doc: pymupdf.Document, langs: str, progress: Progress = quiet) -> int:
    """Aggiunge il testo alle pagine che sono solo fotografie. Lavora sulla copia da convertire."""
    from . import ocr, scanprep
    todo = [i for i, page in enumerate(doc) if not page.get_text().strip() and page.get_images()]
    for n, i in enumerate(todo):
        page = doc[i]
        if page.rotation:
            page.remove_rotation()
        data, matrix = ocr.read(scanprep.capture(page, ocr.DPI), langs)
        if matrix.a > 0 and abs(matrix.b) < .002 * matrix.a:
            ocr.place(page, data, matrix)
        else:
            # Pagina storta o capovolta: in un documento da modificare il testo deve stare dritto, quindi nella
            # copia la pagina diventa la sua immagine raddrizzata, con il testo sopra.
            layer = pymupdf.open("pdf", data)
            pix = page.get_pixmap(matrix=matrix * pymupdf.Matrix(.5, .5), alpha=False)
            fresh = doc.new_page(i + 1, width=layer[0].rect.width, height=layer[0].rect.height)
            fresh.insert_image(fresh.rect, pixmap=pix)
            fresh.show_pdf_page(fresh.rect, layer, 0)
            layer.close()
            doc.delete_page(i)
        progress(n + 1, len(todo))
    return len(todo)


def require_text(layout: Layout) -> None:
    if layout.fixed and any(s.paras or s.image for page in layout.pages for s in page.shapes):
        return
    if not any(p.text.strip() for page in layout.pages for p in walk(page.blocks)) and not any(
            isinstance(b, Picture) for page in layout.pages for b in page.blocks):
        raise PdfError(tr("Il documento non contiene testo: usa prima Riconosci testo."))


# ---------------------------------------------------------------- HTML
def _hex(color: int) -> str:
    return f"#{color:06x}"


def _uri(data: bytes) -> str:
    return f"data:image/{image_kind(data)};base64,{base64.b64encode(data).decode()}"


NUMBERS = {"lowerLetter": "a", "upperLetter": "A", "lowerRoman": "i", "upperRoman": "I"}


class _Html:
    def __init__(self, layout: Layout) -> None:
        self.layout = layout
        self.out: list[str] = []
        self.cell = 0                                   # quante celle ci stanno intorno
        self.open: list[tuple[object, str]] = []        # elenchi aperti: chi sono e con che etichetta

    def look(self, look: Look, base: Look) -> str:
        css = []
        if look.font != base.font:
            css.append(f"font-family:'{look.font}',sans-serif")
        if look.size != base.size and not look.script:
            css.append(f"font-size:{look.size:g}pt")
        if look.color != base.color:
            css.append(f"color:{_hex(look.color)}")
        if look.shade >= 0:
            css.append(f"background:{_hex(look.shade)}")
        return ";".join(css)

    def runs(self, runs: list[Span], base: Look, bold: bool = False) -> str:
        text = ""
        for s in runs:
            part = html.escape(s.text)
            for on, tag in ((s.look.script > 0, "sup"), (s.look.script < 0, "sub"), (s.look.strike, "s"),
                            (s.look.underline and not s.look.link, "u"), (s.look.italic, "em"),
                            (s.look.bold and not bold, "strong")):
                if on and part.strip():
                    part = f"<{tag}>{part}</{tag}>"
            if css := self.look(s.look, base):
                part = f"<span style=\"{css}\">{part}</span>"
            if s.look.link:
                part = f'<a href="{html.escape(s.look.link)}">{part}</a>'
            text += part
        return text.strip()

    def close(self, keep: int = 0) -> None:
        while len(self.open) > keep:
            self.out.append(f"</{self.open.pop()[1]}>")

    def para(self, p: Para) -> None:
        body = self.layout.body
        css = []
        if p.align != "left":
            css.append(f"text-align:{p.align}")
        look = p.look
        if look.size and p.step:
            css.append(f"line-height:{p.step / look.size:.2f}")
        inner = replace_look(body, look)
        if whole := self.look(look, body):
            css.append(whole)
        if p.heading and look.size == body.size:        # i titoli della pagina web sarebbero più grandi
            css.append(f"font-size:{look.size:g}pt")
        if self.cell and len(p.lines) == 1:
            css.append("white-space:nowrap")
        if p.border:
            css.append(f"border-bottom:{max(.5, p.border.width):.1f}pt solid {_hex(p.border.color)}")
        if p.bar:
            css.append(f"border-left:{max(1, p.bar.width):.1f}pt solid {_hex(p.bar.color)};padding-left:8pt")
        if p.listing:
            group, level, kind, start = p.listing
            tag = "ul" if kind == "bullet" else "ol"
            key = (tag, level) if tag == "ul" else (group, level)
            while self.open and self.open[-1][0] != key and len(self.open) > level:
                self.out.append(f"</{self.open.pop()[1]}>")
            if not self.open or self.open[-1][0] != key:
                extra = "" if tag == "ul" else f' type="{NUMBERS.get(kind[0], "1")}"' + (
                    f' start="{start}"' if start > 1 else "")
                self.out.append(f"<{tag}{extra}>")
                self.open.append((key, tag))
            style = f' style="{";".join(css)}"' if css else ""
            self.out.append(f"<li{style}>{self.runs(p.runs, inner)}</li>")
            return
        self.close()
        css.append(f"margin:{max(0, p.before):.0f}pt {max(0, p.right):.0f}pt 0 {max(0, p.left):.0f}pt")
        if abs(p.first) > .7:
            css.append(f"text-indent:{p.first:.0f}pt")
        tag = f"h{p.heading}" if p.heading else "p"
        self.out.append(f'<{tag} style="{";".join(css)}">{self.runs(p.runs, inner, bool(p.heading))}</{tag}>')

    def table(self, t: Table) -> None:
        total = sum(t.widths) or 1
        plain = not any(c.edges or c.fill >= 0 for c in t.cells)
        self.out.append(f'<table{" role=presentation" if plain else ""} style="width:{total:.0f}pt;'
                        f'margin-top:{max(0, t.before):.0f}pt"><colgroup>'
                        + "".join(f"<col style=\"width:{100 * w / total:.1f}%\">" for w in t.widths) + "</colgroup>")
        row = -1
        for c in t.cells:
            while row < c.row:
                self.out.append("<tr>" if row < 0 else "</tr>\n<tr>")
                row += 1
            css = [f"padding:2pt {max(2, t.pad):.0f}pt", f"vertical-align:{'middle' if c.middle else 'top'}"]
            css += [f"border-{side}:{max(.5, e.width):.1f}pt solid {_hex(e.color)}" for side, e in c.edges.items()]
            if c.fill >= 0:
                css.append(f"background:{_hex(c.fill)}")
            tag = "td" if plain or c.row or len(t.heights) < 2 else "th"
            spans = (f' rowspan="{c.rows}"' if c.rows > 1 else "") + (f' colspan="{c.cols}"' if c.cols > 1 else "")
            self.out.append(f'<{tag}{spans} style="{";".join(css)}">')
            self.cell += 1
            self.blocks(c.blocks)
            self.cell -= 1
            self.out.append(f"</{tag}>")
        self.out.append("</tr></table>")

    def blocks(self, blocks: list) -> None:
        for b in blocks:
            if isinstance(b, Para):
                self.para(b)
                continue
            self.close()
            if isinstance(b, Picture):
                self.out.append(f'<p style="text-align:{b.align}"><img alt="" style="width:{b.rect.width:.0f}pt" '
                                f'src="{_uri(b.data)}"></p>')
            elif isinstance(b, Table):
                self.table(b)
            elif isinstance(b, Columns):
                self.out.append('<div class="colonne">')
                for _, _, inner in b.boxes:
                    self.out.append("<div>")
                    self.blocks(inner)
                    self.out.append("</div>")
                self.out.append("</div>")
        self.close()


def replace_look(body: Look, look: Look) -> Look:
    """L'aspetto già dato dal paragrafo: sui pezzi di testo si scrive solo ciò che cambia."""
    return Look(look.font, look.size, body.bold, body.italic, look.color)


def _css(layout: Layout) -> str:
    body = layout.body
    return (f"font:{body.size:g}pt '{body.font}',sans-serif;color:{_hex(body.color)}}}\n"
            "img{max-width:100%;height:auto}table{border-collapse:collapse;max-width:100%}th{text-align:left}"
            "ul,ol{margin:0}.colonne{display:flex;flex-wrap:wrap;gap:1.5rem}.colonne>div{flex:1 1 14rem}"
            "hr.pagina{border:0;margin:2rem 0}\n")


def _page_html(w: _Html, page) -> None:
    for s in page.shapes:
        if s.image and not s.behind:
            w.out.append(f"<p><img alt=\"\" style=\"width:{s.rect.width:.0f}pt\" src=\"{_uri(s.image)}\"></p>")
    w.blocks(page.blocks)


def to_html(layout: Layout, title: str, lang: str) -> bytes:
    page = layout.pages[0]
    left, _, right, _ = layout.margins.get((round(page.width), round(page.height)), (56, 56, 56, 56))
    w = _Html(layout)
    for n, page in enumerate(layout.pages):
        if n:
            w.out.append('<hr class="pagina">')
        _page_html(w, page)
    head = (f'<!DOCTYPE html>\n<html lang="{html.escape(lang or "it")}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width">\n<title>{html.escape(title)}</title>\n<style>\n'
            f"body{{max-width:{page.width - left - right:.0f}pt;margin:2rem auto;padding:0 1rem;{_css(layout)}"
            "</style>\n</head>\n<body>\n")
    return (head + "\n".join(w.out) + "\n</body>\n</html>\n").encode()


# ---------------------------------------------------------------- EPUB
def to_epub(layout: Layout, title: str, lang: str) -> bytes:
    """Libro EPUB 3: un capitolo per ogni titolo principale, con l'indice."""
    from lxml import etree
    from lxml import html as parser
    lang = lang or "it"
    levels = [p.heading for page in layout.pages for b in page.blocks for p in walk([b]) if p.heading]
    top = min(levels, default=0)
    if top and levels.count(top) == 1 and len(set(levels)) > 1:
        top = sorted(set(levels))[1]                    # un solo titolo grande: è quello del documento
    chapters: list[tuple[str, list[str]]] = [(title, [])]
    for page in layout.pages:
        part: list = []

        def flush(page=page, part=part) -> None:
            w = _Html(layout)
            _page_html(w, replace(page, blocks=list(part), shapes=page.shapes if not chapters[-1][1] else []))
            chapters[-1][1].extend(w.out)
            part.clear()
        for b in page.blocks:
            if isinstance(b, Para) and b.heading and b.heading <= top:
                flush()
                if chapters[-1][1]:
                    chapters.append((b.text.strip(), []))
                else:
                    chapters[-1] = (b.text.strip(), [])
            part.append(b)
        flush()
    chapters = [c for c in chapters if c[1]] or chapters
    media: dict[str, bytes] = {}

    def xhtml(name: str, body: str, extra: str = "") -> bytes:
        tree = parser.document_fromstring(f"<html><head><title>{html.escape(_BAD_XML.sub('', name))}</title>"
                                          f"<link rel='stylesheet' href='stile.css'></head><body>{body}</body></html>")
        for image in tree.iter("img"):
            data = base64.b64decode(image.get("src").split(",", 1)[1])
            file = f"img-{hashlib.sha1(data).hexdigest()[:16]}.{image_kind(data)}"
            media[file] = data
            image.set("src", file)
        text = etree.tostring(tree, method="xml", encoding="unicode").split(">", 1)[1]
        return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml" '
                f'xml:lang="{html.escape(lang)}" lang="{html.escape(lang)}"{extra}>{text}').encode()

    files = {f"c{n + 1}.xhtml": xhtml(name, "\n".join(body)) for n, (name, body) in enumerate(chapters)}
    index = "".join(f'<li><a href="c{n + 1}.xhtml">{html.escape(name)}</a></li>'
                    for n, (name, _) in enumerate(chapters))
    files["indice.xhtml"] = xhtml(tr("Indice"),
                                  tr("<nav epub:type=\"toc\"><h1>Indice</h1><ol>{0}</ol></nav>").format(index),
                                  ' xmlns:epub="http://www.idpf.org/2007/ops"')
    files["stile.css"] = f"body{{margin:5%;{_css(layout)}".encode()
    items = "".join(f"<item id=\"c{n + 1}\" href=\"c{n + 1}.xhtml\" media-type=\"application/xhtml+xml\"/>"
                    for n in range(len(chapters)))
    items += ''.join(f'<item id="{Path(n).stem}" href="{n}" media-type="image/{Path(n).suffix[1:]}"/>' for n in media)
    package = (f'<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
               f'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">'
               f'urn:uuid:{uuid.uuid4()}</dc:identifier><dc:title>{html.escape(_BAD_XML.sub("", title))}</dc:title>'
               f'<dc:language>{html.escape(lang)}</dc:language><meta property="dcterms:modified">'
               f'{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}</meta></metadata><manifest>'
               '<item id="indice" href="indice.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
               f'<item id="stile" href="stile.css" media-type="text/css"/>{items}</manifest><spine>'
               + "".join(f"<itemref idref=\"c{n + 1}\"/>" for n in range(len(chapters))) + "</spine></package>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)      # deve essere il primo, non compresso
        z.writestr("META-INF/container.xml", ('<?xml version="1.0"?>\n<container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="libro/libro.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>'))
        z.writestr("libro/libro.opf", package)
        for name, data in {**files, **media}.items():
            z.writestr(f"libro/{name}", data)
    return buf.getvalue()


# ---------------------------------------------------------------- Markdown
def _mark(text: str, sign: str) -> str:
    """I segni Markdown vanno attaccati alle parole, non agli spazi."""
    core = text.strip()
    return text.replace(core, f"{sign}{core}{sign}", 1) if core else text


def _md_text(p: Para) -> str:
    text = ""
    for s in p.runs:
        part = re.sub(r"([\\`*_\[\]<>])", r"\\\1", s.text.replace("\t", " "))
        part = _mark(part, "*") if s.look.italic else part
        part = _mark(part, "**") if s.look.bold and not p.heading else part
        text += f"[{part.strip()}]({s.look.link})" if s.look.link else part
    return text.strip()


def grid(t: Table) -> list[list[str]]:
    rows = [["" for _ in t.widths] for _ in t.heights]
    for c in t.cells:
        rows[c.row][c.col] = "\n".join(p.text.strip() for p in walk(c.blocks) if p.text.strip())
    return rows


def _md_blocks(blocks: list) -> list[str]:
    out: list[str] = []
    listing = False
    for b in blocks:
        item = isinstance(b, Para) and b.listing
        if isinstance(b, Table):
            if any(c.edges or c.fill >= 0 for c in b.cells) or len(b.heights) > 2:
                rows = [[c.replace("|", "\\|").replace("\n", "<br>") for c in r] for r in grid(b)]
                rows.insert(1, ["---"] * len(b.widths))
                out.append("\n".join("| " + " | ".join(r) + " |" for r in rows))
            else:                                       # tabella usata solo per affiancare
                for c in b.cells:
                    out += _md_blocks(c.blocks)
        elif isinstance(b, Columns):
            for _, _, inner in b.boxes:
                out += _md_blocks(inner)
        elif isinstance(b, Para) and b.text.strip():
            text = _md_text(b)
            if item:
                _, level, kind, _ = b.listing
                text = "   " * level + ("- " if kind == "bullet" else f"{b.marker.strip('()')} ") + text
                if listing:
                    out[-1] += "\n" + text
                    continue
            elif b.heading:
                text = "#" * b.heading + " " + text
            else:
                text = re.sub(r"^(#|[+-] |\d+(?=[.)] ))", r"\\\1" if text[:1] in "#+-" else r"\1", text)
            out.append(text)
        listing = item
    return out


def to_markdown(layout: Layout) -> bytes:
    out = [part for page in layout.pages for part in _md_blocks(page.blocks)]
    return ("\n\n".join(out) + "\n").encode()


# ---------------------------------------------------------------- Excel
@dataclass
class Sheet:
    page: int
    table: Table


def _cell(text: str) -> tuple[object, str]:
    """Numeri veri per Excel. I casi ambigui (1.234, 00123) restano testo."""
    if re.fullmatch(r"-?(0|[1-9]\d{0,14})", text):
        return int(text), "0"
    if m := re.fullmatch(r"(-?)(?:€ ?)?(\d{1,3}(?:\.\d{3})*|\d+),(\d{1,6})(?: ?([€%]))?", text):
        value = float(f"{m[1]}{m[2].replace('.', '')}.{m[3]}")
        shape = "#,##0." + "0" * len(m[3])
        if m[4] == "%":
            return value / 100, "0." + "0" * len(m[3]) + "%"
        return value, shape + (' "€"' if "€" in text else "")
    return _BAD_XML.sub("", text), "@"


def _guess(doc: pymupdf.Document, progress: Progress) -> list[Sheet]:
    """Nessun bordo da nessuna parte: si prova dagli allineamenti del testo."""
    out = []
    for i, page in enumerate(doc):
        finder = page.find_tables(strategy="text", use_layout=False)
        for t in finder.tables if finder else ():
            rows = [[(c or "").strip() for c in row] for row in t.extract()]
            if len(rows) < 2 or len(rows[0]) < 2 or not any(any(r) for r in rows):
                continue
            size = pymupdf.Rect(t.bbox)
            cells = [Cell(r, c, 1, 1, size, [Para([], runs=[Span(text, Look(bold=not r), 0, 0)])])
                     for r, row in enumerate(rows) for c, text in enumerate(row)]
            out.append(Sheet(i, Table(size, [size.width / len(rows[0])] * len(rows[0]), [15.0] * len(rows), cells)))
        progress(i + 1, len(doc))
    return out


def tables(doc: pymupdf.Document, layout: Layout, progress: Progress = quiet) -> tuple[list[Sheet], bool]:
    """Le tabelle del documento; il secondo valore dice se le colonne sono solo dedotte."""
    def inside(blocks: list):
        for b in blocks:
            if isinstance(b, Table):
                ruled = any(c.edges or c.fill >= 0 for c in b.cells)
                if len(b.cells) > 1 and (ruled or (len(b.heights) > 1 and len(b.widths) > 1)):
                    yield b, ruled
                else:
                    for c in b.cells:
                        yield from inside(c.blocks)
            elif isinstance(b, Columns):
                for _, _, inner in b.boxes:
                    yield from inside(inner)

    every = [(Sheet(n, t), ruled) for n, page in enumerate(layout.pages) for t, ruled in inside(page.blocks)]
    if found := [s for s, ruled in every if ruled]:
        return found, False
    if every:
        return [s for s, _ in every], True
    if found := _guess(doc, progress):
        return found, True
    raise PdfError(tr("Non ho trovato tabelle. Se è una scansione, usa prima Riconosci testo."))


def to_xlsx(found: list[Sheet]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    book = Workbook()
    book.remove(book.active)
    for n, item in enumerate(found):
        t = item.table
        sheet = book.create_sheet(tr("Tabella {0} (pag. {1})").format(n + 1, item.page + 1))
        rows = grid(t)
        for c in t.cells:
            value, fmt = _cell(rows[c.row][c.col])
            cell = sheet.cell(c.row + 1, c.col + 1)
            cell.value = value
            if isinstance(value, str):
                cell.data_type = "s"                    # «=1+1» resta testo, mai formula
            cell.number_format = fmt
            paras = list(walk(c.blocks))
            if paras:
                look = paras[0].look
                cell.font = Font(name=look.font, size=look.size, bold=look.bold, italic=look.italic,
                                 color=f"FF{look.color:06X}")
            align = paras[0].align if paras else "left"
            cell.alignment = Alignment(horizontal=align if align != "left" else None, wrap_text="\n" in str(value) or (
                bool(paras) and len(paras[0].lines) > 1), vertical="center" if c.middle else "top")
            if c.fill >= 0:
                cell.fill = PatternFill("solid", fgColor=f"FF{c.fill:06X}")
            sides = {k: Side("thin" if e.width < 1.2 else "medium", color=f"FF{e.color:06X}")
                     for k, e in c.edges.items()}
            for r in range(c.row, c.row + c.rows):      # il bordo di una cella unita va dato a tutte le sue parti
                for k in range(c.col, c.col + c.cols):
                    if sides:
                        sheet.cell(r + 1, k + 1).border = Border(**sides)
            if c.rows > 1 or c.cols > 1:
                sheet.merge_cells(start_row=c.row + 1, start_column=c.col + 1, end_row=c.row + c.rows,
                                  end_column=c.col + c.cols)
        for k, w in enumerate(t.widths):
            text = max((len(line) for r in rows for line in r[k].split("\n")), default=0)
            sheet.column_dimensions[get_column_letter(k + 1)].width = max(4, min(70, max(w / 5.6, min(text, 18) + 2)))
        if len(rows) > 2:
            sheet.freeze_panes = "A2"
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- passando da LibreOffice
# formato: (da quale documento nostro, filtro)
OPEN = {"odt": "docx", "rtf": "docx", "doc": "docx", "ods": "xlsx", "xls": "xlsx", "odp": "pptx", "ppt": "pptx"}


def through_office(data: bytes, source: str, kind: str) -> bytes:
    """I formati di LibreOffice e quelli vecchi di Office li scrive LibreOffice, da Word, Excel o PowerPoint."""
    if not tools.find_office():
        raise PdfError(tr("Per il formato {0} serve LibreOffice, che non è installato. Il formato {1} non ne ha "
                          "bisogno e LibreOffice lo apre comunque.").format(kind.upper(), source.upper()))
    with tempfile.TemporaryDirectory(prefix="pergamena-lo-", ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / f"doc.{source}"
        path.write_bytes(data)
        return tools.office_convert(path, Path(tmp) / "out", kind).read_bytes()
