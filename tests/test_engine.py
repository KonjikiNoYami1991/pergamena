import os
import shutil
import stat
import sys
import subprocess
from pathlib import Path

import pymupdf
import pytest

from pergamena import edit_ops, ocr, reflow, signing, verifica
from pergamena.engine import PasswordNeeded, PdfDoc, PdfError, group_lines, merge_files, parse_ranges
from tests.conftest import build_pdf, envelope

RED = (1, 0, 0)


def text(pdf, i=0):
    return pdf.page(i).get_text()


def reopen(pdf, tmp_path, name="out.pdf"):
    path = str(tmp_path / name)
    pdf.save(path)
    return PdfDoc.open(path)


def dark(img, x, y):
    c = img.pixelColor(int(x), int(y))
    return c.lightness() < 100


# --- apertura, salvataggio, annulla

def test_ranges():
    assert parse_ranges("1-3, 5; 8-", 9) == [0, 1, 2, 4, 7, 8]
    assert parse_ranges("", 4) == parse_ranges(" , ", 4) == [0, 1, 2, 3]      # niente indicato: tutte
    for bad in ("0", "4-2", "x", "10", "-"):
        with pytest.raises(PdfError):
            parse_ranges(bad, 9)


def test_bad_files(tmp_path):
    empty, junk = tmp_path / "a.pdf", tmp_path / "b.pdf"
    empty.write_bytes(b"")
    junk.write_bytes(b"non sono un pdf" * 50)
    for p in (empty, junk, tmp_path / "manca.pdf"):
        with pytest.raises(PdfError):
            PdfDoc.open(str(p))


def test_undo_redo_and_failed_edit(sample):
    pdf = PdfDoc.open(sample)
    pdf.add_note(0, (100, 100), "ciao", RED)
    assert pdf.modified and len(pdf.annots(0)) == 1
    pdf.undo()
    assert not pdf.annots(0) and not pdf.modified
    pdf.redo()
    assert pdf.annots(0)[0].text == "ciao"
    with pytest.raises(ZeroDivisionError), pdf.edit("x", {0}):
        pdf.doc.delete_page(1)
        raise ZeroDivisionError
    assert pdf.count == 3 and pdf.undo_label() == "Aggiungi nota"


@pytest.mark.skipif(sys.platform == "win32", reason="permessi e collegamenti Unix")
def test_save_keeps_mode_and_symlink(sample, tmp_path):
    os.chmod(sample, 0o640)
    link = tmp_path / "link.pdf"
    link.symlink_to(sample)
    pdf = PdfDoc.open(str(link))
    pdf.rotate([0], 90)
    pdf.save()
    assert link.is_symlink() and stat.S_IMODE(os.stat(sample).st_mode) == 0o640
    assert PdfDoc.open(sample).page(0).rotation == 90
    pdf.rotate([0], 90)          # un secondo salvataggio deve funzionare
    pdf.save()
    assert PdfDoc.open(sample).page(0).rotation == 180


def test_open_image(tmp_path):
    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 50, 50), False)
    pix.clear_with(80)
    pix.save(tmp_path / "foto.png")
    pdf = PdfDoc.open(str(tmp_path / "foto.png"))
    assert pdf.count == 1 and pdf.path is None and pdf.title == "foto.pdf"


# --- protezione

def test_password_roundtrip(sample, tmp_path):
    pdf = PdfDoc.open(sample)
    pdf.protect("utente", "capo", int(pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_ACCESSIBILITY))
    out = str(tmp_path / "chiuso.pdf")
    pdf.save(out)
    with pytest.raises(PasswordNeeded):
        PdfDoc.open(out)
    user = PdfDoc.open(out, "utente")
    with pytest.raises(PdfError):
        user.rotate([0], 90)
    owner = PdfDoc.open(out, "capo")
    owner.rotate([0], 90)
    owner.undo()
    owner.rotate([1], 90)
    owner.save()                  # salvare NON deve togliere la protezione
    with pytest.raises(PasswordNeeded):
        PdfDoc.open(out)
    owner = PdfDoc.open(out, "capo")
    owner.unprotect()
    owner.save()
    assert PdfDoc.open(out).count == 3


# --- pagine

def test_pages(sample, tmp_path):
    pdf = PdfDoc.open(sample)
    pdf.add_bookmark("Terza", 2)
    pdf.move_pages([2], 0)
    assert "numero 3" in text(pdf) and pdf.toc() == [(1, "Terza", 0)]
    pdf.move_pages([0, 1], 3)
    assert ["numero 2" in text(pdf, 0), "numero 3" in text(pdf, 1), "numero 1" in text(pdf, 2)] == [True] * 3
    pdf.duplicate_pages([0])
    assert "numero 2" in text(pdf, 1) and pdf.count == 4
    pdf.insert_blank(1, 0)
    assert not text(pdf, 1).strip()
    pdf.delete_pages([1, 2])
    assert pdf.count == 3
    with pytest.raises(PdfError):
        pdf.delete_pages([0, 1, 2])
    assert pdf.insert_files([sample], pdf.count) == 3 and pdf.count == 6
    parts = pdf.split(str(tmp_path), pdf.parts_every(4))
    assert [PdfDoc.open(p).count for p in parts] == [4, 2]
    merged = PdfDoc.from_bytes(merge_files([sample, parts[1]]), "x")
    assert merged.count == 5 and [t[1] for t in merged.toc()][0] == "campione"


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_crop_and_stamps(tmp_path, rotation):
    pdf = PdfDoc.open(build_pdf(tmp_path / "r.pdf", 1, rotation))
    w, h = pdf.size(0)
    pdf.crop([0], (20, 40, 10, 0))
    assert pdf.size(0) == pytest.approx((w - 30, h - 40), abs=1)
    pdf.undo()
    pdf.stamp_pages([0], "{n} / {tot}", watermark=False, size=11, color=(0, 0, 0))
    r = pdf.to_display(0, pdf.page(0).search_for("1 / 1")[0])
    assert abs((r.x0 + r.x1) / 2 - w / 2) < 3 and r.y1 > h - 40
    pdf.stamp_pages([0], "BOZZA", watermark=True, size=60, color=RED, opacity=.3)
    r = pdf.to_display(0, pdf.page(0).search_for("BOZZA")[0])
    assert abs((r.x0 + r.x1) / 2 - w / 2) < 30 and abs((r.y0 + r.y1) / 2 - h / 2) < 30


