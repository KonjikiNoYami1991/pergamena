"""Scrivere dentro un PDF come in un programma di scrittura.

Un PDF contiene lettere messe in un punto preciso: niente paragrafi, niente a capo.
Qui le righe tornano paragrafi con larghezza, allineamento, rientro e interlinea; quando
il testo cambia si rifanno solo le righe toccate, e quelle dopo scendono o salgono intere.
Alla fine un controllo confronta la pagina prima e dopo: se è cambiato qualcos'altro,
la modifica viene annullata.
"""
from __future__ import annotations

import logging
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field, replace

import pymupdf

from . import fontmatch
from .edit_ops import FLAGS, OriginalFont, Style, append_content, clusters, pick, pick_font, style_of
from .engine import PdfDoc, PdfError, matches
from .i18n import tr
from .layout import MARKER, SYMBOLS, font_name

log = logging.getLogger(__name__)
Rect = pymupdf.Rect


@dataclass
class Glyph:
    c: str
    x0: float
    x1: float
    style: Style


@dataclass
class Row:
    glyphs: list[Glyph]
    base: float
    start: int = 0                      # posizione della prima lettera nel testo del blocco
    glued: bool = False                 # finiva con un trattino di sillabazione
    hard: bool = False                  # chi ha scritto è andato a capo apposta

    @property
    def x0(self) -> float:
        return self.glyphs[0].x0

    @property
    def x1(self) -> float:
        return self.glyphs[-1].x1

    @property
    def size(self) -> float:
        return max(g.style.size for g in self.glyphs)

    @property
    def text(self) -> str:
        return "".join(g.c for g in self.glyphs)

    @property
    def rect(self) -> Rect:
        return Rect(self.x0, self.base - .8 * self.size, self.x1, self.base + .25 * self.size)


@dataclass
class Piece:
    """Testo tutto con lo stesso aspetto. Un «a capo» voluto è un \\n nel testo."""
    text: str
    style: Style


@dataclass
class Block:
    page: int
    rows: list[Row]
    turn: int = 0                       # verso del testo: 0, 90, 180, 270
    align: str = "left"
    left: float = 0
    width: float = 0
    first: float = 0                    # rientro della prima riga
    leading: float = 0
    pieces: list[Piece] = field(default_factory=list)

    @property
    def box(self) -> Rect:
        """Nel sistema del testo, dove si legge sempre da sinistra a destra."""
        out = Rect(self.rows[0].rect)
        for r in self.rows:
            out |= r.rect
        return Rect(self.left, out.y0, max(self.left + self.width, out.x1), out.y1)

    @property
    def bbox(self) -> Rect:
        return Rect(self.box * _frame(self.turn))

    @property
    def text(self) -> str:
        return "".join(p.text for p in self.pieces)

    @property
    def style(self) -> Style:
        return max(self.pieces, key=lambda p: len(p.text)).style


def _frame(turn: int) -> pymupdf.Matrix:
    """Dal sistema del testo a quello della pagina."""
    return pymupdf.Matrix(turn)


# ---------------------------------------------------------------- lettura
def _lines(pdf: PdfDoc, i: int) -> list[tuple[int, int, Row]]:
    """(blocco, verso, riga) nel sistema del testo; il testo invisibile delle scansioni non conta."""
    out = []
    for b, block in enumerate(pdf.page(i).get_text("rawdict", flags=FLAGS)["blocks"]):
        for line in block.get("lines", ()):
            dx, dy = line["dir"]
            turn = next((t for t in (0, 90, 180, 270) if abs(pymupdf.Point(1, 0) * _frame(t)
                                                              - pymupdf.Point(dx, dy)) < .01), None)
            if turn is None:
                continue
            back = ~_frame(turn)
            glyphs = []
            for span in line["spans"]:
                if not span.get("alpha", 255) or span["font"] == "GlyphLessFont":
                    continue
                style = style_of(span)
                for ch in span["chars"]:
                    box = Rect(ch["bbox"]) * back
                    at = pymupdf.Point(ch["origin"]) * back
                    glyphs.append((at.y, Glyph(ch["c"], at.x, max(at.x, box.x1), style)))
            while glyphs and glyphs[-1][1].c.isspace():
                glyphs.pop()
            while glyphs and glyphs[0][1].c.isspace():
                glyphs.pop(0)
            if glyphs:
                sizes: Counter = Counter()
                for y, g in glyphs:
                    sizes[(round(g.style.size, 1), round(y, 1))] += 1
                base = max(sizes, key=lambda k: (sizes[k], k[0]))[1]
                for y, g in glyphs:
                    if abs(y - base) > .05 * g.style.size:
                        g.style = replace(g.style, rise=round(y - base, 2))
                out.append((b, turn, Row([g for _, g in glyphs], base)))
    return out


def _marks(pdf: PdfDoc, i: int, lines: list[tuple[int, int, Row]]) -> None:
    """Sottolineature, barrature e collegamenti diventano parte dell'aspetto delle lettere."""
    page = pdf.page(i)
    bars = []
    for d in page.get_drawings():
        r = Rect(d["rect"])
        if r.height < 2.2 and r.width > 2 and len(d["items"]) < 3:
            bars.append((r, d))
    links = [ln for ln in page.get_links() if ln["kind"] in (pymupdf.LINK_URI, pymupdf.LINK_GOTO)]
    for _, turn, row in lines:
        if turn:
            continue
        for r, _ in bars:
            y = (r.y0 + r.y1) / 2
            kind = "underline" if 0 < y - row.base < .28 * row.size else \
                "strike" if .15 * row.size < row.base - y < .42 * row.size else ""
            if not kind or r.x0 < row.x0 - 2 or r.x1 > row.x1 + 2:
                continue
            for g in row.glyphs:
                if r.x0 - .6 < (g.x0 + g.x1) / 2 < r.x1 + .6:
                    g.style = replace(g.style, **{kind: True})
        for ln in links:
            r = Rect(ln["from"])
            if not r.y0 < row.base - .2 * row.size < r.y1:
                continue
            key = ln.get("uri") or f"#{ln.get('page', -1)}"
            for g in row.glyphs:
                if r.x0 - .6 < (g.x0 + g.x1) / 2 < r.x1 + .6:
                    g.style = replace(g.style, link=key)


