"""Commenti con risposte, segnalibri, misure, firme a mano, collegamenti, campi trovati da soli, divisione."""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from pergamena import autofields, create, marks, seal, signing, verifica
from pergamena.engine import PdfDoc, PdfError
from pergamena.theme import load_fonts

RED = (.8, .1, .1)
CM = {"factor": 1 / marks.UNITS["cm"], "unit": "cm"}
INVOICE = """<?xml version="1.0"?><p:FatturaElettronica xmlns:p="urn:x" versione="FPR12"><FatturaElettronicaHeader>
<CedentePrestatore><DatiAnagrafici><Anagrafica><Denominazione>Officina Esempio &amp; C.</Denominazione></Anagrafica>
</DatiAnagrafici></CedentePrestatore><CessionarioCommittente><DatiAnagrafici><Anagrafica><Nome>Anna</Nome>
<Cognome>Bianchi</Cognome></Anagrafica></DatiAnagrafici></CessionarioCommittente></FatturaElettronicaHeader>
<FatturaElettronicaBody><DatiGenerali><DatiGeneraliDocumento><TipoDocumento>TD04</TipoDocumento><Data>2026-12-10</Data>
<Numero>7/B</Numero><ImportoTotaleDocumento>1234.5</ImportoTotaleDocumento></DatiGeneraliDocumento></DatiGenerali>
<DatiBeniServizi><DettaglioLinee><Descrizione>Canone</Descrizione><PrezzoUnitario>1234.5</PrezzoUnitario>
<PrezzoTotale>1234.5</PrezzoTotale><AliquotaIVA>22.00</AliquotaIVA></DettaglioLinee></DatiBeniServizi>
<Allegati><NomeAttachment>../nota.txt</NomeAttachment><Attachment>Y2lhbw==</Attachment></Allegati>
</FatturaElettronicaBody></p:FatturaElettronica>"""


def blank(pages: int = 1, rotation: int = 0) -> PdfDoc:
    doc = pymupdf.open()
    for n in range(pages):
        page = doc.new_page(width=600, height=800)
        page.insert_text((72, 72), f"pagina numero {n + 1} di prova")
        page.set_rotation(rotation)
    return PdfDoc.from_bytes(doc.tobytes(), "prova.pdf")


def again(pdf: PdfDoc) -> PdfDoc:
    return PdfDoc.from_bytes(pdf.export_bytes(), "prova.pdf")


def test_replies_and_state(app, tmp_path):
    pdf = blank()
    pdf.add_markup(0, "highlight", [pymupdf.Rect(70, 60, 200, 76)], (1, .8, .2), "Ada", "da rivedere")
    root = pdf.annots(0)[0]
    marks.reply(pdf, root, "fatto", "Ugo")
    marks.set_state(pdf, root, "Completed", "Ugo")
    pdf = again(pdf)
    a, = pdf.annots(0)
    assert [r.text for r in a.replies] == ["fatto"] and a.state == "Completed"
    assert pdf.annot_at(0, pymupdf.Point(72, 65)).xref == a.xref
    marks.set_state(pdf, a, "")
    assert pdf.annots(0)[0].state == ""
    assert "numero" in marks.marked_text(pdf, a)
    pdf.set_annot_text(0, a.xref, "=1+1")
    for kind in ("html", "csv", "txt"):
        out = tmp_path / f"r.{kind}"
        assert marks.summary(pdf, str(out)) == 1
        assert "fatto" in out.read_text(encoding="utf-8")
    assert "'=1+1" in (tmp_path / "r.csv").read_text(encoding="utf-8")
    pdf.delete_annot(0, a.xref)
    assert not pdf.annots(0)


def test_bookmark_tree(app):
    pdf = blank(3)
    for n, name in enumerate("ABC"):
        pdf.add_bookmark(name, n)
    assert pdf.nest_bookmark(1, 1) and not pdf.nest_bookmark(0, 1) and not pdf.nest_bookmark(0, -1)
    assert pdf.move_bookmark(0, 1) == 1         # si porta dietro il figlio
    assert pdf.toc() == [(1, "C", 2), (1, "A", 0), (2, "B", 1)]
    pdf.edit_bookmark(0, title="Z", page=0)
    assert pdf.toc()[0] == (1, "Z", 0)
    assert pdf.move_bookmark(0, -1) == 0
    pdf.undo()
    assert pdf.toc()[0] == (1, "C", 2)