# --- annotazioni

@pytest.mark.parametrize("rotation", [0, 90])
def test_annotations(tmp_path, rotation):
    pdf = PdfDoc.open(build_pdf(tmp_path / "a.pdf", 1, rotation))
    chars = [c for c in pdf.chars(0) if c.line == 1]
    for kind in ("highlight", "underline", "strikeout", "squiggly"):
        pdf.add_markup(0, kind, pdf.line_rects(chars), (1, .8, 0))
    for kind in ("line", "arrow", "rect", "circle"):
        pdf.add_shape(0, kind, (60, 300), (160, 340), RED)
    pdf.add_ink(0, [[(60, 400), (90, 420), (140, 400)]], RED)
    pdf.add_freetext(0, (200, 300, 330, 330), "Casella è qui", RED)
    stamp = pdf.add_stamp(0, (200, 350, 330, 390), "APPROVATO", (0, .5, .2))
    pdf.set_annot_rect(0, stamp, (210, 360, 340, 400))
    pdf.set_annot_color(0, stamp, RED)
    note = pdf.add_note(0, (300, 100), "nota", (1, .8, 0))
    pdf.set_annot_text(0, note, "nota cambiata")
    again = reopen(pdf, tmp_path)
    kinds = sorted(a.kind for a in again.annots(0))
    assert kinds == sorted(["Highlight", "Underline", "StrikeOut", "Squiggly", "Line", "Line", "Square",
                            "Circle", "Ink", "FreeText", "FreeText", "Text"])
    assert "nota cambiata" in [a.text for a in again.annots(0)]
    # l'evidenziazione cade davvero sulla riga, anche a pagina ruotata
    r = again.to_display(0, pdf.line_rects(chars)[0])
    img = again.render(0, 2)
    c = img.pixelColor(int(r.x0 * 2 + 2), int((r.y0 + 1) * 2))
    assert c.blue() < 120 < c.red()
    again.flatten()
    assert not again.annots(0) and "APPROVATO" in text(again)


# --- oscuramento

def test_redaction_removes_data(sample, tmp_path):
    pdf = PdfDoc.open(sample)
    pdf.add_note(0, (150, 105), "ripete SEGRETO123", RED)
    for i in range(pdf.count):
        for hit in pdf.search(i, "SEGRETO123"):
            pdf.add_redaction(i, [q.rect for q in hit.quads])
    assert pdf.redaction_count() == 3 and "SEGRETO123" in text(pdf)
    assert pdf.apply_redactions() == 3
    out = tmp_path / "oscurato.pdf"
    pdf.save(str(out))
    doc = pymupdf.open(out)
    everything = out.read_bytes() + b"".join(
        doc.xref_object(x).encode() + (doc.xref_stream(x) or b"") for x in range(1, doc.xref_length()))
    assert b"SEGRETO123" not in everything
    assert b"SEGRETO123".hex().encode() not in everything.lower()
    for page in doc:
        t = page.get_text()
        assert "SEGRETO" not in t and "Prima riga con Codice" in t and "Seconda riga vicina" in t
    assert pdf.undo_label() == ""         # niente ritorno ai dati rimossi


# --- moduli

def test_forms(sample, tmp_path):
    pdf = PdfDoc.open(sample)
    pdf.add_field(0, "text", (50, 300, 200, 320), "nome")
    pdf.add_field(0, "check", (50, 330, 64, 344), "ok")
    pdf.add_field(0, "combo", (50, 350, 200, 370), "scelta", ["uno", "due"])
    pdf.add_field(1, "text", (50, 300, 200, 320), "nome")
    w = {x.field_name: x for x in pdf.widgets(0)}
    pdf.set_field(0, w["nome"].xref, "Città è bella")
    pdf.set_field(0, {x.field_name: x for x in pdf.widgets(0)}["ok"].xref, True)
    pdf.set_field(0, {x.field_name: x for x in pdf.widgets(0)}["scelta"].xref, "due")
    again = reopen(pdf, tmp_path)
    vals = {x.field_name: x.field_value for x in again.widgets(0)}
    assert vals["nome"] == "Città è bella" and vals["scelta"] == "due" and vals["ok"] not in ("Off", False, "")
    assert [x.field_name for x in again.widgets(1)] == ["nome_2"]


