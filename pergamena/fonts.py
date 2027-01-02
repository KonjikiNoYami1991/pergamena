"""Caratteri dei documenti convertiti: quelli che il computer non ha si sostituiscono con uno simile, stretto o
allargato quanto basta perché le righe vadano a capo negli stessi punti."""
from __future__ import annotations

import logging
import os
import re
from collections import defaultdict
from functools import cache
from pathlib import Path

import pymupdf

from . import paths

log = logging.getLogger(__name__)
# ci sono sempre: su Windows e Mac di serie, su Linux con sosia dalle stesse misure
COMMON = {"Arial", "Times New Roman", "Courier New", "Calibri", "Cambria", "Symbol"}
# caratteri di MuPDF con le stesse misure: tondo, grassetto, corsivo, grassetto corsivo
BASE = {"Arial": ("helv", "hebo", "heit", "hebi"), "Times New Roman": ("tiro", "tibo", "tiit", "tibi"),
        "Courier New": ("cour", "cobo", "coit", "cobi")}


SERIF = re.compile(r"(?<!sans)serif|georgia|garamond|times|palat|bookman|charter|minion|constantia|baskerville|didot|"
                   r"playfair|merriweather|century(?!gothic)|roman|caslon|bodoni|libertin|gentium|lora|slab|cambria|"
                   r"caladea|antiqua|perpetua|rockwell|sitka|crimson|cormorant|spectral|bitter|charter|utopia|"
                   r"literata|vollkorn|cardo|tinos|gelasio|schoolbook|c059|p052|sabon|plantin|bembo|goudy|elzevir")
SANS = re.compile(r"sans|gothic|verdana|tahoma|segoe|trebuchet|roboto|lato|inter|aptos|montserrat|poppins|nunito|"
                  r"raleway|futura|gill|frutiger|univers|myriad|ubuntu|oswald|din|type3|helvet|arial|arimo|calibri|"
                  r"carlito|candara|corbel|optima|avenir|akzidenz|franklin|gotham|proxima|barlow|titillium|cabin|"
                  r"dosis|quicksand|karla|manrope|mulish|rubik|archivo|bahnschrift|lucida|meiryo|albany|swiss|"
                  r"grotesk|grotesque|interstate|eurostile|avantgarde|kalinga|leelawadee|ebrima|nirmala")


def _model(family: str, serif: bool) -> str:
    """Il più simile fra i caratteri che ci sono ovunque."""
    name = key(family)
    if re.search(r"mono|code|courier|console|consolas|typewriter", name):
        return "Courier New"
    if SANS.search(name):
        return "Arial"
    return "Times New Roman" if serif or SERIF.search(name) else "Arial"


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@cache
def installed() -> frozenset[str]:
    """Nomi, senza spazi e in minuscolo, dei caratteri di questo computer."""
    names: set[str] = set()
    try:
        if paths.WINDOWS:
            import winreg
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as fonts:
                        for n in range(winreg.QueryInfoKey(fonts)[1]):
                            names.update(winreg.EnumValue(fonts, n)[0].split(" (")[0].split(" & "))
                except OSError:
                    continue
        elif paths.MACOS:
            for folder in ("/System/Library/Fonts", "/Library/Fonts", Path.home() / "Library" / "Fonts"):
                for _, _, files in os.walk(folder):
                    names.update(os.path.splitext(f)[0] for f in files)
        else:
            for line in paths.run(["fc-list", ":", "family"]).stdout.decode(errors="replace").splitlines():
                names.update(line.split(","))
    except (OSError, ValueError) as exc:
        log.info("elenco dei caratteri non disponibile: %s", exc)
    return frozenset(filter(None, map(key, names)))


def present(family: str) -> bool:
    wanted = key(family)
    return family in COMMON or any(n == wanted or n.startswith(wanted) and re.fullmatch(
        r"(regular|bold|italic|light|medium|semibold|black|thin|variable|roman|oblique|book|vf|[0-9]|opsz|wght)+",
        n[len(wanted):]) for n in installed())


def substitutes(doc: pymupdf.Document, name) -> dict[tuple[str, bool, bool], tuple[str, int]]:
    """Per ogni (famiglia, grassetto, corsivo) che manca: il sostituto e la larghezza in percentuale.

    `name` ricava la famiglia dal nome interno del PDF."""
    real: dict = defaultdict(float)
    text: dict = defaultdict(lambda: defaultdict(int))
    serif: dict = defaultdict(int)
    pace: dict = defaultdict(list)              # larghezza media delle lettere, pezzo per pezzo
    missing: dict[str, bool] = {}
    for n, page in enumerate(doc):
        if n >= 40 and len(missing) == 0:
            break
        for block in page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
            for line in block.get("lines", ()):
                for s in line["spans"]:
                    family = name(s["font"])
                    if missing.setdefault(family, not present(family)) and s["text"].strip():
                        size = max(1, len(s["text"]))
                        flags = s["flags"]
                        serif[family] += size if flags & 4 else -size
                        look = family, bool(flags & 16), bool(flags & 2)
                        if line["dir"][0] > .999 and s["size"] > 1:
                            wide = (s["bbox"][2] - s["bbox"][0]) / s["size"]
                            real[look] += wide
                            if size > 2:
                                pace[family].append(wide / size)
                            for c in s["text"]:
                                text[look][c] += 1
                        else:
                            real[look] += 0
    out = {}
    for look in real:
        family, bold, italic = look
        best = 0
        new = _model(family, serif[family] > 0)
        steps = sorted(pace[family])
        if len(steps) > 9 and steps[-1 - len(steps) // 10] - steps[len(steps) // 10] < .03 * steps[len(steps) // 2]:
            new = "Courier New"                 # lettere tutte larghe uguali
        font = pymupdf.Font(BASE[new][bold + 2 * italic])
        width = sum(font.glyph_advance(ord(c)) * k for c, k in text[look].items())
        if width:
            best = round(100 * real[look] / width)
        out[look] = new, min(125, max(80, best or 100))
    if out:
        log.info("caratteri sostituiti: %s", out)
    return out


def width(text: str, family: str, bold: bool, italic: bool) -> float:
    """Larghezza di un testo a corpo 1 nei caratteri con misure note, 0 se non si sa."""
    if family not in BASE:
        return 0
    font = pymupdf.Font(BASE[family][bold + 2 * italic])
    return sum(font.glyph_advance(ord(c)) for c in text)