def blocks(pdf: PdfDoc, i: int) -> list[Block]:
    found = _lines(pdf, i)
    out: list[Block] = []
    for turn in {t for _, t, _ in found}:
        rows = _fuse([r for _, t, r in found if t == turn])
        if not turn:
            _marks(pdf, i, [(0, 0, r) for r in rows])
        # pallini e numeri d'elenco restano dove sono: segnano solo l'inizio di un paragrafo
        marks = [r for r in rows if (m := _marker(r.text)) and m.end() == len(r.text) and any(
            abs(o.base - r.base) < .4 * o.size and 0 < o.x0 - r.x1 < 4 * o.size for o in rows)]
        rows = [r for r in rows if not any(r is m for m in marks)]
        fresh = {id(r) for r in rows if any(abs(m.base - r.base) < .4 * r.size and 0 < r.x0 - m.x1 < 4 * r.size
                                            for m in marks)}
        out += [_block(i, part, turn) for part in _group(rows, fresh)]
    room = _widen(pdf.page(i), out)
    for k, b in enumerate(out):
        _write_pieces(b, room.get(k, b.width))
    return out


def _fuse(rows: list[Row]) -> list[Row]:
    """Pezzi della stessa riga, scritti in momenti diversi, tornano una riga sola."""
    out: list[Row] = []
    for row in sorted(rows, key=lambda r: (round(r.base), r.x0)):
        # sulla stessa linea, oppure un apice o un pedice attaccato
        mate = next((o for o in reversed(out[-12:]) if (abs(o.base - row.base) < .1 * row.size or (
            abs(o.base - row.base) < .5 * max(o.size, row.size) and not .8 < row.size / o.size < 1.25))
                     and -.3 * row.size < row.x0 - o.x1 < .45 * min(o.size, row.size)), None)
        if mate:
            if row.x0 - mate.x1 > .12 * row.size:
                mate.glyphs.append(Glyph(" ", mate.x1, row.x0, mate.glyphs[-1].style))
            if mate.size < row.size:                    # l'apice veniva prima: comanda la riga grande
                for g in mate.glyphs:
                    g.style = replace(g.style, rise=round(g.style.rise + mate.base - row.base, 2))
                mate.base = row.base
            elif abs(row.base - mate.base) > .1 * row.size:
                for g in row.glyphs:
                    g.style = replace(g.style, rise=round(g.style.rise + row.base - mate.base, 2))
            mate.glyphs += row.glyphs
        else:
            out.append(row)
    return out


def _word_width(row: Row) -> float:
    end = next((g.x0 for g in row.glyphs if g.c.isspace()), row.x1)
    return end - row.x0


def _marker(text: str) -> re.Match | None:
    return MARKER.match(text.translate(SYMBOLS))


def _group(rows: list[Row], fresh: set[int]) -> list[list[Row]]:
    """Paragrafi, dalla sola geometria: l'ordine in cui il PDF scrive le righe non conta."""
    done: list[list[Row]] = []
    open_: list[list[Row]] = []
    for row in sorted(rows, key=lambda r: (r.base, r.x0)):
        open_ = [g for g in open_ if row.base - g[-1].base < 3 * max(row.size, g[-1].size)]
        best = None
        for g in open_:
            last = g[-1]
            step = row.base - last.base
            shared = min(last.x1, row.x1) - max(last.x0, row.x0)
            if step < .6 * row.size or shared < .4 * min(last.x1 - last.x0, row.x1 - row.x0):
                continue
            if step > 1.9 * row.size or abs(row.size - last.size) > .12 * row.size:
                continue
            if len(g) > 1 and abs(step - (last.base - g[-2].base)) > .14 * row.size:
                continue
            if id(row) in fresh or _marker(row.text) and len(row.text.split()) > 1:
                continue
            left, right = min(r.x0 for r in g), max([row.x1] + [r.x1 for r in g])
            size = row.size
            middle = abs((last.x0 + last.x1) - (row.x0 + row.x1)) < .5 * size and abs(last.x0 - row.x0) > .3 * size
            flush = abs(last.x1 - row.x1) < .15 * size
            text0 = _text_start(g[0])
            if not (middle or flush or abs(row.x0 - left) < .45 * size or abs(row.x0 - text0) < .45 * size
                    or (len(g) == 1 and 0 < last.x0 - row.x0 < 4.5 * size)):
                continue
            if not middle and last.x1 + _word_width(row) + .25 * size < right and right - left > 12 * size:
                continue                        # la riga prima finiva presto: era l'ultima del suo paragrafo
            if last.glyphs[0].style.bold != row.glyphs[0].style.bold and _all_bold(last) != _all_bold(row):
                continue                        # un titolo e il testo sotto
            if best is None or step < row.base - best[-1].base:
                best = g
        if best is None:
            open_.append([row])
            done.append(open_[-1])
        else:
            best.append(row)
    return done


def _all_bold(row: Row) -> bool:
    return all(g.style.bold for g in row.glyphs if not g.c.isspace())


def _text_start(row: Row) -> float:
    """Dove comincia il testo dopo un pallino o un numero d'elenco."""
    m = _marker(row.text)
    k = m.end() if m else 0
    while k < len(row.glyphs) and row.glyphs[k].c.isspace():
        k += 1
    return row.glyphs[k].x0 if k < len(row.glyphs) else row.x0


def _sheet(page: pymupdf.Page) -> Rect:
    """La pagina non ruotata, dove stanno le coordinate del testo."""
    return Rect(page.rect * page.derotation_matrix) if page.rotation else page.rect


