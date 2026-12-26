"""Esportazione in Word, Excel, HTML e Markdown.

Il PDF non conosce paragrafi né titoli: si ricostruiscono da posizione, corpo e stile.
Il risultato è testo che scorre, non una copia identica dell'impaginazione.
"""
from __future__ import annotations

import base64
import html
import io
import re
from collections import Counter
from dataclasses import dataclass, field

import pymupdf

from .engine import PdfError, group_lines
from .tools import Progress, quiet


@dataclass
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    color: int = 0


@dataclass
class Block:
    kind: str                           # para, table, image, break
    runs: list[Run] = field(default_factory=list)
    size: float = 0
    heading: int = 0
    bullet: bool = False
    rows: list[list[str]] = field(default_factory=list)
    image: bytes = b""
    width: float = 0

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


def ruled_tables(page: pymupdf.Page, strategy: str = "lines") -> list:
    """Tabelle vere: almeno due righe e due colonne, con qualcosa scritto dentro."""
    out = []
    # senza modello di analisi della pagina: non è nei pacchetti e scarterebbe tabelle vere
    finder = page.find_tables(strategy=strategy, use_layout=False)
    for t in finder.tables if finder else ():
        rows = [[(c or "").strip() for c in row] for row in t.extract()]
        if len(rows) > 1 and len(rows[0]) > 1 and any(any(r) for r in rows):
            out.append((pymupdf.Rect(t.bbox), rows))
    return out


def _png(data: bytes, ext: str) -> bytes:
    if ext in ("png", "jpeg", "jpg"):
        return data
    pix = pymupdf.Pixmap(data)
    if pix.colorspace and pix.colorspace.n > 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return pix.tobytes("png")


def _paragraph(lines: list[dict]) -> Block:
    runs: list[Run] = []
    for line in lines:
        first = True
        for s in line["spans"]:
            run = Run(s["text"], bool(s["flags"] & 16), bool(s["flags"] & 2), s["color"])
            if first and runs:
                last = runs[-1]
                if len(last.text) > 1 and last.text[-1] == "-" and last.text[-2].isalpha() and run.text[:1].islower():
                    last.text = last.text[:-1]
                elif not last.text.endswith(" "):
                    last.text += " "
            first = False
            if runs and (runs[-1].bold, runs[-1].italic, runs[-1].color) == (run.bold, run.italic, run.color):
                runs[-1].text += run.text
            else:
                runs.append(run)
    sizes = Counter()
    for line in lines:
        for s in line["spans"]:
            sizes[round(s["size"] * 2) / 2] += len(s["text"].strip())
    block = Block("para", runs, sizes.most_common(1)[0][0])
    if re.match(r"\s*[•◦▪‣·]\s", block.text):
        block.bullet = True
        runs[0].text = re.sub(r"^\s*[•◦▪‣·]\s*", "", runs[0].text)
    return block


def page_blocks(page: pymupdf.Page) -> list[Block]:
    tables = ruled_tables(page)
    done, out, lines = set(), [], []

    def flush() -> None:
        if lines:
            ids = group_lines([(pymupdf.Rect(ln["bbox"]), max(s["size"] for s in ln["spans"]), b,
                                "".join(s["text"] for s in ln["spans"])) for b, ln in lines])
            for k in dict.fromkeys(ids):
                out.append(_paragraph([ln for (_, ln), i in zip(lines, ids, strict=True) if i == k]))
            lines.clear()

    data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT | pymupdf.TEXT_PRESERVE_IMAGES)
    for n, block in enumerate(data["blocks"]):
        if block["type"] == 1:
            r = pymupdf.Rect(block["bbox"])
            if min(r.width, r.height) > 8:
                flush()
                out.append(Block("image", image=_png(block["image"], block["ext"]), width=r.width))
            continue
        for line in block["lines"]:
            if not "".join(s["text"] for s in line["spans"]).strip():
                continue
            mid = pymupdf.Rect(line["bbox"])
            mid = pymupdf.Point((mid.x0 + mid.x1) / 2, (mid.y0 + mid.y1) / 2)
            inside = next((k for k, (r, _) in enumerate(tables) if mid in r), None)
            if inside is None:
                lines.append((n, line))
            elif inside not in done:
                flush()
                done.add(inside)
                out.append(Block("table", rows=tables[inside][1]))
    flush()
    return out


