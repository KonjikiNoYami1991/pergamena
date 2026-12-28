"""Scrive in formato Word l'impaginazione ricostruita da layout.py.

Il documento resta modificabile davvero: paragrafi che scorrono, stili con un nome, elenchi, tabelle,
colonne, intestazioni e numeri di pagina veri. Solo fondi, disegni e foto hanno una posizione fissa.
"""
from __future__ import annotations

import io
import re
from dataclasses import replace

import pymupdf
from lxml import etree

from .layout import METRICS, Cell, Columns, Edge, Layout, Look, Para, Picture, Shape, Span, Table, natural, walk

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
EMU = 12700
BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def el(tag: str, *children, **attrs):
    """Un elemento del vocabolario di Word; gli attributi prendono lo stesso prefisso."""
    node = etree.Element(f"{{{W}}}{tag}", nsmap={"w": W})
    for k, v in attrs.items():
        if v is not None:
            node.set(f"{{{W}}}{k}", str(v))
    node.extend(c for c in children if c is not None)
    return node


def tw(points: float) -> int:
    return round(points * 20)


def rgb(color: int) -> str:
    return f"{max(0, color):06X}"


def luminance(color: int) -> float:
    r, g, b = (color >> 16 & 255, color >> 8 & 255, color & 255)
    return (.299 * r + .587 * g + .114 * b) / 255


