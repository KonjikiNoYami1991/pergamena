"""Il carattere del computer più vicino a quello di un PDF, quando quello del PDF non ha tutte le lettere.

Tre gradi, dal migliore: la stessa famiglia installata (stesso peso, corsivo e larghezza, o il più vicino), un
gemello con le stesse misure (Liberation per Arial, Carlito per Calibri…), infine il più simile fra i caratteri
comuni, scelto confrontando la larghezza delle lettere già scritte nel documento."""
from __future__ import annotations

import logging
import mmap
import os
import re
import struct
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pymupdf

from . import fonts as kinds
from . import paths

log = logging.getLogger(__name__)
FAMILY, METRIC, SIMILAR = "family", "metric", "similar"

_WEIGHTS = {"thin": 100, "hairline": 100, "extralight": 200, "ultralight": 200, "light": 300, "semilight": 350,
            "demilight": 350, "regular": 400, "roman": 400, "book": 400, "normal": 400, "medium": 500, "md": 500,
            "semibold": 600, "demibold": 600, "demi": 600, "sb": 600, "bold": 700, "bd": 700, "extrabold": 800,
            "ultrabold": 800, "black": 900, "heavy": 900, "blk": 900}
_ITALIC = {"italic", "oblique", "it", "ita", "ital", "obl", "slanted", "kursiv", "inclined"}
_NARROW = {"condensed", "cond", "cn", "narrow", "compressed"}
_NOISE = {"mt", "ps", "psmt", "std", "pro", "bt", "com", "w1g", "lt"}
_PREFIX = {"extra", "ultra", "semi", "demi"}


@dataclass(frozen=True)
class Look:
    key: str                # famiglia senza spazi, in minuscolo, senza le parole di stile
    family: str             # famiglia da mostrare
    weight: int = 400       # 100 sottilissimo … 900 nerissimo
    italic: bool = False
    narrow: bool = False


@dataclass(frozen=True)
class Face:
    look: Look
    path: str
    index: int = 0
    mono: bool = False
    name: str = ""          # come lo si mostra: famiglia e stile
    ps: str = ""            # la famiglia ricavata dal nome PostScript, che è quello scritto nei PDF


@dataclass
class Match:
    font: pymupdf.Font
    level: str              # FAMILY, METRIC o SIMILAR
    name: str               # il carattere usato, da mostrare
    wanted: str             # la famiglia che il documento chiedeva


def words(name: str) -> list[str]:
    return re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name.split("+")[-1])


def parse(name: str, style: str = "") -> Look:
    """Famiglia e stile dal nome di un carattere: «ABCDEF+TimesNewRomanPS-BoldItalicMT», «Inter SemiBold»…"""
    parts = words(name) + words(style)
    family: list[str] = []
    weight, italic, narrow = 400, False, False
    k = 0
    while k < len(parts):
        low = parts[k].lower()
        pair = low + parts[k + 1].lower() if low in _PREFIX and k + 1 < len(parts) else ""
        if pair in _WEIGHTS:
            weight, k = _WEIGHTS[pair], k + 2
            continue
        if not family:                                  # la prima parola è sempre il nome
            family.append(parts[k])
        elif low in _WEIGHTS:
            weight = _WEIGHTS[low] if _WEIGHTS[low] != 400 or weight == 400 else weight
        elif low in _ITALIC:
            italic = True
        elif low in _NARROW:
            narrow = True
        elif low == "bdita":
            weight, italic = 700, True
        elif low not in _NOISE:
            family.append(parts[k])
        k += 1
    shown = " ".join(family)
    return Look(kinds.key(shown), shown, weight, italic, narrow)


