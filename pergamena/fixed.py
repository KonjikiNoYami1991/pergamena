"""Pagine fitte, da catalogo o da manuale: ogni pezzo di testo in una casella al suo posto.

Quando una pagina è un mosaico di riquadri, disegni con le scritte attorno e testo girato, farla scorrere come un
tema di scuola la sforma. Qui disegni e fondi restano dove sono e il testo, sempre modificabile, sta sopra in caselle.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace

import pymupdf

from . import fonts
from .layout import (
    SIGN,
    Builder,
    Line,
    Look,
    Page,
    Para,
    Raw,
    Rect,
    Rule,
    Shape,
    Span,
    _first_word,
    _join,
    _overlap,
    _rows,
    font_name,
)


INDEX = re.compile(r"(?:\. ?|…|_){5,}\s*\S{1,8}$")       # voce di indice con i puntini


KNOWN = {font_name(n) for n in ("Arial", "Arial Narrow", "Times", "Courier", "Calibri", "Cambria", "Verdana", "Tahoma",
                                "Georgia", "Trebuchet", "DejaVuSans", "DejaVuSerif", "SegoeUI", "Symbol")}


# ---------------------------------------------------------------- caratteri fatti di simboli
def _ink(pix: pymupdf.Pixmap, side: int = 16) -> list[float]:
    """La forma di una lettera su una griglia, senza i margini."""
    w, h, data, stride = pix.width, pix.height, pix.samples, pix.stride
    rows = [[255 - v for v in data[y * stride:y * stride + w]] for y in range(h)]
    top = max(map(max, rows), default=0) if w else 0
    if top < 60:
        return []
    ys = [y for y in range(h) if max(rows[y]) > top / 2]
    xs = [x for x in range(w) if any(rows[y][x] > top / 2 for y in ys)]
    x0, y0, dx, dy = xs[0], ys[0], xs[-1] + 1 - xs[0], ys[-1] + 1 - ys[0]
    half = range(1, 2 * side, 2)
    return [rows[y0 + j * dy // (2 * side)][x0 + i * dx // (2 * side)] / top for j in half for i in half]


def _alike(a: list[float], b: list[float]) -> float:
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    both = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** .5
    return sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True)) / both if both else 0


def symbols(doc: pymupdf.Document) -> frozenset:
    """I caratteri in cui le lettere non disegnano lettere: icone, note, numeri cerchiati. Scritti con un altro
    carattere diventerebbero lettere a caso, perciò si confronta la forma stampata con quella attesa."""
    def plain(name: str) -> bool:
        return font_name(name) in KNOWN
    pages = [p for p in doc if any(not plain(f[3]) for f in p.get_fonts())]
    looks: dict[str, dict[str, float]] = defaultdict(dict)
    model: dict[str, list[list[float]]] = {}
    for page in pages:
        for block in page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
            for span in (s for ln in block.get("lines", ()) if ln["dir"][0] > .999 for s in ln["spans"]):
                name = span["font"]
                if plain(name) or len(looks[name]) >= 14 or span["size"] < 3:
                    continue
                for c in span["chars"]:
                    sign = c["c"]
                    if not (sign.isascii() and sign.isalnum()) or sign in looks[name] or len(looks[name]) >= 14:
                        continue
                    if sign not in model:
                        model[sign] = []
                        for face in ("helv", "tiro", "cour", "heit"):
                            one = pymupdf.open().new_page(width=60, height=60)
                            one.insert_text((15, 42), sign, fontname=face, fontsize=36)
                            model[sign].append(_ink(one.get_pixmap(colorspace="gray")))
                    seen = _ink(page.get_pixmap(clip=Rect(c["bbox"]), dpi=int(min(400, 2600 / span["size"])),
                                                colorspace="gray", alpha=False))
                    if seen:
                        looks[name][sign] = max(_alike(seen, m) for m in model[sign])
    return frozenset(name for name, v in looks.items() if len(v) > 1 and sum(v.values()) / len(v) < .26)


# ---------------------------------------------------------------- disegni
def _touch(a: Rect, b: Rect, gap: float) -> bool:
    return a.x0 - gap < b.x1 and b.x0 - gap < a.x1 and a.y0 - gap < b.y1 and b.y0 - gap < a.y1


def _clusters(rects: list[Rect], gap: float) -> list[Rect]:
    """Rettangoli vicini riuniti in uno solo."""
    out: list[Rect] = []
    for r in sorted((Rect(r) for r in rects), key=lambda r: r.y0):
        again = True
        while again:
            again = False
            for g in out:
                if _touch(g, r, gap):
                    out.remove(g)
                    r |= g
                    again = True
                    break
        out.append(r)
    return out


def _art(raw: Raw) -> list[Rect]:
    """Zone di disegno a mano libera: diventano immagini."""
    gap, zones = 2.5, _clusters(raw.art, 2.5)
    while len(zones) > 40:                      # tanti pezzetti: meglio poche figure intere
        gap *= 2
        zones = _clusters(zones, gap)
    return [z & raw.area for z in zones if z.width > .3 and z.height > .3]


def _line_box(r: Rule) -> Rect:
    return Rect(r.x0, r.y0, max(r.x1, r.x0 + .1), max(r.y1, r.y0 + .1))


# ---------------------------------------------------------------- testo
def _home(line: Line, boxes: list[Rect]) -> int:
    """Il riquadro più piccolo che contiene la riga, -1 se nessuno."""
    x, y = (line.x0 + line.x1) / 2, line.middle
    held = [(b.get_area(), n) for n, b in enumerate(boxes) if b.x0 < x < b.x1 and b.y0 < y < b.y1]
    return min(held)[1] if held else -1


def _icons(raw: Raw, lines: list[Line], zones: list[Rect]) -> None:
    """Disegnini in mezzo o in coda a una riga, come il libretto che rimanda a una pagina: entrano nella riga come
    figurine, così seguono il testo quando lo si riscrive."""
    def kept(r: Rect) -> bool:
        return max(r.width, r.height) <= 40
    pieces: list[tuple[Rect, object]] = [(Rect(f.rect), f) for f in raw.fills if not f.used and kept(f.rect)]
    pieces += [(_line_box(r), r) for r in raw.rules if not r.used and kept(_line_box(r))]
    pieces += [(Rect(z), z) for z in zones if kept(z)] + [(Rect(p.rect), p) for p in raw.pictures if kept(p.rect)]
    groups: list[tuple[Rect, list]] = []
    for box, item in sorted(pieces, key=lambda p: p[0].x0):
        members = [item]
        again = True
        while again:
            again = False
            for other in groups:
                if _touch(other[0], box, 1.5):
                    groups.remove(other)
                    box, members = box | other[0], members + other[1]
                    again = True
                    break
        groups.append((box, members))
    for box, members in groups:
        if box.width > 44 or box.height > 24 or min(box.width, box.height) < 2:
            continue
        y = (box.y0 + box.y1) / 2
        row = [ln for ln in lines if ln.base - 1.1 * ln.size < y < ln.base + .35 * ln.size
               and box.height < 1.8 * ln.size and not ln.spans[0].look.image]
        if any(ln.x0 < box.x1 - 1 and box.x0 + 1 < ln.x1 for ln in row):
            continue
        if any((Rect(ln.x0, ln.top, ln.x1, ln.bottom) & box).get_area() > .3 * box.get_area() for ln in lines):
            continue                            # fa da fondo a una scritta
        before = [ln for ln in row if -1 <= box.x0 - ln.x1 < .9 * ln.size + 2]
        after = [ln for ln in row if -1 <= ln.x0 - box.x1 < .9 * ln.size + 2]
        if not before and not after:
            continue
        mate = (before or after)[0]
        clip = (box + (-.6, -.6, .6, .6)) & raw.area
        look = Look(SIGN, mate.spans[0].look.size, image=raw.picture(clip, dpi=300), drop=clip.y1 - mate.base)
        span = Span("\ufffc", look, box.x0, box.x1)
        if before:
            mate.spans.append(span)
        else:
            mate.spans.insert(0, span)
        for item in members:
            if isinstance(item, Rect):
                zones.remove(item)
            elif item in raw.pictures:
                raw.pictures.remove(item)
            else:
                item.used = True


def _afloat(lines: list[Line]) -> list[Shape]:
    """Le figurine che scendono sotto la riga o sono più alte di lei restano ferme al loro posto: dentro la riga
    i programmi di scrittura le taglierebbero. Nel testo resta lo spazio vuoto, largo uguale."""
    out = []
    for ln in lines:
        for n, s in enumerate(ln.spans):
            look = s.look
            if not look.image:
                continue
            pix = pymupdf.Pixmap(look.image)
            w, h = pix.width * 72 / 300, pix.height * 72 / 300
            if h <= .95 * ln.size and look.drop <= max(.6, .3 * h):
                continue                        # sta nella riga: al più risulta un filo più in alto
            x = (s.x0 + s.x1 - w) / 2
            out.append(Shape(Rect(x, ln.base + look.drop - h, x + w, ln.base + look.drop), image=look.image))
            plain = next((o.look for o in ln.spans[n + 1:] + ln.spans[:n] if not o.look.image), Look(size=ln.size))
            count = max(1, round((s.x1 - s.x0) / (.27 * plain.size)))
            unit = (fonts.width("\u00a0", plain.font, False, False) or .278) * plain.size
            wide = round(max(50, min(200, 100 * (s.x1 - s.x0) / (count * unit))))
            # lo spazio non si stacca dalla parola a cui era attaccata la figurina, e si va a capo dall'altro lato
            first, final = n == 0, n == len(ln.spans) - 1
            s.text = "\u200b" * (first and not final) + "\u00a0" * count + "\u200b" * (final and not first)
            s.look = Look(plain.font, plain.size, stretch=wide)
            ln.pinned = True                    # la figurina non segue il testo: le righe restano com'erano
    return out


def _seat(lines: list[Line]) -> None:
    """Un simbolo scritto a parte in mezzo a una riga prende la base della riga, così ne fa parte."""
    for ln in lines:
        if not all(s.look.image or not s.text.strip() for s in ln.spans):
            continue
        near = [o for o in lines if o is not ln and not o.spans[0].look.image and abs(o.base - ln.base) < .6 * o.size
                and (-1 < ln.x0 - o.x1 < .9 * o.size or -1 < o.x0 - ln.x1 < .9 * o.size)]
        if near:
            mate = min(near, key=lambda o: abs(o.base - ln.base))
            for s in ln.spans:
                if s.look.image:
                    s.look = replace(s.look, drop=s.look.drop + ln.base - mate.base, size=mate.spans[0].look.size)
            ln.base, ln.size = mate.base, mate.size


def _groups(lines: list[Line], raw: Raw) -> list[list[Line]]:
    """Righe una sotto l'altra che formano un blocco di testo."""
    boxes = [f.rect for f in raw.fills if f.rect.height > 8 and f.rect.width > 12]
    flat = [r for r in raw.rules if r.flat and not r.used and r.x1 - r.x0 > 15]
    tall = [r for r in raw.rules if not r.flat and not r.used and r.y1 - r.y0 > 8]
    lines = sorted(lines, key=lambda ln: (ln.base, ln.x0))
    homes = [_home(ln, boxes) for ln in lines]
    above: dict[int, int] = {}
    heirs: dict[int, list[int]] = {}
    for n, b in enumerate(lines):
        left = min(b.x0, b.marker_x) if b.marker else b.x0
        best = None
        for k in range(n - 1, -1, -1):
            a = lines[k]
            step = b.base - a.base
            if step > 3.2 * b.size:
                break
            wide = _overlap(a.x0, a.x1, left, b.x1)
            if step < .5 * b.size or wide < .25 * min(a.x1 - a.x0, b.x1 - left):
                continue
            best = k if best is None or a.base > lines[best].base + 2 else best
        if best is None or homes[best] != homes[n]:
            continue
        a = lines[best]
        step, big = b.base - a.base, max(a.size, b.size)
        start = min(a.x0, a.marker_x) if a.marker else a.x0
        level = abs(start - left) < 4 * big or abs(a.x0 + a.x1 - b.x0 - b.x1) < 6
        if not level or step > 1.75 * big or abs(a.size - b.size) > .16 * big:
            continue
        if any(a.base < (r.y0 + r.y1) / 2 < b.base - .3 * b.size and _overlap(r.x0, r.x1, left, b.x1) > 5
               for r in flat):
            continue
        if any(_overlap(r.y0, r.y1, a.top, b.bottom) > 6 and min(start, left) + 2 < r.x0 < max(a.x1, b.x1) - 2
               and (r.x0 > min(a.x1, b.x1) - 1 or r.x0 < max(start, left) + 1) for r in tall):
            continue
        above[n] = best
        heirs.setdefault(best, []).append(n)
    for kids in heirs.values():
        if len(kids) > 1:                       # due colonne sotto lo stesso titolo: non sono la sua continuazione
            for n in kids:
                del above[n]
    out: dict[int, list[Line]] = {}
    root: dict[int, int] = {}
    for n, ln in enumerate(lines):
        root[n] = root[above[n]] if n in above else n
        out.setdefault(root[n], []).append(ln)
    return list(out.values())


