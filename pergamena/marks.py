"""Segni sulla pagina oltre a quelli semplici di engine.py: risposte ai commenti, forme a più punti,
misure in scala, spunte, firme disegnate, collegamenti."""
from __future__ import annotations

import csv
import html
import io
import json
import math
import re
from datetime import datetime

import pymupdf

from .engine import AnnotInfo, PdfDoc, PdfError
from .i18n import tr

ANNOTATE = pymupdf.PDF_PERM_ANNOTATE
UNITS = {"mm": 72 / 25.4, "cm": 72 / 2.54, "m": 7200 / 2.54, "km": 7_200_000 / 2.54, "in": 72.0, "ft": 864.0}
STATES = {"Accepted": tr("Accettato"), "Rejected": tr("Rifiutato"), "Completed": tr("Completato"),
          "Cancelled": tr("Annullato")}
_num = "{:.3f}".format


def _new(pdf: PdfDoc, data: str, stream: bytes | None = None) -> int:
    xref = pdf.doc.get_new_xref()
    pdf.doc.update_object(xref, data)
    if stream is not None:
        pdf.doc.update_stream(xref, stream, new=1)
    return xref


def _appearance(pdf: PdfDoc, annot_xref: int) -> int:
    kind, value = pdf.doc.xref_get_key(annot_xref, "AP/N")
    return int(value.split()[0]) if kind == "xref" else 0


# ---------------------------------------------------------------- risposte e stato
def _answer(pdf: PdfDoc, a: AnnotInfo, text: str, author: str):
    """Un commento legato a un altro: i programmi lo mostrano nell'elenco, non sulla pagina."""
    page = pdf.doc[a.page]
    annot = page.add_text_annot(a.rect.tl, text)
    annot.set_info(content=text, title=author)
    annot.update()
    xref, doc = annot.xref, pdf.doc
    doc.xref_set_key(xref, "IRT", f"{a.xref} 0 R")
    doc.xref_set_key(xref, "RT", "/R")
    doc.xref_set_key(xref, "F", "28")
    look = _appearance(pdf, xref)
    if look:
        doc.update_stream(look, b" ")
    return annot


def reply(pdf: PdfDoc, a: AnnotInfo, text: str, author: str = "") -> int:
    with pdf.edit(tr("Rispondi al commento"), {a.page}, need=ANNOTATE):
        return _answer(pdf, a, text, author).xref


def set_state(pdf: PdfDoc, a: AnnotInfo, state: str, author: str = "") -> None:
    """Stato secondo il modello «Review» di Acrobat; `None` riapre il commento."""
    with pdf.edit(tr("Cambia stato del commento"), {a.page}, need=ANNOTATE):
        xref = _answer(pdf, a, STATES.get(state, tr("Riaperto")), author).xref
        pdf.doc.xref_set_key(xref, "StateModel", "(Review)")
        pdf.doc.xref_set_key(xref, "State", f"({state or 'None'})")
        pdf.doc.xref_set_key(xref, "F", "30")


def marked_text(pdf: PdfDoc, a: AnnotInfo) -> str:
    """Le parole coperte da un'evidenziazione o da una sottolineatura."""
    if a.kind not in ("Highlight", "Underline", "StrikeOut", "Squiggly"):
        return ""
    page = pdf.doc[a.page]
    annot = page.load_annot(a.xref)
    points = (annot.vertices or []) if annot else []
    quads = [pymupdf.Quad(points[k:k + 4]).rect for k in range(0, len(points) - 3, 4)]
    chars = [c for c in pdf.chars(a.page)
             if any((c.rect.x0 + c.rect.x1) / 2 >= q.x0 and (c.rect.x0 + c.rect.x1) / 2 <= q.x1
                    and q.y0 <= (c.rect.y0 + c.rect.y1) / 2 <= q.y1 for q in quads)]
    return " ".join(pdf.chars_text(chars).split())


def when(date: str) -> str:
    """Da «D:20261227…» a una data che si legge."""
    m = re.match(r"D:(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?", date or "")
    if not m:
        return ""
    y, mo, d, h, mi = m.groups()
    text = "/".join(v for v in (d, mo, y) if v)
    return f"{text} {h}:{mi}" if h and mi else text


