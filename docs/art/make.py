"""Disegna l'intestazione e le figurine del README. Si rilancia con: python docs/art/make.py"""
# ruff: noqa: E501  (le righe di SVG restano intere, si leggono meglio)
import re
from pathlib import Path

HERE = Path(__file__).parent
ICONS = HERE.parent.parent / "pergamena" / "assets" / "icons"
FONT = "-apple-system, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
LOGO = ('<rect x="6" y="6" width="116" height="116" rx="28" fill="url(#logo)"/>'
        '<path d="M42 26h38a11 11 0 0 1 11 11v54H46a11 11 0 0 1-11-11V33a7 7 0 0 1 7-7z" fill="#fff6e6"/>'
        '<path d="M46 91h52a9 9 0 0 1-9 11H50a11 11 0 0 1-11-11z" fill="#f3d9ae"/>'
        '<path d="M47 43h32M47 55h32M47 67h20" stroke="#a62f1b" stroke-width="5" stroke-linecap="round" fill="none"/>'
        '<path d="M80 62l15-15 8 8-15 15-10 2z" fill="#ffd43b" stroke="#7c2213" stroke-width="3" '
        'stroke-linejoin="round"/>')
# (icona, colore) delle figurine: gli stessi colori delle famiglie di strumenti nel programma
TILES = {"read": ("book-open", "#b23a22"), "annotate": ("highlighter", "#9a6200"), "edit": ("pencil", "#865000"),
         "convert": ("arrow-right-left", "#1d5a9e"), "compress": ("gauge", "#1d5a9e"),
         "sign": ("signature", "#6b3fa0"), "batch": ("files", "#1d6b45"), "access": ("accessibility", "#2f5d66"),
         "windows": ("monitor", "#1d5a9e"), "mac": ("command", "#5e5447"), "linux": ("layers", "#1d6b45"),
         "android": ("grid-2x2", "#1d6b3d"), "ocr": ("scan-text", "#a3341f"), "compare": ("git-compare", "#2f5d66"),
         "language": ("globe", "#6b3fa0"), "shield": ("shield-check", "#2f5d66"),
         "objects": ("mouse-pointer-2", "#865000"), "features": ("layout-grid", "#b23a22"), "look": ("eye", "#9a6200"),
         "install": ("download", "#1d6b45"), "details": ("list-checks", "#1d5a9e"), "limits": ("triangle-alert", "#9a6200"),
         "network": ("globe", "#2f5d66"), "tested": ("circle-check", "#1d6b45"), "develop": ("file-code", "#5e5447"),
         "new": ("wand-sparkles", "#6b3fa0")}
BANNER = {
    "light": dict(a="#fbf3e4", b="#f3dfc4", line="#e4cfae", title="#3b1a10", text="#5e4a3a", chip="#ffffff",
                  chip_text="#6b3a25", page="#fffdf9", ink="#d9c7ab"),
    "dark": dict(a="#2a1d17", b="#1a1411", line="#4a362b", title="#fff1e4", text="#d8c5b4", chip="#3a2a22",
                 chip_text="#ffd0bd", page="#2f2620", ink="#5a483c"),
}


def tile(icon: str, color: str) -> str:
    inner = re.search(r"<svg[^>]*>(.*)</svg>", (ICONS / f"{icon}.svg").read_text(), re.S)[1]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">'
            f'<rect width="48" height="48" rx="12" fill="{color}"/><g transform="translate(12 12)" fill="none" '
            f'stroke="#ffffff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{inner.strip()}</g></svg>')


def sheet(x: int, y: int, turn: float, c: dict) -> str:
    rows = "".join(f'<rect x="14" y="{24 + 16 * k}" width="{w}" height="6" rx="3" fill="{c["ink"]}"/>'
                   for k, w in enumerate((70, 92, 84, 92, 56, 88, 40)))
    return (f'<g transform="translate({x} {y}) rotate({turn})"><rect width="120" height="156" rx="10" fill="{c["page"]}" '
            f'stroke="{c["line"]}" stroke-width="2"/>{rows}</g>')


def divider(c: dict) -> str:
    """Un filo con tre punti al centro, tra una parte e l'altra della pagina."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="24" viewBox="0 0 900 24">'
            f'<path d="M40 12h370M490 12h370" stroke="{c["line"]}" stroke-width="2" stroke-linecap="round"/>'
            f'<circle cx="430" cy="12" r="4" fill="#b4391f"/><circle cx="450" cy="12" r="4" fill="#d99a2b"/>'
            f'<circle cx="470" cy="12" r="4" fill="#1d5a9e"/></svg>\n')


def badge(x: int, y: int, icon: str, color: str) -> str:
    inner = re.search(r"<svg[^>]*>(.*)</svg>", (ICONS / f"{icon}.svg").read_text(), re.S)[1]
    return (f'<g transform="translate({x} {y})"><rect width="48" height="48" rx="14" fill="{color}"/>'
            f'<g transform="translate(12 12)" fill="none" stroke="#ffffff" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round">{inner.strip()}</g></g>')


def banner(c: dict) -> str:
    chips, x = "", 250
    for name in ("Linux", "macOS", "Windows", "Android"):
        w = 26 + 11 * len(name)
        chips += (f'<rect x="{x}" y="212" width="{w}" height="34" rx="17" fill="{c["chip"]}" stroke="{c["line"]}"/>'
                  f'<text x="{x + w / 2}" y="235" text-anchor="middle" font-size="17" font-weight="600" '
                  f'fill="{c["chip_text"]}">{name}</text>')
        x += w + 10
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="320" viewBox="0 0 1280 320" role="img" aria-labelledby="t">
<title id="t">Pergamena: PDF reader and editor for Linux, macOS, Windows and Android</title>
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["a"]}"/><stop offset="1" stop-color="{c["b"]}"/></linearGradient>
<linearGradient id="logo" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#e8683f"/><stop offset="1" stop-color="#a62f1b"/></linearGradient></defs>
<rect x="1" y="1" width="1278" height="318" rx="28" fill="url(#bg)" stroke="{c["line"]}" stroke-width="2"/>
{sheet(960, 96, -9, c)}{sheet(1070, 70, 6, c)}
<g transform="translate(1040 180) rotate(-4)"><rect width="150" height="40" rx="8" fill="#ffd43b" opacity=".55"/></g>
<g transform="translate(1066 92) rotate(6)" fill="none" stroke="#1c6ee8" stroke-width="3"><rect x="14" y="16" width="92" height="38" rx="3" stroke-dasharray="7 6"/><circle cx="106" cy="54" r="7" fill="#ffffff"/></g>
{badge(878, 52, "signature", "#6b3fa0")}{badge(1196, 44, "pencil", "#865000")}{badge(1206, 226, "gauge", "#1d5a9e")}{badge(900, 244, "arrow-right-left", "#1d6b45")}
<g transform="translate(64 72) scale(1.25)">{LOGO}</g>
<g font-family="{FONT}"><text x="250" y="128" font-size="72" font-weight="700" fill="{c["title"]}">Pergamena</text>
<text x="252" y="172" font-size="24" fill="{c["text"]}">PDF reader and editor · Lettore ed editor PDF</text>
{chips}</g></svg>
'''


if __name__ == "__main__":
    for name, (icon, color) in TILES.items():
        (HERE / f"{name}.svg").write_text(tile(icon, color) + "\n")
    for name, colors in BANNER.items():
        (HERE / f"banner-{name}.svg").write_text(banner(colors))
        (HERE / f"divider-{name}.svg").write_text(divider(colors))