def test_form_calculations(sample, tmp_path):
    from pergamena.engine import plain_number
    pdf = PdfDoc.open(sample)
    for k, name in enumerate(("prezzo", "quantità", "spese", "totale", "con spese")):
        pdf.add_field(0, "text", (50, 300 + 30 * k, 200, 320 + 30 * k), name)

    def xref(name):
        return next(x.xref for x in pdf.widgets(0) if x.field_name == name)

    def values():
        return {x.field_name: x.field_value for x in pdf.widgets(0)}
    pdf.set_calculation(0, xref("totale"), "PRD", ["prezzo", "quantità"], 2)
    pdf.set_calculation(0, xref("con spese"), "SUM", ["totale", "spese"], 1)
    assert pdf.calculation(xref("totale")) == ("PRD", ["prezzo", "quantità"], 2)
    assert pdf.calculation(xref("prezzo")) is None
    # i numeri scritti all'italiana si contano lo stesso, e i calcoli vanno in catena
    pdf.set_field(0, xref("prezzo"), "1.234,5")
    pdf.set_field(0, xref("quantità"), "4")
    pdf.set_field(0, xref("spese"), "0,25")
    assert float(values()["totale"]) == 4938 and float(values()["con spese"]) == 4938.25
    again = reopen(pdf, tmp_path)
    shown = again.doc[0].get_text()
    assert "4938,00" in shown and "4938,2" in shown and "1234,5" in shown and "0,25" in shown, shown
    assert again.typed(next(x for x in again.widgets(0) if x.field_name == "prezzo")) == "1234,5"
    result = next(x for x in again.widgets(0) if x.field_name == "totale")
    assert result.field_flags & pymupdf.PDF_FIELD_IS_READ_ONLY and again.calculation(result.xref)[0] == "PRD"
    # tolto il calcolo il campo torna libero
    pdf.set_calculation(0, xref("totale"), None, [])
    assert pdf.calculation(xref("totale")) is None and not pdf.has_script(xref("totale"))
    assert not next(x for x in pdf.widgets(0) if x.field_name == "totale").field_flags & pymupdf.PDF_FIELD_IS_READ_ONLY
    with pytest.raises(PdfError):
        pdf.set_calculation(0, xref("totale"), "SUM", ["totale"])
    with pytest.raises(PdfError):
        pdf.set_calculation(0, xref("totale"), "SUM", [])
    # un campo qualunque non viene toccato: una virgola in un indirizzo resta una virgola
    assert plain_number("Via Roma, 12") == "Via Roma, 12" and plain_number("-3,50") == "-3.50"
    assert plain_number("1.000.000,5") == "1000000.5" and plain_number("12.5") == "12.5"
    pdf.add_field(0, "text", (50, 500, 200, 520), "note")
    pdf.set_field(0, xref("note"), "12,5")
    assert values()["note"] == "12,5"


# --- modifica del contenuto

def block(pdf, word, i=0):
    return next(b for b in reflow.blocks(pdf, i) if word in b.text)


def rewrite(pdf, word, old, new, **kw):
    """Sostituisce una parte del testo, come farebbe chi scrive nel riquadro."""
    b = block(pdf, word)
    at = b.text.index(old)
    return reflow.rewrite(pdf, b, reflow.swap(b.pieces, [(at, at + len(old))], new), **kw)


@pytest.mark.parametrize("rotation", [0, 90, 270])
def test_rewrite_line(tmp_path, rotation):
    pdf = PdfDoc.open(build_pdf(tmp_path / "e.pdf", 1, rotation))
    before = pdf.page(0).search_for("SEGRETO123")[0]
    rewrite(pdf, "SEGRETO", "Codice SEGRETO123 dentro", "una parola perché sì")
    again = reopen(pdf, tmp_path)
    got = text(again)
    got = " ".join(got.split())
    assert "SEGRETO" not in got and "Prima riga con una parola perché sì" in got
    assert "Seconda riga vicina, da non toccare" in got and "Pagina numero 1" in got
    r = again.page(0).search_for("Prima riga")[0]
    assert abs(r.x0 - 50) < 1 and abs(r.y1 - before.y1) < 3
    assert len(edit_ops.image_targets(again, 0)) == 1