@pytest.mark.parametrize("rotation", [0, 90, 270])
def test_drawings_move_and_measures_follow(app, rotation):
    pdf = blank(rotation=rotation)
    text = marks.add_measure(pdf, 0, "distance", [(100, 100), (100 + 72 / 2.54 * 5, 100)], RED, **CM)
    assert text == "5 cm"
    marks.add_measure(pdf, 0, "area", [(100, 200), (200, 200), (200, 300), (100, 300)], RED, factor=.1, unit="m")
    for kind in ("polyline", "polygon", "cloud"):
        marks.add_points(pdf, 0, kind, [(300, 100), (400, 100), (400, 180)], RED)
    marks.add_tick(pdf, 0, "check", (300, 400), RED)
    pdf = again(pdf)
    for a in pdf.annots(0):
        pdf.set_annot_rect(0, a.xref, a.rect + (10, 30, 10, 30))
        moved = next(b for b in pdf.annots(0) if b.xref == a.xref)
        assert max(abs(v) for v in moved.rect - (a.rect + (10, 30, 10, 30))) < .1
        assert moved.text == a.text
    area = next(a for a in pdf.annots(0) if "²" in a.text)
    assert area.text == "100 m² (perimetro 40 m)"
    r = area.rect
    pdf.set_annot_rect(0, area.xref, (r.x0, r.y0, r.x0 + 2 * r.width, r.y1))
    assert "200" in next(a for a in pdf.annots(0) if a.xref == area.xref).text[:4]
    with pytest.raises(PdfError):
        marks.add_measure(pdf, 0, "area", [(0, 0), (1, 1)], RED, **CM)


def test_seals(app, tmp_path):
    load_fonts()
    pen = [[QPointF(10, 40), QPointF(40, 10), QPointF(80, 50), QPointF(120, 20)]]
    photo = QImage(400, 200, QImage.Format.Format_RGB32)
    photo.fill(QColor("#d9d4c8"))
    p = QPainter(photo)
    p.setPen(QPen(QColor("#101840"), 8))
    p.drawLine(120, 120, 280, 80)
    p.end()
    photo.save(str(tmp_path / "f.png"))
    cut = seal.from_image(str(tmp_path / "f.png"), True)
    assert cut["w"] < 200 and cut["h"] < 70         # il foglio intorno è sparito
    for one in (seal.from_text("Anna Bianchi", "Caveat", "#1b3a8f"), seal.from_strokes(pen, "#14161a"), cut):
        one = seal.unpack(seal.pack(one))
        for rotation in (0, 90):
            pdf = blank(rotation=rotation)
            marks.add_seal(pdf, 0, (100, 300, 300, 360), one)
            a, = pdf.annots(0)
            assert a.name == "Firma a mano" and a.text == ""
            pdf.set_annot_rect(0, a.xref, (100, 400, 300, 460))
            pdf = again(pdf)
            pix = pdf.doc[0].get_pixmap(clip=pdf.to_display(0, (100, 400, 300, 460)))
            dark = sum(1 for v in pix.samples[::3] if v < 128) / (pix.width * pix.height)
            assert .003 < dark < .5, dark
            corner = pix.pixel(1, 1)
            assert min(corner) > 240            # sfondo trasparente
    assert seal.unpack({"w": 1}) is None


def test_links(app):
    for rotation in (0, 90):
        pdf = blank(2, rotation)
        marks.set_link(pdf, 0, (70, 60, 200, 80), {"page": 1})
        ln, = pdf.links(0)
        assert ln["page"] == 1 and pymupdf.Rect(ln["from"]) == pdf.to_display(0, (70, 60, 200, 80))
        marks.set_link(pdf, 0, None, {"uri": "www.esempio.it"}, ln)
        new, = pdf.links(0)
        assert new["uri"] == "https://www.esempio.it" and new["from"] == ln["from"]
        with pytest.raises(PdfError):
            marks.set_link(pdf, 0, None, {"uri": "file:///etc/passwd"}, new)
        with pytest.raises(PdfError):
            marks.set_link(pdf, 0, (0, 0, 9, 9), {"page": 7})
        marks.delete_link(pdf, 0, new)
        assert not pdf.links(0)