def _right(paras: list[Para], x1: float) -> float:
    """Bordo destro della casella: abbastanza largo per ogni riga, non tanto da tirare su la prima parola di quella
    dopo. In mezzo c'è lo spazio per caratteri appena diversi."""
    least = 1e9
    for p in paras:
        for a, b in zip(p.lines, p.lines[1:], strict=False):
            least = min(least, a.x1 + .25 * a.size + _first_word(b))
    x0 = min(p.lines[0].x0 for p in paras)
    if least > x1:
        return min((x1 + least) / 2, x1 + .06 * (x1 - x0) + 2)
    return x1 + .6


def _hang(p: Para, x0: float) -> None:
    """Pallino o numero davanti alla riga, con la tabulazione che tiene il testo dov'era."""
    line = p.lines[0]
    look = p.runs[0].look if p.runs else line.spans[0].look
    wide = sum(.3 if c in ".,;:)(•-" else .56 for c in p.marker) * line.size
    if line.x0 - line.marker_x > wide:
        p.runs.insert(0, Span(p.marker + "\t", look, 0, 0))
        if len(p.lines) == 1:
            p.left = line.x0 - x0
        p.first = line.marker_x - x0 - p.left
        p.tabs.insert(0, (line.x0 - x0, "left", False))
    else:
        p.runs.insert(0, Span(p.marker + " ", look, 0, 0))
        p.first = line.marker_x - x0 - p.left
        if len(p.lines) == 1:
            p.left, p.first = p.left + p.first, 0
    p.marker = ""