def read(doc: pymupdf.Document, progress: Progress = quiet) -> list[Block]:
    out: list[Block] = []
    for i, page in enumerate(doc):
        if i:
            out.append(Block("break"))
        out += page_blocks(page)
        progress(i + 1, len(doc))
    sizes = Counter()
    for b in out:
        if b.kind == "para":
            sizes[b.size] += len(b.text)
    if not sizes and not any(b.kind == "table" for b in out):
        raise PdfError("Il documento non contiene testo: usa prima Riconosci testo.")
    body = sizes.most_common(1)[0][0] if sizes else 11
    big = sorted({b.size for b in out if b.kind == "para" and b.size > 1.15 * body and len(b.text) < 200}, reverse=True)
    for b in out:
        if b.kind == "para" and b.size in big and len(b.text) < 200 and not b.bullet:
            b.heading = min(3, big.index(b.size) + 1)
    return out


_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def to_docx(blocks: list[Block], title: str, size: tuple[float, float]) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor
    out = Document()
    out.core_properties.author = ""
    out.core_properties.title = title
    out.core_properties.comments = ""
    section = out.sections[0]
    section.page_width, section.page_height = Pt(size[0]), Pt(size[1])
    section.left_margin = section.right_margin = Pt(min(56, size[0] * .1))
    room = size[0] - 2 * min(56, size[0] * .1)
    for b in blocks:
        if b.kind == "break":
            out.add_page_break()
        elif b.kind == "image":
            try:
                out.add_picture(io.BytesIO(b.image), width=Pt(min(b.width, room)))
            except Exception:                       # formato che Word non accetta
                png = pymupdf.Pixmap(b.image).tobytes("png")
                out.add_picture(io.BytesIO(png), width=Pt(min(b.width, room)))
        elif b.kind == "table":
            table = out.add_table(rows=len(b.rows), cols=max(map(len, b.rows)), style="Table Grid")
            for r, row in enumerate(b.rows):
                for c, text in enumerate(row):
                    table.cell(r, c).text = _BAD_XML.sub("", text)
            out.add_paragraph()
        else:
            p = out.add_heading(level=b.heading) if b.heading else out.add_paragraph(
                style="List Bullet" if b.bullet else None)
            for r in b.runs:
                run = p.add_run(_BAD_XML.sub("", r.text))
                run.bold, run.italic = r.bold or None, r.italic or None
                run.font.size = Pt(b.size)
                if r.color or b.heading:
                    run.font.color.rgb = RGBColor.from_string(f"{r.color:06X}")
    buf = io.BytesIO()
    out.save(buf)
    return buf.getvalue()


def to_html(blocks: list[Block], title: str, lang: str) -> bytes:
    esc = html.escape
    out = [f'<!DOCTYPE html>\n<html lang="{esc(lang or "it")}">\n<head>\n<meta charset="utf-8">\n'
           f'<meta name="viewport" content="width=device-width">\n<title>{esc(title)}</title>\n<style>body{{max-width:'
           '46rem;margin:2rem auto;padding:0 1rem;font:1rem/1.6 sans-serif}img{max-width:100%}table{border-collapse:'
           'collapse}td,th{border:1px solid #888;padding:.3rem .6rem;text-align:left}</style>\n</head>\n<body>']
    listing = False
    for b in blocks:
        if b.bullet != listing:
            out.append("<ul>" if b.bullet else "</ul>")
            listing = b.bullet
        if b.kind == "image":
            kind = "png" if b.image[:4] == b"\x89PNG" else "jpeg"
            out.append(f'<p><img alt="" src="data:image/{kind};base64,{base64.b64encode(b.image).decode()}"></p>')
        elif b.kind == "table":
            rows = ["".join(f"<{t}>{esc(c)}</{t}>" for c in row) for k, row in enumerate(b.rows)
                    for t in ("th" if k == 0 else "td",)]
            out.append("<table>\n" + "\n".join(f"<tr>{r}</tr>" for r in rows) + "\n</table>")
        elif b.kind == "para":
            text = ""
            for r in b.runs:
                part = esc(r.text)
                part = f"<em>{part}</em>" if r.italic else part
                text += f"<strong>{part}</strong>" if r.bold and not b.heading else part
            tag = f"h{b.heading}" if b.heading else "li" if b.bullet else "p"
            out.append(f"<{tag}>{text.strip()}</{tag}>")
    if listing:
        out.append("</ul>")
    return "\n".join([*out, "</body>\n</html>\n"]).encode()