def test_rewrite_keeps_mixed_styles(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Totale ", fontname="helv", fontsize=12)
    page.insert_text((50 + pymupdf.get_text_length("Totale ", "helv", 12), 100), "euro 5",
                     fontname="hebo", fontsize=12)
    doc.save(tmp_path / "s.pdf")
    pdf = PdfDoc.open(str(tmp_path / "s.pdf"))
    before = pdf.page(0).search_for("euro")[0].x0
    rewrite(pdf, "Totale", "Totale ", "Totale complessivo ")
    assert text(pdf).replace("\n", "").strip() == "Totale complessivo euro 5"
    assert pdf.page(0).search_for("euro")[0].x0 > before + 40
    assert [p.style.bold for p in block(pdf, "euro").pieces] == [False, True]


def test_rewrite_subset_font_and_pending_marks(tmp_path):
    font = next((p for p in Path("/usr/share/fonts").rglob("DejaVuSans.ttf")), None)
    if font is None:
        pytest.skip("serve DejaVu Sans")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font("dj", fontfile=str(font))
    page.insert_text((50, 100), "abc abc", fontname="dj", fontsize=14)
    page.insert_text((50, 200), "da oscurare dopo", fontsize=12)
    page.insert_link({"kind": pymupdf.LINK_URI, "uri": "https://example.org", "from": pymupdf.Rect(48, 85, 120, 105)})
    doc.subset_fonts()
    doc.save(tmp_path / "f.pdf", garbage=3)
    pdf = PdfDoc.open(str(tmp_path / "f.pdf"))
    pdf.add_redaction(0, [(50, 188, 100, 204)])
    assert rewrite(pdf, "abc", "abc abc", "cab cab")["font"] == ""        # lettere già presenti
    assert rewrite(pdf, "cab", "cab cab", "zuppa")["font"] != ""          # servono lettere nuove
    assert "zuppa" in text(pdf) and "da oscurare dopo" in text(pdf)
    assert pdf.redaction_count() == 1 and len(pdf.page(0).get_links()) == 1


HTML = """<html><body style="font-family:'Liberation Serif'"><h1>Relazione annuale 2026</h1>
<p>Questo è un <b>paragrafo importante</b> con parole in <i>corsivo</i> e abbastanza testo da andare a capo
più di una volta, così si prova la modifica di un paragrafo intero.</p>
<p style="color:#0055aa">Importo totale: 1.250,00 euro</p></body></html>"""


@pytest.mark.parametrize("maker", ["google-chrome", "soffice"])
def test_edit_real_generators(tmp_path, maker):
    """PDF veri: caratteri ridotti, ToUnicode, contenuti con matrici proprie."""
    if not shutil.which(maker):
        pytest.skip(f"serve {maker}")
    src = tmp_path / "d.html"
    src.write_text(HTML, encoding="utf-8")
    cmd = ([maker, "--headless", "--no-sandbox", "--no-pdf-header-footer", f"--print-to-pdf={tmp_path}/d.pdf"]
           if maker == "google-chrome" else
           [maker, "--headless", "--convert-to", "pdf:writer_web_pdf_Export", "--outdir", str(tmp_path)])
    subprocess.run([*cmd, str(src)], capture_output=True, timeout=90, check=False)
    pdf = PdfDoc.open(str(tmp_path / "d.pdf"))

    before = block(pdf, "Importo")
    # stesse lettere: deve restare il carattere originale
    assert rewrite(pdf, "Importo", "1.250", "5.210")["font"] == ""
    after = block(pdf, "Importo")
    assert after.style.font == before.style.font and after.style.color == before.style.color
    assert abs(after.bbox.x1 - before.bbox.x1) < 1 and abs(after.bbox.y0 - before.bbox.y0) < 1
    # lettere nuove: carattere di sistema, ma il testo è giusto
    rewrite(pdf, "Importo", "Importo totale: 5.210,00 euro", "Somma: 9 ¥ €")
    rewrite(pdf, "paragrafo importante", "paragrafo importante", "testo che si allunga parecchio")
    b = block(pdf, "allunga")
    assert any(p.style.bold for p in b.pieces) and any(p.style.italic for p in b.pieces)
    got = " ".join(text(reopen(pdf, tmp_path)).split())
    assert "Somma: 9 ¥ €" in got and "un testo che si allunga parecchio con parole in corsivo" in got
    assert "Relazione annuale 2026" in got and "importante" not in got and "\ufffd" not in got


def test_group_lines():
    def row(x0, y, x1, block, text="testo", size=12):
        return pymupdf.Rect(x0, y, x1, y + 14), size, block, text
    # paragrafo a righe separate, poi un titolo, poi un elenco e una tabella
    rows = [row(50, 100, 400, 0), row(50, 118, 395, 1), row(50, 136, 120, 2),
            row(50, 180, 160, 3, "Titolo", 18),
            row(50, 220, 380, 4, "• uno"), row(50, 238, 380, 5, "• due"),
            row(50, 300, 90, 6, "Lunedì"), row(250, 300, 290, 7, "Chiuso"), row(50, 325, 170, 8, "Martedì")]
    assert group_lines(rows) == [0, 0, 0, 1, 2, 3, 4, 5, 6]


def columns(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=400)
    page.insert_textbox((50, 50, 250, 200), "Un paragrafo lungo che va a capo più volte "
                        "perché la colonna è stretta e il testo non basta.", fontsize=12)
    page.insert_textbox((50, 130, 250, 200), "Il paragrafo dopo, che deve scendere.", fontsize=12)
    page.insert_text((300, 60), "A lato", fontsize=12)
    page.insert_text((50, 380), "Piede", fontsize=12)
    doc.save(tmp_path / "b.pdf")
    return PdfDoc.open(str(tmp_path / "b.pdf"))


def test_rewrite_wraps_and_pushes(tmp_path):
    pdf = columns(tmp_path)
    b = block(pdf, "stretta")
    assert "\n" not in b.text
    where = {w: pdf.page(0).search_for(w)[0] for w in ("Il paragrafo", "A lato", "Piede")}
    report = rewrite(pdf, "stretta", "è stretta",
                     "è davvero molto stretta, tanto che ci vogliono altre righe, e non poche, per starci")
    now = {w: pdf.page(0).search_for(w)[0] for w in where}
    assert report["pushed"] == 1 or report["pushed"] == 2
    assert now["Il paragrafo"].y0 > where["Il paragrafo"].y0 + 10
    assert now["A lato"] == where["A lato"] and now["Piede"] == where["Piede"] and not report["overflow"]
    assert block(pdf, "stretta").bbox.x1 < 256
    pdf.undo()
    assert pdf.page(0).search_for("Il paragrafo")[0] == where["Il paragrafo"]


def test_move_block_and_align(tmp_path):
    pdf = columns(tmp_path)
    old = block(pdf, "Piede").bbox
    reflow.move_block(pdf, block(pdf, "Piede"), 100, -20)
    new = block(pdf, "Piede").bbox
    assert new.x0 - old.x0 == pytest.approx(100, abs=.5) and new.y0 - old.y0 == pytest.approx(-20, abs=.5)
    b = block(pdf, "stretta")
    reflow.rewrite(pdf, b, b.pieces, align="right")
    ends = [ln["bbox"][2] for bl in pdf.page(0).get_text("dict")["blocks"] for ln in bl["lines"]
            if ln["bbox"][3] < 125 and ln["bbox"][0] < 260]
    assert len(ends) >= 3 and max(ends) - min(ends) < 1


def test_superscript_survives(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Superficie di 40 m", fontsize=12)
    x = 50 + pymupdf.get_text_length("Superficie di 40 m", "helv", 12)
    page.insert_text((x, 95.5), "2", fontsize=7)
    page.insert_text((x + 4, 100), " netti", fontsize=12)
    doc.save(tmp_path / "a.pdf")
    pdf = PdfDoc.open(str(tmp_path / "a.pdf"))
    assert block(pdf, "Superficie").text == "Superficie di 40 m2 netti"
    rewrite(pdf, "Superficie", "Superficie", "Area totale")
    spans = [s for b in pdf.page(0).get_text("dict")["blocks"] for ln in b["lines"] for s in ln["spans"]]
    two = next(s for s in spans if s["text"].strip() == "2")
    assert two["size"] == pytest.approx(7, abs=.1) and two["origin"][1] == pytest.approx(95.5, abs=.2)
    assert next(s for s in spans if "netti" in s["text"])["origin"][1] == pytest.approx(100, abs=.2)


def test_replace_all(sample):
    pdf = PdfDoc.open(sample)
    done = reflow.replace_all(pdf, "riga", "linea", list(range(pdf.count)))["done"]
    assert done >= pdf.count and "riga" not in text(pdf).lower() and "linea" in text(pdf)
    pdf.undo()
    assert "linea" not in text(pdf)
    assert reflow.replace_all(pdf, "rig", "x", [0], whole=True)["done"] == 0
    assert not pdf.search(0, "rig", whole=True) and len(pdf.search(0, "riga", whole=True)) == 3


def test_replace_one(sample):
    pdf = PdfDoc.open(sample)
    hits = pdf.search(0, "riga")
    reflow.replace_one(pdf, 0, hits[1].quads[0].rect, "riga", "frase")
    got = " ".join(text(pdf).split())
    assert "Seconda frase vicina" in got and "Prima riga" in got and "Terza riga" in got


@pytest.mark.parametrize("rotation", [0, 90])
def test_images(tmp_path, rotation):
    pdf = PdfDoc.open(build_pdf(tmp_path / "i.pdf", 1, rotation))
    t = edit_ops.image_targets(pdf, 0)[0]
    edit_ops.place_image(pdf, t, (200, 300, 320, 420))
    t = edit_ops.image_targets(pdf, 0)
    assert len(t) == 1 and tuple(t[0].bbox) == pytest.approx((200, 300, 320, 420), abs=.1)
    r = pdf.to_display(0, (200, 300, 320, 420))
    c = pdf.render(0, 1).pixelColor(int(r.x0 + 60), int(r.y0 + 60))
    assert c.red() > 150 > c.green()
    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 30, 30), False)
    pix.set_rect(pix.irect, (20, 160, 60))
    pix.save(tmp_path / "verde.png")
    edit_ops.replace_image(pdf, t[0], str(tmp_path / "verde.png"))
    c = pdf.render(0, 1).pixelColor(int(r.x0 + 60), int(r.y0 + 60))
    assert c.green() > 120 > c.red()
    edit_ops.delete_image(pdf, edit_ops.image_targets(pdf, 0)[0])
    assert not edit_ops.image_targets(pdf, 0) and "Pagina numero 1" in text(pdf)


