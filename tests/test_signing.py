"""Firma con carta (SoftHSM), Aruba e CSC (servizi finti in locale), gruppi di file, marca e lungo termine."""
import base64
import datetime
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pymupdf
import pytest

from pergamena import signing, verifica, worker
from pergamena.engine import PdfError

SOFTHSM = next((p for p in ("/usr/lib/softhsm/libsofthsm2.so", "/usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so",
                            "/usr/lib64/pkcs11/libsofthsm2.so") if os.path.exists(p)), "")
needs_card = pytest.mark.skipif(not SOFTHSM, reason="serve SoftHSM")

FILL = """
import sys, pkcs11
from pkcs11 import Attribute as A, ObjectClass as O, KeyType as K
from cryptography.hazmat.primitives.serialization import pkcs12
from pkcs11.util.rsa import decode_rsa_private_key
from cryptography.hazmat.primitives import serialization as s
key, cert, _ = pkcs12.load_key_and_certificates(open(sys.argv[2], 'rb').read(), b'segreta')
slot = next(x for x in pkcs11.lib(sys.argv[1]).get_slots(token_present=True) if x.get_token().label == 'Prova')
der = key.private_bytes(s.Encoding.DER, s.PrivateFormat.TraditionalOpenSSL, s.NoEncryption())
with slot.get_token().open(rw=True, user_pin='12345') as session:
    session.create_object({A.CLASS: O.CERTIFICATE, A.CERTIFICATE_TYPE: 0, A.TOKEN: True, A.LABEL: 'firma', A.ID: b'1',
        A.SUBJECT: cert.subject.public_bytes(), A.VALUE: cert.public_bytes(s.Encoding.DER)})
    session.create_object({**decode_rsa_private_key(der), A.TOKEN: True, A.LABEL: 'firma', A.ID: b'1', A.SIGN: True,
        A.PRIVATE: True, A.SENSITIVE: True, A.ALWAYS_AUTHENTICATE: sys.argv[3] == 'sempre'})
"""


def child(env, *args, secret):
    out = subprocess.run(worker.command(*args), input=json.dumps(secret) + "\n", env=env, capture_output=True,
                         text=True, timeout=120, encoding="utf-8")
    return out.returncode, [json.loads(line) for line in out.stdout.splitlines()], out.stderr.strip()


@pytest.fixture(params=["una volta", "sempre"])
def card(request, tmp_path, p12):
    (tmp_path / "hsm").mkdir()
    conf = tmp_path / "softhsm.conf"
    conf.write_text(f"directories.tokendir = {tmp_path / 'hsm'}\n")
    env = {**os.environ, "SOFTHSM2_CONF": str(conf)}
    subprocess.run(["softhsm2-util", "--init-token", "--free", "--label", "Prova", "--pin", "12345", "--so-pin",
                    "99999999"], env=env, check=True, capture_output=True)
    subprocess.run([sys.executable, "-c", FILL, SOFTHSM, p12[0], request.param], env=env, check=True)
    return env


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


@needs_card
def test_card_signs_many(card, tmp_path, sample, p12):
    code, said, err = child(card, "certs", SOFTHSM, secret={})
    assert code == 0, err
    (found,), = said
    assert (found["name"], found["kind"], found["valid"], found["pin"]) == ("Persona di Prova", "sign", True, "")
    base = {"kind": "card", "lib": SOFTHSM, "slot": found["slot"], "cert": found["sha"]}
    bad = tmp_path / "rotto.pdf"
    bad.write_bytes(b"non sono un PDF")
    # tre file con un solo PIN: quello rotto non ferma gli altri
    code, said, err = child(card, "sign", job(tmp_path, [sample, bad, sample], **base), secret={"pin": "12345"})
    assert code == 0, err
    assert ["error" in s for s in said] == [False, True, False]
    assert Path(said[0]["out"]).name == "campione_firmato.pdf" and said[2]["out"].endswith("(2).pdf")
    good(said[0]["out"], p12[1])
    doc = pymupdf.open(said[0]["out"])
    assert [len(list(p.widgets())) for p in doc] == [0, 0, 1]
    code, said, err = child(card, "sign", job(tmp_path, [sample], **{**base, "format": "p7m"}), secret={"pin": "12345"})
    assert code == 0 and said[0]["out"].endswith("campione.pdf.p7m"), err
    assert good(said[0]["out"], p12[1]).doc.formato == "CAdES"
    assert verifica.content(said[0]["out"])[1] == Path(sample).read_bytes()


