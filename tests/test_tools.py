"""Strumenti che creano documenti nuovi."""
import io
import shutil
import zipfile

from lxml import etree
from pathlib import Path

import pymupdf
import pytest

from pergamena import edit_ops, export, fonts, layout, reflow, slides, tools, word
from pergamena.engine import PdfDoc, PdfError
from pergamena.paths import ASSETS
from tests.conftest import build_pdf

A4 = pymupdf.paper_rect("a4")


def pages(n=5, rotation=0, words=None):
    doc = pymupdf.open()
    for i in range(n):
        p = doc.new_page(width=420, height=595)
        p.insert_text((50, 80), f"PAG{i + 1}", fontsize=30)
        for k, line in enumerate(words or ()):
            p.insert_text((50, 120 + 16 * k), line, fontsize=11)
        p.set_rotation(rotation)
    return doc


def found(page):
    return [w[4] for w in sorted(page.get_text("words"), key=lambda w: (round(w[1] / 40), w[0]))]


@pytest.mark.parametrize("rotation", [0, 90])
def test_per_sheet(rotation):
    out = tools.per_sheet(pages(5, rotation), 4, "a4", True)
    assert len(out) == 2
    if not rotation:
        assert found(out[0]) == ["PAG1", "PAG2", "PAG3", "PAG4"]
    assert "PAG5" in out[1].get_text()
    assert all(w[0] > 0 and w[2] < out[0].rect.width for w in out[0].get_text("words"))
    assert out[0].search_for("PAG1")[0].width > 20


def test_booklet():
    assert tools.booklet_order(8) == [(7, 0), (1, 6), (5, 2), (3, 4)]
    out = tools.booklet(pages(6), "a4")
    assert len(out) == 4
    assert found(out[0]) == ["PAG1"]            # accanto alla copertina c'è una bianca
    assert out[0].search_for("PAG1")[0].x0 > out[0].rect.width / 2
    assert found(out[3]) == ["PAG4", "PAG5"]


def test_poster_covers_the_page():
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    for x, y, t in ((20, 40, "AltoSx"), (500, 40, "AltoDx"), (20, 820, "BassoSx"), (500, 820, "BassoDx")):
        p.insert_text((x, y), t, fontsize=14)
    out = tools.poster(doc, 2, "a4")
    assert len(out) == 4
    for page, t in zip(out, ("AltoSx", "AltoDx", "BassoSx", "BassoDx"), strict=True):
        hit = page.search_for(t)[0]
        assert hit in page.rect and hit.height > 25, t      # quasi il doppio


def test_halves_and_resize():
    doc = pymupdf.open()
    p = doc.new_page(width=842, height=595)
    p.insert_text((100, 100), "SINISTRA")
    p.insert_text((600, 100), "DESTRA")
    out = tools.halves(doc)
    assert [p.rect.width for p in out] == [421, 421]
    pix = [p.get_pixmap(clip=(0, 80, 421, 110), colorspace=pymupdf.csGRAY) for p in out]
    assert all(min(x.samples) < 60 for x in pix)
    with pytest.raises(PdfError):
        tools.halves(pages(2))
    out = tools.resize(doc, "a3")
    assert abs(out[0].rect.width - 1191) < 2 and "DESTRA" in out[0].get_text()


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("under", [True, False])
def test_overlay_upright(tmp_path, rotation, under):
    path = build_pdf(tmp_path / "a.pdf", 2, rotation)
    pdf = PdfDoc.open(path)
    r = pdf.page(0).rect
    head = pymupdf.open()
    head.new_page(width=r.width, height=r.height).draw_rect((10, 10, 60, 30), fill=(0, 0, 1))
    head.save(tmp_path / "carta.pdf")
    pdf.overlay(str(tmp_path / "carta.pdf"), [0, 1], under=under, repeat=True)
    for i in (0, 1):
        assert pdf.page(i).rotation == rotation
        assert pdf.page(i).get_pixmap().pixel(30, 20)[2] > 200 > 60 > pdf.page(i).get_pixmap().pixel(30, 20)[0]
    pdf.undo()
    assert pdf.page(0).get_pixmap().pixel(30, 20) == (255, 255, 255)


def test_headers(sample):
    pdf = PdfDoc.open(sample)
    pdf.stamp_pages([1, 2], "Foglio {n}/{tot}", watermark=False, size=10, color=(0, 0, 0), place="tr", first=1)
    hit = pdf.page(1).search_for("Foglio 1/2")[0]
    assert hit.y1 < 40 and pdf.page(1).rect.width - hit.x1 < 40
    assert "Foglio 2/2" in pdf.page(2).get_text() and "Foglio" not in pdf.page(0).get_text()