def test_auto_fields(app):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Nome: ______________________")
    page.insert_text((72, 140), "Indirizzo")
    page.draw_line((130, 142), (400, 142))
    page.draw_rect((72, 170, 82, 180))
    page.insert_text((90, 179), "Accetto le condizioni")
    page.insert_text((72, 230), "Un paragrafo normale, con testo e un punto.")
    page.draw_rect((72, 260, 300, 300))
    page.insert_text((80, 280), "Riquadro già pieno")
    pdf = PdfDoc.from_bytes(doc.tobytes(), "m.pdf")
    assert autofields.create(pdf) == 3
    found = {w.field_name: w.field_type_string for w in pdf.doc[0].widgets()}
    assert found == {"Nome": "Text", "Indirizzo": "Text", "Accetto le condizioni": "CheckBox"}
    assert autofields.create(pdf) == 0
    pdf.undo()
    assert not list(pdf.doc[0].widgets())


def test_split_ways(app, tmp_path):
    pdf = blank(6)
    pdf.add_bookmark("Uno: inizio", 1)
    pdf.add_bookmark("Due", 4)
    assert [p for p, _ in pdf.parts_bookmarks()] == [[0], [1, 2, 3], [4, 5]]
    names = [Path(f).name for f in pdf.split(str(tmp_path), pdf.parts_bookmarks())]
    assert names == ["prova_1 Inizio.pdf", "prova_2 Uno inizio.pdf", "prova_3 Due.pdf"]
    with pytest.raises(PdfError):
        pdf.parts_blank()
    pdf.insert_blank(3, 0)
    assert [p for p, _ in pdf.parts_blank()] == [[0, 1, 2], [4, 5, 6]]
    assert sum(len(p) for p, _ in pdf.parts_size(3000)) == 7


def test_invoice(app):
    data = INVOICE.encode()
    assert create.is_invoice(data) and not create.is_invoice(b"<html/>")
    doc = pymupdf.open("pdf", create.from_invoice(data, "IT1.xml"))
    text = doc[0].get_text(flags=pymupdf.TEXT_PRESERVE_WHITESPACE)      # scioglie le legature «ffi»
    for word in ("Nota di credito 7/B", "Officina Esempio & C.", "Anna Bianchi", "10/12/2026", "1.234,50", "22%"):
        assert word in text, word
    assert doc.embfile_names() == ["IT1.xml", ".._nota.txt"] and doc.embfile_get(1) == b"ciao"
    evil = b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/hostname">]>' + data.split(b"?>", 1)[1].replace(b"7/B", b"&x;")
    host = Path("/etc/hostname")
    if host.exists():
        assert host.read_text().strip() not in pymupdf.open("pdf", create.from_invoice(evil, "x.xml"))[0].get_text()


def test_markdown(app, tmp_path):
    src = tmp_path / "a.md"
    src.write_text("# Titolo\n\nUn **testo** con <tag> e [sito](https://a.it).\n\n- uno\n- due\n\n1. primo\n\n"
                   "| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    doc = pymupdf.open("pdf", create.from_text(str(src)))
    text = doc[0].get_text()
    assert "Titolo" in text and "**" not in text and "<tag>" in text and "|" not in text
    assert doc[0].get_links()[0]["uri"] == "https://a.it"


def test_timestamp_and_picture(app, tmp_path, p12):
    """Un servizio di marca temporale finto, in locale."""
    from asn1crypto import tsp
    from pyhanko.sign import signers
    from pyhanko.sign.timestamps import DummyTimeStamper
    signer = signers.SimpleSigner.load_pkcs12(p12[0], passphrase=b"segreta")
    clock = DummyTimeStamper(tsa_cert=signer.signing_cert, tsa_key=signer.signing_key)

    class Service(BaseHTTPRequestHandler):
        def do_POST(self):
            req = tsp.TimeStampReq.load(self.rfile.read(int(self.headers["Content-Length"])))
            body = clock.request_tsa_response(req).dump()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    load_fonts()
    picture = str(tmp_path / "s.pdf")
    marks.seal_page(seal.from_text("Anna", "Caveat", "#1b3a8f"), picture)
    out = str(tmp_path / "f.pdf")
    data = str(tmp_path / "vuoto.pdf")
    Path(data).write_bytes(blank().export_bytes())
    try:
        signing.sign_file(data, out, p12[0], "segreta", corner=(1, 1), picture=picture,
                          tsa=f"http://127.0.0.1:{server.server_port}/")
    finally:
        server.shutdown()
    report = verifica.verify(out, "", [p12[1]], online=False)
    assert report.intact and report.signatures[0].marca_temporale
    with pytest.raises(PdfError, match="marca temporale"):
        signing.sign_file(data, out, p12[0], "segreta", tsa="http://127.0.0.1:9/")