def test_delete_one_of_two_shared_images(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 20, 20), False)
    pix.clear_with(90)
    xref = page.insert_image((50, 50, 100, 100), pixmap=pix)
    page.insert_image((200, 50, 250, 100), xref=xref)
    doc.save(tmp_path / "d.pdf")
    pdf = PdfDoc.open(str(tmp_path / "d.pdf"))
    edit_ops.delete_image(pdf, edit_ops.image_targets(pdf, 0)[0])
    left = edit_ops.image_targets(pdf, 0)
    assert len(left) == 1 and left[0].bbox.x0 == pytest.approx(200)


@pytest.mark.parametrize("rotation", [0, 90])
def test_add_text(tmp_path, rotation):
    pdf = PdfDoc.open(build_pdf(tmp_path / "t.pdf", 1, rotation))
    p = pdf.to_model(0, 100, 350)
    style = edit_ops.Style("Helvetica", 14, (0, 0, 1), False, False, False, False)
    reflow.insert(pdf, 0, tuple(p), [reflow.Piece("Riga nuova\ncon seconda", style)])
    r = pdf.to_display(0, pdf.page(0).search_for("Riga nuova")[0])
    assert r.width > r.height and abs(r.x0 - 100) < 2 and abs(r.y0 - 350) < 6


def test_images_inside_forms(tmp_path):
    """Un'immagine dentro un blocco composto usato su due pagine: cambia solo dove la si tocca."""
    src = pymupdf.open()
    page = src.new_page(width=300, height=300)
    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 20, 20), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    page.insert_image((50, 50, 100, 100), pixmap=pix)
    page.insert_text((50, 200), "Testo del blocco")
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=600, height=600).show_pdf_page(pymupdf.Rect(0, 0, 600, 600), src, 0)
    doc.save(tmp_path / "f.pdf")
    pdf = PdfDoc.open(str(tmp_path / "f.pdf"))
    t = edit_ops.image_targets(pdf, 0)[0]
    assert tuple(t.bbox) == pytest.approx((100, 100, 200, 200), abs=.5)
    edit_ops.place_image(pdf, t, (300, 300, 350, 350))
    first, second = edit_ops.image_targets(pdf, 0), edit_ops.image_targets(pdf, 1)
    assert [tuple(x.bbox) for x in first] == [pytest.approx((300, 300, 350, 350), abs=.5)]
    assert [tuple(x.bbox) for x in second] == [pytest.approx((100, 100, 200, 200), abs=.5)]
    edit_ops.delete_image(pdf, first[0])
    again = reopen(pdf, tmp_path)
    assert not edit_ops.image_targets(again, 0) and len(edit_ops.image_targets(again, 1)) == 1
    assert "Testo del blocco" in text(again) and "Testo del blocco" in text(again, 1)
    b = block(again, "blocco")
    reflow.rewrite(again, b, reflow.swap(b.pieces, [(0, 5)], "Scritta"))
    assert "Scritta del blocco" in text(again) and "Testo del blocco" in text(again, 1)