def test_gray_keeps_text(sample):
    out = tools.gray(pymupdf.open(sample))
    s = out[0].get_pixmap().samples
    assert all(max(s[k:k + 3]) - min(s[k:k + 3]) <= 2 for k in range(0, len(s), 3))
    assert "SEGRETO123" in out[0].get_text()


def test_raster_has_no_text(sample):
    out = tools.raster(pymupdf.open(sample), 100)
    assert len(out) == 3 and not out[0].get_text().strip()
    assert min(out[0].get_pixmap().samples) < 60


@pytest.mark.parametrize("angle", [-4, 2, 7])
def test_deskew(angle):
    src = pages(1, words=["Questa riga serve a misurare l'inclinazione della pagina"] * 24)
    pix = src[0].get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5).prerotate(angle), colorspace=pymupdf.csGRAY)
    doc = pymupdf.open()
    doc.new_page(width=pix.width / 2.5, height=pix.height / 2.5).insert_image(
        (0, 0, pix.width / 2.5, pix.height / 2.5), pixmap=pix)
    doc.insert_pdf(src)
    out, fixed = tools.deskew(doc)
    assert fixed == 1 and "PAG1" in out[1].get_text()
    assert tools.deskew(out)[1] == 0            # già dritta: non si ricomprime
    pix = out[0].get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
    middle = [min(pix.samples[y * pix.stride + 60:y * pix.stride + 300]) for y in range(150, 400)]
    assert sum(v > 200 for v in middle) > 60    # tra una riga e l'altra c'è bianco da lato a lato


def test_save_images(sample, tmp_path):
    assert tools.save_images(pymupdf.open(sample), tmp_path, "foto") >= 1
    first = next(tmp_path.glob("foto_*"))
    assert pymupdf.Pixmap(str(first)).width == 60


def test_qr_is_readable(sample):
    pdf = PdfDoc.open(sample)
    edit_ops.insert_qr(pdf, 0, (200, 300, 380, 420), "https://example.org/perché")
    m = pymupdf.mupdf
    assert m.fz_decode_barcode_from_pixmap2(pdf.page(0).get_pixmap(dpi=150).this, 0)[0] == "https://example.org/perché"
    with pytest.raises(PdfError):
        tools.qr_png("x" * 9000)


# ------------------------------------------------------------ confronto
def test_compare_finds_only_real_changes():
    base = ["Il contratto dura dodici mesi", "Il canone è di 500 euro", "Firma delle parti"]
    old, new = pages(3, words=base), pages(3, words=[base[0], "Il canone è di 650 euro", base[2]])
    out, n = tools.compare(old, new, ("vecchio.pdf", "nuovo.pdf"))
    assert n == 3 and len(out) == 4
    text = " ".join(out[0].get_text().split())
    assert "«500» diventa «650»" in text and "3 differenze" in text and "nuovo.pdf" in text
    assert "Prima, pagina 2" in out[2].get_text() and "Dopo, pagina 2" in out[2].get_text()
    assert tools.compare(old, old, ("a", "b"))[1] == 0


def test_compare_after_our_own_editing(sample):
    """Il testo riscritto va in fondo al file: il confronto deve comunque accoppiarlo."""
    pdf = PdfDoc.open(sample)
    for old, new in (("Seconda riga", "Seconda riga cambiata"), ("perché no?", "certo")):
        b = next(b for b in reflow.blocks(pdf, 0) if old in b.text)
        reflow.rewrite(pdf, b, reflow.swap(b.pieces, reflow.matches(b.text, old, True, False), new))
    out, _ = tools.compare(pymupdf.open(sample), pdf.doc, ("a", "b"))
    text = " ".join(out[0].get_text().split())
    assert "«perché no?» diventa «certo»" in text


def test_compare_with_added_page_and_graphics():
    old = pages(4, words=["testo comune a tutte"])
    new = pages(4, words=["testo comune a tutte"])
    new.new_page(1, width=420, height=595).insert_text((50, 80), "Capitolo inserito dopo, tutto diverso")
    new[4].draw_rect((100, 300, 200, 400), fill=(1, 0, 0))
    assert tools.pair_pages(old, new) == [(0, 0), (None, 1), (1, 2), (2, 3), (3, 4)]
    out, _ = tools.compare(old, new, ("a", "b"))
    text = " ".join(out[0].get_text().split())
    assert "Pagina 2: aggiunta" in text and "Pagina 5: cambia la grafica" in text