def summary(pdf: PdfDoc, path: str) -> int:
    """Riepilogo dei commenti in HTML, CSV o testo, secondo l'estensione. Restituisce quanti sono."""
    rows = []
    for i in range(pdf.count):
        for a in pdf.annots(i):
            if a.kind == "Redact":
                continue
            rows.append((i + 1, a.name, a.author, when(a.date), STATES.get(a.state, ""), marked_text(pdf, a),
                         a.text, [(r.author, when(r.date), r.text) for r in a.replies]))
    if not rows:
        raise PdfError(tr("Non ci sono ancora commenti da raccogliere."))
    kind = path.rsplit(".", 1)[-1].lower()
    if kind == "csv":
        out = io.StringIO()
        w = csv.writer(out, delimiter=";")
        w.writerow((tr("Pagina"), tr("Tipo"), tr("Autore"), tr("Data"), tr("Stato"), tr("Testo segnato"),
                    tr("Commento"), tr("Risposte")))
        for *cells, answers in rows:
            line = [*cells, "\n".join(f"{who or tr('Senza nome')}: {text}" for who, _, text in answers)]
            # una cella che inizia così verrebbe eseguita come formula dal foglio di calcolo
            w.writerow([f"'{c}" if isinstance(c, str) and c[:1] in ("=", "+", "-", "@") else c for c in line])
        data = "\ufeff" + out.getvalue()
    elif kind in ("html", "htm"):
        esc, parts, reply = html.escape, [], tr("Risposta")
        for page, name, who, date, state, mark, text, answers in rows:
            head = ", ".join(v for v in (tr("Pagina {0}").format(page), name, who, date, state) if v)
            parts.append(f"<article><h2>{esc(head)}</h2>" + (f"<blockquote>{esc(mark)}</blockquote>" if mark else "")
                         + (f"<p>{esc(text)}</p>" if text else "") + "".join(
                             f"<p class=r><b>{esc(', '.join(v for v in (w, d) if v) or reply)}:</b> {esc(t)}</p>"
                             for w, d, t in answers) + "</article>")
        title = esc(tr("Commenti di {0}").format(pdf.title))
        data = (f"<!doctype html><html lang=it><meta charset=utf-8><title>{title}</title><style>"
                "body{font:16px/1.5 sans-serif;max-width:46em;margin:2em auto;padding:0 1em;color:#222;background:#fff}"
                "h2{font-size:1em;margin:0}article{border-top:1px solid #888;padding:.8em 0}p{white-space:pre-wrap}"
                "blockquote{margin:.5em 0;padding-left:.8em;border-left:4px solid #b57b00}.r{margin-left:1.5em}"
                f"</style><h1>{title}</h1>{''.join(parts)}</html>")
    else:
        parts = [tr("Commenti di {0}").format(pdf.title)]
        for page, name, who, date, state, mark, text, answers in rows:
            parts.append(", ".join(v for v in (tr("Pagina {0}").format(page), name, who, date, state) if v))
            parts += [f"  «{mark}»"] * bool(mark) + [f"  {text}"] * bool(text)
            parts += [f"    {w or tr('Risposta')}: {t}" for w, _, t in answers]
        data = "\n".join(parts) + "\n"
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(data)
    return len(rows)


# ---------------------------------------------------------------- forme
def add_points(pdf: PdfDoc, i: int, kind: str, points: list, color: tuple, width: float = 2, author: str = "") -> int:
    """Linea spezzata, poligono o nuvoletta di revisione."""
    names = {"polyline": tr("Linea spezzata"), "polygon": tr("Poligono"), "cloud": tr("Nuvola di revisione")}
    if len(points) < (2 if kind == "polyline" else 3):
        raise PdfError(tr("Servono almeno due punti.") if kind == "polyline" else tr("Servono almeno tre punti."))
    with pdf.edit(names[kind], {i}, need=ANNOTATE):
        page = pdf.doc[i]
        annot = (page.add_polyline_annot if kind == "polyline" else page.add_polygon_annot)(points)
        annot.set_colors(stroke=color)
        annot.set_border(width=width, clouds=2 if kind == "cloud" else -1)
        return pdf._finish(page, annot, "", author)