@needs_card
def test_wrong_pin_stops_everything(card, tmp_path, sample):
    (found,), = child(card, "certs", SOFTHSM, secret={})[1]
    listing = job(tmp_path, [sample, sample], kind="card", lib=SOFTHSM, slot=found["slot"], cert=found["sha"])
    code, said, err = child(card, "sign", listing, secret={"pin": "00000"})
    assert (code, said) == (3, []) and "PIN errato" in err and "00000" not in err
    assert child(card, "certs", SOFTHSM, secret={})[1][0][0]["pin"] in ("low", "last")      # un tentativo solo
    assert not list((tmp_path / "fuori").iterdir())


# --- servizi finti

@pytest.fixture
def server():
    """Un server HTTP con le risposte decise dalla prova."""
    made = []

    def start(answer):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                status, data = answer(self.path, self.headers, body)
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args): ...
        web = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        made.append(web)
        return f"http://127.0.0.1:{web.server_port}"
    yield start
    for web in made:
        web.shutdown()


def keys(p12):
    from cryptography.hazmat.primitives.serialization import Encoding, pkcs12
    key, cert, _ = pkcs12.load_key_and_certificates(Path(p12[0]).read_bytes(), b"segreta")
    return key, cert.public_bytes(Encoding.DER)


def arss(p12, tmp_path, log, spoil=False):
    """Il servizio di Aruba, per quel che ne sappiamo dal WSDL e dalle prove pubblicate."""
    from lxml import etree

    def answer(path, headers, body):
        call = etree.fromstring(body)[0][0]
        name, get = etree.QName(call).localname, lambda t: call.findtext(f".//{t}") or ""
        log.append((name, get("otpPwd"), get("session_id")))
        if get("userPWD") != "parola" or get("typeOtpAuth") != "firma" or get("user") != "utente":
            inner = "<return><status>KO</status><description>Wrong password</description></return>"
        elif name == "listCert":
            cert = base64.b64encode(keys(p12)[1]).decode()
            inner = f"<return><app1><id>N-AS0</id><value>{cert}</value></app1><status>OK</status></return>"
        elif name == "opensession":
            inner = "<return>12345678-aaaa-bbbb-cccc-1234567890ab</return>" if get("otpPwd") == "11223344" else \
                "<return>KO-0004</return>"
        elif name == "closesession":
            inner = "<return>OK</return>"
        else:
            assert get("certID") == "N-AS0" and get("session_id")
            source, out = tmp_path / "ricevuto.pdf", tmp_path / "reso"
            source.write_bytes(base64.b64decode(get("binaryinput")))
            kind = "pdf" if name == "pdfsignatureV2" else "p7m"
            signing.sign_file(str(source), str(out), p12[0], "segreta", fmt=kind)
            data = out.read_bytes()
            if spoil:
                data = data.replace(b"%PDF-1", b"%PDF-2", 1)
            inner = (f"<return><binaryoutput>{base64.b64encode(data).decode()}</binaryoutput><status>OK</status>"
                     "<return_code>0000</return_code></return>")
        return 200, (f'<S:Envelope xmlns:S="http://schemas.xmlsoap.org/soap/envelope/"><S:Body><n:{name}Response '
                     f'xmlns:n="http://arubasignservice.arubapec.it/">{inner}</n:{name}Response></S:Body>'
                     "</S:Envelope>").encode()
    return answer


def go(job_path, secret):
    said = []
    signing.run(json.loads(Path(job_path).read_text()), secret, said.append)
    return said


@pytest.mark.parametrize("fmt", ["pdf", "p7m"])
def test_aruba(server, tmp_path, sample, p12, fmt):
    log = []
    url = server(arss(p12, tmp_path, log))
    asked = job(tmp_path, [sample, sample], kind="aruba", url=url, user="utente", format=fmt)
    said = go(asked, {"pin": "parola", "otp": "11223344"})
    assert [s.get("who") for s in said] == ["Persona di Prova"] * 2, said
    good(said[1]["out"], p12[1])
    # un codice solo, usato una volta, e sessione chiusa alla fine
    assert [c[0] for c in log].count("opensession") == 1 and [c[1] for c in log if c[1]] == ["11223344"]
    assert log[-1][0] == "closesession"


