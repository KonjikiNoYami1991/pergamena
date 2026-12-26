"""Converte le icone Lucide del desktop in VectorDrawable. Uso: python android/tools/icone.py"""
import pathlib
import re
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "pergamena" / "assets" / "icons"
OUT = ROOT / "android" / "app" / "src" / "main" / "res" / "drawable"
SKIP = re.compile(r"-(dark|light)$")


def shape(e) -> str:
    def n(key, default=0.0):
        return float(e.get(key, default))

    tag = e.tag.split("}")[-1]
    if tag == "path":
        return e.get("d")
    if tag == "line":
        return f"M{n('x1'):g} {n('y1'):g}L{n('x2'):g} {n('y2'):g}"
    if tag in ("circle", "ellipse"):
        rx, ry = n("rx", e.get("r", 0)), n("ry", e.get("r", 0))
        x, y = n("cx"), n("cy")
        return f"M{x - rx:g} {y:g}a{rx:g} {ry:g} 0 1 0 {2 * rx:g} 0a{rx:g} {ry:g} 0 1 0 {-2 * rx:g} 0Z"
    if tag == "rect":
        x, y, w, h = n("x"), n("y"), n("width"), n("height")
        r = n("rx", e.get("ry", 0))
        if not r:
            return f"M{x:g} {y:g}h{w:g}v{h:g}h{-w:g}Z"
        a = f"a{r:g} {r:g} 0 0 1 "
        return (f"M{x + r:g} {y:g}h{w - 2 * r:g}{a}{r:g} {r:g}v{h - 2 * r:g}{a}{-r:g} {r:g}"
                f"h{2 * r - w:g}{a}{-r:g} {-r:g}v{2 * r - h:g}{a}{r:g} {-r:g}Z")
    if tag in ("polyline", "polygon"):
        p = re.findall(r"-?[\d.]+", e.get("points"))
        d = "M" + "L".join(f"{a} {b}" for a, b in zip(p[::2], p[1::2], strict=True))
        return d + ("Z" if tag == "polygon" else "")
    raise ValueError(tag)


for svg in sorted(SRC.glob("*.svg")):
    if SKIP.search(svg.stem):
        continue
    out = ['<!-- Lucide, licenza ISC. Generata da android/tools/icone.py -->',
           '<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="24dp" '
           'android:height="24dp" android:viewportWidth="24" android:viewportHeight="24">']
    for e in ET.parse(svg).getroot():
        fill = 'android:fillColor="#FFFFFFFF" ' if e.get("fill") == "currentColor" else ""
        out.append(f'    <path android:pathData="{shape(e)}" {fill}android:strokeColor="#FFFFFFFF" '
                   'android:strokeWidth="2" android:strokeLineCap="round" android:strokeLineJoin="round"/>')
    (OUT / f"ic_{svg.stem.replace('-', '_')}.xml").write_text("\n".join([*out, "</vector>", ""]), encoding="utf-8")