# --------------------------------------------------------------- file dei caratteri
def _names(data: bytes, start: int) -> tuple[dict[int, str], bool] | None:
    """Nomi (tabella name) e passo fisso (tabella post) di un carattere che comincia a `start`."""
    try:
        count = struct.unpack_from(">H", data, start + 4)[0]
        tables = {}
        for n in range(count):
            tag, _, offset, length = struct.unpack_from(">4sLLL", data, start + 12 + 16 * n)
            tables[tag] = (offset, length)
        if b"name" not in tables:
            return None
        base = tables[b"name"][0]
        _, records, strings = struct.unpack_from(">HHH", data, base)
        found: dict[int, tuple[int, str]] = {}
        for n in range(records):
            platform, _, language, ident, length, offset = struct.unpack_from(">6H", data, base + 6 + 12 * n)
            if ident not in (1, 2, 4, 6, 16, 17):
                continue
            raw = data[base + strings + offset:base + strings + offset + length]
            if platform == 3:
                text, rank = raw.decode("utf-16-be", "ignore"), 2 + (language == 0x409)
            elif platform == 1:
                text, rank = raw.decode("mac-roman", "ignore"), 1
            else:
                continue
            if text and rank > found.get(ident, (0, ""))[0]:
                found[ident] = (rank, text)
        mono = False
        if b"post" in tables:
            mono = struct.unpack_from(">L", data, tables[b"post"][0] + 12)[0] != 0
        return {k: v[1] for k, v in found.items()}, mono
    except (struct.error, IndexError):
        return None


def _starts(data: bytes) -> list[int]:
    if data[:4] == b"ttcf":
        return list(struct.unpack_from(f">{struct.unpack_from('>L', data, 8)[0]}L", data, 12))
    return [0]