# --- ricerca

def test_search(sample):
    pdf = PdfDoc.open(sample)
    assert len(pdf.search(0, "segreto")) == 1
    assert not pdf.search(0, "segreto", case=True) and len(pdf.search(0, "SEGRETO", case=True)) == 1
    assert pdf.search(0, "Secnda riga", fuzzy=True)
    assert "Codice" in pdf.search(0, "SEGRETO")[0].text


# --- OCR

@pytest.mark.skipif(not ocr.available(), reason="serve tesseract")
@pytest.mark.parametrize("rotation", [0, 90])
def test_ocr(tmp_path, rotation, app):
    src = pymupdf.open()
    page = src.new_page(width=420, height=595)
    page.insert_text((60, 100), "Verbale della riunione", fontsize=20)
    # la scansione è dritta quando la pagina è mostrata con la sua rotazione
    pix = page.get_pixmap(dpi=200)
    doc = pymupdf.open()
    size = (420, 595) if rotation == 0 else (595, 420)
    p = doc.new_page(width=size[0], height=size[1])
    p.insert_image(p.rect, pixmap=pix, rotate=rotation)
    p.set_rotation(rotation)
    doc.save(tmp_path / "scan.pdf")
    pdf = PdfDoc.open(str(tmp_path / "scan.pdf"))
    assert not pdf.has_text(0)
    before = pdf.render(0, 1)
    job, done = ocr.OcrJob(pdf, [0], "ita"), []
    job.finished.connect(lambda n, e: done.append((n, e)))
    job.start()
    for _ in range(600):
        app.processEvents()
        if done:
            break
        job.pool.waitForDone(50)
    assert done == [(1, "")] and "Verbale della riunione" in " ".join(text(pdf).split())
    r = pdf.to_display(0, pdf.page(0).search_for("Verbale")[0])
    assert abs(r.x0 - 60) < 6 and abs(r.y1 - 104) < 10
    assert pdf.render(0, 1) == before


# --- firme

def verify(path, password="", trusted=None):
    return verifica.verify(path, password, trusted, online=False)


def test_sign_verify_tamper(sample, tmp_path, p12):
    cert, pem = p12
    out = str(tmp_path / "firmato.pdf")
    with pytest.raises(PdfError):
        signing.sign_file(sample, out, cert, "sbagliata")
    signing.sign_file(sample, out, cert, "segreta", reason="Prova", corner=(1, 1))
    rep = verify(out)
    assert (rep.level, rep.intact, rep.signatures[0].firmatario) == ("bad", True, "Persona di Prova")
    assert "autofirmato" in rep.summary
    assert verify(out, trusted=[pem]).level == "ok"
    pdf = PdfDoc.open(out)
    assert pdf.signed and pdf.can_append()
    # un commento salvato in coda lascia intatti i byte firmati, ma il motore lo segnala
    pdf.add_note(0, (100, 100), "dopo la firma", RED)
    pdf.save()
    rep = verify(out, trusted=[pem])
    assert rep.intact and rep.level == "bad" and "MODIFICATO" in rep.signatures[0].modifiche
    # seconda firma
    signing.sign_file(out, str(tmp_path / "due.pdf"), cert, "segreta")
    assert len(verify(str(tmp_path / "due.pdf")).signatures) == 2
    raw = bytearray(Path(out).read_bytes())
    pos = raw.find(b"/MediaBox")
    raw[pos + 11] ^= 1
    (tmp_path / "manomesso.pdf").write_bytes(raw)
    rep = verify(str(tmp_path / "manomesso.pdf"), trusted=[pem])
    assert rep.level == "bad" and not rep.intact and "alterato" in rep.summary


def test_sign_encrypted(sample, tmp_path, p12):
    pdf = PdfDoc.open(sample)
    pdf.protect("u", "o", -1)
    out = str(tmp_path / "c.pdf")
    pdf.save(out)
    signing.sign_file(out, str(tmp_path / "cf.pdf"), p12[0], "segreta", pdf_password="o")
    assert verify(str(tmp_path / "cf.pdf"), "o").intact
    assert "password" in verify(str(tmp_path / "cf.pdf")).error


def test_p7m(sample, tmp_path, p12):
    data = Path(sample).read_bytes()
    path = envelope(tmp_path / "atto.pdf.p7m", data, p12[0])
    rep = verify(path, trusted=[p12[1]])
    assert (rep.level, rep.doc.formato) == ("ok", "CAdES")
    assert verifica.content(path) == ("atto.pdf", data)
    for name in ("r.html", "r.txt"):
        verifica.save_report(rep, str(tmp_path / name))
        assert "Persona di Prova" in (tmp_path / name).read_text(encoding="utf-8")
    bad = tmp_path / "rotto.p7m"
    bad.write_bytes(b"non sono una busta")
    assert verify(str(bad)).error
    with pytest.raises(PdfError):
        verifica.content(str(bad))