# ------------------------------------------------------------ esportazione
@pytest.fixture
def report():
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((60, 80), "Relazione annuale", fontsize=24)
    p.insert_text((60, 120), "Questo paragrafo occupa due righe intere e quindi va riu-", fontsize=11)
    p.insert_text((60, 134), "nito in una sola frase, senza trattino nel mezzo.", fontsize=11)
    p.insert_text((60, 170), "Parola in grassetto", fontsize=11, fontname="hebo")
    for r in range(4):
        p.draw_line((60, 300 + 24 * r), (360, 300 + 24 * r))
    for c in range(3):
        p.draw_line((60 + 150 * c, 300), (60 + 150 * c, 372))
    for r, row in enumerate((("Voce", "Importo"), ("Affitto", "1.234,50"), ("=1+1", "00123"))):
        for c, t in enumerate(row):
            p.insert_text((66 + 150 * c, 316 + 24 * r), t, fontsize=11)
    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 60, 40), False)
    pix.set_rect(pix.irect, (200, 40, 40))
    p.insert_image((60, 400, 180, 480), pixmap=pix)
    return doc


def test_docx(report):
    from docx import Document
    doc = Document(io.BytesIO(word.to_docx(layout.analyse(layout.copy(report)), "Relazione")))
    texts = [p.text for p in doc.paragraphs]
    assert doc.paragraphs[0].style.name == "Heading 1" and texts[0] == "Relazione annuale"
    assert "Questo paragrafo occupa due righe intere e quindi va riunito in una sola frase, " \
           "senza trattino nel mezzo." in texts
    assert next(p for p in doc.paragraphs if "grassetto" in p.text).runs[0].bold
    assert [c.text for c in doc.tables[0].rows[1].cells] == ["Affitto", "1.234,50"]
    assert len(doc.inline_shapes) == 1 and not any("Affitto" in t for t in texts)
    assert doc.core_properties.author == ""


def test_word_layout(tmp_path):
    """Due colonne, piè di pagina che si ripete, tabella con sole righe orizzontali, elenco e testo rosso."""
    from docx import Document
    doc = pymupdf.open()
    text = ("Le parole di questa colonna riempiono tutta la riga e vanno a capo da sole, così il programma deve "
            "capire che si tratta di un solo paragrafo e non di tante righe staccate fra loro. ") * 3
    for n in range(2):
        page = doc.new_page()
        for k in range(2):
            page.insert_textbox((60 + 245 * k, 60, 290 + 245 * k, 400), text, fontsize=10, align=3)
        page.insert_text((270, 810), f"Pagina {n + 1}", fontsize=8)
    page = doc.new_page()
    for r, row in enumerate((("Voce", "Prezzo"), ("Cornice", "45,00"), ("Vetro", "12,50"))):
        page.insert_text((62, 100 + 24 * r), row[0], fontsize=11)
        page.insert_text((400 - pymupdf.get_text_length(row[1], fontsize=11), 100 + 24 * r), row[1], fontsize=11)
        page.draw_line((60, 108 + 24 * r), (402, 108 + 24 * r))
    page.insert_text((60, 250), "Attenzione", fontsize=11, color=(1, 0, 0))
    for r, item in enumerate(("primo", "secondo")):
        page.insert_text((60, 280 + 16 * r), f"{r + 1}. {item}", fontsize=11)
    page.insert_text((270, 810), "Pagina 3", fontsize=8)
    out = Document(io.BytesIO(word.to_docx(layout.analyse(layout.copy(doc)), "Prova")))
    xml = out.element.xml
    assert 'w:num="2"' in xml and "PAGE" in out.sections[-1].footer._element.xml
    assert not any("Pagina" in p.text for p in out.paragraphs)
    assert any(p.text.count("un solo paragrafo") >= 3 and p.alignment == 3 for p in out.paragraphs)
    assert [[c.text for c in r.cells] for r in out.tables[-1].rows][1] == ["Cornice", "45,00"]
    red = next(p for p in out.paragraphs if p.text == "Attenzione")
    assert str(red.runs[0].font.color.rgb) == "FF0000"
    item = next(p for p in out.paragraphs if p.text == "secondo")
    assert item._element.pPr.numPr is not None


