"""Pannello Firme: dalla firma alla pagina, il documento com'era, il certificato da vedere e salvare."""
import datetime
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea

from pergamena import dialogs, signing, sigview, verifica
from pergamena.engine import PdfDoc, PdfError

from .test_squeeze import until
from .test_ui import settle, win  # noqa: F401


@pytest.fixture
def twice(sample, tmp_path, p12):
    """Firma visibile, poi una nota aggiunta, poi una seconda firma senza aspetto."""
    one, two = str(tmp_path / "uno.pdf"), str(tmp_path / "due.pdf")
    signing.sign_file(sample, one, p12[0], "segreta", corner=(1, 1))
    first = Path(one).read_bytes()
    pdf = PdfDoc.open(one)
    pdf.add_note(1, (100, 100), "aggiunta dopo la prima firma", (1, 0, 0))
    pdf.save()
    signing.sign_file(one, two, p12[0], "segreta")
    return two, first


def test_places_signed_parts_and_revision(twice):
    path, first = twice
    data = Path(path).read_bytes()
    report = verifica.verify(path, online=False)
    names = [s.campo for s in report.signatures]
    places = sigview.places(pymupdf.open(path))
    seen = [n for n in names if places[n].page is not None]
    assert len(names) == 2 and len(seen) == 1 and places[seen[0]].rect.width > 20
    parts = sigview.signed(data)
    old, new = sorted((parts[n] for n in names), key=lambda p: p.end)
    assert not old.whole and new.whole and old.name == seen[0]
    assert sigview.revision(data, old) == first                 # byte per byte il file della prima firma
    then = pymupdf.open("pdf", sigview.revision(data, old))
    assert not list(then[1].annots()) and list(pymupdf.open(path)[1].annots())


def test_certificate_chain_details_and_pem(twice, p12):
    report = verifica.verify(twice[0], online=False)
    sig = report.signatures[0]
    part = sigview.signed(Path(twice[0]).read_bytes())[sig.campo]
    chain = sigview.chain(sig.cert_der, part.certs)
    assert chain == [sig.cert_der] and sigview.title(chain[0]) == "Persona di Prova"
    facts = dict(sigview.details(chain[0]))
    assert facts["Intestato a"] == "Persona di Prova" and facts["Chiave pubblica"] == "RSA a 2048 bit"
    assert "firma digitale" in facts["Usi consentiti"] and len(facts["Impronta SHA-256"].replace(" ", "")) == 64
    assert "Autofirmato" in facts
    assert sigview.pem(chain).startswith(b"-----BEGIN CERTIFICATE-----")
    # una catena vera: il certificato finale, poi chi lo ha emesso, senza estranei
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding
    now = datetime.datetime.now(datetime.UTC)

    def make(subject, issuer, key, signer, ca):
        def name(text):
            return x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, text)])
        return (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer))
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=2))
                .add_extension(x509.BasicConstraints(ca, None), True)
                .sign(signer, hashes.SHA256()).public_bytes(Encoding.DER))
    root_key, mid_key, leaf_key = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
    root = make("Radice", "Radice", root_key, root_key, True)
    mid = make("Intermedia", "Radice", mid_key, root_key, True)
    leaf = make("Mario Prova", "Intermedia", leaf_key, mid_key, False)
    assert sigview.chain(leaf, [root, sig.cert_der, mid, leaf]) == [leaf, mid, root]
    assert dict(sigview.details(mid))["Tipo"] == "Autorità di certificazione"
    assert "Curva ellittica" in dict(sigview.details(leaf))["Chiave pubblica"]