@pytest.mark.parametrize(("permission", "level"), [("NO_CHANGES", "bad"), ("FILL_FORMS", "warn"), (None, "warn")])
def test_certified_then_filled(tmp_path, p12, permission, level):
    """Un modulo compilato dopo la firma è un errore se chi ha certificato il PDF non ammetteva modifiche."""
    import io

    from pyhanko.pdf_utils.generic import pdf_string
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    doc = pymupdf.open()
    widget = pymupdf.Widget()
    widget.field_type, widget.field_name = pymupdf.PDF_WIDGET_TYPE_TEXT, "importo"
    widget.rect, widget.field_value = pymupdf.Rect(72, 90, 250, 110), "100"
    doc.new_page().add_widget(widget)
    certify = {"certify": True, "docmdp_permissions": fields.MDPPerm[permission]} if permission else {}
    signed = signers.sign_pdf(IncrementalPdfFileWriter(io.BytesIO(doc.tobytes())),
                              signers.PdfSignatureMetadata(field_name="Firma1", **certify),
                              signer=signers.SimpleSigner.load_pkcs12(p12[0], passphrase=b"segreta"))
    writer = IncrementalPdfFileWriter(io.BytesIO(signed.getvalue()))
    field = next(f for f in writer.root["/AcroForm"]["/Fields"] if f.get_object()["/T"] == "importo")
    field.get_object()["/V"] = pdf_string("9999")
    writer.mark_update(field)
    for name, data, expected in (("prima", signed.getvalue(), "ok"), ("dopo", None, level)):
        with (tmp_path / f"{name}.pdf").open("wb") as fh:
            fh.write(data) if data else writer.write(fh)
        assert verify(str(tmp_path / f"{name}.pdf"), trusted=[p12[1]]).level == expected


def test_trusted_list_included():
    from pergamena import motore_firme
    assert "Trusted List AgID n." in motore_firme.ARCHIVIO.tsl_descrizione
    assert len(motore_firme.ARCHIVIO.servizi) > 50


# --- accessibilità

def test_accessibility_report_and_properties(sample, tmp_path):
    pdf = PdfDoc.open(sample)
    assert {t: lv for lv, t, _ in pdf.accessibility_report()}["Lingua"] == "bad"
    pdf.set_metadata({"title": "Titolo"}, "it-IT")
    again = reopen(pdf, tmp_path)
    assert again.language() == "it-IT" and again.metadata()["title"] == "Titolo"


# --- altri sistemi

def test_signed_save_from_memory(sample, tmp_path, p12, monkeypatch):
    """Su Windows i documenti stanno in memoria: i byte firmati devono restare identici."""
    from pergamena import engine
    monkeypatch.setattr(engine, "IN_MEMORY", True)
    out = str(tmp_path / "firmato.pdf")
    signing.sign_file(sample, out, p12[0], "segreta")
    before = Path(out).read_bytes()
    pdf = PdfDoc.open(out)
    assert pdf.can_append()
    pdf.add_note(0, (100, 100), "nota", RED)
    pdf.save()
    after = Path(out).read_bytes()
    assert after.startswith(before) and len(after) > len(before)
    assert len(list(pdf.page(0).annots())) == 1 and verify(out).intact


def test_other_systems(tmp_path, monkeypatch):
    from pergamena import edit_ops, paths, speech
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(paths, "WINDOWS", True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "Programmi"))
    assert paths.config_dir() == tmp_path / "Roaming" / "Pergamena"
    for version in ("9.56.1", "10.07.0"):
        exe = tmp_path / "Programmi" / "gs" / f"gs{version}" / "bin" / "gswin64c.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
    assert "10.07.0" in paths.find("gs")
    assert "winget" in paths.install_hint("tesseract")
    assert speech.command("powershell", "ciao «è»", "it", 50)[2]["PERGAMENA_RATE"] == "5"
    monkeypatch.setattr(edit_ops, "WINDOWS", True)
    monkeypatch.setattr(edit_ops, "_FONT_DIRS", (tmp_path,))
    (tmp_path / "timesbd.ttf").touch()
    style = edit_ops.Style(font="TimesNewRomanPS-BoldMT", size=11, color=(0, 0, 0), bold=True, italic=False,
                          serif=True, mono=False)
    assert set(edit_ops._font_files("TimesNewRoman", style)) == {tmp_path / "timesbd.ttf"}
    monkeypatch.setattr(paths, "WINDOWS", False)
    monkeypatch.setattr(paths, "MACOS", True)
    assert "brew" in paths.install_hint("gs")
    voices = b"Alice               it_IT    # Ciao! Mi chiamo Alice.\nEddy (Italiano (Italia)) it_IT    # Ciao\n"
    monkeypatch.setattr(paths, "run", lambda *a, **k: type("R", (), {"stdout": voices}))
    speech.mac_voice.cache_clear()
    name, args, _, text = speech.command("say", "-ciao", "it", 0)
    assert (name, args[:2], text) == ("say", ["-v", "Alice"], "-ciao")
    speech.mac_voice.cache_clear()