def test_scan_to_word():
    from docx import Document

    from pergamena import ocr
    if not ocr.languages():
        pytest.skip("Tesseract non c'è")
    source = pymupdf.open()
    source.new_page().insert_text((72, 100), "Verbale della riunione", fontsize=16)
    scan = pymupdf.open()
    page = scan.new_page()
    page.insert_image(page.rect, pixmap=source[0].get_pixmap(dpi=200))
    assert export.recognise(scan, "ita") == 1
    out = Document(io.BytesIO(word.to_docx(layout.analyse(layout.copy(scan)), "Prova")))
    assert "Verbale della riunione" in "\n".join(p.text for p in out.paragraphs)


def test_html_and_markdown(report):
    model = layout.analyse(layout.copy(report))
    page = export.to_html(model, "A & B", "it").decode()
    assert ">Relazione annuale</h1>" in page and "<title>A &amp; B</title>" in page and "{{" not in page
    assert "<strong>Parola in grassetto</strong>" in page and page.count("<th ") == 2
    md = export.to_markdown(model).decode()
    assert "# Relazione annuale" in md and "| Affitto | 1.234,50 |" in md and "**Parola in grassetto**" in md


def test_xlsx(report):
    from openpyxl import load_workbook
    found_tables, guessed = export.tables(report, layout.analyse(layout.copy(report)))
    sheet = load_workbook(io.BytesIO(export.to_xlsx(found_tables))).active
    assert not guessed and sheet["B2"].value == 1234.5
    assert sheet["B3"].value == "00123"
    assert sheet["A3"].value == "=1+1" and sheet["A3"].data_type != "f" or sheet["A3"].data_type == "s"
    with pytest.raises(PdfError):
        blank = pymupdf.open("pdf", _blank())
        export.tables(blank, layout.analyse(layout.copy(blank)))


def _blank():
    d = pymupdf.open()
    d.new_page()
    return d.tobytes()


# ------------------------------------------------------------ programmi esterni
@pytest.mark.skipif(not tools.find_office(), reason="serve LibreOffice")
def test_office(report, tmp_path):
    src = tmp_path / "Relazione finale è.docx"
    src.write_bytes(word.to_docx(layout.analyse(layout.copy(report)), "Relazione"))
    out = tools.office_to_pdf(src, tmp_path)
    assert "Relazione annuale" in pymupdf.open(out)[0].get_text()


@pytest.mark.skipif(not shutil.which("gs"), reason="serve Ghostscript")
def test_pdfa(sample, tmp_path):
    out = tmp_path / "archivio.pdf"
    tools.to_pdfa(Path(sample), out, tmp_path)
    doc = pymupdf.open(out)
    assert "pdfaid:part" in doc.get_xml_metadata() and "SEGRETO123" in doc[0].get_text()
    assert doc.xref_get_key(doc.pdf_catalog(), "OutputIntents")[0] != "null"


def dense(width: float = 595, margin: float = 30) -> pymupdf.Document:
    """Fogli A4 pieni fino al margine: testo giustificato a cavallo delle pagine e una tabella che arriva in fondo."""
    words = "Il comune informa i cittadini che gli uffici restano aperti nei giorni indicati dal regolamento".split()
    text = "".join(f"<p>{' '.join(words[(i * k) % len(words)] for k in range(40 + i % 9))}.</p>" for i in range(38))
    story = pymupdf.Story(text, user_css="p{font:10pt serif;text-align:justify;margin:0 0 6pt 0}")
    buf, area = io.BytesIO(), pymupdf.Rect(0, 0, width, 842)
    writer, more = pymupdf.DocumentWriter(buf), True
    while more:
        device = writer.begin_page(area)
        more, _ = story.place(area + (margin, margin, -margin, -margin))
        story.draw(device)
        writer.end_page()
    writer.close()
    doc = pymupdf.open("pdf", buf.getvalue())
    page = doc.new_page(width=width, height=842)
    for r in range(44):
        y = margin + 17.5 * r
        for c in range(3):
            page.draw_rect((margin + 170 * c, y, margin + 170 * (c + 1), y + 17.5), width=.75)
            page.insert_text((margin + 170 * c + 4, y + 12.5), f"Voce {r} {c}", fontsize=10)
    return doc