def add_area(pdf: PdfDoc, i: int, rect, color: tuple, author: str = "") -> int:
    """Evidenziatore su un'area, utile dove non c'è testo da scegliere: foto, grafici, scansioni."""
    with pdf.edit(tr("Evidenzia area"), {i}, need=ANNOTATE):
        page = pdf.doc[i]
        annot = page.add_rect_annot(pymupdf.Rect(rect))
        annot.set_colors(stroke=color, fill=color)
        annot.set_border(width=0)
        annot.set_blendmode(pymupdf.PDF_BM_Multiply)
        return pdf._finish(page, annot, "", author, opacity=.45, blend_mode=pymupdf.PDF_BM_Multiply)


def add_callout(pdf: PdfDoc, i: int, tip: tuple, rect, text: str, color: tuple, author: str = "") -> int:
    """Un riquadro di testo con la freccia che parte da `tip`."""
    with pdf.edit(tr("Aggiungi richiamo"), {i}, need=ANNOTATE):
        page = pdf.doc[i]
        r, p = pymupdf.Rect(rect), pymupdf.Point(tip)
        middle = (r.y0 + r.y1) / 2
        side = r.x0 if p.x < (r.x0 + r.x1) / 2 else r.x1
        knee = pymupdf.Point(side + (-14 if side == r.x0 else 14), middle)
        annot = page.add_freetext_annot(r, text, fontsize=11, text_color=(.1, .13, .19), fill_color=(1, 1, .88),
                                        border_width=1, callout=(p, knee, pymupdf.Point(side, middle)),
                                        line_end=pymupdf.PDF_ANNOT_LE_OPEN_ARROW, rotate=page.rotation)
        annot.set_info(content=text, title=author)
        return annot.xref


TICKS = {"check": (((0, .55), (.36, .95), (1, .08)),), "cross": (((.08, .08), (.92, .92)), ((.92, .08), (.08, .92))),
         "dot": (((.5, .5), (.5, .501)),)}


def add_tick(pdf: PdfDoc, i: int, kind: str, at, color: tuple, size: float = 12, author: str = "") -> int:
    """Spunta, croce o punto pieno centrati dove si tocca, anche sui moduli senza campi."""
    names = {"check": tr("Metti una spunta"), "cross": tr("Metti una croce"), "dot": tr("Metti un punto")}
    with pdf.edit(names[kind], {i}, need=ANNOTATE):
        page = pdf.doc[i]
        shown = pymupdf.Point(at) * page.rotation_matrix
        strokes = [[tuple(pymupdf.Point(shown.x + (x - .5) * size, shown.y + (y - .5) * size) * page.derotation_matrix)
                    for x, y in stroke] for stroke in TICKS[kind]]
        annot = page.add_ink_annot(strokes)
        annot.set_colors(stroke=color)
        annot.set_border(width=size * (.55 if kind == "dot" else .14))
        return pdf._finish(page, annot, "", author)