def _ratio(line: Line) -> float:
    """Quanto è larga davvero la riga rispetto a come verrà scritta: 0 se non si può sapere."""
    if "\t" in line.text or INDEX.search(line.text.strip()) or len(line.text.strip()) < 2:
        return 0
    now = 0.0
    for s in line.spans:
        look = s.look
        if look.image:
            now += s.x1 - s.x0
            continue
        wide = fonts.width(s.text, look.font, look.bold, look.italic) * look.size * (.6 if look.script else 1)
        if not wide and s.text.strip():
            return 0
        now += wide * look.stretch / 100
    return (line.x1 - line.x0) / now if now else 0


def _fit(p: Para) -> float:
    """Lettere appena più strette o più larghe, perché le righe finiscano dove finivano. Restituisce di quanto
    la riga più abbondante supera ancora il suo spazio."""
    def ratios() -> list[tuple[float, Line]]:
        return [(r, ln) for ln in p.lines if (r := _ratio(ln))]
    # le righe corte o con una figurina dicono poco sulla larghezza delle lettere
    seen = sorted(r for r, ln in ratios() if len(ln.text.strip()) > 11 and not any(s.look.image for s in ln.spans)) \
        or sorted(r for r, ln in ratios() if not any(s.look.image for s in ln.spans))
    if not seen:
        return 0
    middle = seen[len(seen) // 2]
    ratio = min(r for r in seen if r > .94 * middle)
    if abs(ratio - 1) > .015:
        for s in [s for ln in p.lines for s in ln.spans] + p.runs:
            if not s.look.image:
                s.look = replace(s.look, stretch=int(max(60, min(200, s.look.stretch * ratio))))
    return max((ln.x1 - ln.x0) * (1 / r - 1) for r, ln in ratios())


def _hung(lines: list[Line]) -> list[list[Line]]:
    """Voci con il seguito rientrato, come in una scheda tecnica: ognuna è un paragrafo."""
    lefts = [ln.x0 for ln in lines]
    low = min(lefts)
    rest = [x for x in lefts if x > low + 1.5]
    heads = [n for n, x in enumerate(lefts) if x <= low + 1.5]
    if len(heads) < 2 or heads[0] or not rest or min(rest) - low < 4 or len(heads) > len(rest) + 2 \
            or any(ln.marker for ln in lines):
        return [lines]
    return [lines[a:b] for a, b in zip(heads, heads[1:] + [len(lines)], strict=True)]


def _wide(line: Line, text: str = "") -> float:
    """Larghezza di una riga, o del suo inizio, come verrà scritta: la minore fra quella vera e quella prevista."""
    real = line.x1 - line.x0
    if text:
        real *= len(text) / max(1, len(line.text.strip()))
    ratio = _ratio(line)
    return min(real, real / ratio) if ratio else real


def _hold(p: Para, right: float) -> None:
    """Dove la riga finiva prima del bordo, e la parola dopo ci sarebbe stata, l'a capo era voluto: resta."""
    if len(p.lines) < 2 or p.align not in ("left", "justify") or any(s.text == "\n" for s in p.runs) \
            or any(t[2] for t in p.tabs):
        return
    cuts = []
    for n, (a, b) in enumerate(zip(p.lines, p.lines[1:], strict=False)):
        word = re.split(r" |(?<=[a-z0-9]-)", b.text.strip())[0]
        # i programmi di scrittura stringono le coppie di lettere: un margine d'incertezza, e nel dubbio si tiene
        if a.x0 + _wide(a) + .25 * a.size + _wide(b, word) < right + .015 * (a.x1 - a.x0):
            cuts.append(n + 1)
    if not cuts:
        return
    head = [s for s in p.runs[:1] if s.x0 == s.x1 == 0]         # pallino o numero messo da _hang
    runs: list[Span] = []
    for a, b in zip([0, *cuts], [*cuts, len(p.lines)], strict=True):
        runs += ([Span("\n", p.lines[a].spans[0].look, 0, 0)] if a else []) + _join(p.lines[a:b], True)
    p.runs = head + runs
    p.align = "left"


def _block(lines: list[Line], raw: Raw, solid: list[Rect]) -> Shape:
    x0 = min(min(ln.x0, ln.marker_x) if ln.marker else ln.x0 for ln in lines)
    x1 = max(ln.x1 for ln in lines)
    build = Builder(raw)
    build.soft = True
    if any(INDEX.search(ln.text.strip()) for ln in lines):
        paras = [build._para([ln], x0, x1) for ln in lines]
        for p in paras:
            p.align, p.left, p.first = "left", p.lines[0].x0 - x0, 0
    else:
        paras = [p for part in _hung(lines) for p in build._stack(part, x0, x1, [None]) if isinstance(p, Para)]
        if len(_hung(lines)) > 1:
            for p in paras:
                if len(p.lines) > 1:
                    p.left = min(ln.x0 for ln in p.lines[1:]) - x0
                    p.first = p.lines[0].x0 - x0 - p.left
    around = Rect(x0, lines[0].top, x1, lines[-1].bottom)
    beside = [z for z in solid if not (z & around).is_empty and z.height > 2.5 * lines[0].size
              and not any(z.x0 < (ln.x0 + ln.x1) / 2 < z.x1 and z.y0 < ln.middle < z.y1 for ln in lines)]
    last, over = None, 0.0
    for p in paras:
        if p.align == "justify" and len(p.lines) < 4:
            p.align = "left"                    # due righe pari a destra non bastano a dirlo giustificato
        pinned = any(getattr(ln, "pinned", False) for ln in p.lines)
        if (beside or pinned) and len(p.lines) > 1 and p.align in ("left", "justify", "maybe"):
            p.runs = [s for n, ln in enumerate(p.lines) for s in      # il testo gira attorno a una figura
                      ([Span("\n", ln.spans[0].look, 0, 0)] if n else []) + _join([ln], True)]
            p.align = "left"
            over = .04 * (x1 - x0)
        else:
            over = max(over, _fit(p))
        if p.marker:
            _hang(p, x0)
        if p.align == "maybe":
            p.align = "left"
        size = max(ln.size for ln in p.lines)
        if len(paras) == 1 and len(p.lines) == 1:
            p.align, p.left, p.first = "left", 0, 0
        if len(p.lines) == 1:
            p.step = 1.15 * size
        p.right = 0
        top = p.lines[0].base - .8 * p.step
        if last is None:
            y0 = top
            p.before = 0
        else:
            low = last.lines[-1].base + .2 * last.step
            if top < low:                       # righe strette: la prima cede l'altezza che manca
                if len(p.lines) == 1:
                    p.step = max(.7 * size, (p.lines[0].base - low) / .8)
                p.before = 0
            else:
                p.before = top - low
        last = p
    single = len(paras) == 1 and len(paras[0].lines) == 1
    right = x1 + max(3, .08 * (x1 - x0)) if single else _right(paras, x1) + min(max(0, over), .04 * (x1 - x0))
    if any(p.align in ("right", "center") for p in paras):
        right = x1 + 1 if any(p.align == "right" for p in paras) else x1 + 2
        x0 -= 0 if any(p.align == "right" for p in paras) else 2
    if any(p.align == "right" for p in paras):
        x0 -= .05 * (x1 - x0) + 2
        for p in paras:
            p.left += .05 * (x1 - x0) + 2 if p.align == "left" else 0
    for p in paras:
        _hold(p, right)
    bottom = last.lines[-1].base + .25 * last.step
    return Shape(Rect(x0, y0, right, bottom), behind=False, paras=paras)


def page(raw: Raw, lines: list[Line]) -> Page:
    """La pagina com'è: prima fondi e linee, poi foto e disegni, sopra il testo."""
    zones = _art(raw)
    _icons(raw, lines, zones)

    def inside(r: Rect) -> bool:
        return any(r in z + (-.5, -.5, .5, .5) for z in zones)

    shapes = list(raw.backdrop)
    flat = [f for f in raw.fills + raw.whites if not f.used and not inside(f.rect)]
    flat += [r for r in raw.rules if not r.used and not inside(_line_box(r))]
    for item in sorted(flat, key=lambda i: i.z):           # nell'ordine in cui erano disegnati
        if isinstance(item, Rule):
            shapes.append(Shape(_line_box(item) & raw.area, edge=item.edge))
        else:
            shapes.append(Shape(item.rect & raw.area, item.color, item.edge, round=item.round))
    shapes += [Shape(p.rect, image=p.data) for p in raw.pictures if not inside(p.rect)]
    shapes += [Shape(z, image=raw.picture(z)) for z in zones]
    build = Builder(raw)
    for line, box, turn in raw.turned:
        shapes.append(Shape(box, text=build._para([line], box.x0, box.x1), turn=turn, behind=False))
    for ln in lines:                            # i fondi ci sono già: niente evidenziatore
        for s in ln.spans:
            if s.look.shade >= 0:
                s.look = replace(s.look, shade=-1)
    _seat(lines)
    segments = [ln for row in _rows(lines) for ln in row if ln.text.strip()]
    shapes += _afloat(segments)
    solid = zones + [p.rect for p in raw.pictures]
    texts = [_block(g, raw, solid) for g in _groups(segments, raw)]
    texts.sort(key=lambda s: (round(s.rect.y0 / 12), s.rect.x0))
    out = Page(raw.area.width, raw.area.height, [], shapes + texts, scan=raw.scan)
    out.fixed = True
    return out


def designed(raw: Raw) -> bool:
    """Vero se la pagina è impaginata come un catalogo o un manuale: fatta scorrere perderebbe la forma.

    Tre indizi, ne basta uno: scritte girate lungo il bordo; disegni con tante didascalie attorno o dentro;
    molti riquadri colorati con il testo dentro, sparsi sulla pagina."""
    if raw.scan:
        return False
    if any(len(line.text.strip()) > 2 for line, _, turn in raw.turned if abs(abs(turn) % 180 - 90) < 10):
        return True
    zones = [z for z in _art(raw) if min(z.width, z.height) > 50] + \
        [p.rect for p in raw.pictures if min(p.rect.width, p.rect.height) > 50]
    labels = 0
    for z in zones:
        near = z + (-14, -14, 14, 14)
        labels += sum(len(ln.text.strip()) < 45 and ln.x1 - ln.x0 < .5 * z.width + 60 and
                      near.x0 < (ln.x0 + ln.x1) / 2 < near.x1 and near.y0 < ln.middle < near.y1 for ln in raw.lines)
    if labels >= 8:
        return True
    boxes = [f.rect for f in raw.fills if f.color not in (-1, 0xFFFFFF) and f.rect.height > 12 and f.rect.width > 40
             and f.rect.get_area() < .5 * raw.area.get_area()]
    held = [b for b in boxes if any(b.x0 < (ln.x0 + ln.x1) / 2 < b.x1 and b.y0 < ln.middle < b.y1 for ln in raw.lines)]
    columns = {round(b.x0 / 20) for b in held}
    return len(held) >= 5 and len(columns) >= 2


def wanted(raws: list[Raw]) -> bool:
    """La scelta automatica per l'intero documento: a posizione fissa se almeno tre pagine su dieci lo chiedono."""
    marks = [designed(raw) for raw in raws]
    return sum(marks) >= max(1, .3 * len(marks))