def test_panel_goes_to_the_signature_opens_the_old_version_and_saves_the_certificate(win, twice, tmp_path,  # noqa: F811
                                                                                     monkeypatch):
    tab = win.open_path(twice[0])
    panel = tab.signatures
    assert until(lambda: panel.report is not None, 60)
    menus = [b for b in panel.findChildren(QPushButton) if b.menu() is not None]
    items = [[a.text() for a in b.menu().actions()] for b in menus]
    assert len(menus) == 2 and all("Mostra il certificato…" in i and "Apri il documento com'era a questa firma" in i
                                   for i in items)
    assert sum(any(t.startswith("Vai alla firma, pagina") for t in i) for i in items) == 1
    assert any("senza aspetto visibile" in w.text() for w in panel.findChildren(QLabel))
    assert all(b.accessibleName() == "Azioni sulla firma di Persona di Prova" for b in menus)
    body = panel.findChild(QScrollArea)
    assert body.widget().width() <= body.viewport().width()      # nulla finisce sotto la barra di scorrimento
    assert body.widget().minimumSizeHint().width() <= 180        # anche quando il pannello è stretto
    cut = [w.text()[:40] for w in body.widget().findChildren(QLabel)
           if w.isVisibleTo(panel) and w.height() < w.heightForWidth(w.width())]
    assert not cut, cut                                          # ogni testo ha tutte le sue righe
    places = sigview.places(tab.pdf.doc)
    seen = next(s for s in panel.report.signatures if places[s.campo].page is not None)
    unseen = next(s for s in panel.report.signatures if places[s.campo].page is None)
    tab.view.go_to(2)
    panel.placeRequested.emit(seen)
    settle()
    assert tab.view._flash[0] == places[seen.campo].page and tab.view._page == places[seen.campo].page
    panel.placeRequested.emit(unseen)                           # non c'è dove andare: lo dice
    assert win.errors and "aspetto visibile" in str(win.errors.pop())
    before = len(win.all_tabs())
    panel.revisionRequested.emit(unseen)                        # l'ultima firma copre tutto: niente scheda nuova
    assert len(win.all_tabs()) == before
    panel.revisionRequested.emit(seen)
    settle()
    assert len(win.all_tabs()) == before + 1
    assert "com'era alla firma di Persona di Prova" in win.pdf.title and not win.pdf.modified
    assert not list(win.pdf.doc[1].annots())
    win.tabs.setCurrentIndex(win.tabs.currentIndex() - 1)
    settle()
    shown = []

    def run(d):
        shown.append(d)
        assert d.list.count() == 1 and "Persona di Prova" in d.text.text() and "RSA a 2048 bit" in d.text.text()
        d._save_one()
        return 1
    monkeypatch.setattr(dialogs.CertificateDialog, "exec", run)
    out = tmp_path / "chi.cer"
    monkeypatch.setattr(win, "_ask_save", lambda *a, **k: str(out))
    panel.certRequested.emit(seen)
    assert shown and out.read_bytes() == seen.cert_der
    out2 = tmp_path / "chi.pem"
    monkeypatch.setattr(win, "_ask_save", lambda *a, **k: str(out2))
    panel.certRequested.emit(seen)
    assert out2.read_bytes().startswith(b"-----BEGIN CERTIFICATE-----")


def test_old_version_of_a_protected_document(sample, tmp_path, p12):
    pdf = PdfDoc.open(sample)
    pdf.protect("u", "o", -1)
    pdf.save(str(tmp_path / "c.pdf"))
    signing.sign_file(str(tmp_path / "c.pdf"), str(tmp_path / "c1.pdf"), p12[0], "segreta", pdf_password="o")
    signing.sign_file(str(tmp_path / "c1.pdf"), str(tmp_path / "c2.pdf"), p12[0], "segreta", pdf_password="o")
    data = (tmp_path / "c2.pdf").read_bytes()
    old = min(sigview.signed(data, "u").values(), key=lambda p: p.end)
    assert sigview.revision(data, old) == (tmp_path / "c1.pdf").read_bytes()
    assert PdfDoc.from_bytes(sigview.revision(data, old), "prima.pdf", False, "u").count == 3
    with pytest.raises(PdfError):
        PdfDoc.from_bytes(sigview.revision(data, old), "prima.pdf", False, "sbagliata")