# ---------------------------------------------------------------- firma disegnata
def add_seal(pdf: PdfDoc, i: int, rect, seal: dict, author: str = "") -> int:
    """Firma o sigla: tracciato (nitido a ogni ingrandimento) oppure immagine con trasparenza.

    `seal`: larghezza `w` e altezza `h`, poi `path` (comandi PDF) oppure `png` (byte)."""
    with pdf.edit(tr("Aggiungi firma a mano"), {i}, need=ANNOTATE):
        doc, page = pdf.doc, pdf.doc[i]
        w, h = seal["w"], seal["h"]
        if seal.get("png"):
            pix = pymupdf.Pixmap(seal["png"])
            if pix.colorspace is None or pix.colorspace.n != 3:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            size = f"/Type/XObject/Subtype/Image/Width {pix.width}/Height {pix.height}/BitsPerComponent 8"
            mask = ""
            if pix.alpha:
                alpha = pymupdf.Pixmap(None, pix)
                mask = f"/SMask {_new(pdf, f'<<{size}/ColorSpace/DeviceGray>>', bytes(alpha.samples))} 0 R"
                pix = pymupdf.Pixmap(pix, 0)
            image = _new(pdf, f"<<{size}/ColorSpace/DeviceRGB{mask}>>", bytes(pix.samples))
            content = f"q {_num(w)} 0 0 {_num(h)} 0 0 cm /Im Do Q"
            resources = f"<</XObject<</Im {image} 0 R>>>>"
        else:
            content, resources = f"q {seal['path']} Q", "<<>>"
        turn = {0: "1 0 0 1 0 0", 90: "0 1 -1 0 0 0", 180: "-1 0 0 -1 0 0", 270: "0 -1 1 0 0 0"}[page.rotation % 360]
        form = _new(pdf, f"<</Type/XObject/Subtype/Form/BBox[0 0 {_num(w)} {_num(h)}]/Matrix[{turn}]"
                         f"/Resources{resources}>>", content.encode())
        annot = page.add_stamp_annot(pymupdf.Rect(rect), stamp=0)
        annot.set_info(title=author, subject="Firma")
        doc.xref_set_key(annot.xref, "Contents", "()")
        doc.xref_set_key(annot.xref, "AP", f"<</N {form} 0 R>>")
        doc.xref_set_key(annot.xref, "Name", "/Firma")
        # il timbro standard adatta il riquadro alle proprie misure: qui comanda quello chiesto
        box = (pymupdf.Rect(rect) * ~page.transformation_matrix).normalize()
        doc.xref_set_key(annot.xref, "Rect", f"[{' '.join(map(_num, box))}]")
        return annot.xref


def seal_page(seal: dict, path: str) -> None:
    """La firma da sola in un PDF di una pagina: serve come sfondo del riquadro della firma digitale."""
    pdf = PdfDoc.from_bytes(_empty(seal["w"], seal["h"]), "firma")
    add_seal(pdf, 0, pdf.doc[0].rect, seal)
    pdf.doc.bake()
    pdf.doc.save(path)
    pdf.close()


def _empty(w: float, h: float) -> bytes:
    doc = pymupdf.open()
    doc.new_page(width=w, height=h)
    return doc.tobytes()


# ---------------------------------------------------------------- misure
def _length(points: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))


def _surface(points: list) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1], strict=True))) / 2


def _write_number(value: float) -> str:
    digits = 2 if value < 100 else 1
    text = f"{value:,.{digits}f}".rstrip("0").rstrip(".")
    return text.translate(str.maketrans(",.", ".,"))


def measured(kind: str, points: list, factor: float, unit: str) -> str:
    """Il valore scritto accanto al disegno. `factor`: unità reali per ogni punto PDF."""
    if kind == "area":
        around = _length([*points, points[0]]) * factor
        return tr("{0} {1}² (perimetro {2} {3})").format(_write_number(_surface(points) * factor ** 2), unit,
                                                         _write_number(around), unit)
    return f"{_write_number(_length(points) * factor)} {unit}"


