"""Gli oggetti grafici già disegnati nella pagina: tratti, riquadri, loghi, immagini. Si trovano, si spostano,
si ridimensionano, si ricolorano e si tolgono senza toccare il resto.

Si lavora sui comandi della pagina, non su una sua fotografia: un oggetto è un pezzo di quei comandi, e ogni
modifica lo avvolge in `q … cm … Q` oppure lo toglie. Testo e disegni restano tali.

Che cosa conta come oggetto:
- un tracciato dipinto (linea, riquadro, curva, forma piena);
- un'immagine o un modulo richiamato con `Do` (i loghi vettoriali spesso sono moduli);
- un blocco `q … Q` che contiene un ritaglio e solo grafica: si muove tutto insieme, ritaglio compreso.
Il testo non è un oggetto di questo strumento: ha il suo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf

from .edit_ops import _form_resource, _names, add_resource
from .engine import PdfDoc, PdfError
from .i18n import tr

SPACE = b" \t\r\n\f\x00"
DELIM = b"()<>[]{}/%"
NUMBER = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)")
BUILD = {"m": 2, "l": 2, "c": 6, "v": 4, "y": 4, "re": 4, "h": 0}
PAINT = {"S": (0, 1), "s": (0, 1), "f": (1, 0), "F": (1, 0), "f*": (1, 0), "B": (1, 1), "B*": (1, 1), "b": (1, 1),
         "b*": (1, 1), "n": (0, 0)}
INSIDE = {"g", "G", "rg", "RG", "k", "K", "w", "sc", "scn", "SC", "SCN", "cs", "CS", "d", "j", "J", "M", "gs", "ri",
          "i"}
FILLS, STROKES = {"g", "rg", "k", "sc", "scn", "cs"}, {"G", "RG", "K", "SC", "SCN", "CS"}
STYLE = {"g", "G", "rg", "RG", "k", "K", "w"}      # ciò che questo strumento scrive davanti a un oggetto
LIMIT = 20000                                       # oltre, è un disegno tecnico: troppi per sceglierli a mano


@dataclass
class Wrap:
    """Il `q … Q` che questo strumento ha già messo attorno a un oggetto: si ritocca invece di aggiungerne un altro."""
    start: int
    end: int
    matrix: pymupdf.Matrix
    outer: pymupdf.Matrix           # la trasformazione in vigore fuori dall'involucro
    style: dict[str, bytes]
    inner: tuple[int, int]


@dataclass
class Obj:
    page: int
    index: int
    kind: str                       # path, image, form, group
    start: int
    end: int
    bbox: pymupdf.Rect              # sulla pagina come la si vede
    ctm: pymupdf.Matrix
    fill: bool = False
    stroke: bool = False
    clip: pymupdf.Rect | None = None        # ritaglio in vigore, sulla pagina come la si vede
    group: int = -1                 # oggetti dello stesso disegno
    wrap: Wrap | None = None
    inside: list[tuple[str, int, int]] = field(default_factory=list)    # colori e spessore scritti dentro al tracciato
    holder: int = 0                 # il modulo che contiene i suoi comandi; 0 è la pagina
    chain: tuple = ()               # i `Do` che dalla pagina portano fin lì: (contenitore, nome, inizio, fine, modulo)
    order: int = 0                  # posto nella pila: i più alti stanno sopra

    @property
    def span(self) -> tuple[int, int]:
        return (self.wrap.start, self.wrap.end) if self.wrap else (self.start, self.end)


@dataclass
class _Frame:
    start: int
    ctm: pymupdf.Matrix
    width: float
    clip: pymupdf.Rect | None
    objs: list[Obj] = field(default_factory=list)
    text: bool = False
    clipped: bool = False
    other: bool = False             # c'è altro oltre a un oggetto e ai comandi di stile
    ops: int = 0
    matrix: pymupdf.Matrix | None = None
    style: dict[str, bytes] = field(default_factory=dict)


def _tokens(data: bytes):
    """(inizio, fine, tipo, valore): tipo n numero, o operatore, x altro operando."""
    i, n = 0, len(data)
    while i < n:
        c = data[i]
        if c in SPACE:
            i += 1
        elif c == 37:                                               # % commento
            while i < n and data[i] not in b"\r\n":
                i += 1
        elif c == 40:                                               # ( stringa
            start, depth, i = i, 1, i + 1
            while i < n and depth:
                if data[i] == 92:
                    i += 1
                elif data[i] == 40:
                    depth += 1
                elif data[i] == 41:
                    depth -= 1
                i += 1
            yield start, i, "x", None
        elif c == 60 and data[i + 1:i + 2] == b"<":                 # << dizionario
            start, depth, i = i, 1, i + 2
            while i < n and depth:
                if data[i:i + 2] == b"<<":
                    depth, i = depth + 1, i + 2
                elif data[i:i + 2] == b">>":
                    depth, i = depth - 1, i + 2
                elif data[i] == 40:
                    for _, end, _, _ in _tokens(data[i:]):
                        i += end
                        break
                else:
                    i += 1
            yield start, i, "x", None
        elif c == 60:                                               # <esadecimale>
            end = data.find(b">", i)
            end = n if end < 0 else end + 1
            yield i, end, "x", None
            i = end
        elif c in b"[]":
            yield i, i + 1, "x", None
            i += 1
        elif c == 47:                                               # /nome
            start, i = i, i + 1
            while i < n and data[i] not in SPACE and data[i] not in DELIM:
                i += 1
            yield start, i, "x", data[start + 1:i]
        elif c in b">)}{":
            i += 1
        else:
            start = i
            while i < n and data[i] not in SPACE and data[i] not in DELIM:
                i += 1
            word = data[start:i]
            if NUMBER.fullmatch(word):
                yield start, i, "n", float(word)
            else:
                yield start, i, "o", word.decode("latin-1")
                if word == b"ID":                                   # immagine dentro i comandi: salta i suoi dati
                    m = re.compile(rb"[\s]EI(?=[\s]|$)").search(data, i)
                    i = m.end() if m else n
                    yield (m.start() + 1 if m else n), i, "o", "EI"


def _box(points: list[tuple[float, float]], m: pymupdf.Matrix, grow: float = 0) -> pymupdf.Rect:
    xs = [x * m.a + y * m.c + m.e for x, y in points]
    ys = [x * m.b + y * m.d + m.f for x, y in points]
    return pymupdf.Rect(min(xs) - grow, min(ys) - grow, max(xs) + grow, max(ys) + grow)


def _view(page: pymupdf.Page) -> pymupdf.Matrix:
    """Da coordinate PDF a pagina come la si vede."""
    return page.transformation_matrix * page.rotation_matrix


def single_stream(page: pymupdf.Page) -> int:
    """I comandi della pagina in un solo flusso, com'è lecito leggerli: uno dopo l'altro."""
    doc, streams = page.parent, page.get_contents()
    if not streams:
        raise PdfError(tr("Questa pagina è vuota."))
    if len(streams) > 1:
        joined = b"\n".join(doc.xref_stream(x) or b"" for x in streams)
        new = doc.get_new_xref()
        doc.update_object(new, "<<>>")
        doc.update_stream(new, joined)
        page.set_contents(new)
        return new
    return streams[0]


def parse(doc: pymupdf.Document, page: pymupdf.Page, i: int, data: bytes, *, holder: int = 0, chain: tuple = (),
          base: pymupdf.Matrix | None = None, cut: pymupdf.Rect | None = None) -> list[Obj]:
    """Gli oggetti di un flusso di comandi: quello della pagina, o quello di un modulo che la riempie."""
    names = _names(doc, holder or page.xref)
    view = _view(page)
    area = page.rect + (-2, -2, 2, 2)
    ident = pymupdf.Matrix(1, 1)
    ctm, width, clip = (base or ident), 1.0, cut
    stack: list[_Frame] = []
    root = _Frame(0, pymupdf.Matrix(ctm), 1.0, cut)
    frame = root
    nums: list[float] = []
    first = -1                      # inizio del primo operando del comando in corso
    last_name: bytes | None = None
    path: list[tuple[float, float]] = []
    path_start, clipping, in_text, groups = -1, False, False, 0
    inline_start = -1
    inside: list[tuple[str, int, int]] = []

    def shown(box_pdf: pymupdf.Rect) -> pymupdf.Rect:
        return (pymupdf.Rect(box_pdf) * view).normalize()

    def add(kind: str, start: int, end: int, box: pymupdf.Rect, fill: bool = False, stroke: bool = False) -> None:
        box = shown(box)
        if (box & area).is_empty and not (box.width == 0 or box.height == 0):
            frame.other = True      # fuori dal foglio: non si vede e non si sceglie
            return
        frame.objs.append(Obj(i, 0, kind, start, end, box, pymupdf.Matrix(ctm), fill, stroke,
                              shown(clip) if clip is not None else None, inside=list(inside), holder=holder,
                              chain=chain))

    for start, end, kind, value in _tokens(data):
        if kind != "o":
            if first < 0:
                first = start
            if kind == "n":
                nums.append(value)
            elif value is not None:
                last_name = value
            continue
        op, at = value, (first if first >= 0 else start)
        args, nums, first = nums, [], -1
        name, last_name = last_name, None
        if in_text:
            in_text = op != "ET"
            continue
        if op in BUILD:
            if not path:
                path_start = at
            need = BUILD[op]
            if op == "re" and len(args) >= 4:
                x, y, w, h = args[-4:]
                path += [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
            elif need and len(args) >= need:
                path += list(zip(args[-need::2], args[-need + 1::2], strict=True))
            continue
        if op in ("W", "W*"):
            clipping = True
            continue
        if op in PAINT:
            if path:
                fill, stroke = PAINT[op]
                scale = (abs(ctm.a * ctm.d - ctm.b * ctm.c)) ** .5
                box = _box(path, ctm, width * scale / 2 if stroke else 0)
                if clipping:
                    clip = box if clip is None else clip & box
                    frame.clipped = True
                if (fill or stroke) and not clipping:
                    add("path", path_start, end, box, bool(fill), bool(stroke))
                elif fill or stroke:
                    frame.other = True          # ritaglio e colore insieme: lo si lascia stare
            path, clipping, inside = [], False, []
            frame.ops += 1
            continue
        if path and op in INSIDE:               # colore o spessore scritti fra il tracciato e la sua pittura
            inside.append((op, at, end))
            if op == "w" and args:
                width = args[-1]
            continue
        frame.ops += 1
        if op == "q":
            stack.append(frame)
            frame = _Frame(at, pymupdf.Matrix(ctm), width, None if clip is None else pymupdf.Rect(clip))
        elif op == "Q":
            if not stack:
                continue                        # un Q di troppo: i lettori lo ignorano
            done, frame = frame, stack.pop()
            ctm, width, clip = done.ctm, done.width, done.clip
            frame.ops += 1
            frame.text |= done.text
            if not done.objs:
                frame.other |= done.text or done.other
                continue
            if len(done.objs) == 1 and not (done.other or done.text or done.clipped) and done.objs[0].wrap is None:
                only = done.objs[0]
                only.wrap = Wrap(done.start, end, done.matrix or pymupdf.Matrix(1, 1), pymupdf.Matrix(done.ctm),
                                 done.style, (only.start, only.end))
                frame.objs.append(only)
            elif done.clipped and not done.text and not done.other:
                box = pymupdf.Rect()
                for o in done.objs:
                    box |= o.bbox
                outer = shown(done.clip) if done.clip is not None else None
                frame.objs.append(Obj(i, 0, "group", done.start, end, box, pymupdf.Matrix(done.ctm), clip=outer,
                                      holder=holder, chain=chain))
            else:
                if not done.text and len(done.objs) > 1:
                    groups += 1
                    for o in done.objs:
                        o.group = groups        # il blocco più esterno di sola grafica vince
                frame.objs += done.objs
                frame.other = True
        elif op == "cm" and len(args) >= 6:
            m = pymupdf.Matrix(*args[-6:])
            ctm = m * ctm
            if frame.ops == 1 and frame is not root:
                frame.matrix = m
            else:
                frame.other = True
        elif op == "w" and args:
            width = args[-1]
            if frame.objs or frame is root:
                frame.other = True
            else:
                frame.style["w"] = data[at:end]
        elif op in STYLE:
            if frame.objs or frame is root:
                frame.other = True
            else:
                frame.style[op] = data[at:end]
        elif op == "BT":
            in_text, frame.text = True, True
        elif op == "Do" and name is not None:
            xref = names.get(name)
            sub = doc.xref_get_key(xref, "Subtype")[1] if xref else ""
            if sub == "/Image":
                add("image", at, end, _box([(0, 0), (1, 0), (1, 1), (0, 1)], ctm))
            elif sub == "/Form":
                b, fm = ([float(v) for v in NUMBER.findall(doc.xref_get_key(xref, key)[1].encode())]
                         for key in ("BBox", "Matrix"))
                inner = (pymupdf.Matrix(*fm) if len(fm) == 6 else pymupdf.Matrix(1, 1)) * ctm
                if len(b) != 4:
                    frame.other = True
                    continue
                corners = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
                box = _box(corners, inner)
                if len(chain) < 3 and shown(box).get_area() > .5 * page.rect.get_area():
                    # un modulo che fa da pagina intera: si entra, altrimenti lì dentro non si sceglierebbe nulla
                    step = (holder, name, at, end, xref)
                    frame.objs += parse(doc, page, i, doc.xref_stream(xref) or b"", holder=xref, chain=(*chain, step),
                                        base=inner, cut=box if clip is None else clip & box)
                    frame.other = True
                else:
                    add("form", at, end, box)
            else:
                frame.other = True
        elif op == "BI":
            inline_start = at
        elif op == "EI":
            if inline_start >= 0:
                add("image", inline_start, end, _box([(0, 0), (1, 0), (1, 1), (0, 1)], ctm))
            inline_start = -1
        elif op in ("ID", "BMC", "BDC", "EMC", "MP", "DP"):
            frame.ops -= 1                      # non disegnano e non cambiano lo stato
        else:
            frame.other = True                  # colori, tratteggi, sfumature: stato che non si tocca
    while stack:                                # un q mai chiuso: vale fino in fondo
        done, frame = frame, stack.pop()
        frame.objs += done.objs
    return frame.objs


def _number(out: list[Obj]) -> list[Obj]:
    if len(out) > LIMIT:
        raise PdfError(tr("Questa pagina ha più di {0} oggetti grafici: è un disegno troppo fitto per sceglierli "
                          "uno a uno.").format(LIMIT))
    run, seen = [], {}
    for n, o in enumerate(out):                 # senza un blocco che li raccolga, fanno gruppo i vicini che si toccano
        o.index = o.order = n
        if o.group >= 0:
            o.group = seen.setdefault((o.holder, o.group), len(seen))
            run = []
            continue
        near = o.kind == "path" and run and run[-1].holder == o.holder and any(
            not ((r.bbox + (-1, -1, 1, 1)) & o.bbox).is_empty for r in run[-48:])
        if not near:
            run = []
        o.group = run[0].group if run else -2 - n
        run = [*run, o] if o.kind == "path" else []
    return out


def objects(pdf: PdfDoc, i: int) -> list[Obj]:
    """Gli oggetti grafici della pagina, dal più in basso al più in alto. Non modifica il documento."""
    page = pdf.page(i)
    data = b"\n".join(pdf.doc.xref_stream(x) or b"" for x in page.get_contents())
    return _number(parse(pdf.doc, page, i, data))


def group_of(items: list[Obj], one: Obj) -> list[Obj]:
    return [o for o in items if o.group == one.group]


def _num(m: pymupdf.Matrix) -> bytes:
    return " ".join(f"{v:.6f}".rstrip("0").rstrip(".") for v in m).encode()


def _color(rgb: tuple[float, float, float], op: str) -> bytes:
    return " ".join(f"{v:.4f}".rstrip("0").rstrip(".") for v in rgb).encode() + b" " + op.encode()


def _private(pdf: PdfDoc, page: pymupdf.Page, i: int, stream: int, picked: set[int]) -> list[Obj]:
    """I moduli in cui stanno gli oggetti scelti diventano copie di questa sola pagina: altrove nulla cambia."""
    doc = pdf.doc
    for _ in range(8):
        items = _number(parse(doc, page, i, doc.xref_stream(stream) or b""))
        step = next((s for k in picked if 0 <= k < len(items) for s in items[k].chain
                     if not s[1].startswith(b"PgF")), None)
        if step is None:
            return items
        parent, _, a, b, xref = step
        new = doc.get_new_xref()
        doc.update_object(new, doc.xref_object(xref))
        doc.update_stream(new, doc.xref_stream(xref) or b"")
        name = f"PgF{new}"
        target = parent or stream
        data = doc.xref_stream(target) or b""
        doc.update_stream(target, data[:a] + f"/{name} Do".encode() + data[b:])
        if parent:
            _form_resource(doc, parent, name, new)
        else:
            add_resource(page, "XObject", name, new)
    raise PdfError(tr("Questa pagina è fatta di troppi moduli uno dentro l'altro."))


def _rewrite(pdf: PdfDoc, i: int, picked: list[int], change) -> None:
    """Riscrive i comandi degli oggetti scelti. `change(oggetto, comandi) -> nuovi comandi` o None per toglierlo."""
    page = pdf.page(i)
    stream = single_stream(page)
    items = _private(pdf, page, i, stream, set(picked))
    chosen = [items[k] for k in set(picked) if 0 <= k < len(items)]
    if not chosen:
        raise PdfError(tr("Non trovo più questi oggetti nella pagina."))
    for holder in {o.holder for o in chosen}:
        target = holder or stream
        data = pdf.doc.xref_stream(target) or b""
        for o in sorted((o for o in chosen if o.holder == holder), key=lambda o: -o.span[0]):
            a, b = o.span
            new = change(o, data)
            data = data[:a] + (b" " if new is None else new) + data[b:]
        pdf.doc.update_stream(target, data)


def delete(pdf: PdfDoc, i: int, picked: list[int]) -> None:
    with pdf.edit(tr("Elimina oggetti") if len(picked) > 1 else tr("Elimina oggetto"), {i}):
        _rewrite(pdf, i, picked, lambda o, data: None)


def _wrapped(o: Obj, data: bytes, matrix: pymupdf.Matrix | None = None, style: dict[str, bytes] | None = None,
             drop: set[str] | None = None) -> bytes:
    wrap = o.wrap
    inner = bytearray(data[o.start:o.end])
    for op, a, b in o.inside:                   # ciò che il tracciato fissava da sé e ora si decide da fuori
        if drop and op in drop:
            inner[a - o.start:b - o.start] = b" " * (b - a)
    inner = bytes(inner)
    matrix = matrix if matrix is not None else (wrap.matrix if wrap else pymupdf.Matrix(1, 1))
    look = dict(wrap.style) if wrap else {}
    look.update(style or {})
    head = b"q " + _num(matrix) + b" cm\n"
    return head + b"".join(v + b"\n" for v in look.values()) + inner + b"\nQ"


def transform(pdf: PdfDoc, i: int, picked: list[int], change: pymupdf.Matrix, label: str = "") -> None:
    """Applica agli oggetti una trasformazione espressa sulla pagina come la si vede (spostare, scalare)."""
    page = pdf.page(i)
    view = _view(page)
    in_pdf = view * change * ~view
    area = page.rect

    def one(o: Obj, data: bytes) -> bytes:
        outer = o.wrap.outer if o.wrap else o.ctm
        det = outer.a * outer.d - outer.b * outer.c
        if abs(det) < 1e-12:
            raise PdfError(tr("Questo oggetto è disegnato con una scala nulla: non si può spostare."))
        new_box = (pymupdf.Rect(o.bbox) * change).normalize()
        if (new_box & area).is_empty:
            raise PdfError(tr("Così l'oggetto finirebbe fuori dal foglio."))
        if o.clip is not None and not (o.clip + (-1, -1, 1, 1)).contains(new_box) and (
                o.clip + (-1, -1, 1, 1)).contains(o.bbox):
            raise PdfError(tr("Questo oggetto sta dentro una maschera di ritaglio: portato lì verrebbe tagliato. "
                              "Prova a scegliere tutto il disegno con un doppio clic."))
        old = o.wrap.matrix if o.wrap else pymupdf.Matrix(1, 1)
        return _wrapped(o, data, old * outer * in_pdf * ~outer)

    many = len(picked) > 1
    with pdf.edit(label or (tr("Sposta oggetti") if many else tr("Sposta oggetto")), {i}):
        _rewrite(pdf, i, picked, one)


def move(pdf: PdfDoc, i: int, picked: list[int], dx: float, dy: float) -> None:
    transform(pdf, i, picked, pymupdf.Matrix(1, 0, 0, 1, dx, dy))


def fit(pdf: PdfDoc, i: int, picked: list[int], old, new) -> None:
    """Porta il riquadro `old` della selezione su `new`: sposta e ridimensiona insieme."""
    old, new = pymupdf.Rect(old).normalize(), pymupdf.Rect(new).normalize()
    if new.width < 1 and new.height < 1:
        raise PdfError(tr("L'oggetto sarebbe troppo piccolo."))
    sx = new.width / old.width if old.width > .01 else 1
    sy = new.height / old.height if old.height > .01 else 1
    sx, sy = max(sx, 1e-3), max(sy, 1e-3)
    m = pymupdf.Matrix(sx, 0, 0, sy, new.x0 - old.x0 * sx, new.y0 - old.y0 * sy)
    many = len(picked) > 1
    moved = abs(sx - 1) < 1e-6 and abs(sy - 1) < 1e-6
    label = (tr("Sposta oggetti") if many else tr("Sposta oggetto")) if moved else (
        tr("Ridimensiona oggetti") if many else tr("Ridimensiona oggetto"))
    transform(pdf, i, picked, m, label)


def restyle(pdf: PdfDoc, i: int, picked: list[int], *, fill: tuple | None = None, stroke: tuple | None = None,
            width: float | None = None) -> int:
    """Colore di riempimento, colore e spessore del tratto. Vale per i tracciati; restituisce quanti ne ha cambiati."""
    done = 0

    def one(o: Obj, data: bytes) -> bytes:
        nonlocal done
        a, b = o.span
        if o.kind != "path":
            return data[a:b]
        style: dict[str, bytes] = {}
        if fill is not None and o.fill:
            style["rg"] = _color(fill, "rg")
        if stroke is not None and o.stroke:
            style["RG"] = _color(stroke, "RG")
        if width is not None and o.stroke:
            style["w"] = f"{max(0.0, width):.3f} w".encode()
        if not style:
            return data[a:b]
        done += 1
        old = dict(o.wrap.style) if o.wrap else {}
        for key in ("g", "k") if "rg" in style else ():
            old.pop(key, None)
        for key in ("G", "K") if "RG" in style else ():
            old.pop(key, None)
        if o.wrap:
            o.wrap.style = old
        drop = (FILLS if "rg" in style else set()) | (STROKES if "RG" in style else set()) | (
            {"w"} if "w" in style else set())
        return _wrapped(o, data, style=style, drop=drop)

    with pdf.edit(tr("Aspetto degli oggetti"), {i}):
        _rewrite(pdf, i, picked, one)
        if not done:
            raise PdfError(tr("Gli oggetti scelti non hanno ciò che volevi cambiare. Colore e spessore valgono "
                              "per linee e forme, non per immagini o disegni composti."))
    return done