def _widen(page: pymupdf.Page, found: list[Block]) -> dict[int, float]:
    """Quanto spazio ha davvero una riga sola: fino a ciò che le sta accanto, o al margine del testo.

    Per i blocchi di più righe restituisce la larghezza che avrebbero a disposizione."""
    flat = [b for b in found if not b.turn]
    room: dict[int, float] = {}
    if not flat:
        return room
    rows = [r for b in flat for r in b.rows]
    walls: list[Rect] = [Rect(x["bbox"]) for x in page.get_image_info()]
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] == "l" and abs(item[1].x - item[2].x) < 1:
                walls.append(Rect(item[1].x, min(item[1].y, item[2].y), item[1].x, max(item[1].y, item[2].y)))
            elif item[0] == "re" and item[1].width < .95 * page.rect.width:
                r = item[1]
                walls += [Rect(r.x0, r.y0, r.x0, r.y1), Rect(r.x1, r.y0, r.x1, r.y1)]
    edge0, edge1 = min(b.box.x0 for b in flat), max(b.box.x1 for b in flat)
    edge1 = max(edge1, _sheet(page).width - edge0)          # margine destro uguale al sinistro, se il testo è corto
    for k, b in enumerate(found):
        if b.turn:
            continue
        if len(b.rows) > 1:
            mine = {id(r) for r in b.rows}
            beside = [w for w in walls if w.x0 >= b.box.x1 - .5 and w.y0 < b.box.y1 and w.y1 > b.box.y0]
            beside += [r.rect for r in rows if id(r) not in mine and r.x0 >= b.box.x1 - .5
                       and b.box.y0 < r.base < b.box.y1]
            # i paragrafi con lo stesso margine sinistro dicono quanto è larga la colonna
            peers = [m for m in flat if len(m.rows) > 1 and abs(m.box.x0 - b.box.x0) < 1]
            column = max(m.box.x1 for m in peers) if len(peers) > 1 and not beside else edge1
            room[k] = min([column] + [w.x0 - 3 for w in beside]) - b.left
            continue
        row = b.rows[0]
        beside = [w for w in walls if w.y0 < row.base - .3 * row.size < w.y1]
        beside += [r.rect for r in rows if abs(r.base - row.base) < .7 * row.size]
        lo = max([edge0] + [w.x1 + 3 for w in beside if w.x1 <= row.x0 + .5])
        hi = min([edge1] + [w.x0 - 3 for w in beside if w.x0 >= row.x1 - .5])
        others = [m.rows[0] for m in flat if m is not b and len(m.rows) == 1]
        ends = [m for m in others if abs(m.x1 - row.x1) < .8 and abs(m.x0 - row.x0) > 2]
        starts = [m for m in others if abs(m.x0 - row.x0) < .8]
        middle = abs((row.x0 + row.x1) / 2 - (edge0 + edge1) / 2) < 2 and row.x0 > edge0 + 8
        number = re.fullmatch(r"[-+(]?[\d.,\s]+[%€$£)]?", row.text) is not None
        if ends and (not starts or number) or row.x1 > edge1 - .8 and row.x0 > (edge0 + edge1) / 2:
            b.align, b.left, b.width = "right", min(lo, row.x0), row.x1 - min(lo, row.x0)
        elif middle:
            half = min(row.x0 + row.x1 - 2 * lo, 2 * hi - row.x0 - row.x1) / 2
            b.align, b.left, b.width = "center", (row.x0 + row.x1) / 2 - half, 2 * half
        else:
            b.width = max(b.width, hi - row.x0)
    return room


def _block(i: int, rows: list[Row], turn: int) -> Block:
    first = rows[0]
    if m := _marker(first.text):           # il pallino o il numero resta dov'è: si modifica solo il testo
        rest = m.end()
        while rest < len(first.glyphs) and first.glyphs[rest].c.isspace():
            rest += 1
        if rest < len(first.glyphs) and first.glyphs[rest].x0 - first.glyphs[m.end() - 1].x1 > .15 * first.size:
            rows = [Row(first.glyphs[rest:], first.base), *rows[1:]]
            first = rows[0]
    size = statistics.median(r.size for r in rows)
    lefts, rights = [r.x0 for r in rows], [r.x1 for r in rows]
    align, indent = "left", 0.0
    if len(rows) > 1:
        mids = [(a + b) / 2 for a, b in zip(lefts, rights, strict=True)]
        ragged = max(lefts[1:] if len(rows) > 2 else lefts) - min(lefts[1:] if len(rows) > 2 else lefts) > .3 * size
        if ragged and max(mids) - min(mids) < .25 * size:
            align = "center"
        elif ragged and max(rights) - min(rights) < .15 * size:
            align = "right"
        elif len(rows) > 2 and max(rights[:-1]) - min(rights[:-1]) < .15 * size:
            align = "justify"
    left = min(lefts) if align in ("center", "right") or len(rows) == 1 else min(lefts[1:])
    if align in ("left", "justify"):
        indent = lefts[0] - left
        if abs(indent) < .1 * size:
            indent = 0.0
    steps = [b.base - a.base for a, b in zip(rows, rows[1:], strict=False)]
    return Block(i, rows, turn, align, left, max(rights) - left, indent,
                 statistics.median(steps) if steps else 1.2 * size)


def _write_pieces(block: Block, room: float) -> None:
    """Il testo del blocco, con gli «a capo» voluti dove la riga aveva ancora posto."""
    rows, pieces = block.rows, []
    size = block.rows[0].size
    if len(rows) > 1 and block.align == "left":
        fits = [a.x1 + _word_width(b) + .25 * size < block.left + block.width - .5
                for a, b in zip(rows, rows[1:], strict=False)]
        narrow = block.width < .72 * room and (len(rows) == 2 or any(fits)) or block.width < .4 * room
        if narrow or sum(fits) > .4 * len(fits):
            block.width = room
            for a, b in zip(rows, rows[1:], strict=False):
                a.hard = a.x1 + _word_width(b) + .25 * size < block.left + room - .5 or \
                    a.glyphs[-1].style.color != b.glyphs[0].style.color
    elif len(rows) > 1 and block.align in ("center", "right"):
        for a, b in zip(rows, rows[1:], strict=False):
            a.hard = a.x1 - a.x0 + _word_width(b) + .25 * size < block.width - .5

    def put(text: str, style: Style) -> None:
        if pieces and pieces[-1].style == style:
            pieces[-1].text += text
        else:
            pieces.append(Piece(text, style))

    count = 0
    for k, row in enumerate(rows):
        row.start = count
        glyphs = row.glyphs
        after = rows[k + 1].text if k + 1 < len(rows) else ""
        if after and len(glyphs) > 2 and glyphs[-1].c in "-\xad" and glyphs[-2].c.isalpha() and after[:1].islower() \
                and not row.hard:
            row.glued = True
            glyphs = glyphs[:-1]
        for g in glyphs:
            put(" " if g.c.isspace() else g.c, g.style)
        count += len(glyphs)
        if after and not row.glued:
            # spazio con l'aspetto della riga: serve solo a unire
            put("\n" if row.hard else " ", glyphs[-1].style)
            count += 1
    block.pieces = pieces


def block_at(found: list[Block], pt) -> Block | None:
    near = [b for b in found if pt in b.bbox + (-3, -3, 3, 3)]
    return min(near, key=lambda b: b.bbox.get_area(), default=None)