def test_aruba_refusals(server, tmp_path, sample, p12):
    log = []
    asked = job(tmp_path, [sample, sample], kind="aruba", url=server(arss(p12, tmp_path, log)), user="utente")
    with pytest.raises(signing.Halt, match="password"):
        go(asked, {"pin": "altra", "otp": "11223344"})
    assert [c[0] for c in log] == ["listCert"]          # il codice OTP non è stato consumato
    with pytest.raises(signing.Halt, match="OTP"):
        go(asked, {"pin": "parola", "otp": "000000"})
    assert [c[0] for c in log].count("opensession") == 1
    asked = job(tmp_path, [sample], kind="aruba", url=server(arss(p12, tmp_path, [], spoil=True)), user="utente")
    said = go(asked, {"pin": "parola", "otp": "11223344"})
    assert "non corrisponde" in said[0]["error"] and not list((tmp_path / "fuori").iterdir())
    with pytest.raises(signing.Halt, match="https"):
        go(job(tmp_path, [sample], kind="aruba", url="http://example.org", user="u"), {})


@pytest.mark.parametrize("way", ["basic", "oauth2client"])
def test_csc(server, tmp_path, sample, p12, way):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, utils
    log = []

    def answer(path, headers, body):
        name = path.removeprefix("/csc/v1/")
        log.append(name)
        key, cert = keys(p12)
        if name == "oauth2/token":
            return 200, json.dumps({"access_token": "gettone" if b"client_secret=parola" in body else ""}).encode()
        ask = json.loads(body)
        if name == "info":
            return 200, json.dumps({"authType": [way]}).encode()
        if name == "auth/login":
            ok = headers["Authorization"] == "Basic " + base64.b64encode(b"utente:parola").decode()
            return (200, b'{"access_token": "gettone"}') if ok else (401, b'{"error_description": "no"}')
        assert headers["Authorization"] == "Bearer gettone"
        if name == "credentials/list":
            return 200, b'{"credentialIDs": ["uno"]}'
        if name == "credentials/info":
            return 200, json.dumps({"cert": {"certificates": [base64.b64encode(cert).decode()]}, "multisign": 2,
                                    "key": {"algo": ["1.2.840.113549.1.1.11"]}}).encode()
        if name == "credentials/authorize":
            assert ask["numSignatures"] == len(ask["hash"]) == 2
            ok = (ask["PIN"], ask["OTP"]) == ("1234", "777")
            return (200, b'{"SAD": "via"}') if ok else (400, b'{"error": "otp"}')
        assert name == "signatures/signHash" and ask["SAD"] == "via"
        how = padding.PKCS1v15(), utils.Prehashed(hashes.SHA256())
        made = [key.sign(base64.b64decode(h), *how) for h in ask["hash"]]
        return 200, json.dumps({"signatures": [base64.b64encode(m).decode() for m in made]}).encode()
    url = server(answer)
    other = tmp_path / "altro.pdf"
    pymupdf.open(sample).save(other)
    asked = job(tmp_path, [sample, other], kind="csc", url=url, user="utente")
    said = go(asked, {"password": "parola", "pin": "1234", "otp": "777"})
    assert sorted(s["n"] for s in said) == [0, 1] and all("out" in s for s in said), said
    for s in said:
        good(s["out"], p12[1])
    assert log.count("credentials/authorize") == 1
    with pytest.raises(signing.Halt, match="Non ho riprovato"):
        go(asked, {"password": "parola", "pin": "1234", "otp": "000"})
    assert log.count("credentials/authorize") == 2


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
    d.way.setCurrentIndex(d.way.findData("p12"))
    assert not d.cert.isVisible() and d.file.isVisible() and d.ok.text() == "Firma 3 file"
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


@needs_card
def test_window_with_a_card(window, card, tmp_path, sample, p12, monkeypatch):
    monkeypatch.setenv("SOFTHSM2_CONF", card["SOFTHSM2_CONF"])
    monkeypatch.setitem(__import__("pergamena.settings").settings.DEFAULTS, "sign_driver", SOFTHSM)
    other = tmp_path / "altro.pdf"
    other.write_bytes(Path(sample).read_bytes())
    d = window([sample, other])
    assert d.way.currentData() == "card"
    assert until(lambda: d.cert.count() and d.proc is None), d.about.text()
    assert "Persona di Prova" in d.cert.currentText() and d.about.text()
    d._submit()
    assert "PIN" in d.error.text()
    d.pin.setText("00000")
    d._submit()
    assert until(lambda: d.proc is None and d.card_tools.isEnabled())
    assert "PIN" in d.error.text() and not d.made, d.error.text()       # sbagliato: fermo tutto, nessun altro tentativo
    assert all(t.startswith("– ") for t in lines(d)), lines(d)
    d.pin.setText("12345")
    d._submit()
    assert until(lambda: d.proc is None and d.stage == "done"), (d.error.text(), lines(d))
    assert len(d.made) == 2
    for out in d.made:
        good(out, p12[1])
