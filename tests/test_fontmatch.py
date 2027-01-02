"""Il carattere con cui si scrivono le lettere che quello del documento non ha."""
import struct
from pathlib import Path

import pymupdf
import pytest

from pergamena import edit_ops, fontmatch, reflow
from pergamena.engine import PdfDoc
from pergamena.fontmatch import Face, parse

ASSETS = Path(fontmatch.__file__).parent / "assets"


@pytest.mark.parametrize("name, key, weight, italic, narrow", [
    ("ABCDEF+TimesNewRomanPS-BoldItalicMT", "timesnew", 700, True, False),
    ("Times New Roman", "timesnew", 400, False, False),
    ("Arial,Bold", "arial", 700, False, False),
    ("ArialMT", "arial", 400, False, False),
    ("Inter SemiBold", "inter", 600, False, False),
    ("HelveticaNeueLTStd-MdCn", "helveticaneue", 500, False, True),
    ("NimbusSansNarrow-Regular", "nimbussans", 400, False, True),
    ("JetBrains Mono Italic", "jetbrainsmono", 400, True, False),
    ("SegoeUI-Semilight", "segoeui", 350, False, False),
    ("C059-BdIta", "c059", 700, True, False),
    ("Calibri-Light", "calibri", 300, False, False),
])
def test_family_and_style_from_a_font_name(name, key, weight, italic, narrow):
    look = parse(name)
    assert (look.key, look.weight, look.italic, look.narrow) == (key, weight, italic, narrow)


def test_family_to_show():
    assert edit_ops.family_shown("ABCDEF+TimesNewRomanPS-BoldMT") == "Times New Roman"
    assert edit_ops.family_shown("JetBrains Mono Italic") == "JetBrains Mono"
    assert edit_ops.family_shown("Calibri,Bold") == "Calibri"


def collection(files: list[Path]) -> bytes:
    """Una raccolta .ttc fatta con più caratteri, come quelle di Windows e macOS."""
    fonts = [f.read_bytes() for f in files]
    head = 12 + 4 * len(fonts)
    out, starts = bytearray(), []
    for data in fonts:
        count = struct.unpack_from(">H", data, 4)[0]
        start = head + len(out)
        starts.append(start)
        block = bytearray(data[:12 + 16 * count])
        body_at = start + len(block)
        body = bytearray()
        for n in range(count):
            tag, checksum, offset, length = struct.unpack_from(">4sLLL", data, 12 + 16 * n)
            struct.pack_into(">4sLLL", block, 12 + 16 * n, tag, checksum, body_at + len(body), length)
            body += data[offset:offset + length] + b"\0" * (-length % 4)
        out += block + body
    return b"ttcf" + struct.pack(">HHL", 2, 0, len(fonts)) + struct.pack(f">{len(fonts)}L", *starts) + bytes(out)


def test_reads_font_files_and_collections(tmp_path):
    single = fontmatch.faces_in(ASSETS / "Caveat.ttf")
    assert [f.look.key for f in single] == ["caveat"] and not single[0].mono
    both = tmp_path / "due.ttc"
    both.write_bytes(collection([ASSETS / "Caveat.ttf", ASSETS / "GreatVibes.ttf"]))
    faces = fontmatch.faces_in(both)
    assert [(f.look.key, f.index) for f in faces] == [("caveat", 0), ("greatvibes", 1)]
    second = pymupdf.Font(fontbuffer=fontmatch.face_bytes(str(both), 1))       # la libreria aprirebbe solo il primo
    assert "Vibes" in second.name and second.has_glyph(ord("k"))
    assert fontmatch.faces_in(tmp_path / "manca.ttf") == []
    (tmp_path / "rotto.ttf").write_bytes(b"\0\1\0\0rotto")
    assert fontmatch.faces_in(tmp_path / "rotto.ttf") == []


def pretend(monkeypatch, *faces):
    """Fa credere che sul computer ci siano solo questi caratteri: (famiglia, stile, file)."""
    found = tuple(Face(parse(family, style), str(ASSETS / file), 0, False, f"{family} {style}".strip())
                  for family, style, file in faces)
    monkeypatch.setattr(fontmatch, "installed", lambda: found)


def test_same_family_then_twin_then_similar(monkeypatch):
    pretend(monkeypatch, ("Calibri", "Regular", "Inter.ttf"), ("Calibri", "Bold", "Caveat.ttf"),
            ("Calibri", "Bold Italic", "GreatVibes.ttf"), ("Carlito", "Regular", "AtkinsonHyperlegibleNext.ttf"),
            ("Liberation Sans", "Regular", "Inter.ttf"), ("Liberation Serif", "Regular", "Caveat.ttf"))
    same = fontmatch.find("ABCDEF+Calibri-Bold", "kwyz")
    assert (same.level, same.name, same.wanted) == (fontmatch.FAMILY, "Calibri Bold", "Calibri")
    assert fontmatch.find("Calibri", "kwyz", bold=True, italic=True).name == "Calibri Bold Italic"   # dallo stile visto
    assert fontmatch.find("Calibri-Light", "kwyz").name == "Calibri Regular"                 # il peso più vicino
    pretend(monkeypatch, ("Carlito", "Regular", "AtkinsonHyperlegibleNext.ttf"),
            ("Liberation Sans", "Regular", "Inter.ttf"), ("Liberation Serif", "Regular", "Caveat.ttf"))
    twin = fontmatch.find("Calibri", "kwyz")
    assert (twin.level, twin.name) == (fontmatch.METRIC, "Carlito Regular")
    assert fontmatch.find("ArialMT", "kwyz").name == "Liberation Sans Regular"
    assert fontmatch.find("TimesNewRomanPSMT", "kwyz").name == "Liberation Serif Regular"
    other = fontmatch.find("Frutiger-Light", "kwyz")
    assert (other.level, other.name) == (fontmatch.SIMILAR, "Liberation Sans Regular")
    assert fontmatch.find("Garamond", "kwyz").name == "Liberation Serif Regular"
    assert fontmatch.find("Frutiger", "\u4e2d") is None                    # nessuno ha quella lettera
    pretend(monkeypatch)
    assert fontmatch.find("Calibri", "kwyz") is None


