"""Da PDF a PowerPoint: una diapositiva per pagina, con testo, tabelle e immagini modificabili al loro posto."""
from __future__ import annotations

import io
import math
import re
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from xml.sax.saxutils import escape, quoteattr

import pymupdf

from .layout import (
    Columns,
    Layout,
    Look,
    Para,
    Picture,
    Raw,
    SIGN,
    Shape,
    Span,
    Table,
    _first_word,
    _join,
    analyse,
    image_kind,
)
from .tools import Progress, quiet

EMU = 12700                             # unità di PowerPoint in un punto
BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
ALIGN = {"left": "l", "right": "r", "center": "ctr", "justify": "just"}
AUTO = {"lowerLetter": "alphaLc", "upperLetter": "alphaUc", "lowerRoman": "romanLc", "upperRoman": "romanUc"}
GROUP = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
         '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
         '</p:grpSpPr>')
TITLE = ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Titolo"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>'
         '<p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr>{0}</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p>'
         '<a:r><a:rPr lang="it-IT"/><a:t>Titolo</a:t></a:r></a:p></p:txBody></p:sp>')


def _rgb(color: int) -> str:
    return f"<a:solidFill><a:srgbClr val=\"{color:06X}\"/></a:solidFill>"


def _place(x: float, y: float, w: float, h: float, turn: float = 0, tag: str = "a") -> str:
    rot = f' rot="{round(turn * 60000) % 21600000}"' if turn else ""
    return (f'<{tag}:xfrm{rot}><a:off x="{x * EMU:.0f}" y="{y * EMU:.0f}"/>'
            f'<a:ext cx="{max(.1, w) * EMU:.0f}" cy="{max(.1, h) * EMU:.0f}"/></{tag}:xfrm>')


def _line(edge, tag: str = "ln") -> str:
    if not edge:
        return f'<a:{tag} w="0"><a:noFill/></a:{tag}>'
    return f'<a:{tag} w="{max(.25, edge.width) * EMU:.0f}">{_rgb(edge.color)}</a:{tag}>'


