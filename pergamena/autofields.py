"""Trova gli spazi da compilare in un modulo stampato: righe, puntini, caselle e riquadri vuoti."""
from __future__ import annotations

import re

import pymupdf

from .engine import PdfDoc
from .i18n import tr

BOXES = "☐□❏❐◻▢"


def _label(words: list, r: pymupdf.Rect, right: bool) -> str:
    """Le parole più vicine: a destra di una casella, altrimenti a sinistra o sopra."""
    middle = (r.y0 + r.y1) / 2
    line = [w for w in words if w[1] - 2 <= middle <= w[3] + 3 and not re.fullmatch(r"[_.…\-\s]+", w[4])]
    if right:
        near, edge = [], r.x1
        for w in sorted(line):
            if w[0] >= r.x1 - 2 and w[0] - edge < 14:
                near.append(w[4])
                edge = w[2]
    else:
        near, edge = [], r.x0
        for w in sorted(line, reverse=True):
            if w[2] <= r.x0 + 3 and edge - w[2] < (12 if near else 40):
                near.insert(0, w[4])
                edge = w[0]
        if not near:
            above = [w for w in words if 0 <= r.y0 - w[3] < 12 and w[0] < r.x1 and w[2] > r.x0]
            near = [w[4] for w in sorted(above, key=lambda w: w[0])]
    text = " ".join(near[:8] if right else near[-6:])
    return re.sub(r"[_.…:*\s]+$", "", re.sub(r"[_…]{2,}|\.{3,}", " ", text)).strip()[:60]


def find(pdf: PdfDoc, i: int) -> list[tuple[str, pymupdf.Rect, str]]:
    """(tipo, riquadro, nome) per ogni spazio trovato nella pagina."""
    page = pdf.doc[i]
    words = page.get_text("words")
    shapes, squares, lines = [], [], []
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] == "re":
                r = pymupdf.Rect(item[1]).normalize()
            elif item[0] == "l":
                r = pymupdf.Rect(item[1], item[2]).normalize()
            elif item[0] == "qu":
                r = pymupdf.Rect(item[1].rect)
            else:
                continue
            filled = d["fill"] is not None and d.get("color") is None and sum(d["fill"]) < 2.7
            if r.height < 2 and 36 < r.width < page.rect.width * .95:
                lines.append(r)
            elif filled:
                continue
            elif 5.5 <= r.width <= 18 and 5.5 <= r.height <= 18 and abs(r.width - r.height) < 3:
                squares.append(r)
            elif r.width > 40 and 11 <= r.height <= 120:
                shapes.append(r)
    out: list[tuple[str, pymupdf.Rect]] = [("check", r) for r in squares]
    chars = pdf.chars(i)
    run: list = []
    for c in [*chars, None]:
        same = (c and run and c.c == run[-1].c and abs(c.rect.y1 - run[-1].rect.y1) < 2
                and c.rect.x0 - run[-1].rect.x1 < 4)
        if not same:
            if run and len(run) >= {"_": 4, ".": 8, "…": 3}[run[0].c]:
                r = pymupdf.Rect(run[0].rect.x0, run[0].rect.y0, run[-1].rect.x1, run[-1].rect.y1)
                out.append(("text", pymupdf.Rect(r.x0, r.y1 - 15, r.x1, r.y1)))
            run = []
        if c and c.c in "_.…":
            run.append(c)
        elif c and c.c in BOXES:
            out.append(("check", pymupdf.Rect(c.rect)))

    def busy(r: pymupdf.Rect) -> bool:
        inner = r + (2, 2, -2, -2)
        return any(pymupdf.Rect(w[:4]).intersects(inner) for w in words)
    out += [("text", r + (1, 1, -1, -1)) for r in shapes if not busy(r)]
    for r in lines:
        # i lati di una cella e le righe sotto un titolo non sono spazi da compilare
        touching = sum(1 for o in lines if o is not r and abs(o.x0 - r.x0) < 2 and abs(o.x1 - r.x1) < 2
                       and abs(o.y0 - r.y0) < 14)
        room = pymupdf.Rect(r.x0, r.y0 - 15, r.x1, r.y0)
        if not touching and not busy(room) and _label(words, room, False):
            out.append(("text", room))
    taken = [pymupdf.Rect(w.rect) for w in page.widgets()]
    result = []
    for kind, r in sorted(out, key=lambda v: (round(v[1].y1 / 4), v[1].x0)):
        if any(abs(pymupdf.Rect(r & t).get_area()) > .3 * r.get_area() for t in taken if r.intersects(t)):
            continue
        taken.append(r)
        result.append((kind, r, _label(words, r, kind == "check")))
    return result


def create(pdf: PdfDoc) -> int:
    """Aggiunge tutti i campi in un colpo solo: un solo Annulla li toglie."""
    fields = []
    for i in range(pdf.count):
        for kind, r, name in find(pdf, i):
            fields.append((i, kind, r, name or (tr("Casella") if kind == "check" else tr("Campo"))))
    if fields:
        pdf.add_fields(fields, tr("Crea campi automaticamente"))
    return len(fields)
