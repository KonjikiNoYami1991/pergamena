"""Disegna l'intestazione e le figurine del README di Android, nello stile di docs/art. Si rilancia con: python android/docs/art/make.py"""
import importlib.util
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("art", HERE.parents[2] / "docs" / "art" / "make.py")
art = importlib.util.module_from_spec(spec)
spec.loader.exec_module(art)

# Le figurine che il README principale non ha: stessi colori delle famiglie di strumenti nell'app.
TILES = {"scan": ("camera", "#a3341f"), "pages": ("layout-grid", "#1d6b45"), "office": ("file-spreadsheet", "#1d5a9e"), "protect": ("lock", "#2f5d66")}


def lines(x: int, y: int, widths, c: dict) -> str:
    return "".join(f'<rect x="{x}" y="{y + 14 * k}" width="{w}" height="6" rx="3" fill="{c["ink"]}"/>' for k, w in enumerate(widths))


def phone(x: int, y: int, c: dict) -> str:
    return (f'<g transform="translate({x} {y})"><rect width="112" height="216" rx="18" fill="{c["page"]}" stroke="{c["line"]}" stroke-width="3"/>'
            f'<rect x="12" y="16" width="88" height="26" rx="6" fill="#b4391f"/>{lines(12, 56, (88, 70, 84, 60, 88, 76, 40), c)}'
            f'<rect x="12" y="166" width="38" height="8" rx="4" fill="#ffd43b"/><rect x="40" y="196" width="32" height="5" rx="2.5" fill="{c["line"]}"/></g>')


def tablet(x: int, y: int, c: dict) -> str:
    return (f'<g transform="translate({x} {y})"><rect width="270" height="186" rx="16" fill="{c["page"]}" stroke="{c["line"]}" stroke-width="3"/>'
            f'<rect x="14" y="14" width="44" height="158" rx="8" fill="{c["ink"]}" opacity=".45"/>'
            f'<rect x="70" y="14" width="88" height="22" rx="5" fill="#b4391f"/>{lines(70, 48, (88, 72, 84, 60, 88, 50), c)}'
            f'<rect x="170" y="14" width="86" height="22" rx="5" fill="#b4391f"/>{lines(170, 48, (86, 64, 80, 86, 52), c)}'
            f'<rect x="170" y="126" width="60" height="8" rx="4" fill="#ffd43b"/></g>')


def banner(c: dict) -> str:
    chips, x = "", 250
    for name in ("Phone · Telefono", "Tablet", "Android 8+"):
        w = 30 + 10 * len(name)
        chips += (f'<rect x="{x}" y="212" width="{w}" height="34" rx="17" fill="{c["chip"]}" stroke="{c["line"]}"/>'
                  f'<text x="{x + w / 2}" y="235" text-anchor="middle" font-size="17" font-weight="600" fill="{c["chip_text"]}">{name}</text>')
        x += w + 10
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="320" viewBox="0 0 1280 320" role="img" aria-labelledby="t">
<title id="t">Pergamena for Android: PDF reader and editor for phones and tablets</title>
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["a"]}"/><stop offset="1" stop-color="{c["b"]}"/></linearGradient>
<linearGradient id="logo" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#e8683f"/><stop offset="1" stop-color="#a62f1b"/></linearGradient></defs>
<rect x="1" y="1" width="1278" height="318" rx="28" fill="url(#bg)" stroke="{c["line"]}" stroke-width="2"/>
{tablet(880, 78, c)}{phone(1120, 62, c)}
<g transform="translate(64 72) scale(1.25)">{art.LOGO}</g>
<g font-family="{art.FONT}"><text x="250" y="118" font-size="62" font-weight="700" fill="{c["title"]}">Pergamena</text>
<text x="252" y="158" font-size="26" font-weight="600" fill="{c["title"]}">for Android · per Android</text>
<text x="252" y="192" font-size="22" fill="{c["text"]}">PDF reader and editor · Lettore ed editor PDF</text>
{chips}</g></svg>
'''


if __name__ == "__main__":
    for name, (icon, color) in TILES.items():
        (HERE / f"{name}.svg").write_text(art.tile(icon, color) + "\n")
    for name, colors in art.BANNER.items():
        (HERE / f"banner-{name}.svg").write_text(banner(colors))