class _Slide:
    def __init__(self, book: _Book, layout: Layout, lang: str) -> None:
        self.book, self.page, self.lang = book, layout.pages[0], lang
        self.parts: list[str] = []
        self.rels = [(f"{REL}/slideLayout", "../slideLayouts/slideLayout1.xml", False)]
        self.ids = 1
        self.titled = False
        loose = [b for b in self._flat(self.page.blocks) if isinstance(b, Para) and b.text.strip()]
        biggest = max(loose, key=lambda p: p.look.size, default=None)
        self.title = next((p for p in loose if p.heading), None) or (
            biggest if biggest and biggest.look.size > 1.15 * layout.body.size else None)
        for s in self.page.shapes:
            self.shape(s)
        edge = max((ln.x1 for b in self._flat(self.page.blocks) if isinstance(b, Para) for ln in b.lines), default=0)
        self.blocks(self.page.blocks, edge)

    @staticmethod
    def _flat(blocks: list):
        for b in blocks:
            if isinstance(b, Columns):
                for _, _, inner in b.boxes:
                    yield from _Slide._flat(inner)
            else:
                yield b

    def _id(self) -> int:
        self.ids += 1
        return self.ids

    def _rel(self, kind: str, target: str, outside: bool = False) -> str:
        item = (f"{REL}/{kind}", target, outside)
        if item not in self.rels:
            self.rels.append(item)
        return f"rId{self.rels.index(item) + 1}"

    # ---- testo
    def _look(self, look: Look, tag: str = "rPr") -> str:
        flags = "".join(f' {k}="{v}"' for k, v, on in (
            ("b", 1, look.bold), ("i", 1, look.italic), ("u", "sng", look.underline and not look.link),
            ("strike", "sngStrike", look.strike),
            ("baseline", 30000 if look.script > 0 else -25000, look.script)) if on)
        shade = f"<a:highlight><a:srgbClr val=\"{look.shade:06X}\"/></a:highlight>" if look.shade >= 0 else ""
        font = quoteattr(look.font)
        link = ""
        if look.link and tag == "rPr":
            link = f'<a:hlinkClick r:id="{self._rel("hyperlink", look.link, True)}"/>'
        if look.stretch != 100:                 # lettere più strette o larghe: qui si può solo avvicinarle
            flags += f' spc="{round((look.stretch - 100) * .5 * look.size)}"'
        return (f'<a:{tag} lang={quoteattr(self.lang)} sz="{max(100, round(look.size * 100))}"{flags} dirty="0">'
                f"{_rgb(look.color)}{shade}<a:latin typeface={font}/><a:cs typeface={font}/>{link}</a:{tag}>")

    def para(self, p: Para, before: float = 0, left: float = 0, edge: float = 0) -> str:
        """Un paragrafo; `left` è il bordo della casella in cui sta."""
        x = min(ln.x0 for ln in p.lines) if p.lines else left
        gap = p.lines[0].x0 - p.lines[0].marker_x if p.lines and p.lines[0].marker else 0
        indent, margin, bullet = 0.0, max(0.0, x - left), "<a:buNone/>"
        if p.listing and gap > 0:
            _, _, kind, start = p.listing
            indent = -gap
            if kind == "bullet":
                bullet = "<a:buFont typeface=\"Arial\"/><a:buChar char={0}/>".format(quoteattr(p.marker.strip() or "•"))
            else:
                shape = AUTO.get(kind[0], "arabic") + ("ParenR" if ")" in p.marker else "Period")
                bullet = f"<a:buFont typeface=\"+mj-lt\"/><a:buAutoNum type=\"{shape}\" startAt=\"{max(1, start)}\"/>"
        elif p.lines and p.align in ("left", "justify") and len(p.lines) > 1:
            indent = max(-margin, p.lines[0].x0 - min(ln.x0 for ln in p.lines[1:]))
            margin = max(0.0, min(ln.x0 for ln in p.lines[1:]) - left)
        step = f"<a:lnSpc><a:spcPts val=\"{round(p.step * 100)}\"/></a:lnSpc>" if len(p.lines) > 1 and p.step else ""
        out = (f'<a:pPr marL="{margin * EMU:.0f}" indent="{indent * EMU:.0f}" algn="{ALIGN.get(p.align, "l")}">{step}'
               f'<a:spcBef><a:spcPts val="{round(max(0, before) * 100)}"/></a:spcBef>{bullet}</a:pPr>')
        for s in self._runs(p, edge):
            for k, part in enumerate(BAD_XML.sub("", s.text).split("\n")):
                if k:
                    out += "<a:br/>"
                if part:
                    out += f"<a:r>{self._look(s.look)}<a:t>{escape(part)}</a:t></a:r>"
        return f'<a:p>{out}{self._look(p.look, "endParaRPr")}</a:p>'

    def held(self, p: Para) -> str:
        """Un paragrafo di una pagina a posizione fissa: rientri, interlinea e a capo sono già decisi in fixed.py."""
        left, first = max(0, p.left), p.first
        if p.tabs and len(p.lines) == 1 and left + first < p.tabs[0][0]:
            # una riga sola con pallino e tabulazione: il rientro sporgente fa da tabulazione, e regge ovunque
            left, first = p.tabs[0][0], left + first - p.tabs[0][0]
        tabs = "".join(f'<a:tab pos="{max(0, t[0]) * EMU:.0f}" algn="{ALIGN.get(t[1], "l")}"/>' for t in p.tabs)
        out = (f'<a:pPr marL="{left * EMU:.0f}" indent="{max(-left, first) * EMU:.0f}" '
               f'algn="{ALIGN.get(p.align, "l")}"><a:lnSpc><a:spcPts val="{max(100, round(p.step * 100))}"/></a:lnSpc>'
               f'<a:spcBef><a:spcPts val="{round(max(0, p.before) * 100)}"/></a:spcBef><a:buNone/>'
               f'{f"<a:tabLst>{tabs}</a:tabLst>" if tabs else ""}</a:pPr>')
        plain = next((r.look for r in p.runs if r.look.font != SIGN), Look())
        for s in p.runs:
            look, text = s.look, s.text
            if look.font == SIGN:               # il simbolo è una figurina sopra il testo: qui resta il suo spazio
                wide = .8 * look.size
                if look.image:
                    pix = pymupdf.Pixmap(look.image)
                    wide = pix.width * 72 / 300 + .1 * look.size
                look = replace(plain, size=look.size, underline=False, strike=False, shade=-1, link="", script=0)
                text = "\u00a0" * max(1, math.ceil(wide / (.25 * look.size))) + text.replace("\ufffc", "")
            for k, part in enumerate(BAD_XML.sub("", text).split("\n")):
                if k:
                    out += "<a:br/>"
                if part:
                    out += f"<a:r>{self._look(look)}<a:t>{escape(part)}</a:t></a:r>"
        end = p.look if p.look.font != SIGN else plain
        return f'<a:p>{out}{self._look(end, "endParaRPr")}</a:p>'

    def signs(self, s: Shape) -> None:
        """Le figurine dei simboli, ognuna dov'era nella riga."""
        for p in s.paras:
            for line in p.lines:
                for span in line.spans:
                    look = span.look
                    if look.font != SIGN or not look.image:
                        continue
                    pix = pymupdf.Pixmap(look.image)
                    w, h = pix.width * 72 / 300, pix.height * 72 / 300
                    self.picture(look.image, pymupdf.Rect(span.x0, line.base + look.drop - h, span.x0 + w,
                                                          line.base + look.drop))

    def held_box(self, s: Shape) -> None:
        """Casella di testo di una pagina a posizione fissa, con l'eventuale fondo."""
        r = s.rect
        fill = _rgb(s.fill) if s.fill >= 0 else "<a:noFill/>"
        one = len(s.paras) == 1 and len(s.paras[0].lines) == 1 and s.fill < 0 and not s.edge
        body = "".join(self.held(p) for p in s.paras)
        self.parts.append(
            f'<p:sp>{self._frame("Testo")}<p:spPr>{_place(r.x0, r.y0, r.width, r.height)}'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill}{_line(s.edge)}</p:spPr><p:txBody>'
            f'<a:bodyPr wrap="{"none" if one else "square"}" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t">'
            f"<a:noAutofit/></a:bodyPr><a:lstStyle/>{body}</p:txBody></p:sp>")
        self.signs(s)

    @staticmethod
    def _runs(p: Para, edge: float) -> list[Span]:
        """Il testo del paragrafo; dove una riga finisce molto prima del bordo l'a capo è voluto."""
        right = max((ln.x1 for ln in p.lines), default=0)
        if len(p.lines) < 5 and right - p.lines[0].x0 < .5 * (edge - p.lines[0].x0):
            right = edge                        # un indirizzo: righe corte in uno spazio molto più largo
        cuts = [n + 1 for n, (a, b) in enumerate(zip(p.lines, p.lines[1:], strict=False))
                if right - a.x1 > 1.3 * _first_word(b) + a.size]
        if not cuts or p.align != "left":
            return p.runs
        out: list[Span] = []
        for a, b in zip([0, *cuts], [*cuts, len(p.lines)], strict=True):
            if out:
                out[-1] = replace(out[-1], text=out[-1].text + "\n")
            out += _join(p.lines[a:b])
        return out

    def _frame(self, name: str, title: bool = False) -> str:
        n = self._id()
        kind = '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr>' if title else \
            '<p:cNvSpPr txBox="1"/><p:nvPr/>'
        return f"<p:nvSpPr><p:cNvPr id=\"{n}\" name=\"{name} {n}\"/>{kind}</p:nvSpPr>"

    def text(self, group: list[Para], edge: float) -> None:
        """Paragrafi vicini nella stessa casella, così si scrive senza inseguire i pezzi."""
        lines = [ln for p in group for ln in p.lines]
        x0 = min(min(ln.x0, ln.marker_x if ln.marker else ln.x0) for ln in lines)
        x1 = max(ln.x1 for ln in lines)
        first, last = group[0], lines[-1]
        size = max(s.look.size for s in lines[0].spans)
        top = lines[0].base - (first.step - .22 * size if len(first.lines) > 1 and first.step else .93 * size)
        only = len(lines) == 1
        slack = .02 * (x1 - x0) + 2
        left, width = x0, x1 - x0 + slack
        if first.align == "center":
            left -= slack / 2
        elif first.align == "right":
            left -= slack
        body = ""
        for k, p in enumerate(group):
            before = 0.0
            if k:
                old = group[k - 1]
                before = p.lines[0].base - old.lines[-1].base - (
                    p.step if len(p.lines) > 1 and p.step else 1.17 * p.look.size)
            body += self.para(p, before, left, edge)
        title = first is self.title and not self.titled
        self.titled |= title
        fill = '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>'
        self.parts.append(
            f'<p:sp>{self._frame("Titolo" if title else "Testo", title)}<p:spPr>'
            f'{_place(left, top, width, last.base + .3 * last.size - top)}{fill}</p:spPr><p:txBody>'
            f'<a:bodyPr wrap="{"none" if only else "square"}" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t">'
            f"<a:noAutofit/></a:bodyPr><a:lstStyle/>{body}</p:txBody></p:sp>")
        for s in self.page.shapes:              # su una fascia colorata la linea non arriva fino al bordo
            if s.fill >= 0 and s.rect.x0 < x0 < s.rect.x1 < edge + 1 and s.rect.y0 < last.base < s.rect.y1:
                edge = 2 * s.rect.x0 + s.rect.width - x0
        for p in group:                         # linea sotto al titolo o a sinistra del paragrafo
            low, high = p.lines[-1].base + .35 * p.look.size, p.lines[0].base - .9 * p.look.size
            if p.border:
                self.box(x0, low, max(x1, edge) - x0, 0, edge=p.border)
            if p.bar:
                self.box(x0 - 8, high, 0, low - high, edge=p.bar)

    @staticmethod
    def _apart(p: Para) -> list[Para]:
        """Pezzi allineati con le tabulazioni: sulla diapositiva ognuno sta nella sua casella."""
        line, pieces = p.lines[0], [[]]
        for s in line.spans:
            if s.text == "\t":
                pieces.append([])
            else:
                pieces[-1].append(s)
        out = []
        for n, spans in enumerate(filter(None, pieces)):
            part = replace(line, spans=spans, marker="" if n else line.marker)
            out.append(replace(p, lines=[part], runs=_join([part]), tabs=[], align=p.align if not n else "left",
                               listing=None if n else p.listing))
        return out

    def blocks(self, blocks: list, edge: float, left: float = -1) -> None:
        """`left` ed `edge`: bordi dello spazio che contiene i blocchi."""
        group: list[Para] = []
        inside = [p.lines[0].x0 for p in self._flat(blocks) if isinstance(p, Para) and p.lines]
        edge -= max(0.0, min(inside) - left) if inside and left >= 0 else 0
        loose = []
        for b in blocks:
            loose += self._apart(b) if isinstance(b, Para) and b.tabs and len(b.lines) == 1 else [b]

        def flush() -> None:
            if group:
                self.text(group, edge)
                group.clear()

        for b in loose:
            if isinstance(b, Para):
                if not b.text.strip():
                    continue
                if group:
                    old = group[-1]
                    gap = b.lines[0].base - old.lines[-1].base
                    if (b is self.title or old is self.title or b.align != old.align or old.border
                            or not .4 * b.look.size < gap < 2.2 * max(b.look.size, old.look.size)):
                        flush()
                group.append(b)
                continue
            flush()
            if isinstance(b, Picture):
                self.picture(b.data, b.rect)
            elif isinstance(b, Table):
                self.table(b)
            elif isinstance(b, Columns):
                for x0, x1, inner in b.boxes:
                    self.blocks(inner, x1, x0)
        flush()

    # ---- oggetti
    def picture(self, data: bytes, r) -> None:
        n, rel = self._id(), self._rel("image", f"../media/{self.book.image(data)}")
        self.parts.append(
            f'<p:pic><p:nvPicPr><p:cNvPr id="{n}" name="Immagine {n}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/>'
            f'</p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{rel}"/><a:stretch><a:fillRect/>'
            f'</a:stretch></p:blipFill><p:spPr>{_place(r.x0, r.y0, r.width, r.height)}<a:prstGeom prst="rect">'
            "<a:avLst/></a:prstGeom></p:spPr></p:pic>")

    def box(self, x: float, y: float, w: float, h: float, *, fill: int = -1, edge=None, turn: float = 0,
            text: str = "", curve: float = 0) -> None:
        n = self._id()
        kind = "line" if fill < 0 and edge and min(w, h) < 1.5 and not text else "rect"
        shape = "<a:avLst/>"
        if kind == "rect" and curve > 1:
            kind = "roundRect"
            adj = min(50000, 1e5 * curve / max(.1, min(w, h)))
            shape = f'<a:avLst><a:gd name="adj" fmla="val {adj:.0f}"/></a:avLst>'
        if kind == "line":                      # il tratto passa a metà dello spessore
            x, y, w, h = (x, y + h / 2, w, 0) if w >= h else (x + w / 2, y, 0, h)
        self.parts.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="Oggetto {n}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'{_place(x, y, w, h, turn)}<a:prstGeom prst="{kind}">{shape}</a:prstGeom>'
            f'{_rgb(fill) if fill >= 0 else "<a:noFill/>"}{_line(edge)}</p:spPr><p:txBody><a:bodyPr wrap="none" '
            f'lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr"/><a:lstStyle/>{text or "<a:p/>"}</p:txBody></p:sp>')

    def shape(self, s: Shape) -> None:
        r = s.rect
        if s.image:
            self.picture(s.image, r)
            return
        if s.paras:
            self.held_box(s)
            return
        x, y, w, h = r.x0, r.y0, r.width, r.height
        text = ""
        if s.text:
            text = self.para(s.text, 0, s.text.lines[0].x0).replace(' algn="l"', ' algn="ctr"', 1)
            if s.turn:                          # la casella è dritta e poi si gira
                size = s.text.lines[0].size
                long = max(w, h) if abs(math.sin(2 * math.radians(s.turn))) < .1 else math.hypot(w, h)
                x, y, w, h = (r.x0 + r.x1 - long - 8) / 2, (r.y0 + r.y1 - 1.5 * size) / 2, long + 8, 1.5 * size
        self.box(x, y, w, h, fill=s.fill, edge=s.edge, turn=s.turn, text=text, curve=s.round)

    def table(self, t: Table) -> None:
        if len(t.cells) == 1 or not any(c.edges or c.fill >= 0 for c in t.cells) and len(t.heights) == 1:
            for c in t.cells:                   # riquadro o testo affiancato, non una vera tabella
                if c.fill >= 0:
                    self.box(c.rect.x0, c.rect.y0, c.rect.width, c.rect.height, fill=c.fill)
                x0, y0, x1, y1 = c.rect
                for side, ends in (("top", (x0, y0, x1, y0)), ("bottom", (x0, y1, x1, y1)),
                                   ("left", (x0, y0, x0, y1)), ("right", (x1, y0, x1, y1))):
                    if side in c.edges:
                        self.box(ends[0], ends[1], ends[2] - ends[0], ends[3] - ends[1], edge=c.edges[side])
                self.blocks(c.blocks, c.rect.x1, c.rect.x0)
            return
        at = {(c.row, c.col): c for c in t.cells}
        covered = {(c.row + r, c.col + k): (r, k, c) for c in t.cells for r in range(c.rows) for k in range(c.cols)}
        rows, extra = "", []
        for r, height in enumerate(t.heights):
            rows += f'<a:tr h="{height * EMU:.0f}">'
            for k in range(len(t.widths)):
                c = at.get((r, k))
                if c is None:
                    dr, dk, _ = covered.get((r, k), (0, 0, None))
                    flag = (' vMerge="1"' if dr else "") + (' hMerge="1"' if dk else "")
                    rows += f'<a:tc{flag}><a:txBody><a:bodyPr/><a:lstStyle/><a:p/></a:txBody><a:tcPr/></a:tc>'
                    continue
                spans = (f' rowSpan="{c.rows}"' if c.rows > 1 else "") + (f' gridSpan="{c.cols}"' if c.cols > 1 else "")
                paras = [b for b in self._flat(c.blocks) if isinstance(b, Para) and b.text.strip()]
                extra += [b for b in self._flat(c.blocks) if not isinstance(b, Para)]
                left = min((ln.marker_x if ln.marker else ln.x0 for p in paras for ln in p.lines), default=c.rect.x0)
                pad = min(max(1.0, left - c.rect.x0), 9.0) if paras and paras[0].align == "left" else 3.0
                text = "".join(self.para(p, p.before if n else 0, left) for n, p in enumerate(paras)) or (
                    '<a:p><a:endParaRPr sz="600"/></a:p>')
                high = max(.5, paras[0].lines[0].base - .93 * paras[0].look.size - c.rect.y0) if paras else .5
                edges = "".join(_line(c.edges.get(side), tag) for side, tag in (
                    ("left", "lnL"), ("right", "lnR"), ("top", "lnT"), ("bottom", "lnB")))
                rows += (f'<a:tc{spans}><a:txBody><a:bodyPr/><a:lstStyle/>{text}</a:txBody><a:tcPr '
                         f'marL="{pad * EMU:.0f}" marR="{min(pad, 4) * EMU:.0f}"'
                         f'marT="{0 if c.middle else min(high, 9) * EMU:.0f}" marB="0" '
                         f'anchor="{"ctr" if c.middle else "t"}">{edges}'
                         f'{_rgb(c.fill) if c.fill >= 0 else "<a:noFill/>"}</a:tcPr></a:tc>')
            rows += "</a:tr>"
        n = self._id()
        grid = "".join(f'<a:gridCol w="{w * EMU:.0f}"/>' for w in t.widths)
        first = ' firstRow="1"' if len(t.heights) > 1 else ""
        self.parts.append(
            f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{n}" name="Tabella {n}"/><p:cNvGraphicFramePr>'
            '<a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
            f'{_place(t.rect.x0, t.rect.y0, sum(t.widths), sum(t.heights), tag="p")}<a:graphic>'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl>'
            f"<a:tblPr{first}/><a:tblGrid>{grid}</a:tblGrid>{rows}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>")
        for b in extra:
            self.blocks([b], t.rect.x1)

    def xml(self) -> str:
        return (f"{HEAD}<p:sld {NS}><p:cSld><p:spTree>{GROUP}{''.join(self.parts)}</p:spTree></p:cSld>"
                "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>")