# ---------------------------------------------------------------- caratteri
class Fonts:
    """Sceglie una volta sola il carattere di ogni aspetto; le parole impossibili passano al sostituto."""

    def __init__(self, pdf: PdfDoc, i: int, pieces: list[Piece]) -> None:
        self.pdf, self.i = pdf, i
        self.main: dict[Style, object] = {}
        self.spare: dict[Style, object] = {}
        self.replaced: set[str] = set()
        self.picked: dict[int, object] = {}         # carattere di riserva -> come è stato scelto
        needed: dict[Style, set[str]] = {}
        for p in pieces:
            needed.setdefault(_plain(p.style), set()).update(c for c in p.text if not c.isspace())
        for style, chars in needed.items():
            self._choose(style, "".join(sorted(chars)))

    def _choose(self, style: Style, chars: str) -> None:
        if not chars:
            self.main[style] = pymupdf.Font("helv")
            return
        got = pick(self.pdf, self.i, style, chars)
        font, same = got.font, got.same
        self.main[style] = font
        if not same:
            self.spare[style] = font
            self.picked[id(font)] = got
            # il carattere del documento resta per le parole che sa scrivere
            known = "".join(c for c in chars if _known(self.pdf, self.i, style, c))
            if known and known != chars:
                keep, same = pick_font(self.pdf, self.i, style, known)
                if same:
                    self.main[style] = keep

    def of(self, word: str, style: Style):
        style = _plain(style)
        font = self.main[style]
        spare = self.spare.get(style)
        if spare is None or spare is font:
            if spare is not None:
                self._used(spare)
            return font
        if isinstance(font, OriginalFont) and font.covers(word) or not isinstance(font, OriginalFont) and all(
                font.has_glyph(ord(c)) for c in word):
            return font
        self._used(spare)
        return spare

    def _used(self, spare) -> None:
        got = self.picked.get(id(spare))
        self.replaced.add(getattr(got, "name", "") or getattr(spare, "name", ""))

    def report(self) -> dict:
        """Che cosa dire a chi scrive: i caratteri di riserva usati, quanto somigliano, quale famiglia mancava."""
        used = [g for g in self.picked.values() if g.name in self.replaced]
        order = (fontmatch.FAMILY, fontmatch.METRIC, fontmatch.SIMILAR)
        worst = max((g.level for g in used), key=order.index, default="")
        return {"font": ", ".join(sorted(f for f in self.replaced if f)), "match": worst,
                "wanted": ", ".join(sorted({g.wanted for g in used if g.level == worst and g.wanted}))}


def font_preview(pdf: PdfDoc, i: int, pieces: list[Piece]) -> dict:
    """Prima di scrivere: quali lettere il carattere del documento non ha e con che cosa verranno scritte."""
    try:
        fonts = Fonts(pdf, i, pieces)
    except PdfError:
        return {"font": "", "match": "", "wanted": "", "missing": ""}
    missing: set[str] = set()
    for p in pieces:
        style = _plain(p.style)
        main = fonts.main.get(style)
        for word in p.text.split():
            if fonts.of(word, p.style) is not main or style in fonts.spare and fonts.spare[style] is main:
                missing.update(c for c in word if not _known(pdf, i, style, c))
    return {**fonts.report(), "missing": " ".join(sorted(missing))}


def font_note(report: dict) -> str:
    """La frase che dice con quale carattere sono scritte le lettere che quello del documento non ha."""
    if not report.get("font"):
        return ""
    if report.get("match") == fontmatch.FAMILY:
        return tr("per quelle uso lo stesso carattere installato su questo computer ({0}).").format(report["font"])
    if report.get("match") == fontmatch.METRIC:
        return tr("per quelle uso {0}, che ha le stesse misure di {1} ma un disegno un po' diverso.").format(
            report["font"], report.get("wanted") or tr("quello del documento"))
    return tr("su questo computer {1} non c'è, quindi per quelle uso {0} e l'aspetto cambia. Per mantenerlo "
              "installa {1}.").format(report["font"], report.get("wanted") or tr("quello del documento"))


def _known(pdf: PdfDoc, i: int, style: Style, char: str) -> bool:
    try:
        return pick_font(pdf, i, style, char)[1]
    except PdfError:
        return False


def _plain(style: Style) -> Style:
    return replace(style, size=1, color=(0, 0, 0), underline=False, strike=False, link="", rise=0)


def variant(pdf: PdfDoc, i: int, style: Style, bold: bool, italic: bool) -> Style:
    """Lo stesso carattere in grassetto o corsivo: prima si cerca fra quelli già nel documento."""
    if (bold, italic) == (style.bold, style.italic):
        return style
    family = font_name(style.font)
    for k in range(max(0, i - 5), min(pdf.count, i + 6)):
        for f in pdf.doc.get_page_fonts(k):
            name = f[3].split("+")[-1]
            low = name.lower()
            if font_name(name) == family and (bool(re.search("bold|black|heavy", low)), bool(
                    re.search("italic|oblique", low))) == (bold, italic):
                return replace(style, font=name, bold=bold, italic=italic)
    plain = re.sub(r"(?i)[-,]?(bold|italic|oblique|regular|roman)+", "", style.font.split("+")[-1])
    return replace(style, font=plain, bold=bold, italic=italic)


# ---------------------------------------------------------------- impaginazione
@dataclass
class Word:
    parts: list[tuple[str, Style]]
    start: int                          # posizione nel testo
    width: float = 0
    space: float = 0                    # spazio prima della parola
    brk: bool = False                   # a capo voluto prima della parola

    @property
    def end(self) -> int:
        return self.start + sum(len(t) for t, _ in self.parts)


@dataclass
class Placed:
    x: float
    y: float
    text: str
    style: Style
    # segni con la loro ascissa e punto finale, per le righe spostate senza cambiarle
    glyphs: list[tuple[str, float]] | None = None
    end: float = 0


def _measure(font, text: str, size: float) -> float:
    return font.text_length(text, size)


def _words(pieces: list[Piece], fonts: Fonts) -> list[Word]:
    out: list[Word] = []
    at, space, brk, open_ = 0, 0.0, False, False
    for p in pieces:
        for m in re.finditer(r"\n|[^\S\n]|[^\s]+", p.text):
            token = m.group()
            if token == "\n":
                if brk:                         # riga vuota
                    out.append(Word([("", p.style)], at + m.start(), brk=True))
                space, brk, open_ = 0.0, True, False
            elif token.isspace():
                space += _space(fonts, p.style)
                open_ = False
            else:
                width = _measure(fonts.of(token, p.style), token, p.style.size)
                if open_:
                    out[-1].parts.append((token, p.style))
                    out[-1].width += width
                else:
                    out.append(Word([(token, p.style)], at + m.start(), width, space, brk))
                space, brk, open_ = 0.0, False, True
        at += len(p.text)
    return out


def _space(fonts: Fonts, style: Style) -> float:
    font = fonts.main.get(_plain(style))
    if isinstance(font, OriginalFont):
        return style.size * font.widths.get(" ", .27)
    return _measure(font, " ", style.size) if font else .27 * style.size


def _changed(old: list[Piece], new: list[Piece]) -> tuple[int, int]:
    """Quante lettere sono uguali all'inizio e alla fine, aspetto compreso."""
    a = [(c, p.style) for p in old for c in p.text]
    b = [(c, p.style) for p in new for c in p.text]
    top = min(len(a), len(b))
    head = 0
    while head < top and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < top - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    return head, tail


