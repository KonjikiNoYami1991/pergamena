"""Firma con un certificato in un file: gruppi di file, marca temporale e lungo termine."""
import datetime
import json
import subprocess
from pathlib import Path

import pymupdf
import pytest

from pergamena import signing, verifica, worker
from pergamena.engine import PdfError

def job(tmp_path, files, **more):
    (tmp_path / "fuori").mkdir(exist_ok=True)
    data = {"format": "pdf", "files": [{"src": str(f)} for f in files], "folder": str(tmp_path / "fuori"),
            "page": "last", "corner": [1, 1], **more}
    path = tmp_path / "lavoro.json"
    path.write_text(json.dumps(data))
    return str(path)


def good(path, pem, *, level="ok"):
    rep = verifica.verify(path, trusted=[pem], online=False)
    assert rep.intact and rep.level == level, rep.summary
    return rep


def go(job_path, secret):
    said = []
    signing.run(json.loads(Path(job_path).read_text()), secret, said.append)
    return said


def test_long_term(tmp_path, monkeypatch):
    """PAdES a lungo termine con una piccola autorità di prova: certificati, CRL e marca dentro il PDF."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from pyhanko.keys import load_cert_from_pemder, load_private_key_from_pemder_data
    from pyhanko.sign.timestamps import DummyTimeStamper
    now = datetime.datetime.now(datetime.UTC)
    day = datetime.timedelta(days=1)
    who = lambda n: x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, n)])   # noqa: E731
    new = lambda: rsa.generate_private_key(public_exponent=65537, key_size=2048)   # noqa: E731

    def issue(name, key, serial, usage, more=(), issuer=None, by=None):
        b = (x509.CertificateBuilder().subject_name(who(name)).issuer_name(who(issuer or name)).serial_number(serial)
             .public_key(key.public_key()).not_valid_before(now - day).not_valid_after(now + 30 * day)
             .add_extension(x509.KeyUsage(*(n in usage for n in (0, 1, 2, 3, 4, 5, 6, 7, 8))), True)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key((by or key).public_key()), False))
        for ext, critical in more:
            b = b.add_extension(ext, critical)
        return b.sign(by or key, hashes.SHA256())
    ca_key, key, tsa_key = new(), new(), new()
    ca = issue("CA di Prova", ca_key, 1, (5, 6), [(x509.BasicConstraints(True, None), True)])
    point = (x509.CRLDistributionPoints([x509.DistributionPoint(
        [x509.UniformResourceIdentifier("http://crl.example/ca.crl")], None, None, None)]), False)
    cert = issue("Persona di Prova", key, 2, (1,), [point], "CA di Prova", ca_key)
    tsa = issue("Marca di Prova", tsa_key, 3, (0,), [
        point, (x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.TIME_STAMPING]), True)], "CA di Prova", ca_key)
    crl = (x509.CertificateRevocationListBuilder().issuer_name(who("CA di Prova")).last_update(now - day / 2)
           .next_update(now + 5 * day).add_extension(x509.CRLNumber(1), False)
           .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
           .sign(ca_key, hashes.SHA256()))
    der = serialization.Encoding.DER
    (tmp_path / "f.p12").write_bytes(pkcs12.serialize_key_and_certificates(
        b"f", key, cert, [ca], serialization.BestAvailableEncryption(b"x")))
    (tmp_path / "ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "tsa.der").write_bytes(tsa.public_bytes(der))
    from asn1crypto import crl as asn1crl
    from pyhanko_certvalidator import fetchers
    from pyhanko_certvalidator.registry import SimpleCertificateStore

    class Crls:
        async def fetch(self, cert, *, use_deltas=None): return [asn1crl.CertificateList.load(crl.public_bytes(der))]
        def fetched_crls(self): return [asn1crl.CertificateList.load(crl.public_bytes(der))]
        def fetched_crls_for_cert(self, cert): return self.fetched_crls()

    class Ocsps:
        def fetched_responses(self): return []

    class Certs:
        def fetched_certs(self): return []

    class Backend(fetchers.FetcherBackend):
        def get_fetchers(self): return fetchers.Fetchers(Ocsps(), Crls(), Certs())
        async def close(self): ...
    monkeypatch.setattr("pyhanko_certvalidator.context._default_fetcher_backend", Backend)
    chain = SimpleCertificateStore()
    chain.register(load_cert_from_pemder(str(tmp_path / "ca.pem")))
    stamper = DummyTimeStamper(load_cert_from_pemder(str(tmp_path / "tsa.der")), load_private_key_from_pemder_data(
        tsa_key.private_bytes(der, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), None), chain)
    monkeypatch.setattr(signing, "_stamper", lambda *a: stamper)
    monkeypatch.setattr(verifica, "chain", lambda cert, others, trusted: (
        [load_cert_from_pemder(str(tmp_path / "ca.pem"))], others))
    doc = pymupdf.open()
    doc.new_page()
    doc.save(tmp_path / "a.pdf")
    asked = job(tmp_path, [tmp_path / "a.pdf"], kind="p12", p12=str(tmp_path / "f.p12"), tsa="http://x", ltv=True)
    said = go(asked, {"pin": "x"})
    assert said[0]["note"] == "", said
    data = Path(said[0]["out"]).read_bytes()
    assert b"/DSS" in data and b"/ETSI.RFC3161" in data
    rep = verifica.verify(said[0]["out"], trusted=[str(tmp_path / "ca.pem")], online=False)
    assert rep.intact and [f.tipo for f in rep.signatures].count("Firma") == 1, rep.summary


def test_password_never_over_http():
    with pytest.raises(PdfError, match="in chiaro"):
        signing._stamper("http://tsa.example", "utente", "parola")


# --- la finestra
def settle(ms=40):
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(test, seconds=60):
    for _ in range(seconds * 20):
        if test():
            return True
        settle(50)
    return False


def lines(d):
    return [d.list.item(k).text() for k in range(d.list.count())]


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    from pergamena import signdialog
    from pergamena.settings import Settings
    (tmp_path / "firmati").mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(tmp_path / "firmati"))
    made = []

    def make(files, **kw):
        d = signdialog.SignDialog(None, Settings(), [str(f) for f in files], **kw)
        made.append(d)
        d.show()
        return d
    yield make
    for d in made:
        d.halt()
        d.close()
        d.deleteLater()


def test_window_signs_a_list_and_retries_the_failed(window, tmp_path, sample, p12):
    broken = tmp_path / "rotto.pdf"
    broken.write_bytes(b"%PDF-1.4 non lo sono davvero")
    second = tmp_path / "secondo.pdf"
    second.write_bytes(Path(sample).read_bytes())
    d = window([sample, broken, second])
    assert d.file.isVisible() and d.ok.text() == "Firma 3 file" and not hasattr(d, "way")
    d._submit()
    assert "certificato" in d.error.text() and d.proc is None
    d.file.edit.setText(p12[0])
    d.pin.setText("segreta")
    d._submit()
    assert d.pin.text() == ""                                   # non resta scritta nella finestra
    assert until(lambda: d.proc is None)
    said = lines(d)
    assert said[0].startswith("✓ campione.pdf: firmato da Persona di Prova") and said[1].startswith("✕ rotto.pdf:")
    assert said[2].startswith("✓ secondo.pdf") and len(d.made) == 2 and d.failed == [1]
    assert d.ok.text() == "Riprova 1 file" and "2 file su 3" in d.state.text()
    for out in d.made:
        good(out, p12[1])
    assert Path(sample).read_bytes().count(b"/ByteRange") == 0  # gli originali non cambiano
    # si aggiusta il file e si riprova solo quello
    broken.write_bytes(Path(sample).read_bytes())
    d.pin.setText("segreta")
    d._submit()
    assert until(lambda: d.proc is None)
    assert len(d.made) == 3 and d.stage == "done" and d.ok.text() == "Chiudi" and "tutti i 3" in d.state.text()
    assert sorted(p.name for p in (tmp_path / "firmati").iterdir()) == [
        "campione_firmato.pdf", "rotto_firmato.pdf", "secondo_firmato.pdf"]


def test_only_a_certificate_file_signs(tmp_path, sample, p12):
    """Carta e firma remota non ci sono più: una richiesta vecchia viene rifiutata con parole chiare."""
    said = []
    for kind in ("card", "aruba", "csc"):
        with pytest.raises(signing.Halt, match="certificato in un file"):
            signing.run({"kind": kind, "format": "pdf", "files": [{"src": sample, "out": str(tmp_path / "x.pdf")}]},
                        {"pin": "12345"}, said.append)
    assert not said and not (tmp_path / "x.pdf").exists()
    code = subprocess.run(worker.command("certs", "qualcosa"), input="{}\n", capture_output=True, text=True,
                          timeout=120).returncode
    assert code != 0


def test_settings_saved_by_older_versions_are_harmless(app, tmp_path, sample, p12):
    from pergamena import signdialog
    from pergamena.settings import Settings
    old = Settings()
    for key, value in (("sign_way", "aruba"), ("sign_driver", "C:/Windows/System32/bit4xpki.dll"),
                       ("sign_app", "C:/GoSign.lnk"), ("aruba_user", "utente"), ("csc_url", "https://csc.example"),
                       ("csc_user", "u"), ("csc_signer", "s"), ("csc_credential", "c"), ("sign_format", "p7m")):
        old._q.setValue(key, value)
    old.sync()
    d = signdialog.SignDialog(None, Settings(), [sample])
    assert d.format.currentData() == "p7m" and d.file.isVisibleTo(d) and d.pin.isVisibleTo(d)
    d.close()
    d.deleteLater()