def _rels(items) -> str:
    return (f"{HEAD}<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">" + "".join(
        f'<Relationship Id="rId{n + 1}" Type="{kind}" Target={quoteattr(target)}'
        f'{" TargetMode=" + quoteattr("External") if outside else ""}/>'
        for n, (kind, target, outside) in enumerate(items)) + "</Relationships>")


def _theme() -> str:
    colors = "".join(f"<a:{k}><a:srgbClr val=\"{v}\"/></a:{k}>" for k, v in (
        ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "3B3024"), ("lt2", "F5F1E9"), ("accent1", "B23A22"),
        ("accent2", "2F6B8A"), ("accent3", "4B7A3F"), ("accent4", "B07A1E"), ("accent5", "6C4A8C"),
        ("accent6", "5E5447"), ("hlink", "1F5FBF"), ("folHlink", "6C4A8C")))
    font = '<a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/>'
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    effect = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    line = f'<a:ln w="9525">{fill}</a:ln>'
    return (f'{HEAD}<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Pergamena">'
            f'<a:themeElements><a:clrScheme name="Pergamena">{colors}</a:clrScheme><a:fontScheme name="Pergamena">'
            f"<a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>"
            f'<a:fmtScheme name="Pergamena"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>{line * 3}'
            f"</a:lnStyleLst><a:effectStyleLst>{effect * 3}</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}"
            "</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>")