class Writer:
    def __init__(self, layout: Layout, title: str, lang: str) -> None:
        from docx import Document
        self.layout = layout
        self.doc = Document()
        self.part = self.doc.part
        props = self.doc.core_properties
        props.author, props.title, props.comments, props.language = "", title, "", lang
        self.body = self.doc.element.body
        self.final = self.body.sectPr
        self.ids = 100
        self.lists: dict = {}
        self.links: dict[str, str] = {}
        self.anchors: list = []             # oggetti a posizione fissa in attesa di un paragrafo
        self.exact = False                  # interlinea in punti: serve nelle caselle a posizione fissa
        self.kind = "body"
        self.heads: dict[int, Look] = {}
        self._styles(lang)
        settings = self.doc.settings.element
        for old in settings.findall(f"{{{W}}}compat"):
            settings.remove(old)
        for zoom in settings.findall(f"{{{W}}}zoom"):
            zoom.set(f"{{{W}}}percent", "100")          # il modello di python-docx lo dimentica
        # comportamento di Word 2013 e successivi: i rientri delle tabelle partono dal bordo
        compat = el("compat", el("compatSetting", name="compatibilityMode", val=15,
                                 uri="http://schemas.microsoft.com/office/word"))
        follow = next((c for c in settings if etree.QName(c).localname in (
            "docVars", "rsids", "mathPr", "themeFontLang", "clrSchemeMapping", "shapeDefaults", "decimalSymbol",
            "listSeparator")), None)
        follow.addprevious(compat) if follow is not None else settings.append(compat)

    # ------------------------------------------------------------ stili
    def _styles(self, lang: str) -> None:
        """Gli stili hanno l'aspetto del documento: cambiarne uno cambia tutti i paragrafi uguali."""
        styles = self.doc.styles.element
        body = self.layout.body
        defaults = styles.find(f"{{{W}}}docDefaults")
        if defaults is not None:
            styles.remove(defaults)
        styles.insert(0, el("docDefaults", el("rPrDefault", el("rPr", self._fonts(body.font), el("lang", val=lang))),
                            el("pPrDefault", el("pPr", el("spacing", before=0, after=0, line=240, lineRule="auto")))))
        normal = self.doc.styles["Normal"].element
        self._restyle(normal, el("pPr", el("widowControl", val=0), self._spacing(0, self.layout.body_step, body)),
                      self._look(body, None))
        from .layout import walk
        found: dict[int, list[Para]] = {}
        for page in self.layout.pages:
            for p in walk(page.blocks):
                if p.heading:
                    found.setdefault(p.heading, []).append(p)
        for level in sorted(found):
            paras = found[level]
            look = max((p.look for p in paras), key=lambda k: sum(p.look == k for p in paras))
            self.heads[level] = look
            node = self.doc.styles[f"Heading {level}"].element
            self._restyle(node, el("pPr", el("keepNext"), el("outlineLvl", val=level - 1)), self._look(look, None))

    @staticmethod
    def _restyle(node, ppr, rpr) -> None:
        for tag in ("pPr", "rPr"):
            for old in node.findall(f"{{{W}}}{tag}"):
                node.remove(old)
        node.extend([ppr, rpr])

    @staticmethod
    def _fonts(name: str):
        return el("rFonts", ascii=name, hAnsi=name, cs=name, eastAsia=name)

    def _look(self, look: Look, base: Look | None):
        """Solo ciò che differisce dallo stile del paragrafo."""
        out = el("rPr")
        if base is None or look.font != base.font:
            out.append(self._fonts(look.font))
        for tag, on, was in (("b", look.bold, base and base.bold), ("i", look.italic, base and base.italic)):
            if on != bool(was):
                out.append(el(tag, val=None if on else 0))
        if look.strike:
            out.append(el("strike"))
        if base is None or look.color != base.color:
            out.append(el("color", val=rgb(look.color)))
        if look.stretch != (base.stretch if base else 100):
            out.append(el("w", val=look.stretch))
        if base is None or look.size != base.size:
            out.extend([el("sz", val=round(look.size * 2)), el("szCs", val=round(look.size * 2))])
        if look.underline:
            out.append(el("u", val="single"))
        if look.shade >= 0:
            out.append(el("shd", val="clear", color="auto", fill=rgb(look.shade)))
        if look.script:
            out.append(el("vertAlign", val="superscript" if look.script > 0 else "subscript"))
        return out

    @staticmethod
    def _spacing(before: float, step: float, look: Look):
        """Interlinea in proporzione dove si conosce il carattere, così resta giusta anche se si cambia corpo."""
        if natural(look, step):
            ratio = step / (METRICS[look.font][0] * look.size)
            ratio = next((r for r in (1, 1.15, 1.5, 2) if abs(ratio - r) < .012), ratio)
            return el("spacing", before=tw(before), after=0, line=round(240 * ratio), lineRule="auto")
        return el("spacing", before=tw(before), after=0, line=max(20, tw(step)), lineRule="exact")

    # ------------------------------------------------------------ elenchi
    def _numbering(self, p: Para) -> int:
        group, level, kind, start = p.listing
        bullet = kind == "bullet"
        key = ("•", p.marker, level, round(p.left)) if bullet else group
        if key in self.lists:
            return self.lists[key]
        root = self.part.numbering_part.element
        number = 500 + len(self.lists)
        line = p.lines[0]
        fmt, shape = ("bullet", p.marker) if bullet else kind
        text = shape if bullet else shape.replace("%", f"%{level + 1}")
        hang = max(6, line.x0 - line.marker_x)
        look = replace(p.runs[0].look, underline=False, strike=False, shade=-1, link="", script=0) if p.runs else Look()
        if bullet:
            look = replace(look, font="Arial" if look.font == "Symbol" else look.font, bold=False, italic=False)
        abstract = el("abstractNum", el("multiLevelType", val="singleLevel" if not level else "hybridMultilevel"),
                      abstractNumId=number)
        for n in range(level + 1):
            abstract.append(el("lvl", el("start", val=max(1, start)), el("numFmt", val=fmt),
                               el("lvlText", val=text), el("lvlJc", val="left"),
                               el("pPr", el("ind", left=tw(p.left), hanging=tw(hang))),
                               self._look(look, None), ilvl=n))
        first = root.find(f"{{{W}}}num")
        if first is not None:
            first.addprevious(abstract)
        else:
            root.append(abstract)
        root.append(el("num", el("abstractNumId", val=number), numId=number))
        self.lists[key] = number
        return number

    # ------------------------------------------------------------ paragrafi
    def para(self, p: Para, flow: Para | None = None):
        """`flow` è il paragrafo già scritto che questo prosegue."""
        base = self.heads.get(p.heading, self.layout.body)
        look = p.look
        node = el("p")
        ppr = el("pPr")
        if p.heading:
            ppr.append(el("pStyle", val=f"Heading{p.heading}"))
        if p.listing:
            ppr.append(el("numPr", el("ilvl", val=p.listing[1]), el("numId", val=self._numbering(p))))
        if p.border or p.bar:
            borders = el("pBdr")
            if p.bar:
                gap = max(1, min(31, round(p.lines[0].x0 - p.lines[0].x0 + 8)))
                borders.append(self._border("left", p.bar, gap))
            if p.border:
                borders.append(self._border("bottom", p.border, 1))
            ppr.append(borders)
        if p.tabs:
            ppr.append(el("tabs", *(el("tab", val=k, leader="dot" if dots else None, pos=tw(x))
                                    for x, k, dots in sorted(p.tabs))))
        ppr.append(el("spacing", before=tw(p.before), after=0, line=max(20, tw(p.step)), lineRule="exact")
                   if self.exact else self._spacing(p.before, p.step, look))
        ind = {}
        if p.listing:
            line = p.lines[0]
            ind = {"left": tw(p.left), "hanging": tw(max(6, line.x0 - line.marker_x))}
        else:
            if abs(p.left) > .7:
                ind["left"] = tw(p.left)
            if p.first > .7:
                ind["firstLine"] = tw(p.first)
            elif p.first < -.7:
                ind["hanging"] = tw(-p.first)
        if abs(p.right) > .7:
            ind["right"] = tw(p.right)
        if ind:
            ppr.append(el("ind", **ind))
        if p.align in ("center", "right", "justify"):
            ppr.append(el("jc", val="both" if p.align == "justify" else p.align))
        if len(ppr):
            node.append(ppr)
        if not p.text:
            ppr.append(self._look(look, base))
        self.runs(node, p.runs, base)
        self._drop_anchors(node)
        return node

    def runs(self, node, spans: list[Span], base: Look) -> None:
        for s in spans:
            text = BAD_XML.sub("", s.text)
            if not text:
                continue
            where = node
            look = s.look
            if look.link:
                where = etree.SubElement(node, f"{{{W}}}hyperlink")
                if look.link not in self.links:
                    self.links[look.link] = self._part().relate_to(
                        look.link, R + "/hyperlink", is_external=True)
                where.set(f"{{{R}}}id", self.links[look.link])
            if s.field:
                for kind, code in (("begin", ""), ("", f" {s.field} "), ("separate", ""), ("text", text), ("end", "")):
                    run = el("r", self._look(look, base))
                    if kind == "text":
                        run.append(self._text(text))
                    elif kind:
                        run.append(el("fldChar", fldCharType=kind))
                    else:
                        code_node = el("instrText")
                        code_node.text = code
                        run.append(code_node)
                    where.append(run)
                continue
            if look.image:
                where.append(self._sign(look))
                continue
            run = el("r", self._look(look, base))
            for k, part in enumerate(re.split(r"([\t\n])", text)):
                if part == "\t":
                    run.append(el("tab"))
                elif part == "\n":
                    run.append(el("br"))
                elif part or not k:
                    run.append(self._text(part))
            where.append(run)

    @staticmethod
    def _text(text: str):
        node = el("t")
        node.text = text
        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        return node

    @staticmethod
    def _border(side: str, edge: Edge, space: int = 0):
        return el(side, val="single", sz=max(2, min(48, round(edge.width * 8))), space=space, color=rgb(edge.color))

    # ------------------------------------------------------------ immagini e forme
    def _part(self):
        if self.kind == "body":
            return self.part
        section = self.doc.sections[0]
        return (section.header if self.kind == "header" else section.footer).part

    def _image(self, data: bytes) -> str:
        part = self._part()
        try:
            rel, _ = part.get_or_add_image(io.BytesIO(data))
        except Exception:                       # formato che Word non accetta
            rel, _ = part.get_or_add_image(io.BytesIO(pymupdf.Pixmap(data).tobytes("png")))
        return rel

    def _next(self) -> int:
        self.ids += 1
        return self.ids

    def _graphic(self, rel: str, w: float, h: float) -> str:
        n = self._next()
        return (f'<a:graphic xmlns:a="{A}"><a:graphicData uri="{PIC}"><pic:pic xmlns:pic="{PIC}"><pic:nvPicPr>'
                f'<pic:cNvPr id="{n}" name="Immagine {n}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
                f'<a:blip xmlns:r="{R}" r:embed="{rel}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>'
                f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{w:.0f}" cy="{h:.0f}"/></a:xfrm><a:prstGeom prst="rect">'
                f'<a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>')

    def _sign(self, look: Look):
        """Una figurina nella riga, al posto di un simbolo che nessun carattere comune possiede."""
        pix = pymupdf.Pixmap(look.image)
        w, h = pix.width * 72 / 300 * EMU, pix.height * 72 / 300 * EMU
        n = self._next()
        xml = (f'<w:drawing xmlns:w="{W}"><wp:inline xmlns:wp="{WP}" distT="0" distB="0" distL="0" distR="0">'
               f'<wp:extent cx="{w:.0f}" cy="{h:.0f}"/><wp:docPr id="{n}" name="Simbolo {n}" descr="simbolo"/>'
               f'{self._graphic(self._image(look.image), w, h)}</wp:inline></w:drawing>')
        return el("r", el("rPr", el("position", val=-round(2 * look.drop))) if abs(look.drop) > .2 else None,
                  etree.fromstring(xml))

    def picture(self, p: Picture):
        w, h = max(1, p.rect.width) * EMU, max(1, p.rect.height) * EMU
        n = self._next()
        xml = (f'<w:drawing xmlns:w="{W}"><wp:inline xmlns:wp="{WP}" distT="0" distB="0" distL="0" distR="0">'
               f'<wp:extent cx="{w:.0f}" cy="{h:.0f}"/><wp:docPr id="{n}" name="Immagine {n}"/>'
               f'{self._graphic(self._image(p.data), w, h)}</wp:inline></w:drawing>')
        node = el("p", el("pPr", el("spacing", before=tw(p.before), after=0, line=240, lineRule="auto"),
                          el("ind", left=tw(p.left)) if p.left > .7 else None,
                          el("jc", val=p.align) if p.align != "left" else None))
        node.append(el("r", etree.fromstring(xml)))
        self._drop_anchors(node)
        return node

    def _drop_anchors(self, node) -> None:
        """Gli oggetti a posizione fissa della pagina si agganciano al suo primo paragrafo."""
        if self.anchors:
            at = 1 if len(node) and node[0].tag == f"{{{W}}}pPr" else 0
            shapes, self.anchors = self.anchors, []     # prima svuotata: anche le caselle contengono paragrafi
            for n, shape in enumerate(shapes):          # in ordine: chi viene dopo sta sopra
                node.insert(at + n, el("r", etree.fromstring(self._anchor(shape))))

    def _anchor(self, s: Shape) -> str:
        r = s.rect
        thin = s.fill < 0 and s.edge is not None and min(r.width, r.height) < 1.5
        w, h = max(.1, r.width), max(.1, r.height)
        x, y, quarter = r.x0, r.y0, ""
        if s.turn and s.text:                   # testo ruotato: la casella è dritta e poi si gira
            import math
            a = math.radians(s.turn)
            size = s.text.lines[0].size
            long = max(r.width, r.height) if abs(math.sin(2 * a)) < .1 else math.hypot(r.width, r.height)
            w, h = long + 8, 1.5 * size
            quarter = {90: "vert", 270: "vert270"}.get(round(s.turn) % 360, "")
            if quarter:                         # testo in verticale: LibreOffice non gira il testo con la casella
                w, h = h, w
            x, y = (r.x0 + r.x1 - w) / 2, (r.y0 + r.y1 - h) / 2
        n = self._next()
        if s.image:
            graphic = self._graphic(self._image(s.image), w * EMU, h * EMU)
        else:
            fill = f"<a:solidFill><a:srgbClr val=\"{rgb(s.fill)}\"/></a:solidFill>" if s.fill >= 0 else "<a:noFill/>"
            line = "<a:ln><a:noFill/></a:ln>"
            if s.edge:
                line = (f'<a:ln w="{s.edge.width * EMU:.0f}"><a:solidFill><a:srgbClr val="{rgb(s.edge.color)}"/>'
                        "</a:solidFill></a:ln>")
            text, anchor, style = "", "ctr", "line" if thin else "rect"
            geometry = "<a:avLst/>"
            if s.round > 1:
                style = "roundRect"
                geometry = (f'<a:avLst><a:gd name="adj" fmla="val {min(50000, 1e5 * s.round / min(w, h)):.0f}"/>'
                            "</a:avLst>")
            if s.paras:
                anchor, self.exact = "t", True
                inner = "".join(etree.tostring(self.para(p), encoding="unicode") for p in s.paras)
                self.exact = False
                text = f"<wps:txbx><w:txbxContent xmlns:w=\"{W}\">{inner}</w:txbxContent></wps:txbx>"
            elif s.text:
                inner = el("p", el("pPr", el("spacing", before=0, after=0), el("jc", val="center")))
                self.runs(inner, s.text.runs, self.layout.body)
                text = (f'<wps:txbx><w:txbxContent xmlns:w="{W}">{etree.tostring(inner, encoding="unicode")}'
                        "</w:txbxContent></wps:txbx>")
            turn = f' rot="{round(s.turn * 60000) % 21600000}"' if s.turn and not quarter else ""
            way = f' vert="{quarter}"' if quarter else ""
            graphic = (f'<a:graphic xmlns:a="{A}"><a:graphicData uri="{WPS}"><wps:wsp xmlns:wps="{WPS}">'
                       f'<wps:cNvSpPr/><wps:spPr><a:xfrm{turn}><a:off x="0" y="0"/><a:ext cx="{w * EMU:.0f}" '
                       f'cy="{h * EMU:.0f}"/></a:xfrm><a:prstGeom prst="{style}">{geometry}'
                       f'</a:prstGeom>{fill}{line}</wps:spPr>{text}<wps:bodyPr{way} wrap="square" lIns="0" tIns="0" '
                       f'rIns="0" bIns="0" anchor="{anchor}"/></wps:wsp></a:graphicData></a:graphic>')
        wrap = "<wp:wrapNone/>"
        if not s.behind and s.image:
            wrap = '<wp:wrapSquare wrapText="bothSides"/>'
        gap = f"{s.gap * EMU:.0f}"
        drawing = (f'<w:drawing xmlns:w="{W}"><wp:anchor xmlns:wp="{WP}" distT="0" distB="0" distL="{gap}" '
                   f'distR="{gap}" simplePos="0" relativeHeight="{n}" behindDoc="{int(s.behind)}" locked="0" '
                   'layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
                   f'<wp:positionH relativeFrom="page"><wp:posOffset>{x * EMU:.0f}</wp:posOffset></wp:positionH>'
                   f'<wp:positionV relativeFrom="page"><wp:posOffset>{y * EMU:.0f}</wp:posOffset></wp:positionV>'
                   f'<wp:extent cx="{w * EMU:.0f}" cy="{h * EMU:.0f}"/>{wrap}'
                   f'<wp:docPr id="{n}" name="Oggetto {n}"/>{graphic}</wp:anchor></w:drawing>')
        if s.image:
            return drawing
        return (f'<mc:AlternateContent xmlns:mc="{MC}"><mc:Choice xmlns:wps="{WPS}" Requires="wps">{drawing}'
                "</mc:Choice></mc:AlternateContent>")

    # ------------------------------------------------------------ tabelle
    def table(self, t: Table, x0: float, room: float):
        out = []
        if t.before > 1 or self.anchors:
            out.append(self.spacer(max(1, t.before)))
        indent = t.rect.x0 - x0
        node = el("tbl", el("tblPr", el("tblW", w=tw(sum(t.widths)), type="dxa"),
                            el("tblInd", w=tw(indent), type="dxa"), el("tblLayout", type="fixed"),
                            el("tblCellMar", el("left", w=tw(t.pad), type="dxa"),
                               el("right", w=tw(t.pad), type="dxa"))),
                  el("tblGrid", *(el("gridCol", w=tw(w)) for w in t.widths)))
        spots: dict[tuple[int, int], Cell] = {}
        for c in t.cells:
            for r in range(c.row, c.row + c.rows):
                spots[(r, c.col)] = c
        for r, height in enumerate(t.heights):
            # il bordo si aggiunge all'altezza: senza toglierlo una tabella lunga finisce nella pagina dopo
            edge = max((c.edges[s].width for c in t.cells for s in ("top", "bottom")
                        if c.row <= r < c.row + c.rows and s in c.edges), default=0)
            row = el("tr", el("trPr", el("cantSplit"), el("trHeight", val=tw(max(1, height - edge)), hRule="atLeast")))
            for k in range(len(t.widths)):
                c = spots.get((r, k))
                if c is None:
                    continue
                pr = el("tcPr", el("tcW", w=tw(sum(t.widths[c.col:c.col + c.cols])), type="dxa"))
                if c.cols > 1:
                    pr.append(el("gridSpan", val=c.cols))
                if c.rows > 1:
                    pr.append(el("vMerge", val="restart" if r == c.row else None))
                if c.edges:
                    pr.append(el("tcBorders", *(self._border(s, c.edges[s]) for s in ("top", "left", "bottom", "right")
                                                if s in c.edges)))
                if c.fill >= 0:
                    pr.append(el("shd", val="clear", color="auto", fill=rgb(c.fill)))
                if c.middle:
                    pr.append(el("vAlign", val="center"))
                cell = el("tc", pr)
                if r == c.row:
                    inner = c.rect.x0 + t.pad
                    self.fill(cell, c.blocks, inner, c.rect.width - 2 * t.pad)
                if not len(cell) or cell[-1].tag != f"{{{W}}}p":
                    cell.append(self.spacer(1))
                row.append(cell)
            node.append(row)
        out.append(node)
        return out

    def spacer(self, height: float):
        node = el("p", el("pPr", el("spacing", before=0, after=0, line=max(20, tw(height)), lineRule="exact"),
                          el("rPr", el("sz", val=2))))
        self._drop_anchors(node)
        return node

    # ------------------------------------------------------------ zone di testo
    def fill(self, target, blocks: list, x0: float, room: float) -> None:
        for b in blocks:
            if isinstance(b, Para):
                target.append(self.para(b))
            elif isinstance(b, Picture):
                target.append(self.picture(b))
            elif isinstance(b, Table):
                if len(target) and target[-1].tag == f"{{{W}}}tbl" and b.before <= 1:
                    target.append(self.spacer(1))
                target.extend(self.table(b, x0, room))
            elif isinstance(b, Columns):            # dentro una cella non esistono colonne
                for a, z, inner in b.boxes:
                    self.fill(target, inner, a, z - a)

    def put(self, *nodes) -> None:
        for n in nodes:
            self.final.addprevious(n)

    def last(self):
        prev = self.final.getprevious()
        return prev if prev is not None and prev.tag == f"{{{W}}}p" else None

    def _low(self, page) -> float:
        """Margine in basso. Ogni pagina finisce con un'interruzione, quindi lo spazio libero in fondo non si vede ma
        serve: ogni programma calcola le righe a modo suo, e una riga in più aprirebbe un'altra pagina."""
        lay = self.layout
        bottom = lay.margins.get((round(page.width), round(page.height)), (56, 56, 56, 56))[3]
        least = min(12, max(4, bottom - 24))
        if lay.footer:
            lines = [ln for p in walk(lay.footer) for ln in p.lines]
            tall = max(ln.bottom for ln in lines) - min(ln.top for ln in lines) if lines else 12
            least = lay.footer_bottom + 1.25 * tall + 2
        return max(4, min(bottom, max(least, bottom - 60)))

    def _loosen(self, page) -> None:
        """Con i margini stretti l'aria di riserva si prende dagli spazi fra i paragrafi, di pochissimo."""
        bottom = self.layout.margins.get((round(page.width), round(page.height)), (56, 56, 56, 56))[3]
        blocks = [b for b in page.blocks[1:] if not isinstance(b, Columns) and b.before > 2]
        missing = 1.6 * self.layout.body_step - (bottom - self._low(page))
        total = sum(b.before for b in blocks)
        if missing > 0 and total:
            for b in blocks:
                b.before *= max(.85, 1 - missing / total)
            missing -= .15 * total
        lines = [p for p in walk(page.blocks) if len(p.lines) > 1 and p.step > 2]
        tall = sum(p.step * len(p.lines) for p in lines)
        if missing > 0 and tall and not any(isinstance(b, Columns) for b in page.blocks):
            for p in lines:                     # al massimo il 2,5%: su una riga da 14 punti è un terzo di punto
                p.step *= max(.975, 1 - missing / tall)

    def _section(self, page, kind: str, cols: list | None = None):
        """Proprietà di sezione: carta, margini e colonne."""
        lay = self.layout
        left, top, right, _ = lay.margins.get((round(page.width), round(page.height)), (56, 56, 56, 56))
        low = self._low(page)
        node = el("sectPr", el("type", val=kind),
                  el("pgSz", w=tw(page.width), h=tw(page.height),
                     orient="landscape" if page.width > page.height else None),
                  el("pgMar", top=tw(top), right=max(0, tw(right) - 20),
                     bottom=tw(low), left=tw(left),
                     header=tw(lay.header_top), footer=tw(lay.footer_bottom), gutter=0))
        if cols:
            spec = el("cols", num=len(cols), space=360, equalWidth=0)
            for n, (a, b, _) in enumerate(cols):
                gap = cols[n + 1][0] - b if n + 1 < len(cols) else 0
                spec.append(el("col", w=tw(b - a), space=tw(max(0, gap))))
            node.append(spec)
        else:
            node.append(el("cols", space=708))
        from docx.oxml import parse_xml
        return parse_xml(etree.tostring(node))      # come lo vuole python-docx, per aggiungere le intestazioni

    def close(self, section) -> None:
        """Chiude la sezione corrente: le sue proprietà stanno nell'ultimo paragrafo."""
        p = self.last()
        if p is None:
            p = self.spacer(1)
            self.put(p)
        ppr = p.find(f"{{{W}}}pPr")
        if ppr is None:
            ppr = el("pPr")
            p.insert(0, ppr)
        if ppr.find(f"{{{W}}}sectPr") is not None:
            p = self.spacer(1)
            self.put(p)
            ppr = p.find(f"{{{W}}}pPr")
        ppr.append(section)

    def build(self) -> bytes:
        lay = self.layout
        kind, current = "nextPage", None            # sezione aperta: (tipo, pagina, colonne)
        for n, page in enumerate(lay.pages):
            left = lay.margins.get((round(page.width), round(page.height)), (56,))[0]
            self._loosen(page)
            blocks = list(page.blocks)
            self.anchors = list(page.shapes)
            opens = blocks[0] if blocks else None
            joins = isinstance(opens, Para) and opens.continues and not page.shapes and n
            if current is not None:
                last = current[1]
                if (last.width, last.height) != (page.width, page.height) or current[2] or isinstance(opens, Columns):
                    self.close(self._section(last, kind, current[2]))
                    kind, current = "nextPage", (page, page, None)
                elif not joins:
                    if isinstance(opens, Para):
                        opens.before = max(0, opens.before)
                        opens.breaks = True
                    else:
                        self.put(el("p", el("pPr", el("spacing", before=0, after=0, line=20, lineRule="exact")),
                                    el("r", el("br", type="page"))))
            else:
                current = (page, page, None)
            current = (current[0], page, current[2])
            if not blocks:
                self.put(self.spacer(12))
            for k, b in enumerate(blocks):
                if isinstance(b, Columns):
                    if k:
                        self._after(b.before)
                        self.close(self._section(page, kind, current[2]))
                        kind = "continuous"
                    current = (page, page, b.boxes)
                    self._columns(b)
                    if k + 1 < len(blocks):
                        self.close(self._section(page, kind, b.boxes))
                        kind, current = "continuous", (page, page, None)
                elif isinstance(b, Para):
                    if k == 0 and joins and self.last() is not None:
                        self._continue(self.last(), b)
                        continue
                    node = self.para(b)
                    if getattr(b, "breaks", False):
                        ppr = node.find(f"{{{W}}}pPr")
                        at = 1 if len(ppr) and ppr[0].tag == f"{{{W}}}pStyle" else 0
                        ppr.insert(at, el("pageBreakBefore"))
                    self.put(node)
                elif isinstance(b, Picture):
                    self.put(self.picture(b))
                else:
                    prev = self.final.getprevious()
                    if prev is not None and prev.tag == f"{{{W}}}tbl" and b.before <= 1:
                        self.put(self.spacer(1))
                    self.put(*self.table(b, left, page.width))
        if self.last() is None:
            self.put(self.spacer(1))
        page = lay.pages[-1]
        section = self._section(page, kind, current[2] if current else None)
        self.body.replace(self.final, section)
        self.final = section
        self._bands()
        buf = io.BytesIO()
        self.doc.save(buf)
        return buf.getvalue()

    def _after(self, space: float) -> None:
        """Spazio sotto l'ultimo paragrafo, prima di una nuova sezione."""
        p = self.last()
        if p is None:
            self.put(self.spacer(max(1, space)))
            return
        node = p.find(f"{{{W}}}pPr/{{{W}}}spacing")
        if node is not None:
            node.set(f"{{{W}}}after", str(tw(space)))

    def _continue(self, node, p: Para) -> None:
        """Il paragrafo resta uno solo, con l'interruzione di pagina nel punto in cui era."""
        node.append(el("r", el("br", type="page")))
        self.runs(node, p.runs, self.layout.body)

    @staticmethod
    def _hyphen(node, spans: list[Span]) -> None:
        """Una parola spezzata fra due colonne torna intera."""
        texts = node.findall(f".//{{{W}}}t")
        if texts and texts[-1].text and re.search(r"[^\W\d]-$", texts[-1].text):
            texts[-1].text = texts[-1].text[:-1]
            spans[0] = replace(spans[0], text=spans[0].text.lstrip())

    def _columns(self, b: Columns) -> None:
        for n, (a, z, inner) in enumerate(b.boxes):
            if not inner:
                continue
            first = inner[0]
            if n:
                brk = el("r", el("br", type="column"))
                last = self.last()
                if isinstance(first, Para) and first.continues and last is not None:
                    # il paragrafo resta uno solo, con l'interruzione di colonna nel mezzo
                    last.append(brk)
                    spans = list(first.runs)
                    self._hyphen(last, spans)
                    self.runs(last, spans, self.layout.body)
                    inner = inner[1:]
                    first = None
            box = el("body")
            self.fill(box, inner, a, z - a)
            nodes = list(box)
            if n and first is not None and nodes:
                if nodes[0].tag != f"{{{W}}}p":
                    nodes.insert(0, self.spacer(1))
                nodes[0].insert(1 if len(nodes[0]) and nodes[0][0].tag == f"{{{W}}}pPr" else 0, brk)
            self.put(*nodes)

    def _bands(self) -> None:
        """Intestazione e piè di pagina veri, con i numeri che si aggiornano."""
        lay = self.layout
        if not lay.header and not lay.footer:
            return
        for name, blocks in (("header", lay.header), ("footer", lay.footer)):
            if not blocks:
                continue
            self.kind, self.links = name, {}
            self.anchors = [s for s in lay.band_shapes if (s.rect.y0 < lay.pages[0].height / 2) == (name == "header")]
            band = getattr(self.doc.sections[0], name)
            band.is_linked_to_previous = False
            node = band._element
            for old in list(node):
                node.remove(old)
            page = lay.pages[0]
            left = lay.margins.get((round(page.width), round(page.height)), (56,))[0]
            self.fill(node, blocks, left, page.width)
            if not len(node) or node[-1].tag != f"{{{W}}}p":
                node.append(self.spacer(1))
        self.kind = "body"
        first = self.doc.sections[0]._sectPr
        if lay.first_plain:
            first.append(el("titlePg"))
        if lay.start != 1:
            cols = first.find(f"{{{W}}}cols")
            cols.addprevious(el("pgNumType", start=lay.start))


def to_docx(layout: Layout, title: str, lang: str = "") -> bytes:
    return Writer(layout, title, lang or "it-IT").build()