@pytest.mark.skipif(not tools.find_office(), reason="serve LibreOffice")
@pytest.mark.parametrize("kind", ["docx", "odt"])
@pytest.mark.parametrize("margin", [20, 45])
def test_a4_pages_stay_pages(tmp_path, kind, margin):
    """Una pagina del PDF resta una pagina in Word e in Writer."""
    doc = dense(margin=margin)
    data = word.to_docx(layout.analyse(layout.copy(doc)), "prova")
    if kind != "docx":
        data = export.through_office(data, "docx", kind)
    path = tmp_path / f"prova.{kind}"
    path.write_bytes(data)
    assert len(pymupdf.open(tools.office_to_pdf(path, tmp_path))) == len(doc)


def test_missing_fonts(monkeypatch):
    """Un carattere che manca diventa uno comune, con la larghezza corretta."""
    monkeypatch.setattr(fonts, "installed", lambda: frozenset({"opensanssemibold"}))
    assert fonts.present("Open Sans") and fonts.present("Arial") and not fonts.present("Inter")
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Un carattere mai visto", fontsize=12, fontname="F9",
                               fontfile=str(ASSETS / "Caveat.ttf"))
    swap = fonts.substitutes(doc, layout.font_name)
    (family, stretch), = swap.values()
    assert family in ("Arial", "Times New Roman") and 80 <= stretch < 100
    look = layout.analyse(layout.copy(doc), fonts=swap).pages[0].blocks[0].look
    assert (look.font, look.stretch) == (family, stretch)


def test_slides_and_book(tmp_path):
    doc = dense()
    doc.new_page(0, width=595, height=842).insert_text((72, 90), "Titolo grande", fontsize=26)
    doc[0].insert_text((72, 200), "Un paragrafo normale", fontsize=11)
    with zipfile.ZipFile(io.BytesIO(slides.to_pptx(layout.copy(doc), "A & B"))) as z:
        assert sum(n.startswith("ppt/slides/slide") for n in z.namelist()) == len(doc)
        first, last = z.read("ppt/slides/slide1.xml").decode(), z.read(f"ppt/slides/slide{len(doc)}.xml").decode()
    assert 'type="title"' in first and "Titolo grande" in first and last.count("<a:tc>") == 44 * 3
    path = tmp_path / "libro.epub"
    path.write_bytes(export.to_epub(layout.analyse(layout.copy(doc)), "A & B", "it"))
    with zipfile.ZipFile(path) as z:
        assert z.namelist()[0] == "mimetype" and z.infolist()[0].compress_type == zipfile.ZIP_STORED
    book = pymupdf.open(path)
    assert "Titolo grande" in "".join(p.get_text() for p in book) and book.metadata["title"] == "A & B"


def manual_page(doc):
    """Una pagina da manuale: linguetta girata sul bordo, riquadro grigio, due colonne, disegno con didascalia."""
    page = doc.new_page(width=612, height=792)
    page.insert_text((590, 300), "Capitolo primo", fontsize=11, rotate=270)
    page.draw_rect(pymupdf.Rect(60, 60, 300, 90), color=None, fill=(.85, .85, .85))
    page.insert_text((70, 80), "Titolo nel riquadro", fontsize=13)
    for k in range(6):
        page.insert_text((60, 130 + 14 * k), f"prima colonna riga {k} con del testo normale", fontsize=10)
        page.insert_text((330, 130 + 14 * k), f"seconda colonna riga {k} con altro testo", fontsize=10)
    page.draw_bezier((100, 400), (160, 330), (240, 470), (300, 400), color=(0, 0, 0))
    page.draw_circle((200, 420), 30, color=(0, 0, 0))
    page.insert_text((320, 405), "Leva dello zoom", fontsize=8)
    return page


def test_fixed_layout_keeps_every_piece_in_place():
    doc = pymupdf.open()
    manual_page(doc)
    manual_page(doc)
    model = layout.analyse(layout.copy(doc), style="auto")
    assert model.fixed and all(p.fixed for p in model.pages)            # la linguetta girata lo fa scegliere da solo
    boxes = [s for s in model.pages[0].shapes if s.paras]
    left = next(s for s in boxes if "prima colonna riga 0" in s.paras[0].text)
    right = next(s for s in boxes if "seconda colonna riga 0" in s.paras[0].text)
    assert abs(left.rect.x0 - 60) < 1 and abs(right.rect.x0 - 330) < 1 and abs(left.rect.y0 - right.rect.y0) < 1
    assert sum(len(p.lines) for p in left.paras) == 6                   # le righe della colonna stanno insieme
    assert any(s.image and s.rect.width > 150 for s in model.pages[0].shapes)   # il disegno è una figura sola
    assert any(s.turn and s.text for s in model.pages[0].shapes)
    export.require_text(model)                  # il testo sta nelle caselle: non è un documento vuoto
    data = word.to_docx(model, "Manuale")
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    assert 'w:w="12240" w:h="15840"' in xml and xml.count('w:type="page"') == 1     # Letter, due pagine
    assert 'vert="vert' in xml and "Leva dello zoom" in xml and 'w:lineRule="exact"' in xml
    assert f"<wp:posOffset>{330 * 12700:.0f}</wp:posOffset>" in xml
    # a richiesta resta un documento che scorre, e un documento normale non diventa mai a caselle da solo
    assert not layout.analyse(layout.copy(doc), style="flow").fixed