def _mark(text: str, sign: str) -> str:
    """I segni Markdown vanno attaccati alle parole, non agli spazi."""
    core = text.strip()
    return text.replace(core, f"{sign}{core}{sign}", 1) if core else text


def to_markdown(blocks: list[Block]) -> bytes:
    out = []
    for b in blocks:
        if b.kind == "table":
            width = max(map(len, b.rows))
            rows = [[c.replace("|", "\\|").replace("\n", "<br>") for c in r] + [""] * (width - len(r)) for r in b.rows]
            rows.insert(1, ["---"] * width)
            out.append("\n".join("| " + " | ".join(r) + " |" for r in rows))
        elif b.kind == "para":
            text = ""
            for r in b.runs:
                part = re.sub(r"([\\`*_\[\]<>])", r"\\\1", r.text)
                part = _mark(part, "*") if r.italic else part
                text += _mark(part, "**") if r.bold and not b.heading else part
            text = text.strip()
            if not b.heading and not b.bullet:
                text = re.sub(r"^(#|[+-] |\d+(?=[.)] ))", r"\\\1" if text[:1] in "#+-" else r"\1", text)
            out.append("#" * b.heading + " " + text if b.heading else f"- {text}" if b.bullet else text)
    return ("\n\n".join(out) + "\n").encode()


def _cell(text: str) -> tuple[object, str]:
    """Numeri veri per Excel. I casi ambigui (1.234, 00123) restano testo."""
    if re.fullmatch(r"-?(0|[1-9]\d{0,14})", text):
        return int(text), "0"
    if m := re.fullmatch(r"(-?)(\d{1,3}(?:\.\d{3})*|\d+),(\d{1,6})", text):
        return float(f"{m[1]}{m[2].replace('.', '')}.{m[3]}"), "#,##0." + "0" * len(m[3])
    return _BAD_XML.sub("", text), "@"


def tables(doc: pymupdf.Document, progress: Progress = quiet) -> tuple[list[tuple[int, list]], bool]:
    """Tabelle (pagina, righe). Se nessuna ha i bordi si prova dagli allineamenti: secondo valore True."""
    for guessed, strategy in ((False, "lines"), (True, "text")):
        found = []
        for i, page in enumerate(doc):
            found += [(i, rows) for _, rows in ruled_tables(page, strategy)]
            progress(i + 1, len(doc))
        if found:
            return found, guessed
    raise PdfError("Non ho trovato tabelle. Se è una scansione, usa prima Riconosci testo.")


def to_xlsx(found: list[tuple[int, list]]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    book = Workbook()
    book.remove(book.active)
    for n, (page, rows) in enumerate(found):
        sheet = book.create_sheet(f"Tabella {n + 1} (pag. {page + 1})")
        widths: Counter = Counter()
        for r, row in enumerate(rows, 1):
            for c, text in enumerate(row, 1):
                value, fmt = _cell(text)
                cell = sheet.cell(r, c)
                cell.value = value
                if isinstance(value, str):
                    cell.data_type = "s"            # «=1+1» resta testo, mai formula
                cell.number_format = fmt
                if r == 1:
                    cell.font = Font(bold=True)
                widths[c] = max(widths[c], min(60, len(text) + 2))
        for c, w in widths.items():
            sheet.column_dimensions[get_column_letter(c)].width = w
        sheet.freeze_panes = "A2"
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()

