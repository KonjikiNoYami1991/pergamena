import datetime
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# le prove leggono i testi in italiano; le altre lingue le prova test_i18n
os.environ["PERGAMENA_LANG"] = os.environ.get("PERGAMENA_PROVE_LINGUA", "it")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from pergamena import settings


@pytest.fixture(scope="session", autouse=True)
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def clean_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setitem(settings.DEFAULTS, "verify_online", False)      # le prove non usano la rete


def envelope(path, data, p12):
    """Busta CAdES con dentro `data`, come i .p7m della PA."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs7, pkcs12
    key, cert, _ = pkcs12.load_key_and_certificates(Path(p12).read_bytes(), b"segreta")
    path.write_bytes(pkcs7.PKCS7SignatureBuilder().set_data(data).add_signer(cert, key, hashes.SHA256())
                     .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary]))
    return str(path)


def build_pdf(path, pages=3, rotation=0):
    doc = pymupdf.open()
    for n in range(pages):
        page = doc.new_page(width=420, height=595)
        page.insert_text((50, 80), f"Pagina numero {n + 1}", fontsize=18, fontname="hebo")
        page.insert_text((50, 110), "Prima riga con Codice SEGRETO123 dentro", fontsize=11)
        page.insert_text((50, 124), "Seconda riga vicina, da non toccare", fontsize=11)
        page.insert_text((50, 138), "Terza riga: perché no?", fontsize=11)
        pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 60, 40), False)
        pix.set_rect(pix.irect, (200, 40, 40))
        page.insert_image((50, 200, 170, 280), pixmap=pix)
        page.set_rotation(rotation)
    doc.set_metadata({"title": "Prova SEGRETO123"})
    doc.save(path)
    doc.close()
    return str(path)


@pytest.fixture
def sample(tmp_path):
    return build_pdf(tmp_path / "campione.pdf")


@pytest.fixture
def p12(tmp_path):
    """Certificato autofirmato usato solo nei test."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Persona di Prova")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.KeyUsage(True, True, False, False, False, False, False, False, False), True)
            .sign(key, hashes.SHA256()))
    p12_path, pem = tmp_path / "prova.p12", tmp_path / "prova.pem"
    p12_path.write_bytes(pkcs12.serialize_key_and_certificates(
        b"prova", key, cert, None, serialization.BestAvailableEncryption(b"segreta")))
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return str(p12_path), str(pem)
