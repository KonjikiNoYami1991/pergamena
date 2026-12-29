"""Ricostruisce l'impaginazione di un PDF: paragrafi, elenchi, colonne, tabelle, immagini.

Un PDF contiene solo lettere e segni messi in un punto preciso. Qui si risale a ciò che chi
scrive si aspetta di trovare: margini, allineamenti, rientri, interlinea, celle, intestazioni.
Tutte le misure sono in punti dall'angolo in alto a sinistra della pagina.
"""
from __future__ import annotations

import bisect
import io
import logging
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace

import pymupdf

from .tools import Progress, quiet

log = logging.getLogger(__name__)
Rect = pymupdf.Rect


# ---------------------------------------------------------------- modello
@dataclass(frozen=True)
class Look:
    """L'aspetto di un pezzo di testo."""
    font: str = "Arial"
    size: float = 11
    bold: bool = False
    italic: bool = False
    color: int = 0
    underline: bool = False
    strike: bool = False
    script: int = 0                 # 1 apice, -1 pedice
    shade: int = -1                 # evidenziatore, -1 nessuno
    link: str = ""
    stretch: int = 100              # larghezza delle lettere in percentuale, per i caratteri sostituiti
    image: bytes = b""              # un simbolo che non si può scrivere, come figurina nella riga
    drop: float = 0                 # quanto la figurina scende sotto la riga


@dataclass
class Span:
    text: str
    look: Look
    x0: float
    x1: float
    field: str = ""                 # PAGE o NUMPAGES


@dataclass
class Line:
    spans: list[Span]
    base: float
    size: float
    marker: str = ""                # pallino o numero d'elenco, tolto dal testo
    marker_x: float = 0

    @property
    def x0(self) -> float:
        return self.spans[0].x0

    @property
    def x1(self) -> float:
        return self.spans[-1].x1

    @property
    def top(self) -> float:
        return self.base - .74 * self.size

    @property
    def bottom(self) -> float:
        return self.base + .2 * self.size

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def text(self) -> str:
        return "".join(s.text for s in self.spans)


@dataclass
class Edge:
    color: int
    width: float


@dataclass
class Para:
    lines: list[Line]
    left: float = 0
    right: float = 0
    first: float = 0                # rientro della prima riga, rispetto a left
    align: str = "left"
    before: float = 0               # spazio sopra
    step: float = 0                 # distanza fra le righe
    tabs: list[tuple[float, str, bool]] = field(default_factory=list)   # posizione, tipo, puntini
    runs: list[Span] = field(default_factory=list)
    marker: str = ""
    listing: tuple | None = None    # (identificativo dell'elenco, livello, formato, inizio)
    heading: int = 0
    border: Edge | None = None      # linea sotto
    bar: Edge | None = None         # linea a sinistra
    continues: bool = False         # prosegue il paragrafo della pagina o colonna precedente
    kind = "para"

    @property
    def text(self) -> str:
        return "".join(s.text for s in self.runs)

    @property
    def look(self) -> Look:
        weight: Counter = Counter()
        for s in self.runs:
            weight[replace(s.look, underline=False, strike=False, script=0, shade=-1, link="")] += len(s.text.strip())
        return weight.most_common(1)[0][0] if weight else Look()


def image_kind(data: bytes) -> str:
    return "png" if data[:4] == b"\x89PNG" else "jpeg"


@dataclass
class Picture:
    rect: Rect
    data: bytes
    before: float = 0
    align: str = "left"
    left: float = 0
    kind = "image"


@dataclass
class Cell:
    row: int
    col: int
    rows: int
    cols: int
    rect: Rect
    blocks: list = field(default_factory=list)
    fill: int = -1
    edges: dict[str, Edge] = field(default_factory=dict)
    middle: bool = False


@dataclass
class Table:
    rect: Rect
    widths: list[float]
    heights: list[float]
    cells: list[Cell]
    before: float = 0
    pad: float = 0
    kind = "table"


@dataclass
class Columns:
    boxes: list[tuple[float, float, list]]
    top: float
    bottom: float
    before: float = 0
    kind = "columns"


@dataclass
class Shape:
    """Fondo colorato, linea o immagine a posizione fissa, dietro o accanto al testo."""
    rect: Rect
    fill: int = -1
    edge: Edge | None = None
    image: bytes = b""
    behind: bool = True
    text: Para | None = None
    turn: float = 0
    gap: float = 6                  # bianco fra l'immagine e il testo che le gira attorno
    paras: list[Para] = field(default_factory=list)     # casella di testo, vedi fixed.py
    round: float = 0                # raggio degli angoli


@dataclass
class Page:
    width: float
    height: float
    blocks: list = field(default_factory=list)
    shapes: list[Shape] = field(default_factory=list)
    scan: bool = False
    empty_scan: bool = False
    fixed: bool = False             # tutto a posizione fissa, vedi fixed.py


@dataclass
class Layout:
    pages: list[Page]
    margins: dict[tuple[int, int], tuple[float, float, float, float]]    # sinistra, alto, destra, basso
    header: list = field(default_factory=list)
    footer: list = field(default_factory=list)
    band_shapes: list[Shape] = field(default_factory=list)
    first_plain: bool = False       # la prima pagina non ha intestazione
    start: int = 1                  # numero scritto sulla prima pagina
    header_top: float = 36
    footer_bottom: float = 36
    body: Look = field(default_factory=Look)
    body_step: float = 0
    fixed: bool = False             # pagine a posizione fissa, vedi fixed.py


# ---------------------------------------------------------------- caratteri
FAMILIES = (
    (r"^(arial|helvetica|liberationsans|nimbussans|freesans|arimo|sfns|texgyreheros)(?!narrow|n$)", "Arial"),
    (r"^(arialn|liberationsansnarrow|helveticacond|nimbussansn)", "Arial Narrow"),
    (r"^(times|liberationserif|nimbusrom|freeserif|tinos|texgyretermes|stix|cmr|cmbx|cmti|cmsl|sfrm|lmroman)",
     "Times New Roman"),
    (r"^(courier|liberationmono|nimbusmon|freemono|cousine|cmtt|lmmono)", "Courier New"),
    (r"^(calibri|carlito)", "Calibri"), (r"^(cambria|caladea)", "Cambria"),
    (r"^verdana", "Verdana"), (r"^tahoma", "Tahoma"), (r"^georgia", "Georgia"), (r"^trebuchet", "Trebuchet MS"),
    (r"^dejavusansmono", "DejaVu Sans Mono"), (r"^dejavusans", "DejaVu Sans"), (r"^dejavuserif", "DejaVu Serif"),
    (r"^garamond", "Garamond"), (r"^segoeui", "Segoe UI"), (r"^consola", "Consolas"), (r"^candara", "Candara"),
    (r"^corbel", "Corbel"), (r"^constantia", "Constantia"), (r"^comicsans", "Comic Sans MS"),
    (r"^centurygothic", "Century Gothic"), (r"^bookman|^urwbookman", "Bookman Old Style"),
    (r"^(palatino|p052|texgyrepagella)", "Palatino Linotype"), (r"^aptos", "Aptos"), (r"^(symbol|wingdings)", "Symbol"),
)
_STYLE = re.compile(r"(?i)[-,_ ]*(bold|italic|oblique|regular|roman|medium|semibold|demi|light|book|black|heavy|thin|"
                    r"psmt|mt|ps|it|bd|obl)$")


def font_name(name: str) -> str:
    """Il nome della famiglia come lo conosce Word, dal nome interno del PDF."""
    raw = re.sub(r"^[A-Z]{6}\+", "", name)
    if raw.startswith("Type3"):                 # caratteri disegnati, senza nome: ne nasce uno ogni 256 lettere
        return "Type3"
    key = re.sub(r"[^a-z0-9]", "", raw.lower())
    for pattern, family in FAMILIES:
        if re.match(pattern, key):
            return family
    base = re.split(r"[-,]", raw)[0]
    while (cut := _STYLE.sub("", base)) != base and len(cut) > 2:
        base = cut
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base).strip() or "Arial"


SIGN = "\x00simbolo"                # finto carattere dei simboli che diventano figurine
SYMBOLS = {0xF0B7: "•", 0xF0A7: "▪", 0xF0D8: "➢", 0xF0FC: "✓", 0xF076: "❖", 0xF0A8: "◻", 0xF02D: "–", 0xF06F: "◻",
           0xF0E0: "→", 0xF0BE: "–", 0xE0B7: "•"}
BULLETS = "•◦▪‣·●○■□◻➢✓❖➤►–—*→§"
MARKER = re.compile(rf"\s*(?:([{re.escape(BULLETS)}-]|o(?=\s))|"
                    r"(\(?(?:\d{1,3}|[a-zA-Z]|[ivxIVX]{1,5})[.)]))(?=\s|$)")


# altezza naturale di una riga e parte sotto la base, in rapporto al corpo
METRICS = {"Arial": (1.149, .212), "Times New Roman": (1.149, .216), "Courier New": (1.133, .3),
           "Calibri": (1.221, .25), "Cambria": (1.172, .222), "Verdana": (1.215, .21), "Georgia": (1.136, .219),
           "Tahoma": (1.207, .207), "Trebuchet MS": (1.161, .222), "Arial Narrow": (1.149, .212),
           "DejaVu Sans": (1.164, .236), "DejaVu Serif": (1.164, .236), "DejaVu Sans Mono": (1.164, .236)}


def natural(look: Look, step: float) -> bool:
    """Vero se l'interlinea si può scrivere in proporzione al carattere, invece che in punti fissi."""
    known = METRICS.get(look.font)
    return bool(known and look.size > 0 and .8 < step / (known[0] * look.size) < 4)


def below(look: Look, step: float) -> float:
    """Quanto spazio della riga sta sotto la base."""
    return METRICS[look.font][1] * look.size if natural(look, step) else .2 * step


def _rgb(value) -> int:
    if value is None:
        return -1
    if isinstance(value, int | float):
        value = (value,) * 3
    if len(value) == 1:
        value = value * 3
    if len(value) == 4:
        c, m, y, k = value
        value = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    r, g, b = (max(0, min(255, round(v * 255))) for v in value)
    return r << 16 | g << 8 | b


def _over_white(color: int, opacity: float | None) -> int:
    if opacity is None or opacity >= .999 or color < 0:
        return color
    parts = (round(255 - (255 - (color >> s & 255)) * opacity) for s in (16, 8, 0))
    r, g, b = parts
    return r << 16 | g << 8 | b


# ---------------------------------------------------------------- lettura della pagina
@dataclass
class Fill:
    rect: Rect
    color: int
    edge: Edge | None = None
    used: bool = False
    round: float = 0
    z: int = -1                     # ordine di disegno: chi viene dopo sta sopra


@dataclass
class Rule:
    x0: float
    x1: float
    y0: float
    y1: float
    edge: Edge
    used: bool = False
    z: int = -1

    @property
    def flat(self) -> bool:
        return self.x1 - self.x0 >= self.y1 - self.y0