def test_similar_font_is_the_one_with_the_closest_letter_widths(monkeypatch):
    pretend(monkeypatch, ("Liberation Sans", "Regular", "Caveat.ttf"), ("Liberation Serif", "Regular", "Inter.ttf"))
    inter = pymupdf.Font(fontfile=str(ASSETS / "Inter.ttf"))
    widths = {c: inter.glyph_advance(ord(c)) for c in "Relazione annuale"}
    assert fontmatch.find("Sconosciuto", "kwyz", widths=widths).name == "Liberation Serif Regular"
    assert fontmatch.kind("Qualcosa", {c: .6 for c in "abcdefghij"}) == "mono"
    assert fontmatch.kind("Minion Pro") == "serif" and fontmatch.kind("Frutiger") == "sans"
    assert fontmatch.kind("Qualcosa") == ""


def document(tmp_path, font: Path, text: str = "Relazione annuale") -> PdfDoc:
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=120)
    page.insert_font(fontname="F0", fontfile=str(font))
    page.insert_text((20, 40), text, fontname="F0", fontsize=18)
    doc.subset_fonts()
    path = tmp_path / "scritta.pdf"
    doc.save(path, garbage=3)
    doc.close()
    return PdfDoc.open(str(path))


def test_new_letters_say_which_font_they_get(tmp_path, monkeypatch):
    pdf = document(tmp_path, ASSETS / "Caveat.ttf")
    block = reflow.blocks(pdf, 0)[0]
    pieces = [reflow.Piece("Relazione annuale e rendiconto", block.pieces[0].style)]
    pretend(monkeypatch, ("Caveat", "Regular", "Caveat.ttf"))
    before = reflow.font_preview(pdf, 0, pieces)
    assert before["match"] == fontmatch.FAMILY and "d" in before["missing"].split() and "R" not in before["missing"]
    assert "stesso carattere" in reflow.font_note(before)
    pretend(monkeypatch, ("Liberation Sans", "Regular", "Inter.ttf"))
    before = reflow.font_preview(pdf, 0, pieces)
    assert before["match"] == fontmatch.SIMILAR and before["wanted"] == "Caveat"
    assert "Caveat non c'è" in reflow.font_note(before) and "Liberation Sans Regular" in reflow.font_note(before)
    report = reflow.rewrite(pdf, block, pieces)
    assert report["match"] == fontmatch.SIMILAR and report["font"] == "Liberation Sans Regular"
    assert "rendiconto" in pdf.page(0).get_text()
    same = [reflow.Piece("Relazione e un leone", block.pieces[0].style)]         # solo lettere già presenti
    assert reflow.font_preview(document(tmp_path, ASSETS / "Caveat.ttf"), 0, same)["font"] == ""
    assert reflow.font_note({"font": ""}) == ""


def test_letters_kept_empty_in_a_partial_opentype_font_are_not_used(tmp_path, monkeypatch):
    found = next((f for f in fontmatch._from_fontconfig() or () if f.path.lower().endswith(".otf")
                  and f.look.weight == 400 and not f.look.italic
                  and (font := fontmatch._load(f.path, 0)) is not None and fontmatch._draws(font, "Relzdkw")), None)
    if found is None:
        pytest.skip("nessun carattere OpenType su questa macchina")
    pdf = document(tmp_path, Path(found.path))
    block = reflow.blocks(pdf, 0)[0]
    style = block.pieces[0].style
    assert edit_ops._embedded_font(pdf, 0, style, "Relazione") is not None
    assert edit_ops._embedded_font(pdf, 0, style, "kwd") is None        # ci sono, ma vuote
    reflow.rewrite(pdf, block, [reflow.Piece("Relazione annuale kwd", style)])
    page = pdf.page(0)
    words = {w[4]: pymupdf.Rect(w[:4]) for w in page.get_text("words")}
    pix = page.get_pixmap(clip=words["kwd"], colorspace=pymupdf.csGRAY)
    assert min(pix.samples) < 128                                       # le lettere nuove si vedono


def test_fonts_are_listed_from_folders_where_there_is_no_fontconfig(tmp_path, monkeypatch):
    """Windows e macOS: si leggono i file delle cartelle dei caratteri, raccolte comprese."""
    from pergamena import paths
    (tmp_path / "sotto").mkdir()
    (tmp_path / "sotto" / "due.ttc").write_bytes(collection([ASSETS / "Caveat.ttf", ASSETS / "GreatVibes.ttf"]))
    (tmp_path / "Inter.ttf").write_bytes((ASSETS / "Inter.ttf").read_bytes())
    (tmp_path / "leggimi.txt").write_text("non è un carattere")
    monkeypatch.setattr(paths, "WINDOWS", True)
    monkeypatch.setattr(fontmatch, "_folders", lambda: [tmp_path, tmp_path / "manca"])
    fontmatch.installed.cache_clear()
    try:
        assert sorted(f.look.key for f in fontmatch.installed()) == ["caveat", "greatvibes", "inter"]
        got = fontmatch.find("GreatVibes-Regular", "kwyz")
        assert (got.level, got.name) == (fontmatch.FAMILY, "Great Vibes Regular") and got.font.has_glyph(ord("k"))
    finally:
        fontmatch.installed.cache_clear()