def _set_line(words: list[Word], x: float, y: float, room: float, align: str, last: bool) -> list[Placed]:
    used = sum(w.width for w in words) + sum(w.space for w in words[1:])
    extra = 0.0
    if align == "right":
        x += room - used
    elif align == "center":
        x += (room - used) / 2
    elif align == "justify" and not last and len(words) > 1:
        extra = (room - used) / (len(words) - 1)
        if extra > 1.2 * words[0].parts[0][1].size:       # riga quasi vuota: meglio a bandiera
            extra = 0.0
    out = []
    for k, w in enumerate(words):
        if k:
            x += w.space + extra
        out.append((x, w))
        x += w.width
    return [(x, y, w) for x, w in out]


def _place(line: list[tuple[float, float, Word]], fonts: Fonts) -> list[Placed]:
    """Le parole di una riga; lo spazio tra l'una e l'altra si scrive davvero, così chi copia lo ritrova."""
    out = []
    for k, (x, y, w) in enumerate(line):
        for text, style in w.parts:
            if text:
                out.append(Placed(x, y, text, style))
                x += _measure(fonts.of(text, style), text, style.size)
        if k + 1 < len(line) and out and _spaces(fonts.of(out[-1].text, out[-1].style)):
            out[-1].text += " "
    return out


def rewrite(pdf: PdfDoc, block: Block, pieces: list[Piece], *, align: str | None = None, left: float | None = None,
            width: float | None = None, move: tuple[float, float] = (0, 0), label: str = tr("Modifica testo"),
            push: bool = True) -> dict:
    """Riscrive il blocco. Restituisce: carattere sostituito, testo che copre altro, righe spostate sotto."""
    align = align or block.align
    left = block.left if left is None else left
    width = block.width if width is None else max(width, block.style.size * 2)
    pieces = [Piece(p.text.replace("\r", "").replace("\t", "    "), p.style) for p in pieces if p.text]
    while pieces and not pieces[-1].text.rstrip():
        pieces.pop()
    if pieces:
        pieces[-1] = Piece(pieces[-1].text.rstrip(), pieces[-1].style)
    i = block.page
    report = {"font": "", "overflow": False, "pushed": 0}
    same_shape = align == block.align and abs(left - block.left) < .01 and abs(width - block.width) < .01 and \
        move == (0, 0)
    head, tail = _changed(block.pieces, pieces)
    if same_shape and head == len(block.text) == sum(len(p.text) for p in pieces):
        return report
    with pdf.edit(label if pieces else tr("Elimina testo"), {i}):
        guard = Guard(pdf, i)
        page = pdf.page(i)
        fonts = Fonts(pdf, i, pieces)
        placed: list[Placed] = []
        rows = block.rows
        total = len(block.text)
        new_total = sum(len(p.text) for p in pieces)
        delta = new_total - total
        # prima riga da rifare: quella toccata, o la precedente se ora può accogliere una parola in più
        start = 0
        if same_shape:
            for k, r in enumerate(rows):
                if r.start <= head:
                    start = k
            if start and not rows[start - 1].hard and head - rows[start].start <= len(rows[start].text.split(" ")[0]):
                start -= 1
        words = [w for w in _words(pieces, fonts) if w.end > (rows[start].start if start else -1)]
        scale = block.leading
        sizes = [p.style.size for p in block.pieces]
        big = max((p.style.size for p in pieces), default=0)
        if sizes and big > max(sizes) * 1.02:            # testo ingrandito: l'interlinea lo segue
            scale *= big / max(sizes)
        ends = {r.start: n for n, r in enumerate(rows) if n > start and r.start >= total - tail
                and same_shape and scale == block.leading}

        def base(n: int) -> float:
            if n < len(rows) and scale == block.leading:
                return rows[n].base
            return (rows[-1].base + (n - len(rows) + 1) * scale) if scale == block.leading else \
                rows[0].base + n * scale

        n, line, moved = start, [], []
        kept = len(rows)                                # da qui in poi le righe originali si tengono

        def close(last: bool) -> None:
            nonlocal n, line
            inset = block.first if n == 0 else 0
            if line and (line[0].parts[0][0] or len(line) > 1):
                placed.extend(_place(_set_line(line, left + inset + move[0], base(n) + move[1], width - inset, align,
                                               last), fonts))
            n, line = n + 1, []

        used = 0.0
        for w in words:
            if w.brk and line:
                close(True)
                used = 0
            room = width - (block.first if n == 0 else 0)
            if line and used + w.space + w.width > room + .02 * room * (align == "justify") + .5:
                close(False)
                used = 0
            if not line and n > start and (w.start - delta) in ends:
                old = ends[w.start - delta]             # da questa parola il testo è identico a prima
                kept = old
                if n != old:
                    shift = base(n) - rows[old].base
                    moved = [(r, base(n + k) - r.base) for k, r in enumerate(rows[old:])]
                    log.debug("righe spostate di %s", shift)
                n += len(rows) - old
                break
            used += (w.space if line else 0) + w.width
            line.append(w)
        else:
            if line:
                close(True)
        for r, dy in moved:
            placed += _as_is(r, dy, fonts, pdf, i)
        gone = rows[start:kept] + [r for r, _ in moved]
        bottom = base(n - 1) + move[1] if n else rows[0].base
        grown = bottom - (rows[-1].base + move[1])
        lower: list[tuple[Row, float]] = []
        if push and grown > .5 and not block.turn and move == (0, 0):
            lower = _make_room(pdf, i, block, grown)
            for r, dy in lower:
                placed += _as_is(r, dy, fonts, pdf, i)
            report["pushed"] = len(lower)
            gone += [r for r, _ in lower]
        new = Rect(left + move[0], rows[0].rect.y0 + move[1], left + move[0] + width, bottom + .25 * block.style.size)
        crowded = bool(pieces) and _covers(pdf, i, block, new, gone)
        frame = _frame(block.turn)
        rotation = page.rotation
        page.set_rotation(0)
        try:
            page.wrap_contents()
            areas = [r.rect for r in gone]
            lost = _erase(page, gone, frame)
            _draw(page, placed, fonts, frame)
            _relink(page, gone, placed, fonts, frame, lost)
            for p in placed:
                w = p.end - p.x if p.glyphs else _measure(fonts.of(p.text, p.style), p.text,
                                                                         p.style.size)
                areas.append(Rect(p.x, p.y - .95 * p.style.size, p.x + w + p.style.size, p.y + .35 * p.style.size))
        finally:
            page.set_rotation(rotation)
        guard.check([a * frame for a in areas])
        limits = _sheet(page)
        report["overflow"] = crowded or Rect(new * frame) not in limits + (-2, -2, 2, 2)
        report.update(fonts.report())
    return report