def _scan(tmp_path, turn=0.0, shade=False, rotation=0):
    """Una pagina di testo vero resa come scansione: storta, capovolta o in ombra. Restituisce anche le parole."""
    import numpy as np
    src = pymupdf.open()
    page = src.new_page(width=420, height=595)
    lines = ["Verbale della riunione", "Il consiglio approva il bilancio preventivo", "con dodici voti favorevoli",
             "e rinvia la discussione sulla biblioteca", "alla seduta di giovedì prossimo"]
    for k, line in enumerate(lines):
        page.insert_text((50, 90 + 34 * k), line, fontsize=15)
    words = {w[4]: pymupdf.Rect(w[:4]) for w in page.get_text("words") if len(w[4]) > 8}
    centre = pymupdf.Point(210, 297.5)
    moving = pymupdf.Matrix(1, 0, 0, 1, -centre.x, -centre.y) * pymupdf.Matrix(turn) \
        * pymupdf.Matrix(1, 0, 0, 1, centre.x, centre.y)
    pix = page.get_pixmap(matrix=moving * pymupdf.Matrix(200 / 72, 200 / 72), clip=None, alpha=False,
                          colorspace=pymupdf.csGRAY)
    # il disegno girato esce in un riquadro più grande: si rimette nel foglio, come fa uno scanner
    full = np.full((round(595 * 200 / 72), round(420 * 200 / 72)), 255, np.uint8)
    got = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    y0, x0 = max(0, -pix.y), max(0, -pix.x)
    part = got[y0:y0 + full.shape[0] - max(0, pix.y), x0:x0 + full.shape[1] - max(0, pix.x)]
    full[max(0, pix.y):max(0, pix.y) + part.shape[0], max(0, pix.x):max(0, pix.x) + part.shape[1]] = part
    if shade:
        ramp = np.linspace(1.0, .22, full.shape[1], dtype=np.float32)[None, :]
        full = (full * ramp).astype(np.uint8)
    image = pymupdf.Pixmap(pymupdf.csGRAY, full.shape[1], full.shape[0], full.tobytes(), False)
    doc = pymupdf.open()
    p = doc.new_page(width=420, height=595)
    p.insert_image(p.rect, pixmap=image)
    p.set_rotation(rotation)
    path = tmp_path / f"scan-{turn}-{shade}-{rotation}.pdf"
    doc.save(path)
    where = {k: (r.tl + r.br) / 2 * moving for k, r in words.items()}
    return str(path), where, " ".join(lines)


def _recognise(path, app):
    pdf = PdfDoc.open(path)
    job, done = ocr.OcrJob(pdf, [0], "ita"), []
    job.finished.connect(lambda n, e: done.append((n, e)))
    job.start()
    for _ in range(900):
        app.processEvents()
        if done:
            break
        job.pool.waitForDone(50)
    assert done == [(1, "")]
    return pdf


@pytest.mark.skipif(ocr.tesserocr is None, reason="serve tesserocr")
@pytest.mark.parametrize("turn,shade,rotation", [(9.0, False, 0), (-14.0, False, 0), (180.0, False, 0),
                                                 (184.0, True, 0), (0.0, True, 0), (6.0, False, 90)])
def test_ocr_reads_crooked_dark_and_upside_down_pages(tmp_path, app, turn, shade, rotation):
    path, where, wanted = _scan(tmp_path, turn, shade, rotation)
    pdf = _recognise(path, app)
    read = " ".join(text(pdf).split())
    assert sum(w in read for w in wanted.split()) >= len(wanted.split()) - 1, read
    # il testo invisibile sta sopra le parole vere, anche se per leggerle la pagina è stata girata
    found = {w[4]: (pymupdf.Rect(w[:4]).tl + pymupdf.Rect(w[:4]).br) / 2 for w in pdf.doc[0].get_text("words")}
    checked = [abs(found[k] - p) for k, p in where.items() if k in found]
    assert len(checked) >= len(where) - 1 and max(checked) < 4, checked
    # annullare toglie il testo, e la pagina non cambia aspetto
    pdf.undo()
    assert not pdf.has_text(0)


def test_scan_preparation_leaves_good_pages_alone(tmp_path):
    import numpy as np

    from pergamena import scanprep
    path, _, _ = _scan(tmp_path)
    page = pymupdf.open(path)[0]
    shot = scanprep.capture(page)
    assert shot.angle == 0
    ready = scanprep.finish(shot)
    assert ready.notes == () and ready.image[:2] == b"P5"
    # una fascia scura con il titolo bianco resta leggibile: non è un'ombra da togliere
    gray = np.full((600, 900), 250, np.uint8)
    gray[200:300] = 40
    gray[235:265, 100:500] = 255
    flat = scanprep.flatten(gray)
    assert flat[250, 300] > 200 and flat[220, 700] < 90
    assert scanprep.skew(np.full((300, 300), 255, np.uint8)) == 0


def test_ocr_languages(monkeypatch, tmp_path):
    """Italiano e inglese sono inclusi; una lingua scaricata vale solo se è integra."""
    import hashlib
    if ocr.tesserocr is None:
        pytest.skip("tesserocr non disponibile")
    assert {"ita", "eng"} <= set(ocr.languages())
    good = (ocr.BUNDLED / "eng.traineddata").read_bytes()
    (tmp_path / "fra.traineddata").write_bytes(good)
    monkeypatch.setattr(ocr, "SOURCE", tmp_path.as_uri() + "/{}.traineddata")
    monkeypatch.setitem(ocr.CATALOG, "fra", ("Francese", len(good), "0" * 64))
    with pytest.raises(PdfError, match="integro"):
        ocr.download("fra")
    assert "fra" not in ocr.languages()
    monkeypatch.setitem(ocr.CATALOG, "fra", ("Francese", len(good), hashlib.sha256(good).hexdigest()))
    ocr.download("fra")
    assert "fra" in ocr.languages()
    page = pymupdf.open().new_page(width=300, height=100)
    page.insert_text((20, 50), "Bonjour Pergamena", fontsize=18)
    out = ocr.read_page(page.get_pixmap(dpi=300).tobytes("png"), "fra+ita")
    assert "Pergamena" in pymupdf.open("pdf", out)[0].get_text()
    ocr.remove("fra")
    assert "fra" not in ocr.languages()