def faces_in(path: Path) -> list[Face]:
    """I caratteri contenuti in un file .ttf, .otf o .ttc. Del file si leggono solo i nomi, non i disegni."""
    out = []
    try:
        with open(path, "rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
            for index, start in enumerate(_starts(data)):
                got = _names(data, start)
                if not got:
                    continue
                names, mono = got
                family = names.get(16) or names.get(1) or ""
                style = names.get(17) or names.get(2) or ""
                if family:
                    out.append(Face(parse(family, style), str(path), index, mono, f"{family} {style}".strip(),
                                    parse(names.get(6, "")).key if names.get(6) else ""))
    except (OSError, ValueError, struct.error):
        return []
    return out


def face_bytes(path: str, index: int) -> bytes:
    """Un solo carattere tolto da una raccolta .ttc, come file a sé: la libreria apre soltanto il primo."""
    data = Path(path).read_bytes()
    if data[:4] != b"ttcf":
        return data
    start = _starts(data)[index]
    count = struct.unpack_from(">H", data, start + 4)[0]
    head = bytearray(data[start:start + 12])
    records, body = bytearray(), bytearray()
    at = 12 + 16 * count
    for n in range(count):
        tag, checksum, offset, length = struct.unpack_from(">4sLLL", data, start + 12 + 16 * n)
        records += struct.pack(">4sLLL", tag, checksum, at + len(body), length)
        body += data[offset:offset + length] + b"\0" * (-length % 4)
    return bytes(head + records + body)


def _folders() -> list[Path]:
    home = Path.home()
    if paths.WINDOWS:
        return [Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts",
                Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local")) / "Microsoft" / "Windows" / "Fonts"]
    if paths.MACOS:
        return [Path("/System/Library/Fonts"), Path("/Library/Fonts"), home / "Library" / "Fonts"]
    return [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), home / ".fonts",
            home / ".local" / "share" / "fonts"]


def _from_fontconfig() -> list[Face] | None:
    """Su Linux l'elenco lo tiene già fontconfig, compresi i caratteri in formati che qui non si leggono."""
    try:
        res = paths.run(["fc-list", "-f", "%{file}|%{index}|%{family[0]}|%{style[0]}|%{spacing}|%{postscriptname}\n"],
                        timeout=15)
    except (OSError, ValueError):
        return None
    if res.returncode:
        return None
    out = []
    for line in res.stdout.decode(errors="replace").splitlines():
        part = line.split("|")
        if len(part) != 6 or not part[0].lower().endswith((".ttf", ".otf", ".ttc", ".pfb")) or not part[2]:
            continue
        index = int(part[1]) if part[1].isdigit() else 0
        out.append(Face(parse(part[2], part[3]), part[0], index & 0xffff, part[4] == "100",
                        f"{part[2]} {part[3]}".strip(), parse(part[5]).key if part[5] else ""))
    return out


@cache
def installed() -> tuple[Face, ...]:
    """Tutti i caratteri di questo computer. Si legge una volta sola."""
    found = None if paths.WINDOWS or paths.MACOS else _from_fontconfig()
    if found is None:
        found = []
        for folder in _folders():
            for root, _, files in os.walk(folder):
                for f in files:
                    if f.lower().endswith((".ttf", ".otf", ".ttc")):
                        found += faces_in(Path(root) / f)
    log.info("caratteri del computer: %d", len(found))
    return tuple(found)


def _by_family() -> dict[str, list[Face]]:
    out: dict[str, list[Face]] = {}
    for face in installed():
        out.setdefault(face.look.key, []).append(face)
    real = set(out)
    for face in installed():                    # «CharterBT» nei PDF è «Bitstream Charter» nell'elenco
        if face.ps and face.ps not in real:
            out.setdefault(face.ps, []).append(face)
    return out


# --------------------------------------------------------------- scelta
# gemelli con le stesse misure: chi li disegna li fa apposta larghi uguali
_TWINS = (("Arial", "Helvetica", "Liberation Sans", "Arimo", "Nimbus Sans", "Albany"),
          ("Times New Roman", "Times", "Liberation Serif", "Tinos", "Nimbus Roman", "Thorndale"),
          ("Courier New", "Courier", "Liberation Mono", "Cousine", "Nimbus Mono PS", "Cumberland"),
          ("Calibri", "Carlito"), ("Cambria", "Caladea"), ("Georgia", "Gelasio"),
          ("Helvetica Neue", "Nimbus Sans", "Liberation Sans", "Arial"),
          ("Palatino", "Palatino Linotype", "Book Antiqua", "P052", "TeX Gyre Pagella"),
          ("Century Schoolbook", "C059", "New Century Schoolbook", "TeX Gyre Schola"),
          ("Bookman", "Bookman Old Style", "URW Bookman", "TeX Gyre Bonum"),
          ("Avant Garde", "ITC Avant Garde Gothic", "URW Gothic", "Century Gothic", "TeX Gyre Adventor"),
          ("Symbol", "Standard Symbols PS"))
_COMMON = {
    "sans": ("Liberation Sans", "Arial", "Helvetica", "Arimo", "Carlito", "Calibri", "DejaVu Sans", "Noto Sans",
             "Segoe UI", "Verdana", "Tahoma", "Inter", "Roboto", "Open Sans", "Trebuchet MS"),
    "serif": ("Liberation Serif", "Times New Roman", "Times", "Tinos", "Caladea", "Cambria", "DejaVu Serif",
              "Noto Serif", "Georgia", "C059", "P052", "Palatino Linotype"),
    "mono": ("Liberation Mono", "Courier New", "Courier", "Cousine", "DejaVu Sans Mono", "Noto Sans Mono",
             "Consolas", "Menlo", "JetBrains Mono"),
}


def _twins(key: str) -> list[str]:
    out = []
    for group in _TWINS:
        keys = [parse(n).key for n in group]
        if key in keys:
            out += [k for k in keys if k != key and k not in out]
    return out


def _nearest(faces: list[Face], want: Look) -> Face:
    """Nella famiglia, lo stile più vicino: prima corsivo e larghezza, poi il peso."""
    return min(faces, key=lambda f: (f.look.italic != want.italic, f.look.narrow != want.narrow,
                                     abs(f.look.weight - want.weight), f.index, len(f.path)))


@cache
def _load(path: str, index: int) -> pymupdf.Font | None:
    try:
        if path.lower().endswith(".ttc"):
            return pymupdf.Font(fontbuffer=face_bytes(path, index))
        return pymupdf.Font(fontfile=path)
    except Exception:       # un file rovinato non deve fermare la scrittura
        log.info("carattere %s non apribile", path, exc_info=True)
        return None


def _draws(font: pymupdf.Font, text: str) -> bool:
    return all(c.isspace() or font.has_glyph(ord(c)) and not font.glyph_bbox(ord(c)).is_empty for c in set(text))


def _distance(font: pymupdf.Font, widths: dict[str, float]) -> float:
    """Quanto le lettere di questo carattere sono larghe diversamente da quelle viste nel documento."""
    total, seen = 0.0, 0
    for c, w in widths.items():
        if len(c) == 1 and not c.isspace() and w > 0 and font.has_glyph(ord(c)):
            total += abs(font.glyph_advance(ord(c)) - w) / w
            seen += 1
    return total / seen if seen else 1.0


def kind(name: str, widths: dict[str, float] | None = None, mono: bool = False, serif: bool | None = None) -> str:
    """«mono», «serif», «sans», oppure «» quando il nome non lo dice e i dati del PDF nemmeno."""
    low = kinds.key(name.split("+")[-1])
    seen = [w for c, w in (widths or {}).items() if len(c) == 1 and c.isalnum()]
    if mono or re.search(r"mono|courier|consol|typewriter|menlo|code", low) or (
            len(seen) > 7 and max(seen) - min(seen) < .02 * max(seen)):
        return "mono"
    if kinds.SANS.search(low):
        return "sans"
    if kinds.SERIF.search(low):
        return "serif"
    return "" if serif is None else "serif" if serif else "sans"


def find(name: str, text: str, *, bold: bool = False, italic: bool = False, widths: dict[str, float] | None = None,
         mono: bool = False, serif: bool | None = None) -> Match | None:
    """Il carattere del computer con cui scrivere `text` al posto di `name`, o None se non ce n'è uno adatto.

    `bold` e `italic` sono ciò che si vede nel documento e valgono quando il nome non dice lo stile.
    `widths`: larghezza delle lettere già scritte nel documento, a corpo 1."""
    want = parse(name)
    if bold and want.weight < 600:
        want = Look(want.key, want.family, 700, want.italic, want.narrow)
    if italic and not want.italic:
        want = Look(want.key, want.family, want.weight, True, want.narrow)
    families = _by_family()
    tried: set[tuple[str, int]] = set()

    def usable(face: Face) -> pymupdf.Font | None:
        if (face.path, face.index) in tried:
            return None
        tried.add((face.path, face.index))
        font = _load(face.path, face.index)
        return font if font is not None and _draws(font, text) else None

    for level, keys in ((FAMILY, [want.key]), (METRIC, _twins(want.key))):
        for key in keys:
            if key in families:
                face = _nearest(families[key], want)
                font = usable(face)
                if font is not None:
                    return Match(font, level, face.name, want.family)
    group = kind(name, widths, mono, serif)
    best: tuple[float, Face, pymupdf.Font] | None = None
    # prima fra i caratteri dello stesso genere; se non ce n'è nessuno, fra gli altri
    for groups in ([group] if group else ["sans", "serif"], [g for g in ("sans", "serif", "mono") if g != group]):
        for order, family in enumerate(n for g in groups for n in _COMMON[g]):
            key = parse(family).key
            if key not in families:
                continue
            face = _nearest(families[key], want)
            font = usable(face)
            if font is None:
                continue
            score = _distance(font, widths) if widths and len(widths) > 4 else order / 100
            if best is None or score < best[0] - 1e-9:
                best = (score, face, font)
        if best is not None:
            break
    if best is not None:
        return Match(best[2], SIMILAR, best[1].name, want.family)
    return None