def _as_is(row: Row, dy: float, fonts: Fonts, pdf: PdfDoc, i: int) -> list[Placed]:
    """Una riga che cambia solo altezza: ogni lettera resta esattamente alla sua ascissa."""
    out: list[Placed] = []
    word: list[Glyph] = []

    def close() -> None:
        if word:
            style = word[0].style
            text = "".join(g.c for g in word)
            if _plain(style) not in fonts.main:
                fonts._choose(_plain(style), text)
            elif _plain(style) not in fonts.spare and not _writes(fonts.main[_plain(style)], text):
                fonts._choose(_plain(style), text + _letters(fonts.main[_plain(style)], row))
            out.append(Placed(word[0].x0, row.base + dy, text, style,
                              [(c, x) for c, x, _ in clusters([(g.c, g.x0, g.x1) for g in word])], word[-1].x1))
            word.clear()

    for g in row.glyphs:
        if g.c.isspace() or (word and word[-1].style != g.style):
            close()
        if not g.c.isspace():
            word.append(g)
        elif out and out[-1].glyphs[-1][0] != " " and _spaces(fonts.of(out[-1].text, out[-1].style)):
            out[-1].glyphs.append((" ", g.x0))
    close()
    return out


def _letters(_font, row: Row) -> str:
    return "".join(sorted({g.c for g in row.glyphs if not g.c.isspace()}))


def _writes(font, text: str) -> bool:
    return font.covers(text) if isinstance(font, OriginalFont) else all(font.has_glyph(ord(c)) for c in text)


def _spaces(font) -> bool:
    """Sa scrivere anche lo spazio?"""
    return " " in font.codes and " " in font.widths if isinstance(font, OriginalFont) else bool(font.has_glyph(32))


def _make_room(pdf: PdfDoc, i: int, block: Block, grown: float) -> list[tuple[Row, float]]:
    """Righe della stessa colonna da far scendere, se sotto c'è solo testo e la pagina basta."""
    me = block.box
    page = pdf.page(i)
    below = sorted((b for b in blocks(pdf, i) if b.turn == 0 and b.box.y0 > me.y1 - 2
                    and b.box.x0 < me.x1 and b.box.x1 > me.x0), key=lambda b: b.box.y0)
    lined = [r.rect for b in [block, *below] for r in b.rows
             if any(g.style.underline or g.style.strike for g in r.glyphs)]
    hard = [Rect(d["rect"]) for d in page.get_drawings()]           # le sottolineature seguono il loro testo
    hard = [h for h in hard if h.height > 2.2 or not any(q.y0 < h.y0 < q.y1 + 1 and h.x0 > q.x0 - 3 and
                                                         h.x1 < q.x1 + 3 for q in lined)]
    hard += [Rect(x["bbox"]) for x in page.get_image_info()]
    sheet = _sheet(page)
    hard = [r for r in hard if r.y0 > me.y1 - 2 and r.x0 < me.x1 and r.x1 > me.x0 and r.height < .9 * sheet.height]
    edge = min([r.y0 for r in hard], default=sheet.y1 - 18)
    out: list[Row] = []
    bottom = me.y1
    for b in below:
        if b.box.y0 - bottom > grown + .3 * block.leading:      # qui c'è già abbastanza bianco
            break
        if b.box.x0 < me.x0 - 40 and b.box.x1 > me.x1 + 40 or b.box.y1 + grown > edge:
            return []
        out += b.rows
        # anche il pallino o il numero d'elenco, che non fa parte del blocco
        bottom = b.box.y1
    if out:
        lines = [r for _, t, r in _lines(pdf, i) if t == 0]
        tops, ends = min(r.base for r in out), max(r.base for r in out)
        whole = [r for r in lines if tops - 1 < r.base < ends + 1 and r.x0 < me.x1 and r.x1 > me.x0 - 60]
        rows = [(0, 0, r) for r in whole]
        _marks(pdf, i, rows)
        out = whole
    return [(r, grown) for r in out]


def _covers(pdf: PdfDoc, i: int, block: Block, new: Rect, gone: list[Row]) -> bool:
    """Il testo riscritto finirebbe su righe che restano dove sono? Si guarda prima di toccare la pagina."""
    mine = {(round(r.base), round(r.x0)) for r in [*block.rows, *gone]}
    old = block.box
    return any(t == block.turn and r.x0 < new.x1 - 1 and r.x1 > new.x0 + 1 and new.y0 + 1 < r.base < new.y1 - 1
               and not (old.y0 < r.base < old.y1 and r.x0 < old.x1 and r.x1 > old.x0)
               and (round(r.base), round(r.x0)) not in mine for _, t, r in _lines(pdf, i))