def add_measure(pdf: PdfDoc, i: int, kind: str, points: list, color: tuple, *, factor: float, unit: str,
                author: str = "", width: float = 1.2) -> str:
    """`kind`: distance, path o area. La scala resta nel file, come la scrivono i programmi per disegni tecnici."""
    if len(points) < (3 if kind == "area" else 2):
        raise PdfError(tr("Servono almeno tre punti.") if kind == "area" else tr("Servono almeno due punti."))
    label = measured(kind, points, factor, unit)
    with pdf.edit(tr("Misura"), {i}, need=ANNOTATE):
        page, doc = pdf.doc[i], pdf.doc
        annot = {"distance": lambda: page.add_line_annot(*points[:2]), "path": lambda: page.add_polyline_annot(points),
                 "area": lambda: page.add_polygon_annot(points)}[kind]()
        if kind == "distance":
            annot.set_line_ends(pymupdf.PDF_ANNOT_LE_BUTT, pymupdf.PDF_ANNOT_LE_BUTT)
            doc.xref_set_key(annot.xref, "Cap", "true")     # il valore sulla linea lo disegna il programma
        annot.set_colors(stroke=color)
        annot.set_border(width=width)
        xref = pdf._finish(page, annot, label, author)
        intent = {"distance": "LineDimension", "path": "PolyLineDimension", "area": "PolygonDimension"}[kind]
        one = f"<</Type/NumberFormat/U {pymupdf.get_pdf_str(unit)}/C {factor:.9f}/D 100>>"
        two = f"<</Type/NumberFormat/U {pymupdf.get_pdf_str(unit + '²')}/C 1/D 100>>"
        inner = f"/X[{one}]/D[{one.replace(f'{factor:.9f}', '1')}]/A[{two}]"
        doc.xref_set_key(xref, "IT", f"/{intent}")
        scale = pymupdf.get_pdf_str(f"1 pt = {factor:.6g} {unit}")
        doc.xref_set_key(xref, "Measure", f"<</Type/Measure/Subtype/RL/R {scale}{inner}>>")
        draw_label(pdf, i, xref)
    return label


def is_measure(pdf: PdfDoc, xref: int) -> bool:
    return pdf.doc.xref_get_key(xref, "Measure")[0] == "dict"


def _shape_points(pdf: PdfDoc, i: int, xref: int) -> tuple[str, list]:
    """Tipo di misura e punti, nello spazio del PDF."""
    kind, key = {"/Line": ("distance", "L"), "/PolyLine": ("path", "Vertices")}.get(
        pdf.doc.xref_get_key(xref, "Subtype")[1], ("area", "Vertices"))
    v = [float(n) for n in re.findall(r"-?[\d.]+", pdf.doc.xref_get_key(xref, key)[1])]
    return kind, list(zip(v[::2], v[1::2], strict=False))


def line_length(pdf: PdfDoc, i: int, xref: int) -> float:
    """Lunghezza sulla carta, in punti."""
    return _length(_shape_points(pdf, i, xref)[1])


def draw_label(pdf: PdfDoc, i: int, xref: int) -> None:
    """Scrive il valore nel disegno: MuPDF ricrea l'aspetto senza la scritta a ogni modifica."""
    doc, page = pdf.doc, pdf.doc[i]
    kind, points = _shape_points(pdf, i, xref)
    look = _appearance(pdf, xref)
    if kind == "distance" or not look or len(points) < 2:
        return
    text = doc.xref_get_key(xref, "Contents")[1].split(" (")[0]
    size, angle = 9, math.radians(page.rotation)
    cx, cy = points[-1] if kind == "path" else (sum(p[0] for p in points) / len(points),
                                                sum(p[1] for p in points) / len(points))
    data = text.encode("cp1252", "replace")
    long = pymupdf.get_text_length(text, "helv", size)
    c, s = math.cos(angle), math.sin(angle)
    lift = 4 if kind != "area" else -size / 3
    raw = data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    matrix = f"{c:.5f} {s:.5f} {-s:.5f} {c:.5f} {cx:.3f} {cy:.3f} cm"
    # fondo chiaro: il numero si legge anche sopra un disegno fitto
    extra = (f"\nq {matrix} 1 1 1 rg {-long / 2 - 2:.2f} {lift - 2:.2f} {long + 4:.2f} {size + 2:.2f} re f "
             f"0.08 0.1 0.15 rg BT /MisF {size} Tf {-long / 2:.2f} {lift + .6:.2f} Td (").encode() + raw + b") Tj ET Q"
    doc.update_stream(look, doc.xref_stream(look) + extra)
    doc.xref_set_key(look, "Resources/Font/MisF",
                     "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>")
    # il riquadro deve contenere anche la scritta
    reach = long / 2 + 6
    old = pymupdf.Rect(*[float(v) for v in re.findall(r"-?[\d.]+", doc.xref_get_key(look, "BBox")[1])])
    box = old | pymupdf.Rect(cx - reach * abs(c) - 16 * abs(s), cy - reach * abs(s) - 16 * abs(c),
                             cx + reach * abs(c) + 16 * abs(s), cy + reach * abs(s) + 16 * abs(c))
    for target, key in ((look, "BBox"), (xref, "Rect")):
        doc.xref_set_key(target, key, f"[{' '.join(map(_num, box))}]")