def test_designed_pages_become_slides_with_every_piece_in_place(report):
    doc = pymupdf.open()
    manual_page(doc)
    manual_page(doc)
    with zipfile.ZipFile(io.BytesIO(slides.to_pptx(layout.copy(doc), "Manuale"))) as z:
        xml = z.read("ppt/slides/slide1.xml").decode()
        pictures = [n for n in z.namelist() if n.startswith("ppt/media/")]
    etree.fromstring(xml.encode())
    assert pictures and "<p:pic>" in xml                                # il disegno resta, come figura
    for text in ("prima colonna riga 5", "seconda colonna riga 0", "Leva dello zoom", "Titolo nel riquadro",
                 "Capitolo primo"):
        assert text in xml
    assert f'<a:off x="{330 * 12700:.0f}"' in xml                       # la seconda colonna parte dov'era
    assert "\x00" not in xml
    # un documento normale resta a caselle larghe con il titolo, e a richiesta ogni pagina si può tenere ferma
    plain = zipfile.ZipFile(io.BytesIO(slides.to_pptx(layout.copy(report), "R"))).read("ppt/slides/slide1.xml")
    held = zipfile.ZipFile(io.BytesIO(slides.to_pptx(layout.copy(report), "R", style="fixed"))).read(
        "ppt/slides/slide1.xml")
    assert b'type="title"' in plain and b'type="title"' not in held
    etree.fromstring(held)


def test_plain_documents_keep_flowing(report):
    assert not layout.analyse(layout.copy(report), style="auto").fixed
    assert layout.analyse(layout.copy(report), style="fixed").fixed


def test_hidden_and_clipped_drawings():
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(100, 100, 300, 130), color=None, fill=(.8, .8, .8))
    page.draw_rect(pymupdf.Rect(50, 50, 400, 400), color=None, fill=(1, 1, 1))     # copre il grigio: non si vede più
    page.draw_rect(pymupdf.Rect(100, 500, 300, 530), color=None, fill=(.5, .5, .5))
    page.insert_text((110, 520), "visibile", fontsize=11)
    raw = layout.Raw(layout.copy(doc)[0])
    assert [round(f.rect.y0) for f in raw.fills if f.color not in (-1, 0xFFFFFF)] == [500]


def test_pages_fitted_to_a4_keep_text_drawings_and_links():
    doc = pymupdf.open()
    page = manual_page(doc)                     # Letter
    page.insert_link({"kind": pymupdf.LINK_URI, "uri": "https://example.org/", "from": pymupdf.Rect(60, 60, 300, 90)})
    doc.new_page(width=792, height=612).insert_text((72, 90), "Pagina coricata", fontsize=20)
    fitted = layout.to_a4(layout.copy(doc))
    assert [(round(p.rect.width), round(p.rect.height)) for p in fitted] == [(595, 842), (842, 595)]
    k = 595.3 / 612
    spot = fitted[0].search_for("Leva dello zoom")[0]
    assert abs(spot.x0 - 320 * k) < 1.5 and "Pagina coricata" in fitted[1].get_text()
    link, = fitted[0].get_links()
    assert link["uri"] == "https://example.org/" and abs(link["from"].x1 - 300 * k) < 1
    model = layout.analyse(fitted, style="fixed")
    xml = zipfile.ZipFile(io.BytesIO(word.to_docx(model, "Manuale"))).read("word/document.xml").decode()
    assert 'w:w="11906" w:h="16838"' in xml and "prima colonna riga 5" in xml
    same = pymupdf.open()
    same.new_page(width=595, height=842)
    assert layout.to_a4(same) is same           # già A4: non si tocca