class _Book:
    def __init__(self) -> None:
        self.media: dict[bytes, str] = {}
        self.slides: list[_Slide] = []

    def image(self, data: bytes) -> str:
        if data not in self.media:
            self.media[data] = f"image{len(self.media) + 1}.{image_kind(data)}"
        return self.media[data]

    def build(self, title: str) -> bytes:
        size = max(((s.page.width, s.page.height) for s in self.slides), key=lambda v: v[0] * v[1])
        # PowerPoint accetta da 1 a 56 pollici
        w, h = (round(min(56 * 72, max(72, v)) * EMU) for v in size)
        kinds = "application/vnd.openxmlformats-officedocument.presentationml"
        count = range(1, len(self.slides) + 1)
        types = (f'{HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                 '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" '
                 'ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
                 + "".join(f'<Override PartName="/{name}" ContentType="{kind}"/>' for name, kind in (
                     ("ppt/presentation.xml", f"{kinds}.presentation.main+xml"),
                     ("ppt/slideMasters/slideMaster1.xml", f"{kinds}.slideMaster+xml"),
                     ("ppt/slideLayouts/slideLayout1.xml", f"{kinds}.slideLayout+xml"),
                     ("ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
                     ("docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
                     *((f"ppt/slides/slide{n}.xml", f"{kinds}.slide+xml") for n in count))) + "</Types>")
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        core = (f'{HEAD}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
                'core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
                'xmlns:dcterms="http://purl.org/dc/terms/" '
                f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{escape(BAD_XML.sub("", title))}'
                f'</dc:title><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>')
        ids = "".join(f"<p:sldId id=\"{255 + n}\" r:id=\"rId{n + 2}\"/>" for n in count)
        deck = (f'{HEAD}<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
                f'</p:sldMasterIdLst><p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="{w}" cy="{h}"/>'
                f'<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        head = _place(36, 24, w / EMU - 72, 48)
        tree = f"<p:spTree>{GROUP}{TITLE.format(head)}</p:spTree>"
        white = '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        colors = ('<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
                  'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
                  'folHlink="folHlink"/>')
        master = (f"{HEAD}<p:sldMaster {NS}><p:cSld>{white}{tree}</p:cSld>{colors}<p:sldLayoutIdLst>"
                  '<p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst><p:txStyles><p:titleStyle/>'
                  "<p:bodyStyle/><p:otherStyle/></p:txStyles></p:sldMaster>")
        layout = (f'{HEAD}<p:sldLayout {NS} type="titleOnly" preserve="1"><p:cSld name="Solo titolo">{tree}</p:cSld>'
                  "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>")
        files = {
            "[Content_Types].xml": types,
            "_rels/.rels": _rels([(f"{REL}/officeDocument", "ppt/presentation.xml", False), (
                "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
                "docProps/core.xml", False)]),
            "docProps/core.xml": core, "ppt/presentation.xml": deck,
            "ppt/_rels/presentation.xml.rels": _rels([
                (f"{REL}/slideMaster", "slideMasters/slideMaster1.xml", False),
                (f"{REL}/theme", "theme/theme1.xml", False),
                *((f"{REL}/slide", f"slides/slide{n}.xml", False) for n in count)]),
            "ppt/theme/theme1.xml": _theme(), "ppt/slideMasters/slideMaster1.xml": master,
            "ppt/slideMasters/_rels/slideMaster1.xml.rels": _rels([
                (f"{REL}/slideLayout", "../slideLayouts/slideLayout1.xml", False),
                (f"{REL}/theme", "../theme/theme1.xml", False)]),
            "ppt/slideLayouts/slideLayout1.xml": layout,
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels": _rels([
                (f"{REL}/slideMaster", "../slideMasters/slideMaster1.xml", False)]),
        }
        for n, s in zip(count, self.slides, strict=True):
            files[f"ppt/slides/slide{n}.xml"] = s.xml()
            files[f"ppt/slides/_rels/slide{n}.xml.rels"] = _rels(s.rels)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, text in files.items():
                z.writestr(name, text)
            for data, name in self.media.items():
                z.writestr(f"ppt/media/{name}", data, zipfile.ZIP_STORED)
        return buf.getvalue()


def to_pptx(doc: pymupdf.Document, title: str, lang: str = "", progress: Progress = quiet,
            fonts: dict | None = None, style: str = "auto") -> bytes:
    """Ogni pagina si legge da sola: su una diapositiva testata e numero restano al loro posto.

    `style` come in layout.analyse. Con auto le pagine molto disegnate (manuali, cataloghi) tengono ogni pezzo
    dov'era, le altre hanno caselle di testo larghe e tabelle vere."""
    from . import fixed
    held = [style == "fixed"] * len(doc)
    if style == "auto":
        copy = pymupdf.open()
        copy.insert_pdf(doc)
        copy.bake()
        for page in copy:
            if page.rotation:
                page.remove_rotation()
        raws = [Raw(page, fonts, frozenset()) for page in copy]
        whole = fixed.wanted(raws)
        held = [whole or fixed.designed(raw) for raw in raws]
    book = _Book()
    for i in range(len(doc)):
        one = pymupdf.open()
        one.insert_pdf(doc, from_page=i, to_page=i)
        book.slides.append(_Slide(book, analyse(one, fonts=fonts, style="fixed" if held[i] else "flow"),
                                  lang or "it-IT"))
        progress(i + 1, len(doc))
    return book.build(title)