# ---------------------------------------------------------------- scrittura
def _erase(page: pymupdf.Page, rows: list[Row], frame: pymupdf.Matrix) -> list[dict]:
    """Toglie solo le lettere delle righe indicate e le loro sottolineature. Rende i collegamenti caduti con esse."""
    if not rows:
        return []
    marks = [Rect(a.rect) for a in page.annots() if a.type[1] == "Redact"]
    for a in [a for a in page.annots() if a.type[1] == "Redact"]:
        page.delete_annot(a)
    links = page.get_links()
    bars = []
    for r in rows:
        s = r.size
        band = Rect(r.x0 + .3, r.base - .32 * s, r.x1 - .3, r.base - .12 * s)   # non tocca le righe vicine
        if band.width <= 0:
            band = Rect(r.x0, band.y0, r.x1, band.y1)
        page.add_redact_annot(Rect(band * frame), fill=False, cross_out=False)
        if any(g.style.underline or g.style.strike for g in r.glyphs):
            bars.append(r.rect)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    if bars:
        for d in page.get_drawings():
            r = Rect(d["rect"])
            if r.height < 2.2 and any(b.x0 - 3 < r.x0 and r.x1 < b.x1 + 3 and b.y0 < r.y0 < b.y1 + 1 for b in bars):
                page.add_redact_annot(r + (-1, -.6, 1, .6), fill=False, cross_out=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, text=pymupdf.PDF_REDACT_TEXT_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
    left = {tuple(round(v) for v in ln["from"]) for ln in page.get_links()}
    for m in marks:
        page.add_redact_annot(m, fill=(0, 0, 0))
    return [ln for ln in links if tuple(round(v) for v in ln["from"]) not in left]


def _draw(page: pymupdf.Page, placed: list[Placed], fonts: Fonts, frame: pymupdf.Matrix) -> None:
    """Scrive nell'ordine di lettura: chi copia il testo o lo ascolta deve ritrovarlo in fila."""
    out: list[str] = []
    writer: tuple | None = None
    to_pdf = frame * ~page.transformation_matrix
    morph = (pymupdf.Point(0, 0), ~frame) if frame != pymupdf.Matrix() else None

    def flush() -> None:
        nonlocal out, writer
        if out:
            append_content(page, "\nq " + " ".join(out) + " Q\n")
        if writer:
            writer[1].write_text(page, color=writer[0][0], morph=morph)
        out, writer = [], None

    for p in placed:
        font = fonts.of(p.text, p.style)
        size, y = p.style.size, p.y + p.style.rise
        if isinstance(font, OriginalFont):
            if writer:
                flush()
            font.register(page)
            r, g, b = p.style.color
            out.append(f"BT {r:.4f} {g:.4f} {b:.4f} rg /{font.name} {size:.4f} Tf")
            if p.glyphs:
                for part, x in p.glyphs:
                    if part in font.codes:
                        out.append(_tm(x, y, to_pdf) + f" <{font.codes[part]}> Tj")
                    else:
                        for c in part:
                            out.append(_tm(x, y, to_pdf) + f" <{font.encode(c)}> Tj")
                            x += font.text_length(c, size)
            else:
                out.append(_tm(p.x, y, to_pdf) + f" <{font.encode(p.text)}> Tj")
            out.append("ET")
            continue
        key = (p.style.color, p.style.alpha)
        if out or writer and writer[0] != key:
            flush()
        if writer is None:
            writer = key, pymupdf.TextWriter(page.rect, opacity=p.style.alpha)
        for part, x in p.glyphs or [(p.text, p.x)]:
            writer[1].append((x, y), part, font, size)
    flush()
    lines = []
    for x0, x1, y, style in _stretches(placed, fonts):
        for on, dy in ((style.underline, .12), (style.strike, -.27)):
            if on:
                a, b = pymupdf.Point(x0, y + dy * style.size), pymupdf.Point(x1, y + dy * style.size)
                a, b = a * to_pdf, b * to_pdf
                r, g, bl = style.color
                lines.append(f"{r:.4f} {g:.4f} {bl:.4f} RG {max(.4, .055 * style.size):.3f} w "
                             f"{a.x:.3f} {a.y:.3f} m {b.x:.3f} {b.y:.3f} l S")
    if lines:
        append_content(page, "\nq " + " ".join(lines) + " Q\n")


def _tm(x: float, y: float, to_pdf: pymupdf.Matrix) -> str:
    at = pymupdf.Point(x, y) * to_pdf
    # l'asse y del foglio va in su: le lettere si raddrizzano ribaltando la seconda riga della matrice
    return f"{to_pdf.a:.5g} {to_pdf.b:.5g} {-to_pdf.c:.5g} {-to_pdf.d:.5g} {at.x:.4f} {at.y:.4f} Tm"


def _stretches(placed: list[Placed], fonts: Fonts):
    """Tratti continui da sottolineare o barrare, spazi compresi."""
    run = None
    for p in placed:
        end = p.end if p.glyphs else p.x + _measure(fonts.of(p.text, p.style), p.text.rstrip(), p.style.size)
        if run and run[2] == p.y and (run[3].underline, run[3].strike, run[3].link) == (
                p.style.underline, p.style.strike, p.style.link) and p.x >= run[1] - 1:
            run[1] = end
            continue
        if run:
            yield tuple(run)
        run = [p.x, end, p.y, p.style]
    if run:
        yield tuple(run)


def _relink(page: pymupdf.Page, gone: list[Row], placed: list[Placed], fonts: Fonts, frame: pymupdf.Matrix,
            lost: list[dict]) -> None:
    """I collegamenti seguono le parole a cui appartengono."""
    keys = {g.style.link for r in gone for g in r.glyphs} | {p.style.link for p in placed}
    keys.discard("")
    sample: dict[str, dict] = {}
    for ln in [*page.get_links(), *lost]:
        key = ln.get("uri") or f"#{ln.get('page', -1)}"
        r = Rect(ln["from"])
        if key in keys and any(r.y0 < row.base - .2 * row.size < r.y1 and r.x0 < row.x1 and r.x1 > row.x0
                               for row in gone):
            sample.setdefault(key, ln)
            if ln not in lost:
                page.delete_link(ln)
        elif ln in lost:
            page.insert_link(ln)
    for x0, x1, y, style in _stretches(placed, fonts):
        if not style.link:
            continue
        rect = Rect(Rect(x0, y - .8 * style.size, x1, y + .25 * style.size) * frame)
        if style.link in sample:
            new = {k: v for k, v in sample[style.link].items() if k in ("kind", "uri", "page", "to", "zoom")}
            page.insert_link({**new, "from": rect})
        elif not style.link.startswith("#"):
            page.insert_link({"kind": pymupdf.LINK_URI, "uri": style.link, "from": rect})


# ---------------------------------------------------------------- controllo
class Guard:
    """Fotografa la pagina prima; dopo, tutto ciò che non andava toccato deve essere uguale."""
    DPI = 50

    def __init__(self, pdf: PdfDoc, i: int) -> None:
        self.pdf, self.i = pdf, i
        self.before = self._shot()

    def _shot(self) -> pymupdf.Pixmap:
        return self.pdf.page(self.i).get_pixmap(dpi=self.DPI, colorspace=pymupdf.csGRAY, alpha=False, annots=False)

    def check(self, areas: list) -> None:
        """`areas` nel sistema della pagina non ruotata."""
        after, before = self._shot(), self.before
        page = self.pdf.page(self.i)
        k = self.DPI / 72
        for r in areas:
            box = Rect(Rect(r) * page.rotation_matrix).normalize() + (-3, -3, 3, 3)
            box = pymupdf.IRect(*(int(v * k) for v in box)) + (0, 0, 1, 1)
            for pix in (before, after):
                pix.set_rect(box & pix.irect, (255,))
        a, b = before.samples, after.samples
        if a == b:
            return
        wrong = sum(1 for x, y in zip(a, b, strict=True) if abs(x - y) > 90)
        if wrong > 6:
            log.warning("la modifica cambiava altri %d punti della pagina %d", wrong, self.i + 1)
            raise PdfError(tr("Questa modifica avrebbe cambiato anche altre parti della pagina, quindi non l'ho fatta. "
                           "Il documento è rimasto com'era."))


def insert(pdf: PdfDoc, i: int, at: tuple[float, float], pieces: list[Piece], width: float = 0,
           align: str = "left") -> dict:
    """Testo nuovo, vero contenuto della pagina. `at`: angolo da cui parte la prima riga, dritto per chi guarda."""
    if not "".join(p.text for p in pieces).strip():
        return {"font": "", "overflow": False, "pushed": 0}
    page = pdf.page(i)
    frame = _frame(-page.rotation % 360)
    x, y = pymupdf.Point(at) * ~frame
    with pdf.edit(tr("Aggiungi testo"), {i}):
        guard = Guard(pdf, i)
        fonts = Fonts(pdf, i, pieces)
        placed: list[Placed] = []
        limit = width or 1e6
        lines: list[tuple[list[Word], bool]] = []
        line: list[Word] = []
        used = 0.0
        for w in _words(pieces, fonts):
            if line and (w.brk or used + w.space + w.width > limit):
                lines.append((line, w.brk))
                line, used = [], 0.0
            used += (w.space if line else 0) + w.width
            line.append(w)
        lines.append((line, True))
        for k, (words, last) in enumerate(lines):
            size = max(s.size for w in words for _, s in w.parts)
            y += size if not k else 1.25 * size
            placed += _place(_set_line(words, x, y, limit if width else 0, align if width else "left", last), fonts)
        rotation = page.rotation
        page.set_rotation(0)
        try:
            page.wrap_contents()
            _draw(page, placed, fonts, frame)
            _relink(page, [], placed, fonts, frame, [])
        finally:
            page.set_rotation(rotation)
        guard.check([Rect(p.x, p.y - p.style.size, p.x + _measure(fonts.of(p.text, p.style), p.text, p.style.size)
                          + p.style.size, p.y + .35 * p.style.size) * frame for p in placed])
    return {"font": "", "overflow": False, "pushed": 0}


def page_delta(block: Block, dx: float, dy: float) -> tuple[float, float]:
    """Uno spostamento sulla pagina visto nel verso del blocco."""
    d = pymupdf.Point(dx, dy) * ~_frame(block.turn)
    return d.x, d.y


def move_block(pdf: PdfDoc, block: Block, dx: float, dy: float) -> dict:
    """Sposta il blocco intero, lettera per lettera, nel sistema della pagina."""
    d = pymupdf.Point(*page_delta(block, dx, dy))
    i = block.page
    report = {"font": "", "overflow": False, "pushed": 0}
    with pdf.edit(tr("Sposta testo"), {i}):
        guard = Guard(pdf, i)
        page = pdf.page(i)
        fonts = Fonts(pdf, i, block.pieces)
        placed = []
        for r in block.rows:
            shifted = Row([Glyph(g.c, g.x0 + d.x, g.x1 + d.x, g.style) for g in r.glyphs], r.base + d.y)
            placed += _as_is(shifted, 0, fonts, pdf, i)
        frame, rotation = _frame(block.turn), page.rotation
        page.set_rotation(0)
        try:
            page.wrap_contents()
            lost = _erase(page, block.rows, frame)
            _draw(page, placed, fonts, frame)
            _relink(page, block.rows, placed, fonts, frame, lost)
        finally:
            page.set_rotation(rotation)
        old = [r.rect + (-2, -.2 * r.size, .3 * r.size, .15 * r.size) for r in block.rows]
        guard.check([Rect(r * frame) for r in old] + [Rect((r + (d.x, d.y, d.x, d.y)) * frame) for r in old])
        report.update(fonts.report())
    return report


# ---------------------------------------------------------------- trova e sostituisci
def swap(pieces: list[Piece], spans: list[tuple[int, int]], new: str) -> list[Piece]:
    """Il testo nuovo prende l'aspetto della prima lettera che sostituisce."""
    out, at = [], 0
    for p in pieces:
        text, pos = "", at
        for c in p.text:
            hit = next((s for s in spans if s[0] <= pos < s[1]), None)
            if hit is None:
                text += c
            elif pos == hit[0]:
                text += new
            pos += 1
        at = pos
        out.append(Piece(text, p.style))
    return out


def replace_one(pdf: PdfDoc, i: int, rect, needle: str, new: str, *, case: bool = False, whole: bool = False) -> dict:
    """Sostituisce la sola comparsa che sta in quel punto della pagina."""
    rect = Rect(rect)
    b = block_at(blocks(pdf, i), (rect.tl + rect.br) / 2)
    best = None
    for span in matches(b.text, needle, case, whole) if b else ():
        row = next((r for r in reversed(b.rows) if r.start <= span[0]), b.rows[0])
        g = row.glyphs[min(span[0] - row.start, len(row.glyphs) - 1)]
        at = pymupdf.Point(g.x0, row.base) * _frame(b.turn)
        far = min(abs(at - p) for p in (rect.tl, rect.tr, rect.bl, rect.br))
        if best is None or far < best[0]:
            best = far, span
    if best is None:
        raise PdfError(tr("Questo testo non si può sostituire: è dentro un'immagine, una nota o un campo."))
    return rewrite(pdf, b, swap(b.pieces, [best[1]], new), label=tr("Sostituisci"))


def replace_all(pdf: PdfDoc, needle: str, new: str, pages: list[int], *, case: bool = False, whole: bool = False,
                progress=lambda _d, _t: None) -> dict:
    """Sostituisce dappertutto in un solo passo annullabile."""
    done, skipped, fonts, crowded = 0, 0, set(), 0
    todo = [i for i in pages if matches(pdf.page(i).get_text().replace("\n", " "), needle, case, whole)
            or any(matches(b.text, needle, case, whole) for b in blocks(pdf, i))]
    if not todo:
        return {"done": 0, "skipped": 0, "font": "", "overflow": 0}
    with pdf.edit(tr("Sostituisci tutto"), set(todo)):
        for n, i in enumerate(todo):
            bad: set[int] = set()
            while True:                         # se un blocco non si può riscrivere la pagina riparte senza di lui
                snap = pdf.snapshot("", i)
                got = [0, 0, set()]
                failed = None
                for k in range(len(blocks(pdf, i))):
                    now = blocks(pdf, i)
                    spans = matches(now[k].text, needle, case, whole) if k < len(now) and k not in bad else []
                    if not spans:
                        continue
                    try:
                        report = rewrite(pdf, now[k], swap(now[k].pieces, spans, new))
                    except PdfError:
                        failed = (k, len(spans))
                        break
                    got[0] += len(spans)
                    got[1] += report["overflow"]
                    got[2].add(report["font"])
                if failed is None:
                    break
                pdf.rollback(snap)
                bad.add(failed[0])
                skipped += failed[1]
            done, crowded, fonts = done + got[0], crowded + got[1], fonts | got[2]
            progress(n + 1, len(todo))
        if not done:
            raise PdfError(tr("Ho trovato il testo, ma in questo documento non riesco a riscriverlo senza rovinare "
                              "altro."))
    fonts.discard("")
    return {"done": done, "skipped": skipped, "font": ", ".join(sorted(fonts)), "overflow": crowded}


__all__ = ["Block", "Piece", "block_at", "blocks", "insert", "matches", "move_block", "page_delta",
           "replace_all", "replace_one", "rewrite", "swap", "variant"]