class Raw:
    """Tutto quello che c'è in una pagina, ancora senza un ordine."""

    def __init__(self, page: pymupdf.Page, fonts: dict | None = None, signs: frozenset = frozenset()) -> None:
        self.page = page
        self.signs = signs              # caratteri fatti di simboli: diventano figurine, vedi fixed.py
        self.fonts = fonts or {}        # sostituti dei caratteri che mancano, vedi fonts.py
        self.area = Rect(page.rect)
        self.fills: list[Fill] = []
        self.rules: list[Rule] = []
        self.art: list[Rect] = []
        self.whites: list[Fill] = []
        self.lines: list[Line] = []
        self.turned: list[tuple[Line, Rect, float]] = []
        self.pictures: list[Picture] = []
        self.backdrop: list[Shape] = []
        self._plain: pymupdf.Page | None = None
        self._drawings()
        for n, item in enumerate(i for i in self.fills + self.rules + self.whites if i.z < 0):
            item.z = 10 ** 6 + n
        self._merge()
        hidden = self._text()
        self._dots()
        self._images(hidden)
        if self.scan and self.lines:
            _tame(self.lines)
            self._photo()

    # immagini della pagina senza il testo, per fondi e disegni
    def picture(self, rect: Rect, text: bool = False, dpi: int = 200) -> bytes:
        page = self.page
        if not text:
            if self._plain is None:
                doc = pymupdf.open()
                doc.insert_pdf(page.parent, from_page=page.number, to_page=page.number, annots=False, widgets=False)
                self._plain = doc[0]
                self._plain._keep = doc
                self._plain.add_redact_annot(self._plain.rect, fill=False, cross_out=False)
                self._plain.apply_redactions(images=0, graphics=0, text=0)
            page = self._plain
        return page.get_pixmap(clip=rect, dpi=dpi, alpha=False).tobytes("png")

    def _drawings(self) -> None:
        page_area = self.area.get_area()
        order = 0
        clips: list[tuple[int, Rect]] = []          # i ritagli in vigore: un fondo può sporgere da ciò che mostra
        for d in self.page.get_drawings(extended=True):
            level = d.get("level", 0)
            while clips and clips[-1][0] >= level:
                clips.pop()
            if d["type"] in ("clip", "group"):
                seen = Rect(d["scissor"]) & self.area if d.get("scissor") else self.area
                clips.append((level, seen & clips[-1][1] if clips else seen))
                continue
            order += 1
            for group in (self.fills, self.rules, self.whites):
                for item in reversed(group):
                    if item.z >= 0:
                        break
                    item.z = order
            view = clips[-1][1] if clips else self.area
            r = Rect(d["rect"]) & view
            if d["rect"].width < 0 or d["rect"].height < 0 or (r.is_empty and max(r.width, r.height) < 1):
                continue
            fill = _over_white(_rgb(d.get("fill")), d.get("fill_opacity")) if d.get("fill") is not None else -1
            stroke = _over_white(_rgb(d.get("color")), d.get("stroke_opacity")) if d.get("color") is not None else -1
            width = d.get("width") or 0
            corner = 0.0
            curves = [it for it in d["items"] if it[0] == "c"]
            straight = all(it[0] in ("re", "qu") or (it[0] == "l" and (
                abs(it[1].x - it[2].x) < .5 or abs(it[1].y - it[2].y) < .5)) for it in d["items"] if it[0] != "c")
            if curves:
                small = min(14., .35 * min(r.width, r.height) + 1)
                rounded = straight and len(curves) <= 8 and len(d["items"]) > len(curves) and all(
                    max(p.x for p in c[1:]) - min(p.x for p in c[1:]) <= small
                    and max(p.y for p in c[1:]) - min(p.y for p in c[1:]) <= small for c in curves)
                if not rounded:
                    self._sketch(d, r, view)
                    continue
                corner = min(max(max(p.x for p in c[1:]) - min(p.x for p in c[1:]) for c in curves),
                             .5 * min(r.width, r.height))
            elif not straight or (fill >= 0 and self._shaped(d, r)):
                self._sketch(d, r, view)
                continue
            if fill < 0 and stroke < 0:
                continue
            if fill >= 0 and not curves and len(d["items"]) == 1 and d["items"][0][0] in ("re", "qu") \
                    and (d.get("fill_opacity") or 1) > .98 and min(r.width, r.height) > 4:
                self._cover(r)                  # ciò che un fondo pieno nasconde non c'è più
            if fill >= 0:
                thin = min(r.width, r.height)
                if thin <= 2.5 and max(r.width, r.height) > 3 * thin:
                    whole = Rect(d["rect"])     # una linea sul bordo del ritaglio resta spessa com'era
                    if min(whole.width, whole.height) <= 2.5:
                        thin = min(whole.width, whole.height)
                        r = Rect(r.x0, whole.y0, r.x1, whole.y1) if whole.width >= whole.height else \
                            Rect(whole.x0, r.y0, whole.x1, r.y1)
                    self.rules.append(Rule(r.x0, r.x1, r.y0, r.y1, Edge(fill, max(.25, thin))))
                    continue
                if len(d["items"]) > 4 and not curves and len({it[0] for it in d["items"]} - {"l"}):
                    for it in d["items"]:       # più rettangoli in un solo disegno
                        if it[0] == "re":
                            self._fill(Rect(it[1]) & view, fill, None)
                    continue
                if fill == 0xFFFFFF and stroke < 0 and (r.get_area() > .8 * page_area or not self._under(r)):
                    if r.get_area() < .05 * page_area and (any(
                            k.x0 < r.x1 and r.x0 < k.x1 and k.y0 < r.y1 and r.y0 < k.y1 for k in self.rules) or any(
                            f.edge and not (f.rect & r).is_empty and r not in f.rect for f in self.fills)):
                        self.whites.append(Fill(r, 0xFFFFFF))   # un cartellino bianco che copre un tratto di linea
                    continue
                self._fill(r, fill, Edge(stroke, width) if stroke >= 0 else None, corner)
                continue
            edge = Edge(stroke, max(.25, width))
            for it in d["items"]:
                if it[0] == "l":
                    a, b = it[1], it[2]
                    x0, x1 = max(view.x0, min(a.x, b.x)), min(view.x1, max(a.x, b.x))
                    y0, y1 = max(view.y0, min(a.y, b.y)), min(view.y1, max(a.y, b.y))
                    if x0 <= x1 and y0 <= y1:
                        self.rules.append(Rule(x0, x1, y0, y1, edge))
                elif it[0] in ("re", "qu") or curves:
                    box = r if curves else (Rect(it[1]) if it[0] == "re" else it[1].rect) & view
                    if box.is_empty and max(box.width, box.height) < 1:
                        continue
                    if min(box.width, box.height) < 1.5:
                        self.rules.append(Rule(box.x0, box.x1, box.y0, box.y1, edge))
                    else:
                        self.fills.append(Fill(Rect(box), -1, edge, round=corner))
                    if curves:
                        break

    @staticmethod
    def _shaped(d: dict, r: Rect) -> bool:
        """Vero per una figura a lati dritti che non è un rettangolo: una L, una E, una freccia a gradini."""
        lines = [it for it in d["items"] if it[0] == "l"]
        if len(lines) < 5 or len(lines) != len(d["items"]) or r.get_area() < 4:
            return False
        twice = sum(a.x * b.y - b.x * a.y for _, a, b in lines)
        return abs(twice) / 2 < .9 * Rect(d["rect"]).get_area()

    def _sketch(self, d: dict, r: Rect, view: Rect) -> None:
        """Un disegno a mano libera. Se è fatto di pezzi lontani, come i segni di taglio agli angoli del foglio,
        ogni pezzo conta per sé: altrimenti l'intera pagina sembrerebbe un disegno solo."""
        if r.get_area() < .05 * self.area.get_area() or len(d["items"]) < 2:
            self.art.append(r)
            return
        parts: list[Rect] = []
        for it in d["items"]:
            if it[0] == "re":
                box = Rect(it[1])
            elif it[0] == "qu":
                box = it[1].rect
            else:
                xs, ys = [p.x for p in it[1:] if hasattr(p, "x")], [p.y for p in it[1:] if hasattr(p, "x")]
                if not xs:
                    continue
                box = Rect(min(xs), min(ys), max(xs), max(ys))
            half = (d.get("width") or 0) / 2 + .2
            box += (-half, -half, half, half)
            again = True
            while again:
                again = False
                for other in parts:
                    if box.x0 <= other.x1 and other.x0 <= box.x1 and box.y0 <= other.y1 and other.y0 <= box.y1:
                        parts.remove(other)
                        box |= other
                        again = True
                        break
            parts.append(box)
        self.art += [p & view for p in parts if not (p & view).is_empty]

    def _merge(self) -> None:
        """Riunisce le linee disegnate a pezzi, una per cella, e ricorda dove si toccavano."""
        self.joints: list[tuple[float, float]] = []
        out: list[Rule] = []
        for r in sorted(self.rules, key=lambda r: (r.flat, round(r.y0 if r.flat else r.x0, 1), r.x0, r.y0)):
            last = out[-1] if out else None
            if last and last.flat and r.flat and abs(last.y0 - r.y0) < .4 and last.edge == r.edge and \
                    -1 < r.x0 - last.x1 < 1.5:
                self.joints.append((r.x0, r.y0))
                last.x1 = max(last.x1, r.x1)
            else:
                out.append(r)
        self.rules = out

    def _cover(self, r: Rect) -> None:
        box = r + (-.5, -.5, .5, .5)
        self.fills = [f for f in self.fills if f.rect not in box]
        self.rules = [k for k in self.rules if Rect(k.x0, k.y0, k.x1, k.y1) not in box]
        self.art = [a for a in self.art if a not in box]

    def _under(self, r: Rect) -> bool:
        return any(r in f.rect and f.color not in (-1, 0xFFFFFF) for f in self.fills)

    def _fill(self, r: Rect, color: int, edge: Edge | None, corner: float = 0) -> None:
        if r.width > 1 and r.height > 1:
            self.fills.append(Fill(r, color, edge, round=corner))

    def _text(self) -> bool:
        # niente TEXT_COLLECT_STYLES: scambia i bordi delle tabelle per sottolineature e perde lettere
        flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE
        links = [(Rect(ln["from"]), ln["uri"]) for ln in self.page.get_links() if ln.get("uri")]
        marks = [f for f in self.fills if f.color >= 0 and f.rect.height < 60]
        flat = [r for r in self.rules if r.flat and r.edge.width < 3]
        shown = hidden = 0
        for block in self.page.get_text("rawdict", flags=flags)["blocks"]:
            for ln in block.get("lines", ()):
                spans: list[Span] = []
                base = size = weight = 0.0
                up = ln["dir"][0] > .999
                for s in ln["spans"]:
                    chars = [c for c in s["chars"] if c["c"] != "\u200b"]
                    text = "".join(c["c"] for c in chars)
                    if not text or s["size"] < 1:
                        continue
                    state = s.get("char_flags", 16)
                    glyphless = s["font"] == "GlyphLessFont" or not state & (16 | 32) or s.get("alpha", 255) == 0
                    hidden += glyphless * len(text)
                    shown += (not glyphless) * len(text)
                    bold = bool(s["flags"] & 16) or state & 48 == 48
                    look = Look(font_name(s["font"]), round(s["size"] * 2) / 2, bold, bool(s["flags"] & 2),
                                0 if glyphless else s["color"],
                                script=1 if s["flags"] & 1 else 0)
                    if swap := self.fonts.get((look.font, bold, look.italic)):
                        look = replace(look, font=swap[0], stretch=swap[1])
                    if s["font"].lower().split("+")[-1].startswith(("symbol", "wingdings", "opensymbol")):
                        text = "".join(SYMBOLS.get(ord(c), c) for c in text)
                        look = replace(look, font="Arial", stretch=100)
                    if s["font"] in self.signs and up:
                        text = "".join(c["c"] if c["c"].isspace() else "\ufffc" for c in chars)
                        look = Look(SIGN, look.size, color=look.color)
                    n = len(text.strip())
                    if n and s["size"] * n >= size * weight * .5 and not look.script:
                        if s["size"] > size or not weight:
                            base, size = s["origin"][1], s["size"]
                        weight += n
                    if not base:
                        base, size = s["origin"][1], s["size"]
                    self._split(spans, text, chars, look, links, marks,
                                self._strokes(flat, ln["bbox"], s["origin"][1], s["size"]), s["origin"][1])
                if not spans or not "".join(s.text for s in spans).strip():
                    continue
                for s in spans:                 # apici e pedici: riconosciuti anche dalla sola altezza
                    lift = base - s.lift
                    if s.look.size < .85 * size and abs(lift) > .08 * size:
                        s.look = replace(s.look, script=1 if lift > 0 else -1, size=round(size * 2) / 2)
                    elif s.look.script:
                        s.look = replace(s.look, script=0)
                line = Line(spans, base, size)
                _trim(line)
                if up:
                    if self.signs:
                        self._signs(line)
                    self.lines.append(line)
                elif line.text.strip():
                    import math
                    turn = -math.degrees(math.atan2(-ln["dir"][1], ln["dir"][0]))
                    self.turned.append((line, Rect(ln["bbox"]), turn))
        return hidden > 3 * max(1, shown)

    def _signs(self, line: Line) -> None:
        """I simboli che esistono solo nel loro carattere diventano figurine dentro la riga."""
        for s in line.spans:
            if s.look.font != SIGN:
                continue
            size = s.look.size
            r = Rect(s.x0 - .2, line.base - 1.05 * size, s.x1 + .2, line.base + .3 * size) & self.area
            if r.is_empty:
                continue
            pix = self.page.get_pixmap(clip=r, dpi=300, alpha=False)
            gray = pymupdf.Pixmap(pymupdf.csGRAY, pix)
            rows = [y for y in range(gray.height)
                    if min(gray.samples[y * gray.stride:y * gray.stride + gray.width]) < 215]
            if not rows:
                s.look = replace(s.look, font="Arial")
                s.text = " " * len(s.text)
                continue
            top, low = max(0, rows[0] - 2), min(gray.height, rows[-1] + 3)
            r = Rect(r.x0, r.y0 + top * 72 / 300, r.x1, r.y0 + low * 72 / 300)
            data = self.page.get_pixmap(clip=r, dpi=300, alpha=False).tobytes("png")
            s.look = replace(s.look, image=data, drop=r.y1 - line.base)

    @staticmethod
    def _strokes(flat: list[Rule], box, base: float, size: float) -> list[tuple[Rule, bool]]:
        """Linee che sottolineano (True) o barrano (False) questa riga, non più larghe della riga stessa."""
        out = []
        for r in flat:
            y = (r.y0 + r.y1) / 2 - base
            if r.x0 >= box[0] - 2 and r.x1 <= box[2] + 2 and r.x1 - r.x0 > 2:
                if 0 <= y < .32 * size:
                    out.append((r, True))
                elif -.45 * size < y < -.15 * size:
                    out.append((r, False))
        return out

    @staticmethod
    def _split(spans, text, chars, look, links, marks, strokes, origin) -> None:
        """Un pezzo per ogni tratto con lo stesso aspetto, tenendo conto di collegamenti ed evidenziatore."""
        for c, sign in zip(chars, text, strict=True):
            b = c["bbox"]
            x, y = (b[0] + b[2]) / 2, origin - .3 * look.size
            link = next((u for r, u in links if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1), "") if links else ""
            shade = -1
            for f in marks:
                r = f.rect
                if r.x0 - 1 <= x <= r.x1 + 1 and r.y0 <= y <= r.y1 and r.height < 1.9 * look.size:
                    shade = f.color
            under = strike = False
            for r, below in strokes:
                if r.x0 - .5 <= x <= r.x1 + .5:
                    r.used = True
                    under, strike = under or below, strike or not below
            this = look
            if link or shade >= 0 or under or strike:
                this = replace(look, link=link, shade=shade, underline=under, strike=strike)
            if spans and spans[-1].look == this and spans[-1].lift == origin:
                spans[-1].text += sign
                spans[-1].x1 = b[2]
            else:
                span = Span(sign, this, b[0], b[2])
                span.lift = origin
                spans.append(span)

    def _photo(self) -> None:
        """Dalla fotografia della pagina: linee delle tabelle, figure, colore e grassetto del testo."""
        dpi = 100
        k = dpi / 72
        pix = self.page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
        gray = pymupdf.Pixmap(pymupdf.csGRAY, pix)
        w, h, data = gray.width, gray.height, gray.samples
        dark = data.translate(bytes(1 if v < 185 else 0 for v in range(256)))
        grid = dark if gray.stride == w else b"".join(dark[y * gray.stride:y * gray.stride + w] for y in range(h))
        long = re.compile(rb"\x01{%d,}" % round(24 * k))
        found: list[Rule] = []

        def add(flat: bool, at: int, a: int, b: int) -> None:
            for r in reversed(found[-40:]):
                p, q, s = (r.x0, r.x1, r.y1) if flat else (r.y0, r.y1, r.x1)
                if r.flat == flat and at / k - s < 1.2 and _overlap(a / k, b / k, p, q) > .6 * min(q - p, (b - a) / k):
                    if flat:
                        r.y1, r.x0, r.x1 = at / k, min(p, a / k), max(q, b / k)
                    else:
                        r.x1, r.y0, r.y1 = at / k, min(p, a / k), max(q, b / k)
                    return
            box = (a / k, b / k, at / k, at / k) if flat else (at / k, at / k, a / k, b / k)
            found.append(Rule(*box, Edge(0, .5)))

        for y in range(h):
            for m in long.finditer(grid, y * w, y * w + w):
                add(True, y, m.start() - y * w, m.end() - y * w)
        for x in range(w):
            for m in long.finditer(grid[x::w]):
                add(False, x, m.start(), m.end())
        words = [Rect(ln.x0, ln.top, ln.x1, ln.bottom) for ln in self.lines]
        for r in found:
            thick = (r.y1 - r.y0) if r.flat else (r.x1 - r.x0)
            if r.flat and 6 < thick < 60 and r.x1 - r.x0 > 80:      # fascia piena, come l'intestazione di una tabella
                x, y = round((r.x0 + 2) * k), round((r.y0 + 2) * k)
                shade = pix.pixel(min(pix.width - 1, x), min(pix.height - 1, y))
                self.fills.append(Fill(Rect(r.x0, r.y0, r.x1, r.y1), shade[0] << 16 | shade[1] << 8 | shade[2]))
                self.rules += [Rule(r.x0, r.x1, r.y0, r.y0, Edge(0, .5)), Rule(r.x0, r.x1, r.y1, r.y1, Edge(0, .5))]
                continue
            if thick > 3 or (r.flat and any(b.x0 - 3 < r.x0 and r.x1 < b.x1 + 3 and b.y0 < r.y0 < b.y1 + 3
                                            for b in words)):
                continue
            mid = (r.y0 + r.y1) / 2 if r.flat else (r.x0 + r.x1) / 2
            r.edge = Edge(0, max(.5, min(2, thick)))
            if r.flat:
                r.y0 = r.y1 = mid
            else:
                r.x0 = r.x1 = mid
            self.rules.append(r)
        self._figures(grid, w, h, k, words)
        self._ink(pix, k)

    def _figures(self, grid: bytes, w: int, h: int, k: float, words: list[Rect]) -> None:
        """Zone piene d'inchiostro che non sono parole: foto, loghi, grafici."""
        side = 8
        full = set()
        for gy in range(h // side):
            rows = [grid[(gy * side + n) * w:(gy * side + n + 1) * w] for n in range(0, side, 2)]
            for gx in range(w // side):
                if sum(row.count(1, gx * side, gx * side + side) for row in rows) > .3 * side * side / 2:
                    full.add((gx, gy))
        for b in words:
            for gy in range(int(b.y0 * k / side), int(b.y1 * k / side) + 1):
                for gx in range(int(b.x0 * k / side), int(b.x1 * k / side) + 1):
                    full.discard((gx, gy))
        while full:
            queue = [full.pop()]
            group = list(queue)
            while queue:
                x, y = queue.pop()
                for p in [(x + i, y + j) for i in (-2, -1, 0, 1, 2) for j in (-2, -1, 0, 1, 2)]:
                    if p in full:
                        full.remove(p)
                        queue.append(p)
                        group.append(p)
            xs, ys = [p[0] for p in group], [p[1] for p in group]
            r = Rect(min(xs), min(ys), max(xs) + 1, max(ys) + 1) * (side / k)
            if min(r.width, r.height) > 24 and len(group) * (side / k) ** 2 > .2 * r.get_area() \
                    and r.get_area() < .7 * self.area.get_area() and not any(
                        (r & b).get_area() > .5 * b.get_area() for b in words):
                r = (r + (-3, -3, 3, 3)) & self.area
                self.pictures.append(Picture(r, self.page.get_pixmap(clip=r, dpi=200, alpha=False).tobytes("jpg")))

    def _ink(self, pix: pymupdf.Pixmap, k: float) -> None:
        """Colore e grassetto delle parole, dai punti più scuri della fotografia."""
        data, stride, n = pix.samples, pix.stride, pix.n
        weights: list[tuple[Line, float]] = []
        for ln in self.lines:
            box = (max(0, int(ln.x0 * k)), max(0, int((ln.base - .62 * ln.size) * k)),
                   min(pix.width, int(ln.x1 * k) + 1), min(pix.height, int(ln.base * k) + 1))
            dots = []
            for y in range(box[1], box[3]):
                row = data[y * stride + box[0] * n:y * stride + box[2] * n]
                dots += zip(row[0::n], row[1::n], row[2::n], strict=True)
            if len(dots) < 12:
                continue
            dots.sort(key=sum)
            edge = max(0, box[0] - 4)
            back = sorted((tuple(data[y * stride + x * n:y * stride + x * n + 3]) for y in range(box[1], box[3])
                           for x in range(edge, box[0] - 1)), key=sum) or dots
            back = back[len(back) // 2]
            if sum(back) < 330:                         # testo chiaro su fondo scuro
                dots.reverse()
            some = dots[:max(3, len(dots) // 25)]
            ink = [round(statistics.fmean(d[c] for d in some)) for c in range(3)]
            paper = sum(dots[-max(1, len(dots) // 4)])
            half = (sum(ink) + paper) / 2
            cover = sum((sum(d) < half) == (sum(ink) < paper) for d in dots) / len(dots)
            if max(ink) - min(ink) > 45 or min(ink) > 200 or (ln.size > 12 and min(ink) > 45):
                color = ink[0] << 16 | ink[1] << 8 | ink[2]
                for s in ln.spans:
                    s.look = replace(s.look, color=color)
            weights.append((ln, cover))
        usual = statistics.median(c for _, c in weights) if weights else 1
        for ln, cover in weights:
            if cover > (1.18 if ln.size > 11.5 else 1.3) * usual and len(ln.text) > 2:
                for s in ln.spans:
                    s.look = replace(s.look, bold=True)

    def _dots(self) -> None:
        """Pallini d'elenco disegnati invece che scritti, come fanno i browser."""
        small = [r for r in self.art if 1 < r.width < 8 and .7 < r.width / max(.1, r.height) < 1.4]
        small += [f.rect for f in self.fills if f.color >= 0 and 1 < f.rect.width < 8
                  and .8 < f.rect.width / f.rect.height < 1.25]
        for r in small:
            y = (r.y0 + r.y1) / 2
            near = min((ln for ln in self.lines if 1 < ln.x0 - r.x1 < 26 and ln.top < y < ln.base),
                       key=lambda ln: ln.x0, default=None)
            if near and r.width < .75 * near.size and not near.marker:
                near.marker, near.marker_x = "•" if any(r is a for a in self.art) else "▪", r.x0
                near.marker_color = near.spans[0].look.color
                self.art = [a for a in self.art if a is not r]
                self.fills = [f for f in self.fills if f.rect is not r]

    def _images(self, hidden: bool) -> None:
        self.scan = False
        page_area = self.area.get_area()
        for info in self.page.get_image_info(xrefs=True):
            r = Rect(info["bbox"]) & self.area
            if r.is_empty or min(r.width, r.height) < 3:
                continue
            if r.get_area() > .8 * page_area:
                if hidden or not self.lines:
                    self.scan = True            # il testo riconosciuto prende il posto della fotografia
                    continue
                self.backdrop.append(Shape(r, image=self.picture(r, dpi=150)))
                continue
            self.pictures.append(Picture(r, self._extract(info, r)))

    def _extract(self, info: dict, r: Rect) -> bytes:
        a, b, c, d = info["transform"][:4]
        xref = info.get("xref")
        if xref and a > 0 and d > 0 and abs(b) + abs(c) < .01 and Rect(info["bbox"]) in self.area + (-1, -1, 1, 1):
            try:
                raw = self.page.parent.extract_image(xref)
                if raw["ext"] in ("png", "jpeg") and not raw.get("smask") and raw.get("colorspace", 3) <= 3:
                    return raw["image"]
                if raw.get("smask"):
                    pix, mask = pymupdf.Pixmap(self.page.parent, xref), pymupdf.Pixmap(self.page.parent, raw["smask"])
                    if pix.colorspace and pix.colorspace.n > 3:
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    if (pix.width, pix.height) == (mask.width, mask.height):
                        if pix.alpha:
                            pix = pymupdf.Pixmap(pix, 0)
                        return pymupdf.Pixmap(pix, mask).tobytes("png")
            except Exception:
                log.info("immagine %s presa dal disegno della pagina", xref)
        return self.picture(r)


def _trim(line: Line) -> None:
    """Toglie gli spazi ai bordi, tenendo giuste le posizioni."""
    spans = line.spans
    while len(spans) > 1 and not spans[0].text.strip():
        spans.pop(0)
    while len(spans) > 1 and not spans[-1].text.strip():
        spans.pop()
    for s, cut in ((spans[0], len(spans[0].text) - len(spans[0].text.lstrip())),
                   (spans[-1], -(len(spans[-1].text) - len(spans[-1].text.rstrip())))):
        if cut and len(s.text.strip()):
            each = min((s.x1 - s.x0) / len(s.text), .3 * s.look.size)
            if cut > 0:
                s.text, s.x0 = s.text[cut:], s.x0 + cut * each
            else:
                s.text, s.x1 = s.text[:cut], s.x1 + cut * each


# ---------------------------------------------------------------- righe e gruppi
def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return min(a1, b1) - max(a0, b0)


def _bounds(item) -> tuple[float, float, float, float]:
    if isinstance(item, Line):
        x0 = min(item.x0, item.marker_x) if item.marker else item.x0
        return x0, item.top, item.x1, item.bottom
    if isinstance(item, Rule):
        return item.x0, item.y0, item.x1, item.y1
    return tuple(item.rect)


def _bands(items: list) -> list[list]:
    """Fasce orizzontali separate da bianco."""
    out: list[list] = []
    limit = -1e9
    for it in sorted(items, key=lambda i: _bounds(i)[1]):
        _, top, _, bottom = _bounds(it)
        if out and top < limit - .5:
            out[-1].append(it)
            limit = max(limit, bottom)
        else:
            out.append([it])
            limit = bottom
    return out


def _spread(items: list) -> list[list[float]]:
    """Intervalli orizzontali occupati, uniti quando si toccano."""
    out: list[list[float]] = []
    for x0, _, x1, _ in sorted(map(_bounds, items)):
        if out and x0 <= out[-1][1]:
            out[-1][1] = max(out[-1][1], x1)
        else:
            out.append([x0, x1])
    return out


def _free(gap: tuple[float, float], band: list) -> tuple[float, float] | None:
    """La parte più larga di `gap` che resta bianca anche in questa fascia."""
    points = [gap[0]]
    for a, b in _spread([i for i in band if not (isinstance(i, Rule) and i.flat)]):
        if b > gap[0] and a < gap[1]:
            points += [max(a, gap[0]), min(b, gap[1])]
    points.append(gap[1])
    a, b = max(zip(points[::2], points[1::2], strict=True), key=lambda p: p[1] - p[0])
    return (a, b)


def _clear(lines: list[Line], x0: float, x1: float) -> list[tuple[float, float]]:
    """Strisce verticali che nessuna riga attraversa."""
    out, at = [], None
    for ln in sorted(lines, key=lambda i: i.x0):
        if at is not None and ln.x0 - at > .8 * ln.size:
            out.append((at, ln.x0))
        at = max(at or x0, ln.x1)
    return out


def _size(items: list) -> float:
    sizes = [i.size for i in items if isinstance(i, Line)]
    return statistics.median(sizes) if sizes else 11


class Builder:
    """Trasforma il contenuto grezzo di una pagina in blocchi ordinati."""

    def __init__(self, raw: Raw) -> None:
        self.soft = False               # vedi _join
        self.raw = raw
        self.floats: list[Picture] = []

    # ---- tabelle disegnate
    def ruled(self) -> list[tuple[Rect, list[Rect]]]:
        out = []
        page = self.raw.page
        try:
            if self.raw.scan:                   # le linee vengono dalla fotografia: si ridisegnano su un foglio
                sheet = pymupdf.open()
                page = sheet.new_page(width=self.raw.area.width, height=self.raw.area.height)
                for r in self.raw.rules:
                    page.draw_line((r.x0, r.y0), (r.x1, r.y1), width=.5)
                for ln in self.raw.lines:       # senza testo la ricerca non trova niente
                    page.insert_text((ln.x0, ln.base), "x", fontsize=max(4, .6 * ln.size))
            finder = page.find_tables(strategy="lines", use_layout=False)
        except Exception:
            log.info("ricerca delle tabelle non riuscita", exc_info=True)
            return out
        for t in finder.tables if finder else ():
            cells = [Rect(c) for c in t.cells if c]
            box = Rect(t.bbox)
            if len(cells) < 2 or box.width < 20 or box.height < 8:
                continue
            inside = [ln for ln in self.raw.lines if _inside(ln, box)]
            if not inside:
                continue
            # riquadri che contengono quasi tutta la pagina: sono decorazioni, non tabelle
            crossing = sum(1 for ln in inside if not any(_inside(ln, c, 3) for c in cells))
            if crossing > .15 * len(inside):
                continue
            if sum(1 for c in cells if any(_inside(ln, c) for ln in inside)) < 2:
                continue
            out.append((box, cells))
        for box, cells in self.striped():
            rivals = [t for t in out if (t[0] & box).get_area() > 0]
            if all(len(t[1]) < len(cells) and (t[0] & box).get_area() > .7 * t[0].get_area() for t in rivals):
                out = [t for t in out if t not in rivals] + [(box, cells)]
        return out

    def striped(self) -> list[tuple[Rect, list[Rect]]]:
        """Tabelle con le sole linee orizzontali, come fatture e articoli scientifici."""
        groups: list[list[Rule]] = []
        for rule in sorted((r for r in self.raw.rules if r.flat and r.x1 - r.x0 > 120), key=lambda r: r.y0):
            for g in groups:
                if abs(g[-1].x0 - rule.x0) < 3 and abs(g[-1].x1 - rule.x1) < 3 and rule.y0 - g[-1].y0 < 420:
                    if rule.y0 - g[-1].y0 > 5:
                        g.append(rule)
                    break
            else:
                groups.append([rule])
        out = []
        for g in groups:
            x0, x1 = min(r.x0 for r in g), max(r.x1 for r in g)
            if len(g) < 2 or any(not r.flat and x0 - 2 < r.x0 < x1 + 2 and _overlap(r.y0, r.y1, g[0].y0, g[-1].y0) > 5
                                 for r in self.raw.rules):
                continue
            ys = [r.y0 for r in g]
            head = [f.rect for f in self.raw.fills if x0 - 3 < f.rect.x0 and f.rect.x1 < x1 + 3
                    and 8 < f.rect.height < 60 and abs(f.rect.y1 - ys[0]) < 4]
            if sum(h.width for h in head) > .9 * (x1 - x0):
                ys.insert(0, head[0].y0)
            lines = [ln for ln in self.raw.lines if x0 - 3 < ln.x0 and ln.x1 < x1 + 3]
            inside = [ln for ln in lines if ys[0] < ln.middle < ys[-1]]
            if len(inside) < 4 or len(ys) < 3:
                continue
            joints = Counter(round(x) for x, y in self.raw.joints if ys[0] - 2 < y < ys[-1] + 2 and x0 + 3 < x < x1 - 3)
            cuts = sorted(x for x, n in joints.items() if n >= 2)
            if not cuts:
                cuts = [(a + b) / 2 for a, b in _clear(inside, x0, x1)]
            if not cuts or any(ln.x0 < c - 2 and ln.x1 > c + 2 for c in cuts for ln in inside):
                continue
            xs = [x0, *cuts, x1]

            def full(row: list[Line], xs=xs) -> bool:
                spots = {bisect.bisect(xs, (ln.x0 + ln.x1) / 2) for ln in row}
                return len(spots) >= max(2, (len(xs) - 1) / 2)

            marks = [ys[0]]
            for a, b in zip(ys, ys[1:], strict=False):  # più righe di testo fra due linee sono più righe di tabella
                rows = [row for row in _level([ln for ln in inside if a < ln.middle < b], False) if full(row)]
                for p, q in zip(rows, rows[1:], strict=False):
                    marks.append((max(ln.bottom for ln in p) + min(ln.top for ln in q)) / 2)
                marks.append(b)
            usual = statistics.median(b - a for a, b in zip(marks, marks[1:], strict=False))
            after = _level([ln for ln in lines if ys[-1] < ln.middle < ys[-1] + 1.4 * usual], False)
            if joints and after and not any(ln.x0 < c - 2 and ln.x1 > c + 2 for c in cuts for ln in after[0]) \
                    and full(after[0]):            # il totale sotto l'ultima linea
                marks.append(max(ln.bottom for ln in sum(after, []) if ln.x0 > cuts[-1] - 2) + 2)
            if not head:       # l'intestazione sopra la prima linea
                above = _level([ln for ln in lines if ys[0] - 1.4 * max(usual, 14) < ln.middle < ys[0]], True)
                if above and full(above[0]) and not any(
                        ln.x0 < c - 2 and ln.x1 > c + 2 for c in cuts for ln in above[0]):
                    marks.insert(0, min(ln.top for ln in above[0]) - 3)
            if len(marks) < 3:
                continue
            cells = [Rect(a, t, b, u) for t, u in zip(marks, marks[1:], strict=False)
                     for a, b in zip(xs, xs[1:], strict=False)]
            out.append((Rect(x0, marks[0], x1, marks[-1]), cells))
        return out

    def grid(self, box: Rect, cells: list[Rect], items: list) -> Table:
        xs, ys = _axis([v for c in cells for v in (c.x0, c.x1)]), _axis([v for c in cells for v in (c.y0, c.y1)])
        widths = [b - a for a, b in zip(xs, xs[1:], strict=False)]
        heights = [b - a for a, b in zip(ys, ys[1:], strict=False)]
        out, taken = [], set()
        for c in sorted(cells, key=lambda c: (round(c.y0), c.x0)):
            c0, c1, r0, r1 = _near(xs, c.x0), _near(xs, c.x1), _near(ys, c.y0), _near(ys, c.y1)
            spots = {(r, k) for r in range(r0, r1) for k in range(c0, c1)}
            if not spots or spots & taken:
                continue
            taken |= spots
            out.append(Cell(r0, c0, r1 - r0, c1 - c0, Rect(xs[c0], ys[r0], xs[c1], ys[r1])))
        for r in range(len(heights)):
            for k in range(len(widths)):
                if (r, k) not in taken:
                    out.append(Cell(r, k, 1, 1, Rect(xs[k], ys[r], xs[k + 1], ys[r + 1])))
        table = Table(Rect(xs[0], ys[0], xs[-1], ys[-1]), widths, heights, sorted(out, key=lambda c: (c.row, c.col)))
        self._dress(table)
        self._pour(table, items)
        return table

    def _dress(self, table: Table) -> None:
        """Bordi e fondo di ogni cella, dai segni disegnati nella pagina."""
        near = table.rect + (-3, -3, 3, 3)
        rules = [r for r in self.raw.rules if near.x0 <= (r.x0 + r.x1) / 2 <= near.x1
                 and near.y0 <= (r.y0 + r.y1) / 2 <= near.y1]
        fills = [f for f in self.raw.fills if (f.rect & near).get_area() > .5 * f.rect.get_area() or
                 (f.color < 0 and f.rect in near)]
        for cell in table.cells:
            c = cell.rect
            for f in fills:
                shared = (f.rect & c).get_area()
                if f.color >= 0 and shared > .7 * c.get_area() and f.rect.get_area() > .5 * c.get_area():
                    cell.fill = f.color
                    f.used = True
                elif f.color >= 0 and f.rect in c + (-1, -1, 1, 1) and shared > .6 * c.get_area():
                    cell.fill = f.color
                    f.used = True
                if f.edge and shared > .8 * c.get_area() and abs(f.rect.get_area() - c.get_area()) < .2 * c.get_area():
                    cell.edges.update(dict.fromkeys(("top", "bottom", "left", "right"), f.edge))
                    f.used = True
            for side, flat, at, a, b in (("top", True, c.y0, c.x0, c.x1), ("bottom", True, c.y1, c.x0, c.x1),
                                         ("left", False, c.x0, c.y0, c.y1), ("right", False, c.x1, c.y0, c.y1)):
                got = 0.0
                edge = None
                for r in rules:
                    if r.flat != flat:
                        continue
                    pos = (r.y0 + r.y1) / 2 if flat else (r.x0 + r.x1) / 2
                    lo, hi = (r.x0, r.x1) if flat else (r.y0, r.y1)
                    if abs(pos - at) < 2.5 and _overlap(lo, hi, a, b) > 0:
                        got += _overlap(lo, hi, a, b)
                        edge = r.edge
                        r.used = True
                if edge and got > .6 * (b - a):
                    cell.edges[side] = edge
        for f in fills:
            if f.color < 0 and f.edge and f.rect in near:
                f.used = True
                r = f.rect
                for cell in table.cells:
                    c = cell.rect
                    for side, gap in (("top", c.y0 - r.y0), ("bottom", c.y1 - r.y1), ("left", c.x0 - r.x0),
                                      ("right", c.x1 - r.x1)):
                        if abs(gap) < 2.5 and (_overlap(c.x0, c.x1, r.x0, r.x1) > 3
                                               if side in ("top", "bottom") else _overlap(c.y0, c.y1, r.y0, r.y1) > 3):
                            cell.edges.setdefault(side, f.edge)

    def _pour(self, table: Table, items: list) -> None:
        held: dict[int, list] = defaultdict(list)
        for it in items:
            x0, y0, x1, y1 = _bounds(it)
            best = max(table.cells, key=lambda c: max(0, _overlap(x0, x1 + .01, c.rect.x0, c.rect.x1))
                       * max(0, _overlap(y0, y1 + .01, c.rect.y0, c.rect.y1)))
            held[id(best)].append(it)
        gaps = [min(_bounds(i)[0] for i in held[id(c)]) - c.rect.x0 for c in table.cells if held[id(c)]]
        table.pad = max(0, min(5.4, min(gaps, default=0)))
        for c in table.cells:
            inner = held[id(c)]
            if not inner:
                continue
            x0, x1 = c.rect.x0 + table.pad, c.rect.x1 - table.pad
            top, bottom = min(_bounds(i)[1] for i in inner), max(_bounds(i)[3] for i in inner)
            over, under = top - c.rect.y0, c.rect.y1 - bottom
            c.middle = over > 4 and abs(over - under) < 3 and c.rect.height > 1.7 * (bottom - top)
            c.blocks = self.flow(inner, x0, x1, None if c.middle else c.rect.y0)
        for k in range(len(table.widths)):      # colonne di numeri: allineate a destra o al centro tutte insieme
            alone = [(c, c.blocks[0]) for c in table.cells if c.col == k and c.cols == 1 and len(c.blocks) == 1
                     and isinstance(c.blocks[0], Para) and len(c.blocks[0].lines) == 1 and not c.blocks[0].marker]
            places = [(p.lines[0].x0, p.lines[0].x1) for _, p in alone]
            if len(alone) < 2 or max(a for a, _ in places) - min(a for a, _ in places) < 2:
                continue
            ends = [b for _, b in places]
            mids = [(a + b) / 2 for a, b in places]
            align = "right" if max(ends) - min(ends) < 1.5 else "center" if max(mids) - min(mids) < 1.5 else ""
            for c, p in alone if align else ():
                off = c.rect.x1 - table.pad - max(ends) if align == "right" else 0
                p.align, p.left, p.first, p.right = align, -5, 0, off if off > 1 else 0

    # ---- dalla pagina ai blocchi
    def page(self, lines: list[Line], x0: float, x1: float, top: float) -> tuple[list, list[Shape]]:
        raw = self.raw
        shapes = list(raw.backdrop)
        items: list = _bind(lines)
        pictures = list(raw.pictures)
        for box, cells in self.ruled():
            inner = [i for i in items if _inside(i, box)] + [p for p in pictures if p.rect in box + (-2, -2, 2, 2)]
            items = [i for i in items if not any(i is k for k in inner)]
            pictures = [p for p in pictures if not any(p is k for k in inner)]
            raw.art = [a for a in raw.art if a not in box]
            items.append(self.grid(box, cells, inner))
        items, art, behind = self._artwork(items)
        pictures += art
        shapes += behind
        items = self._frames(items, pictures)
        for p in pictures:
            beside = [i for i in items if isinstance(i, Line)
                      and _overlap(i.top, i.bottom, p.rect.y0, p.rect.y1) > .4 * i.size]
            around = [i for i in items if isinstance(i, Line) and _overlap(i.x0, i.x1, p.rect.x0, p.rect.x1) > 20
                      and -2 < max(p.rect.y0 - i.bottom, i.top - p.rect.y1) < 40]
            if around and beside:               # la colonna in cui sta la figura: le righe dell'altra non contano
                a, b = min(i.x0 for i in around), max(i.x1 for i in around)
                if a - 2 <= p.rect.x0 and p.rect.x1 <= b + 2:
                    beside = [i for i in beside if _overlap(i.x0, i.x1, a, b) > 4]
            over = [i for i in beside if _overlap(i.x0, i.x1, p.rect.x0, p.rect.x1) > 4]
            if any(t.kind == "table" and p.rect in t.rect for t in items if isinstance(t, Table)):
                continue
            if over:
                shapes.append(Shape(p.rect, image=p.data))
            elif beside:
                self.floats.append(p)
                gap = min(max(p.rect.x0 - i.x1, i.x0 - p.rect.x1) for i in beside)
                shapes.append(Shape(p.rect, image=p.data, behind=False, gap=max(0, min(30, gap - 1))))
            else:
                items.append(p)
        for r in raw.rules:
            if r.used or not r.flat:
                continue
            if r.x1 - r.x0 > 20 and x0 - 3 <= r.x0 and r.x1 <= x1 + 3 and not any(
                    _overlap(*_bounds(i)[1::2], r.y0, r.y1 + .1) > 0 and not isinstance(i, Line)
                    and _overlap(_bounds(i)[0], _bounds(i)[2], r.x0, r.x1) > 0 for i in items):
                r.used = True
                items.append(r)
        blocks = self.flow(items, x0, x1, top)
        self._bars(blocks)
        for f in raw.fills:
            if not f.used and not self._is_mark(f, lines):
                shapes.append(Shape(f.rect, f.color, f.edge))
        for r in raw.rules:
            if not r.used:
                shapes.append(Shape(Rect(r.x0, r.y0, max(r.x1, r.x0 + .1), max(r.y1, r.y0 + .1)), edge=r.edge))
        for line, box, turn in raw.turned:
            para = self._para([line], box.x0, box.x1)
            shapes.append(Shape(box, text=para, turn=turn, behind=False))
        return blocks, shapes

    @staticmethod
    def _is_mark(f: Fill, lines: list[Line]) -> bool:
        return f.color >= 0 and any(s.look.shade == f.color and _overlap(s.x0, s.x1, f.rect.x0, f.rect.x1) > 0
                                    and f.rect.y0 <= ln.base <= f.rect.y1 for ln in lines for s in ln.spans)

    def _artwork(self, items: list) -> tuple[list, list[Picture], list[Shape]]:
        """Grafici e disegni: diventano immagini, con le etichette che hanno dentro."""
        raw = self.raw
        groups: list[Rect] = []
        for r in sorted(raw.art, key=lambda r: r.y0):
            r = Rect(r)
            merged = True
            while merged:
                merged = False
                for g in groups:
                    if not (g + (-6, -6, 6, 6)).intersect(r).is_empty:
                        groups.remove(g)
                        r |= g
                        merged = True
                        break
            groups.append(r)
        pictures, shapes = [], []
        for g in groups:
            # le forme semplici accanto al disegno ne fanno parte, per esempio le barre di un grafico
            grown = True
            while grown:
                grown = False
                for f in raw.fills + raw.rules:
                    r = f.rect if isinstance(f, Fill) else Rect(f.x0, f.y0, f.x1 + .1, f.y1 + .1)
                    if not f.used and r.get_area() < .3 * raw.area.get_area() and r.width < .6 * raw.area.width \
                            and not (g + (-14, -14, 14, 14)).intersect(r).is_empty:
                        f.used = True
                        g |= r
                        grown = True
            if g.width < 4 or g.height < 4:
                continue
            words = [i for i in items if isinstance(i, Line) and _inside(i, g + (-4, -4, 4, 4))]
            dense = sum((i.x1 - i.x0) * i.size for i in words) > .22 * g.get_area()
            longest = max((i.x1 - i.x0 for i in words), default=0)
            if words and (dense or longest > .6 * raw.area.width) or any(
                    isinstance(i, Table) and not (i.rect & g).is_empty for i in items):
                shapes.append(Shape(g, image=raw.picture(g)))
                continue
            near = [i for i in items if isinstance(i, Line) and i.size < 13 and i.x1 - i.x0 < .4 * g.width
                    and i not in words and _inside(i, g + (-12, -4, 12, 14))]
            if min(g.width, g.height) > 60:
                words += near
                for w in near:
                    g |= Rect(_bounds(w))
            items = [i for i in items if not any(i is w for w in words)]
            pictures.append(Picture(g, raw.picture(g + (-1, -1, 1, 1), text=True)))
        return items, pictures, shapes

    def _frames(self, items: list, pictures: list[Picture]) -> list:
        """Riquadri con un bordo o un fondo e del testo dentro: tabelle di una sola cella."""
        raw = self.raw
        found = sorted((f for f in raw.fills if not f.used and f.rect.width > 40
                        and f.rect.height < .6 * raw.area.height), key=lambda f: f.rect.get_area())
        for f in found:
            box = f.rect
            inner = [i for i in items if _inside(i, box)]
            words = [i for i in inner if not isinstance(i, Rule)]
            if not words:
                continue
            across = [i for i in items if not any(i is k for k in inner) and
                      not (Rect(_bounds(i)) & box).is_empty]
            size = _size(words)
            if across or box.height < 1.75 * size or any(
                    min((p.rect & box).width, (p.rect & box).height) > 2 for p in pictures):
                continue
            beside = [i for i in items if not any(i is k for k in inner)
                      and _overlap(*_bounds(i)[1::2], box.y0, box.y1) > 2]
            if beside and box.height > .3 * raw.area.height:
                continue
            f.used = True
            cell = Cell(0, 0, 1, 1, box, fill=f.color)
            if f.edge:
                cell.edges = dict.fromkeys(("top", "bottom", "left", "right"), f.edge)
            table = Table(box, [box.width], [box.height], [cell])
            for r in raw.rules:                         # un bordo disegnato solo su un lato
                if not r.used and Rect(r.x0, r.y0, r.x1 + .1, r.y1 + .1) in box + (-3, -3, 3, 3):
                    for side, gap in (("top", r.y0 - box.y0), ("bottom", r.y1 - box.y1), ("left", r.x0 - box.x0),
                                      ("right", r.x1 - box.x1)):
                        if r.flat == (side in ("top", "bottom")) and abs(gap) < 3:
                            cell.edges[side] = r.edge
                            r.used = True
            self._pour(table, inner)
            items = [i for i in items if not any(i is k for k in inner)] + [table]
        return items

    # ---- colonne e tabelle senza bordi
    def flow(self, items: list, x0: float, x1: float, top: float | None) -> list:
        """Mette in ordine una zona: dall'alto in basso, colonne comprese."""
        bands, out, single = _bands(items), [], []
        cursor = [top]

        def flush() -> None:
            if single:
                out.extend(self._stack([i for b in single for i in b], x0, x1, cursor))
                single.clear()

        k = 0
        while k < len(bands):
            found = self._columns(bands, k)
            if found is None:
                single.append(bands[k])
                k += 1
                continue
            end, cuts = found
            size = _size([i for b in bands[k:end] for i in b])
            while single and k > 0:             # righe iniziali di una sola colonna
                last = single[-1]
                close = min(_bounds(i)[1] for i in bands[k]) - max(_bounds(i)[3] for i in last) < .55 * size
                if not close or any(a < c < b for a, b in _spread(last) for c in cuts) or len(_spread(last)) > 1 or \
                        end - k < 3:
                    break
                bands[k - 1:k + 1] = [single.pop(), bands[k]]
                k -= 1
            flush()
            group = bands[k:end]
            out.append(self._side(group, cuts, x0, x1, cursor))
            k = end
        flush()
        return out

    @staticmethod
    def _columns(bands: list[list], k: int) -> tuple[int, list[float]] | None:
        """Da quale fascia a quale il contenuto è diviso da uno spazio bianco verticale, e dove."""
        spread = _spread([i for i in bands[k] if not isinstance(i, Rule)])
        size = _size(bands[k])
        gaps = [(a[1], b[0]) for a, b in zip(spread, spread[1:], strict=False) if b[0] - a[1] > max(6, .9 * size)]
        if not gaps:
            return None
        reach = []
        for gap in gaps:
            last, keep, j = k, gap, k + 1
            while j < len(bands):
                small = _free(keep, bands[j])
                need = max(5, .7 * size)
                if small is None or small[1] - small[0] < need:
                    break
                kinds = [i for i in bands[j] if not isinstance(i, Rule)]
                if any(_bounds(i)[2] <= small[0] + 1 for i in kinds) and any(
                        _bounds(i)[0] >= small[1] - 1 for i in kinds):
                    last, keep = j, small
                elif kinds:
                    # una sola parte: vale solo se più avanti ne torna un'altra
                    probe = _free(keep, bands[j])
                    keep = probe if probe else keep
                j += 1
            reach.append((last, keep))
        end = max(last for last, _ in reach)
        cuts = [(a + b) / 2 for last, (a, b) in reach if last == end]
        # coda di una sola colonna, attaccata a ciò che precede
        while end + 1 < len(bands):
            nxt = [i for i in bands[end + 1] if not isinstance(i, Rule)]
            gap = min(_bounds(i)[1] for i in bands[end + 1]) - max(_bounds(i)[3] for i in bands[end])
            sides = {sum(c < _bounds(i)[0] for c in cuts) for i in nxt}
            if not nxt or gap > .55 * size or len(sides) != 1 or any(
                    _bounds(i)[0] < c < _bounds(i)[2] for i in nxt for c in cuts):
                break
            mates = [i for i in bands[end] if isinstance(i, Line) and sum(c < i.x0 for c in cuts) in sides]
            if not mates or not isinstance(nxt[0], Line) or abs(mates[-1].size - nxt[0].size) > .6:
                break
            end += 1
        return end + 1, cuts

    def _side(self, group: list[list], cuts: list[float], x0: float, x1: float, cursor: list):
        """Contenuti affiancati: colonne di giornale, tabella senza bordi oppure una riga con tabulazioni."""
        count = len(cuts) + 1

        def col(item) -> int:
            a, _, b, _ = _bounds(item)
            return sum(c < (a + b) / 2 for c in cuts)

        items = [i for b in group for i in b]
        rules = [i for i in items if isinstance(i, Rule)]
        parts = [[i for i in items if not isinstance(i, Rule) and col(i) == c] for c in range(count)]
        top, bottom = min(_bounds(i)[1] for i in items), max(_bounds(i)[3] for i in items)
        extents = [(min(_bounds(i)[0] for i in p), max(_bounds(i)[2] for i in p)) for p in parts if p]
        if len(extents) < count:
            return self._stack(items, x0, x1, cursor)[0]
        texts = [[i for i in p if isinstance(i, Line)] for p in parts]
        widths = [b - a for a, b in extents]
        dense = all(len(t) >= 4 and sum(i.x1 - i.x0 > .8 * w for i in t) > .5 * len(t)
                    for t, w in zip(texts, widths, strict=True))
        if dense and max(widths) < 1.5 * min(widths) and min(len(ln.text) for t in texts for ln in t[:1]) > 8:
            before = top - cursor[0] if cursor[0] is not None else 0
            boxes = []
            for (a, b), p in zip(extents, parts, strict=True):
                boxes.append((a, b, self.flow(p + [r for r in rules if a - 3 <= r.x0 and r.x1 <= b + 3], a, b, top)))
            cursor[0] = bottom
            return Columns(boxes, top, bottom, max(0, before))
        # righe della tabella: quelle allineate restano distinte, il resto sta in una riga sola
        rows: list[list] = []
        for b in group:
            words = [i for i in b if not isinstance(i, Rule)]
            lines_between = any(isinstance(i, Rule) for i in b)
            if not words:
                if rows:
                    rows[-1] += b
                continue
            if rows:
                used = {col(i) for i in words}
                last = max((_bounds(i)[3] for i in rows[-1] if not isinstance(i, Rule)), default=0)
                gap = min(_bounds(i)[1] for i in words) - last
                ruled = lines_between or any(isinstance(i, Rule) for i in rows[-1]) or any(
                    r.flat and last - 1 < r.y0 < min(_bounds(i)[1] for i in words) + 1 for r in self.raw.rules)
                if len(used) < count and gap < .55 * _size(words) and not ruled:
                    rows[-1] += b
                    continue
            rows.append(list(b))
        aligned = total = 0
        for row in rows:
            firsts = [min((i for i in row if isinstance(i, Line) and col(i) == c), key=lambda i: i.base, default=None)
                      for c in range(count)]
            bases = [f.base for f in firsts if f]
            if len(bases) > 1:
                total += 1
                aligned += max(bases) - min(bases) < 2.5
        if len(rows) > 1 and aligned < .75 * total:
            rows = [items]
        simple = all(len([i for i in r if col(i) == c and not isinstance(i, Rule)]) <= 1 for r in rows
                     for c in range(count)) and all(isinstance(i, Line) for i in items)
        if len(rows) == 1 and simple and aligned:
            return self._tabbed(items, x0, x1, cursor)
        bounds = [min(x0, extents[0][0]), *cuts, max(x1, extents[-1][1])]
        # il bordo sinistro di ogni colonna sta appena prima del suo contenuto
        for c in range(1, count):
            lo, hi = extents[c - 1][1], extents[c][0]
            ends = Counter(round(x, 1) for x, y in self.raw.joints
                           if top - 12 < y < bottom + 12 and lo - 1 <= x <= hi + 1)
            bounds[c] = ends.most_common(1)[0][0] if ends else max(lo + .25 * (hi - lo), hi - 6)
        flat = sorted({round(r.y0, 1) for r in [*self.raw.rules, *rules] if r.flat and top - 12 < r.y0 < bottom + 12
                       and r.x1 - r.x0 > .3 * (bounds[-1] - bounds[0])})
        ys = [top - 1]
        for above, below in zip(rows, rows[1:], strict=False):
            a = max(_bounds(i)[3] for i in above if not isinstance(i, Rule))
            b = min(_bounds(i)[1] for i in below if not isinstance(i, Rule))
            ys.append(next((y for y in flat if a - 2 <= y <= b + 2), (a + b) / 2))
        ys.append(next((y for y in flat if bottom - 2 <= y < bottom + 12), bottom + 1))
        fills = [f for f in self.raw.fills if f.color >= 0 and not f.used and f.rect.y0 <= top <= f.rect.y1 + 1
                 and f.rect.height < 5 * _size(items) and top - f.rect.y0 < 14 and f.rect.width > .5 * (x1 - x0)]
        if fills:
            ys[0] = min(f.rect.y0 for f in fills)
        elif over := [y for y in flat if top - 12 < y <= top]:
            ys[0] = over[-1]
        if cursor[0] is not None:
            ys[0] = max(ys[0], cursor[0])
        cells = [Rect(a, c, b, d) for c, d in zip(ys, ys[1:], strict=False)
                 for a, b in zip(bounds, bounds[1:], strict=False)]
        within = [r for r in rules if all(abs(r.y0 - y) > 2.5 for y in ys)]
        for r in rules:
            r.used = False
        table = self.grid(Rect(bounds[0], ys[0], bounds[-1], ys[-1]), cells,
                          [i for i in items if not isinstance(i, Rule)] + within)
        for r in rules:
            r.used = True
        table.before = max(0, table.rect.y0 - cursor[0]) if cursor[0] is not None else 0
        cursor[0] = table.rect.y1
        return table

    # ---- paragrafi
    def _room(self, line: Line, x0: float, x1: float) -> tuple[float, float]:
        """Spazio a disposizione della riga, tolte le immagini a lato."""
        for p in self.floats:
            if _overlap(line.top, line.bottom, p.rect.y0 - 2, p.rect.y1 + 2) > 0:
                if p.rect.x1 <= line.x0 + 2:
                    x0 = max(x0, p.rect.x1)
                elif p.rect.x0 >= line.x1 - 2:
                    x1 = min(x1, p.rect.x0)
        return x0, x1

    def _tabbed(self, lines: list[Line], x0: float, x1: float, cursor: list) -> Para:
        """Pezzi sulla stessa riga, separati da tabulazioni."""
        lines = sorted(lines, key=lambda ln: ln.x0)
        first = lines[0]
        spans = list(first.spans)
        tabs = []
        for ln in lines[1:]:
            if abs(ln.x1 - x1) < 3 and ln.x0 > x0 + .3 * (x1 - x0):
                tabs.append((ln.x1 - x0, "right", False))
            elif abs((ln.x0 + ln.x1) / 2 - (x0 + x1) / 2) < 3:
                tabs.append(((ln.x0 + ln.x1) / 2 - x0, "center", False))
            else:
                tabs.append((ln.x0 - x0, "left", False))
            spans += [Span("\t", ln.spans[0].look, ln.x0, ln.x0), *ln.spans]
        size = max(ln.size for ln in lines)
        whole = Line(spans, first.base, size, first.marker, first.marker_x)
        para = Para([whole], first.x0 - x0, 0, 0, tabs=tabs, runs=_join([whole]), step=1.2 * size, marker=first.marker)
        self._place(para, cursor)
        return para

    def _place(self, para: Para, cursor: list) -> None:
        """Spazio prima, dal punto in cui finiva il blocco precedente."""
        under = below(para.look, para.step)
        top = para.lines[0].base - para.step + under
        if cursor[0] is not None:
            para.before = max(0, top - cursor[0])
        cursor[0] = max(cursor[0] or 0, para.lines[-1].base + under)

    def _stack(self, items: list, x0: float, x1: float, cursor: list) -> list:
        """Una sola colonna: paragrafi, immagini, tabelle e linee, dall'alto in basso."""
        out: list = []
        lines: list[Line] = []

        def flush() -> None:
            if lines:
                rows = _rows(lines)
                for group in self._paragraphs(rows, x0, x1):
                    if len(group[0]) > 1:
                        out.append(self._tabbed(group[0], x0, x1, cursor))
                    else:
                        para = self._para([r[0] for r in group], x0, x1)
                        self._place(para, cursor)
                        out.append(para)
                lines.clear()

        for it in sorted(items, key=lambda i: _bounds(i)[1]):
            if isinstance(it, Line):
                lines.append(it)
                continue
            flush()
            if isinstance(it, Rule):
                last = out[-1] if out else None
                if isinstance(last, Para) and not last.border and it.y0 - last.lines[-1].base < 14:
                    last.border = it.edge
                    last.left = min(last.left, max(0, it.x0 - x0)) if last.align == "left" else last.left
                    if x1 - it.x1 > 3:
                        last.right = x1 - it.x1
                else:
                    para = Para([Line([Span("", Look(size=2), it.x0, it.x1)], it.y0, 2)], max(0, it.x0 - x0),
                                max(0, x1 - it.x1), step=2, border=it.edge)
                    if cursor[0] is not None:
                        para.before = max(0, it.y0 - 2 - cursor[0])
                    out.append(para)
                cursor[0] = max(cursor[0] or 0, it.y1)
                continue
            if cursor[0] is not None:
                it.before = max(0, it.rect.y0 - cursor[0])
            if isinstance(it, Picture):
                mid = (it.rect.x0 + it.rect.x1) / 2
                it.align = ("center" if abs(mid - (x0 + x1) / 2) < 4 and it.rect.x0 > x0 + 4 else
                            "right" if abs(it.rect.x1 - x1) < 3 and it.rect.x0 > x0 + 20 else "left")
                it.left = max(0, it.rect.x0 - x0) if it.align == "left" else 0
            cursor[0] = it.rect.y1
            out.append(it)
        flush()
        return out

    def _paragraphs(self, rows: list[list[Line]], x0: float, x1: float) -> list[list[list[Line]]]:
        """Riunisce le righe che un programma di scrittura avrebbe mandato a capo da solo."""
        steps: dict[float, Counter] = defaultdict(Counter)
        for a, b in zip(rows, rows[1:], strict=False):
            step = b[0].base - a[0].base
            if abs(a[0].size - b[0].size) < .3 and .9 * a[0].size < step < 2.2 * a[0].size:
                steps[round(a[0].size)][round(step * 2) / 2] += 1
        usual = {}
        for size, seen in steps.items():
            top = seen.most_common(1)[0][1]
            usual[size] = min(s for s, n in seen.items() if n >= max(2, .5 * top) or len(seen) == 1 or n == top)
        for size, step in list(usual.items()):  # righe molto distanti sono paragrafi, se non è così in tutto il testo
            if step > 1.75 * size and steps[size][step] < 3:
                usual[size] = 1.25 * size
        # tratti di righe simili: servono per sapere quanto è larga la colonna di testo
        groups: list[list[list[Line]]] = []
        for k, row in enumerate(rows):
            line = row[0]
            if k:
                last = rows[k - 1][0]
                step = line.base - last.base
                normal = usual.get(round(line.size), 1.25 * line.size)
                same = (len(row) == 1 and len(rows[k - 1]) == 1 and abs(line.size - last.size) < .12 * line.size
                        and step < min(1.12 * normal + .5, 2.2 * line.size) and not line.marker
                        and not _solid(last, line))
                if same:
                    groups[-1].append(row)
                    continue
            groups.append([row])
        out = []
        for group in groups:
            if len(group) == 1:
                out.append(group)
                continue
            lines = [r[0] for r in group]
            rooms = [self._room(ln, x0, x1) for ln in lines]
            lefts = [ln.x0 - r[0] for ln, r in zip(lines, rooms, strict=True)]
            rights = [r[1] - ln.x1 for ln, r in zip(lines, rooms, strict=True)]
            mids = [(a - b) / 2 for a, b in zip(lefts, rights, strict=True)]
            low, tight = min(lefts), min(rights)
            centered = max(mids) - min(mids) < 3 and max(lefts) - min(lefts) > 4
            flushed = max(rights) - min(rights) < 2 and max(lefts[1:]) - min(lefts[1:]) > 4 and lefts[0] > 8 or (
                len(lines) == 2 and max(rights) - min(rights) < 2 and (min(lefts) > 40 or _apart(lines, lefts)))
            current = [group[0]]
            for n in range(1, len(group)):
                a, b = lines[n - 1], lines[n]
                word = _first_word(b)
                if centered or flushed:
                    room = lefts[n - 1] - low + rights[n - 1] - tight
                    fits = word + .25 * a.size < room - 2
                else:
                    fits = word + .25 * a.size < rights[n - 1] - tight - 1
                base = min(lefts[max(0, n - 1):n + 2]) if not a.marker else lefts[n]
                indent = not centered and not flushed and lefts[n] - base > .7 * b.size and (
                    n + 1 == len(group) or lefts[n + 1] < lefts[n] - .7 * b.size)
                if indent and rights[n - 1] - tight < 2 and not _ends(a):
                    indent = False
                if fits or indent:
                    out.append(current)
                    current = []
                current.append(group[n])
            out.append(current)
        return out

    def _para(self, lines: list[Line], x0: float, x1: float) -> Para:
        rooms = [self._room(ln, x0, x1) for ln in lines]
        lefts = [ln.x0 - r[0] for ln, r in zip(lines, rooms, strict=True)]
        rights = [r[1] - ln.x1 for ln, r in zip(lines, rooms, strict=True)]
        size = _size(lines)
        first = lines[0]
        align = "left"
        if len(lines) > 1:
            mids = [(a - b) / 2 for a, b in zip(lefts, rights, strict=True)]
            rest = lefts[1:] if not first.marker else lefts
            ragged = max(rest) - min(rest) > 4 if len(rest) > 1 else min(lefts) > 40 or _apart(lines, lefts)
            if max(rights) - min(rights) < 2 and max(lefts) - min(lefts) > 4 and ragged and not first.marker:
                align = "right"
            elif max(mids) - min(mids) < 3 and max(lefts) - min(lefts) > 4 and not first.marker:
                align = "center"
            elif max(rights[:-1]) - min(rights[:-1]) < 1.6 and max(rest) - min(rest) < 1.6 and len(lines) > 2:
                align = "justify"
            elif len(lines) == 2 and rights[0] < 1.2 and abs(lefts[0] - lefts[1]) < 30:
                align = "maybe"
        elif not first.marker:
            left, right = lefts[0], rights[0]
            if abs(left - right) < (5 if left < 40 else 11) and left > 6:
                align = "center"
            elif abs(right) < 2.5 and left > .35 * (x1 - x0):
                align = "right"
        base = lefts[1:] if len(lines) > 1 else lefts
        left = max(0, min(base)) if align not in ("center", "right") else 0
        indent = lefts[0] - left if align not in ("center", "right") else 0
        if abs(indent) < 1:
            indent = 0
        right = 0.0
        if len(lines) > 1 and align in ("left", "justify", "maybe"):
            # il carattere sul computer di chi legge può essere un po' più largo: resta un margine di sicurezza
            spare = min(16, .8 * min(_first_word(ln) for ln in lines[1:]))
            right = min(rights) - (spare if align == "left" else 0)
            right = right if right > 3 else 0
        elif len(lines) == 1:
            # una riga sola non deve mai andare a capo per una differenza minima di larghezza
            right = min(0, rights[0] - .05 * (first.x1 - first.x0) - 1) if align == "left" else 0
            right = max(right, -30)
        if len(lines) > 1:
            step = statistics.median(b.base - a.base for a, b in zip(lines, lines[1:], strict=False))
        else:
            step = 1.2 * size
        para = Para(lines, left, right, indent, align, step=step, marker=first.marker, runs=_join(lines, self.soft))
        leader = re.search(r"\s*(?:\. ?|…|_){5,}\s*(?=\S{1,8}$)", para.text) if len(lines) == 1 else None
        if leader:                              # voce di indice: puntini fino al numero di pagina
            _leader(para, leader.span(), first.x1 - x0)
        return para

    def _bars(self, blocks: list) -> None:
        """Linee verticali accanto a un paragrafo, come nelle citazioni."""
        for r in self.raw.rules + [f for f in self.raw.fills if f.rect.width < 6]:
            if r.used or (isinstance(r, Rule) and r.flat):
                continue
            x, y0, y1 = (r.x0, r.y0, r.y1) if isinstance(r, Rule) else (r.rect.x0, r.rect.y0, r.rect.y1)
            for b in blocks:
                if isinstance(b, Para) and 0 < b.lines[0].x0 - x < 30 and y0 - 2 < b.lines[0].top + 4 \
                        and b.lines[-1].base < y1 + 2:
                    b.bar = r.edge if isinstance(r, Rule) else Edge(r.color, r.rect.width)
                    r.used = True


def _axis(values: list[float]) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > 2:
            out.append(v)
    return out


def _near(axis: list[float], v: float) -> int:
    return min(range(len(axis)), key=lambda k: abs(axis[k] - v))


def _inside(item, box: Rect, slack: float = 0) -> bool:
    x0, y0, x1, y1 = _bounds(item)
    y = (y0 + y1) / 2
    if slack:
        return box.x0 - slack <= x0 and x1 <= box.x1 + slack and box.y0 - slack <= y <= box.y1 + slack
    return box.x0 <= (x0 + x1) / 2 <= box.x1 and box.y0 <= y <= box.y1


def _bind(lines: list[Line]) -> list[Line]:
    """Attacca pallini e numeri d'elenco, spesso scritti a parte, alla riga che aprono."""
    alone = [ln for ln in lines if MARKER.fullmatch(ln.text)]
    rest = [ln for ln in lines if not any(ln is a for a in alone)]
    for a in alone:
        mates = [ln for ln in rest if not ln.marker and abs(ln.base - a.base) < .3 * ln.size
                 and -1 < ln.x0 - a.x1 < 5 * max(8, ln.size)]
        near = min(mates, key=lambda ln: ln.x0, default=None)
        blocked = near and any(o is not near and abs(o.base - a.base) < 3 and a.x1 <= o.x0 < near.x0 for o in rest)
        if near and not blocked:
            near.marker, near.marker_x = MARKER.fullmatch(a.text)[0].strip(), a.x0
        else:
            rest.append(a)
    return rest


def _rows(lines: list[Line]) -> list[list[Line]]:
    """Righe con la stessa base. Un pallino staccato entra a far parte della riga che apre."""
    rows: list[list[Line]] = []
    for ln in sorted(lines, key=lambda i: (i.base, i.x0)):
        if rows and abs(rows[-1][0].base - ln.base) < .25 * min(ln.size, rows[-1][0].size) + .5:
            rows[-1].append(ln)
        else:
            rows.append([ln])
    out = []
    for row in rows:
        row.sort(key=lambda i: i.x0)
        merged = [row[0]]
        for ln in row[1:]:
            last = merged[-1]
            gap = ln.x0 - last.x1
            if (mark := MARKER.fullmatch(last.text)) and len(merged) == 1 and not last.marker and gap < 60:
                ln.marker, ln.marker_x = mark[0].strip(), last.x0
                merged[-1] = ln
            elif gap < max(.9 * ln.size, 6):
                if gap > .12 * ln.size and not last.text.endswith(" "):
                    last.spans[-1].text += " "
                last.spans += ln.spans
                last.size = max(last.size, ln.size)
            else:
                merged.append(ln)
        head = merged[0]
        if not head.marker and (mark := MARKER.match(head.text)) and mark.end() < len(head.text.rstrip()):
            _unmark(head, mark)
        out.append(merged)
    return out


def _unmark(line: Line, mark: re.Match) -> None:
    """Stacca il segno d'elenco scritto insieme al testo."""
    text = line.text
    end = mark.end() + len(text[mark.end():]) - len(text[mark.end():].lstrip())
    if mark[1] and mark[1] in "–—-*o" and not text[mark.end():mark.end() + 1].isspace():
        return
    line.marker_x, line.marker = line.x0, mark[0].strip()
    left = end
    while left and line.spans:
        s = line.spans[0]
        if len(s.text) <= left:
            left -= len(s.text)
            line.spans.pop(0)
        else:
            s.x0 += (s.x1 - s.x0) * left / len(s.text)
            s.text = s.text[left:]
            left = 0


def _first_word(line: Line) -> float:
    text = line.text.lstrip()
    word = text.split(" ")[0]
    return (line.x1 - line.x0) * len(word) / max(1, len(text))


def _ends(line: Line) -> bool:
    return line.text.rstrip()[-1:] in ".!?:;"


def _apart(lines: list[Line], lefts: list[float]) -> bool:
    """Due righe a filo a destra che cominciano entrambe con la maiuscola: non è un capoverso rientrato."""
    short = len(lines[0].text) < 14 and len(lines[1].text) < 14
    return abs(lefts[0] - lefts[1]) > 4 and (short or lines[1].text[:1].isupper() and not _ends(lines[0]))


def _solid(a: Line, b: Line) -> bool:
    """Vero se due righe hanno stili interi diversi: un titolo in grassetto e il testo che segue."""
    def whole(ln: Line):
        looks = {(s.look.bold, s.look.color, s.look.font) for s in ln.spans if s.text.strip()}
        return looks.pop() if len(looks) == 1 else None
    x, y = whole(a), whole(b)
    return x is not None and y is not None and x != y


def _join(lines: list[Line], soft: bool = False) -> list[Span]:
    """Il testo delle righe di seguito, senza i trattini di fine riga. Con `soft` il trattino resta, ma facoltativo:
    ricompare solo se la riga si spezza di nuovo lì."""
    runs: list[Span] = []
    for n, line in enumerate(lines):
        for k, s in enumerate(line.spans):
            if n and not k and runs:
                last = runs[-1]
                broken = len(last.text) > 1 and last.text[-1] in "-\u00ad" and last.text[-2].isalpha()
                if broken and s.text[:1].islower():
                    last.text = last.text[:-1] + ("\u00ad" if soft else "")
                elif not last.text.endswith((" ", "\t")):
                    if last.look.script or last.look.link:
                        runs.append(Span(" ", s.look, last.x1, last.x1))
                    else:
                        last.text += " "
            if runs and runs[-1].look == s.look and not s.field and not runs[-1].field:
                runs[-1] = Span(runs[-1].text + s.text, s.look, runs[-1].x0, s.x1)
            else:
                runs.append(Span(s.text, s.look, s.x0, s.x1, s.field))
    return runs


def _leader(para: Para, cut: tuple[int, int], at: float) -> None:
    out, pos, done = [], 0, False
    for s in para.runs:
        a, b = max(0, cut[0] - pos), min(len(s.text), cut[1] - pos)
        pos += len(s.text)
        if a < b:
            text = s.text[:a] + ("" if done else "\t") + s.text[b:]
            done = True
        else:
            text = s.text
        if text:
            out.append(replace(s, text=text))
    para.runs = out
    para.tabs.append((at, "right", True))


# ---------------------------------------------------------------- scansioni
def _tame(lines: list[Line]) -> None:
    """Il testo riconosciuto non ha un carattere vero: se ne sceglie uno e una grandezza credibile."""
    faces = {"Arial": pymupdf.Font("helv"), "Times New Roman": pymupdf.Font("tiro")}
    ratios: dict[str, list[float]] = {f: [] for f in faces}
    for ln in lines:
        text = ln.text.strip()
        if len(text) > 25:
            for f, font in faces.items():
                ratios[f].append((ln.x1 - ln.x0) / max(.1, font.text_length(text, 1)) / ln.size)
    family = "Arial"
    if ratios["Arial"]:
        family = min(faces, key=lambda f: abs(statistics.median(ratios[f]) - 1))
    font = faces[family]
    for ln in lines:
        text = ln.text.strip()
        size = (ln.x1 - ln.x0) / max(.1, font.text_length(text, 1))
        ln.size = max(5, min(72, size if len(text) > 3 else ln.size))
    near = sorted(lines, key=lambda i: (round(i.x0 / 6), i.base))
    sizes = [ln.size for ln in near]
    for n in range(1, len(near) - 1):           # una riga letta male non deve cambiare corpo a metà paragrafo
        a, b, c = near[n - 1:n + 2]
        if max(b.base - a.base, c.base - b.base) < 2.2 * b.size and abs(sizes[n - 1] / sizes[n + 1] - 1) < .1:
            b.size = statistics.median(sizes[n - 1:n + 2])
    # i pallini vengono letti come lettere
    starts = Counter(round(ln.x0 / 3) for ln in lines if re.match(r"[e°*¢«»@©o]\s+\S", ln.text))
    for ln in lines:
        if re.match(r"[e°*¢«»@©o]\s+\S", ln.text) and starts[round(ln.x0 / 3)] > 1:
            ln.spans[0].text = "•" + ln.spans[0].text[1:]
        elif ln.text.strip() in ("e", "°", "*", "¢", "«", "»", "@", "©", "o"):
            ln.spans[0].text = "•"
    # poche grandezze ben distinte, come in un documento vero
    bins: list[list[Line]] = []
    for ln in sorted(lines, key=lambda i: i.size):
        if bins and ln.size < 1.13 * statistics.median(k.size for k in bins[-1]):
            bins[-1].append(ln)
        else:
            bins.append([ln])
    for group in bins:
        long = [ln.size for ln in group if len(ln.text) > 20] or [ln.size for ln in group]
        size = round(statistics.median(long) * 2) / 2
        for ln in group:
            ln.size = size
            for s in ln.spans:
                s.look = Look(family, size, color=0)


# ---------------------------------------------------------------- intestazioni e piè di pagina
def _signature(line: Line, height: float) -> tuple[str, int]:
    """Il testo senza numeri e la distanza dal bordo più vicino, uguale anche su fogli di altro formato."""
    text = re.sub(r"\d+", "#", " ".join(line.text.split()))
    return f"{text}{line.spans[0].look.color}", round(min(line.base, height - line.base) / 4)


def _running(raws: list[Raw]) -> tuple[list[list[Line]], list[list[Line]]]:
    """Righe che si ripetono in alto o in basso nella maggior parte delle pagine."""
    tops: list[list[Line]] = [[] for _ in raws]
    ends: list[list[Line]] = [[] for _ in raws]
    if len(raws) < 2:
        return tops, ends
    seen: dict[tuple, set[int]] = defaultdict(set)
    for n, raw in enumerate(raws):
        for ln in raw.lines:
            if ln.base < .14 * raw.area.height or ln.base > .88 * raw.area.height:
                seen[(ln.base < raw.area.height / 2, *_signature(ln, raw.area.height))].add(n)
    need = max(2, .6 * (len(raws) - 1))
    keys = {k for k, pages in seen.items() if len(pages) >= need}
    body = Counter(round(ln.size) for raw in raws for ln in raw.lines).most_common(1)
    body = body[0][0] if body else 10

    def chapter(ln: Line) -> bool:
        """«Capitolo 1», «Capitolo 2» in grande in cima alle pagine sono titoli, non intestazioni."""
        return ln.size > 1.35 * body and bool(re.search(r"\d", ln.text))
    # un titolo ripetuto non basta: tutto ciò che sta più fuori deve ripetersi anch'esso
    for n, raw in enumerate(raws):
        for high, target in ((True, tops), (False, ends)):
            taken: list[list[Line]] = []
            after = None                        # la prima riga che non si ripete
            for row in _level(raw.lines, not high):
                signs = [_signature(ln, raw.area.height) for ln in row]
                if not all(any((high, text, place + d) in keys for d in (-1, 0, 1)) for text, place in signs) or any(
                        map(chapter, row)):
                    after = row
                    break
                taken.append(row)
            # una banda è staccata dal testo: righe fitte che si ripetono sono testo uguale, non intestazioni
            while taken and after and abs(after[0].base - taken[-1][0].base) < 1.7 * max(
                    after[0].size, taken[-1][0].size):
                after = taken.pop()
            for row in taken:
                target[n] += row
    return tops, ends


def _level(lines: list[Line], upward: bool) -> list[list[Line]]:
    """Le righe della pagina, dal bordo verso il centro, insieme quelle alla stessa altezza."""
    out: list[list[Line]] = []
    for ln in sorted(lines, key=lambda i: i.base, reverse=upward):
        if out and abs(out[-1][0].base - ln.base) < 3:
            out[-1].append(ln)
        else:
            out.append([ln])
    return out


def _number(bands: list[list[Line]], total: int) -> int:
    """Sostituisce i numeri di pagina con campi che Word aggiorna. Restituisce il numero della prima pagina."""
    start = 1
    pages = [n for n, b in enumerate(bands) if b]
    if len(pages) < 2:
        return start
    model = bands[pages[-1]]
    for k, line in enumerate(sorted(model, key=lambda i: (i.base, i.x0))):
        rows = []
        for n in pages:
            other = sorted(bands[n], key=lambda i: (i.base, i.x0))
            rows.append(re.findall(r"\d+", other[k].text) if k < len(other) else [])
        count = len(rows[-1])
        if not count or any(len(r) != count for r in rows):
            continue
        kinds = []
        for c in range(count):
            shift = {int(r[c]) - n for r, n in zip(rows, pages, strict=True) if len(r[c]) < 7}
            if len(shift) == 1:
                kinds.append("PAGE")
                start = max(0, shift.pop())
            elif {r[c] for r in rows} == {str(total)}:
                kinds.append("NUMPAGES")
            else:
                kinds.append("")
        out, c = [], 0
        for s in line.spans:
            for part in re.split(r"(\d+)", s.text):
                if part.isdigit():
                    out.append(replace(s, text=part, field=kinds[c] if c < count else ""))
                    c += 1
                elif part:
                    out.append(replace(s, text=part))
        line.spans = out
    return start


# ---------------------------------------------------------------- tutto il documento
def walk(blocks: list):
    """Tutti i paragrafi, anche dentro celle e colonne."""
    for b in blocks:
        if isinstance(b, Para):
            yield b
        elif isinstance(b, Table):
            for c in b.cells:
                yield from walk(c.blocks)
        elif isinstance(b, Columns):
            for _, _, inner in b.boxes:
                yield from walk(inner)


def _settle(blocks: list) -> None:
    """Paragrafi di due righe o di una: giustificati se lo sono i vicini."""
    paras = [b for b in blocks if isinstance(b, Para)]
    for k, p in enumerate(paras):
        if p.align == "maybe":
            near = [q.align for q in paras[max(0, k - 3):k + 4]]
            p.align = "justify" if "justify" in near else "left"
        for q in blocks:
            if isinstance(q, Table):
                pass
    for b in blocks:
        if isinstance(b, Table):
            for c in b.cells:
                _settle(c.blocks)
        elif isinstance(b, Columns):
            for _, _, inner in b.boxes:
                _settle(inner)


def _value(marker: str) -> tuple[int, str, str] | None:
    """(valore, formato, modello) di un numero d'elenco."""
    m = re.fullmatch(r"(\(?)(\w+)([.)])", marker)
    if not m:
        return None
    core, shape = m[2], f"{m[1]}%{m[3]}"
    if core.isdigit():
        return int(core), "decimal", shape
    if len(core) == 1:
        kind = "lowerLetter" if core.islower() else "upperLetter"
        return ord(core.lower()) - 96, kind, shape
    if re.fullmatch(r"(?i)[ivx]+", core):
        values = {"i": 1, "v": 5, "x": 10}
        digits = [values[c] for c in core.lower()]
        total = sum(-a if a < b else a for a, b in zip(digits, [*digits[1:], 0], strict=True))
        return total, "lowerRoman" if core.islower() else "upperRoman", shape
    return None


def _lists(paras: list[Para], body: Look) -> None:
    """Riconosce gli elenchi veri. Un numero isolato, o il numero di un titolo, resta testo."""
    group = 0
    current: dict[tuple, tuple[int, int]] = {}       # (formato, modello, rientro) -> (gruppo, valore)
    levels: list[float] = []

    def level(x: float) -> int:
        for n, known in enumerate(levels):
            if abs(known - x) < 4:
                return n
        levels.append(x)
        levels.sort()
        return levels.index(x)

    marked = [(k, p) for k, p in enumerate(paras) if p.marker]
    places = sorted({round(p.lines[0].marker_x) for _, p in marked})
    for x in places:
        if not levels or x - levels[-1] > 4:
            levels.append(x)
    last = -9
    for k, p in marked:
        line = p.lines[0]
        value = _value(p.marker)
        big = p.look.size > 1.15 * body.size
        if value is None:
            if k - last > 1:
                current.clear()
            group += 1
            p.listing = ("•", min(8, level(round(line.marker_x))), "bullet", 1)
            last = k
            continue
        number, kind, shape = value
        key = (kind, shape, round(line.marker_x / 4))
        near = [q for _, q in marked if q is not p and _value(q.marker) and abs(_value(q.marker)[0] - number) == 1
                and _value(q.marker)[2] == shape and abs(q.lines[0].marker_x - line.marker_x) < 6]
        if big or not near:
            _literal(p)
            continue
        known = current.get(key)
        if known and known[1] + 1 == number:
            current[key] = (known[0], number)
        else:
            group += 1
            current[key] = (group, number)
        start = number if current[key][1] == number and (not known or known[1] + 1 != number) else 0
        p.listing = (current[key][0], min(8, level(round(line.marker_x))), (kind, shape), start)
        last = k


def _literal(p: Para) -> None:
    """Il numero torna nel testo."""
    look = p.runs[0].look if p.runs else Look()
    line = p.lines[0]
    hang = line.x0 - line.marker_x
    if len(p.lines) > 1 and abs(p.first) < 2 and hang > 1:
        p.runs.insert(0, Span(p.marker + "\t", look, 0, 0))
        p.first = -hang
        p.tabs.insert(0, (p.left, "left", False))
    else:
        wide = hang > 1.2 * line.size * len(p.marker) * .5 + 6
        p.runs.insert(0, Span(p.marker + ("\t" if wide else " "), look, 0, 0))
        if wide:
            p.tabs.insert(0, (p.left + p.first, "left", False))
        p.first -= hang
        if p.align in ("left", "justify", "maybe") and len(p.lines) == 1:
            p.left, p.first = max(0, p.left + p.first), 0
    p.marker = ""


def _headings(paras: list[Para], body: Look, top: list[Para]) -> None:
    """Titoli: più grandi del testo, oppure brevi e in grassetto, prima di un paragrafo."""
    def stands(p: Para) -> bool:
        text = p.text.strip()
        return 1 < len(text) < 160 and len(p.lines) < 4 and not p.listing and "\t" not in text and not p.border or \
            bool(p.border and p.text.strip() and len(p.lines) == 1)
    sizes: Counter = Counter()
    chosen = []
    for k, p in enumerate(top):
        look = p.look
        if not stands(p) or not p.runs:
            continue
        full = all(s.look.bold for s in p.runs if s.text.strip())
        big = look.size >= 1.12 * body.size
        tone = look.color != body.color and look.color not in (0,)
        nxt = top[k + 1] if k + 1 < len(top) else None
        leads = nxt is not None and nxt.look.size <= look.size and nxt.look != look
        if big and (full or tone or look.size > 1.25 * body.size) and leads or (
                full and leads and look.size >= .98 * body.size and p.align != "right" and len(p.lines) == 1
                and not p.text.strip().endswith((".", ",")) and (p.before > .5 * look.size or tone)):
            rank = (round(look.size, 1), full, look.color)
            sizes[rank] += 1
            chosen.append((p, rank))
    order = sorted(sizes, key=lambda r: (-r[0], not r[1]))[:6]
    for p, rank in chosen:
        if rank in order:
            p.heading = order.index(rank) + 1


def _follow(before: list, after: list) -> None:
    """Segna se il primo paragrafo di una zona continua l'ultimo di quella prima."""
    a = before[-1] if before else None
    b = after[0] if after else None
    if not (isinstance(a, Para) and isinstance(b, Para)) or b.marker or b.listing or b.heading or a.heading or a.border:
        return
    if not a.text.strip() or not b.text.strip() or a.tabs or b.tabs:
        return
    if a.look != b.look or abs(a.left - b.left) > 1.5 or a.align not in ("left", "justify"):
        return
    full = len(a.lines) == 1 or a.lines[-1].x1 > max(ln.x1 for ln in a.lines) - .12 * (a.lines[-1].x1 - a.lines[-1].x0)
    if full and not _ends(a.lines[-1]) and (b.text.lstrip()[:1].islower() or a.align == "justify") and b.first < 2:
        b.continues = True


def analyse(doc: pymupdf.Document, progress: Progress = quiet, fonts: dict | None = None,
            style: str = "flow") -> Layout:
    """L'intero documento. `doc` viene modificato: passarne una copia. `fonts`: caratteri da sostituire.

    `style`: flow, testo che scorre; fixed, ogni pezzo al suo posto; auto, si decide guardando le pagine."""
    doc.bake()                                  # moduli e commenti diventano parte della pagina
    from . import fixed
    raws = []
    signs = fixed.symbols(doc) if style == "fixed" else frozenset()
    for n, page in enumerate(doc):
        if page.rotation:
            page.remove_rotation()
        raws.append(Raw(doc[n], fonts, signs))
        progress(n + 1, 2 * len(doc))
    if style == "auto":
        style = "fixed" if fixed.wanted(raws) else "flow"
        if style == "fixed" and (signs := fixed.symbols(doc)):
            raws = [Raw(page, fonts, signs) for page in doc]
    tops, ends = _running(raws)
    out = Layout([], {})
    out.start = max(_number(tops, len(raws)), _number(ends, len(raws)))
    # margini comuni alle pagine dello stesso formato
    frames: dict[tuple[int, int], list[float]] = {}
    bodies = []
    for raw, high, low in zip(raws, tops, ends, strict=True):
        skip = {id(ln) for ln in high + low}
        lines = [ln for ln in raw.lines if id(ln) not in skip]
        bodies.append(lines)
        key = (round(raw.area.width), round(raw.area.height))
        boxes = [_bounds(ln) for ln in lines] + [tuple(p.rect) for p in raw.pictures]
        boxes += [(r.x0, r.y0, r.x1, r.y1) for r in raw.rules if r.flat and r.x1 - r.x0 > .3 * raw.area.width]
        if not boxes:
            continue
        # l'altezza della prima riga come la calcola un programma di scrittura, non quella delle sole lettere
        heads = [ln.base - 1.2 * ln.size + below(ln.spans[0].look, 1.2 * ln.size) for ln in lines if ln.spans]
        now = [_side_edge([ln.x0 for ln in lines], min(b[0] for b in boxes), 1),
               max(0, min([b[1] for b in boxes] + heads)),
               _side_edge([ln.x1 for ln in lines], max(b[2] for b in boxes), -1), max(b[3] for b in boxes)]
        old = frames.get(key)
        frames[key] = [min(now[0], old[0]), min(now[1], old[1]), max(now[2], old[2]), max(now[3], old[3])] \
            if old else now
    header_done = footer_done = False
    if style == "fixed":
        for n, raw in enumerate(raws):
            out.pages.append(fixed.page(raw, raw.lines))
            progress(len(raws) + n + 1, 2 * len(raws))
        out.start, out.fixed = 1, True
        return _dress_up(out)
    for n, (raw, lines) in enumerate(zip(raws, bodies, strict=True)):
        key = (round(raw.area.width), round(raw.area.height))
        x0, y0, x1, _ = frames.get(key, [56, 56, raw.area.width - 56, raw.area.height - 56])
        x0, x1 = max(0, x0), min(raw.area.width, x1)
        build = Builder(raw)
        for band, target in ((tops[n], "header"), (ends[n], "footer")):
            if band and (n == len(raws) - 1 or not (header_done if target == "header" else footer_done)):
                pass
        page = Page(raw.area.width, raw.area.height, scan=raw.scan, empty_scan=raw.scan and not raw.lines)
        page.blocks, page.shapes = build.page(lines, x0, x1, y0)
        out.pages.append(page)
        progress(len(raws) + n + 1, 2 * len(raws))
    # l'ultima pagina con la banda fa da modello: è quella su cui i numeri sono diventati campi
    for bands, name in ((tops, "header"), (ends, "footer")):
        pages = [n for n, b in enumerate(bands) if b]
        if not pages:
            continue
        n = pages[-1]
        raw = raws[n]
        key = (round(raw.area.width), round(raw.area.height))
        x0, _, x1, _ = frames.get(key, [56, 56, raw.area.width - 56, raw.area.height - 56])
        lines = bands[n]
        blocks = Builder(raw)._stack(lines, x0, x1, [None])
        setattr(out, name, blocks)
        if name == "header":
            out.header_top = max(0, min(ln.top for ln in lines) - .1 * lines[0].size)
        else:
            out.footer_bottom = max(0, raw.area.height - max(ln.bottom for ln in lines) - .1 * lines[0].size)
        out.first_plain = out.first_plain or 0 not in pages
    for key, (a, b, c, d) in frames.items():
        out.margins[key] = (a, b, max(0, key[0] - c), max(0, key[1] - d))
    # aspetto del testo corrente
    weight: Counter = Counter()
    steps: Counter = Counter()
    for page in out.pages:
        _settle(page.blocks)
        for p in walk(page.blocks):
            weight[p.look] += len(p.text) if len(p.lines) > 1 else len(p.text) // 3
    out.body = weight.most_common(1)[0][0] if weight else Look()
    for page in out.pages:
        for p in walk(page.blocks):
            if len(p.lines) > 1 and p.look.size == out.body.size:
                steps[round(p.step * 2) / 2] += len(p.lines)
    out.body_step = steps.most_common(1)[0][0] if steps else 1.2 * out.body.size
    everything = [p for page in out.pages for p in walk(page.blocks)]
    loose = [p for page in out.pages for b in page.blocks if not isinstance(b, Table) for p in walk([b])]
    for p in loose:                             # una riga sola prende l'interlinea del testo simile
        if len(p.lines) == 1 and abs(p.look.size - out.body.size) < .3 and p.step != 2:
            p.before = max(0, p.before - (out.body_step - p.step))
            p.step = out.body_step
    _lists(everything, out.body)
    outer = [b for page in out.pages for b in page.blocks]
    top = [p for b in outer for p in (
        [b] if isinstance(b, Para) else list(walk([b])) if isinstance(b, Columns) else [])]
    _headings(everything, out.body, top)
    for a, b in zip(out.pages, out.pages[1:], strict=False):
        if (a.width, a.height) == (b.width, b.height):
            _follow(a.blocks, b.blocks)
    for page in out.pages:
        for b in page.blocks:
            if isinstance(b, Columns):
                for (_, _, left), (_, _, right) in zip(b.boxes, b.boxes[1:], strict=False):
                    _follow(left, right)
    return out


def _dress_up(out: Layout) -> Layout:
    """Aspetto del testo corrente quando le pagine sono fatte di caselle."""
    weight: Counter = Counter()
    for page in out.pages:
        for p in (p for s in page.shapes for p in s.paras):
            weight[p.look] += len(p.text)
    out.body = weight.most_common(1)[0][0] if weight else Look()
    out.body_step = 1.2 * out.body.size
    return out


def _side_edge(values: list[float], edge: float, sign: int) -> float:
    """Il margine su cui si allineano le righe, anche se una tabella sporge di qualche punto."""
    seen = Counter(round(v) for v in values)
    for v, n in sorted(seen.items(), key=lambda t: sign * t[0]):
        if n >= max(3, .12 * len(values)) and 0 <= sign * (v - edge) < 14:
            near = [x for x in values if abs(x - v) < 1]
            return min(near) if sign > 0 else max(near)
    return edge


A4_SIZE = (595.3, 841.9)                    # 210 x 297 mm in punti


def is_a4(width: float, height: float) -> bool:
    w, h = A4_SIZE
    return abs(min(width, height) - w) < 3 and abs(max(width, height) - h) < 3


def to_a4(doc: pymupdf.Document) -> pymupdf.Document:
    """Ogni pagina rimpicciolita o ingrandita fino a stare in un A4, dritto o coricato come l'originale.

    Testo e disegni restano tali, solo in scala; i collegamenti si rimettono al loro posto."""
    if all(is_a4(p.rect.width, p.rect.height) for p in doc):
        return doc
    doc.bake()                                  # moduli e commenti: altrimenti non seguirebbero la pagina
    short, long = A4_SIZE
    out = pymupdf.open()
    for page in doc:
        if page.rotation:
            page.remove_rotation()
        r = page.rect
        w, h = (long, short) if r.width > r.height else (short, long)
        k = min(w / r.width, h / r.height)
        x, y = (w - k * r.width) / 2, (h - k * r.height) / 2
        new = out.new_page(width=w, height=h)
        new.show_pdf_page(pymupdf.Rect(x, y, x + k * r.width, y + k * r.height), doc, page.number)
        for link in page.get_links():
            if link.get("kind") == pymupdf.LINK_URI and link.get("uri"):
                a = link["from"]
                new.insert_link({"kind": pymupdf.LINK_URI, "uri": link["uri"], "from": pymupdf.Rect(
                    x + k * (a.x0 - r.x0), y + k * (a.y0 - r.y0), x + k * (a.x1 - r.x0), y + k * (a.y1 - r.y0))})
    out.set_metadata(doc.metadata or {})
    if doc.language:
        out.set_language(doc.language)
    return out


def copy(doc: pymupdf.Document) -> pymupdf.Document:
    return pymupdf.open("pdf", io.BytesIO(doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE)))