def refresh_measure(pdf: PdfDoc, i: int, xref: int) -> None:
    """Dopo uno spostamento o un ridimensionamento ricalcola il valore e la scritta."""
    kind, points = _shape_points(pdf, i, xref)
    scale = pdf.doc.xref_get_key(xref, "Measure/X")[1]
    c = re.search(r"/C\s*([\d.]+)", scale)
    old = pdf.doc.xref_get_key(xref, "Contents")[1]
    unit = re.search(r"[\d.,]+ ([a-z]+)", old)
    if c and unit:
        pdf.doc.xref_set_key(xref, "Contents", pymupdf.get_pdf_str(
            measured(kind, points, float(c[1]), unit[1])))
    if kind == "distance":
        page = pdf.doc[i]           # va tenuta: senza pagina l'annotazione non è più valida
        page.load_annot(xref).update()
    draw_label(pdf, i, xref)


# ---------------------------------------------------------------- collegamenti
def _link(target: dict, rect) -> dict:
    if target.get("uri"):
        uri = target["uri"].strip()
        if "@" in uri and "/" not in uri and ":" not in uri:
            uri = f"mailto:{uri}"
        elif not re.match(r"[a-zA-Z][\w+.-]*:", uri):
            uri = f"https://{uri}"
        if uri.split(":")[0].lower() not in ("http", "https", "mailto"):
            raise PdfError(tr("Sono ammessi indirizzi web (http, https) e di posta."))
        return {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(rect), "uri": uri}
    return {"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(rect), "page": target["page"], "to": pymupdf.Point(0, 0)}


def set_link(pdf: PdfDoc, i: int, rect, target: dict, old: dict | None = None) -> None:
    """Crea un collegamento, o cambia la destinazione di `old`. `rect` è nello spazio della pagina non ruotata."""
    if "page" in target and not 0 <= target["page"] < pdf.count:
        raise PdfError(tr("Questo documento ha {0} pagine.").format(pdf.count))
    if old:
        rect = pymupdf.Rect(old["from"]) * pdf.doc[i].derotation_matrix
    new = _link(target, rect)
    with pdf.edit(tr("Modifica collegamento") if old else tr("Aggiungi collegamento"), {i}):
        page = pdf.doc[i]
        if old:
            _drop_link(page, old)
        page.insert_link(new)


def _drop_link(page, old: dict) -> None:
    found = next((ln for ln in page.get_links() if ln.get("xref") == old.get("xref")), None)
    if found is None:
        raise PdfError(tr("Questo collegamento non c'è più."))
    page.delete_link(found)


def delete_link(pdf: PdfDoc, i: int, old: dict) -> None:
    with pdf.edit(tr("Elimina collegamento"), {i}):
        _drop_link(pdf.doc[i], old)


# ---------------------------------------------------------------- segnalibri dai titoli
def headings(path: str, doc: pymupdf.Document) -> int:
    """Scrive in `path` i titoli trovati: [livello, testo, pagina da 1]. Lavora in un processo a parte."""
    from . import layout
    toc, level = [], 0
    model = layout.analyse(layout.copy(doc))
    for n, page in enumerate(model.pages):
        for p in _paras(page.blocks):
            if p.heading and p.text.strip():
                level = min(p.heading, level + 1, 4)
                toc.append([level, " ".join(p.text.split())[:120], n + 1])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(toc, f)
    return len(toc)


def _paras(blocks):
    for b in blocks:
        if b.kind == "para":
            yield b
        elif b.kind == "columns":
            for _, _, inner in b.boxes:
                yield from _paras(inner)


def today() -> str:
    return datetime.now().strftime("%d/%m/%Y")
