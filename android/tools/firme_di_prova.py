"""Crea i PDF firmati di prova e gli esiti attesi, calcolati da P7MReader stesso: i test Android li confrontano.

Uso: python android/tools/firme_di_prova.py /percorso/di/P7MReader   (nell'ambiente con i suoi requirements.txt)
Certificati e nomi sono inventati. Non usa la rete.
"""
import asyncio
import base64
import datetime as dt
import io
import json
import os
import pathlib
import sys

OUT = pathlib.Path(__file__).resolve().parents[1] / "app" / "src" / "test" / "resources" / "firme"
os.environ.update(QT_QPA_PLATFORM="offscreen", P7MREADER_LANG="it")
sys.path.insert(0, sys.argv[1])
os.chdir(sys.argv[1])
import P7MReader as P  # noqa: E402
from asn1crypto import cms as ac_cms, core as ac, keys as ak, x509 as ax  # noqa: E402
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization as ser  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa  # noqa: E402
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID, ObjectIdentifier  # noqa: E402
from pyhanko.pdf_utils import generic, writer  # noqa: E402
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter  # noqa: E402
from pyhanko.pdf_utils.reader import PdfFileReader  # noqa: E402
from pyhanko.sign import fields, signers, timestamps  # noqa: E402
from pyhanko_certvalidator.registry import SimpleCertificateStore  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
DAY = dt.timedelta(days=1)
QC, SSCD, TYPE_SIGN = "0.4.0.1862.1.1", "0.4.0.1862.1.4", "0.4.0.1862.1.6.1"


def oid(s):
    return ac.ObjectIdentifier(s).dump()


def seq(*parts):
    body = b"".join(parts)
    head = bytes([len(body)]) if len(body) < 128 else bytes([0x81, len(body)])
    return b"\x30" + head + body


QUALIFIED = seq(seq(oid(QC)), seq(oid(SSCD)), seq(oid("0.4.0.1862.1.6"), seq(oid(TYPE_SIGN))))


def issue(cn, issuer=None, *, ca=False, start=NOW - 30 * DAY, end=NOW + 700 * DAY, key=None, qualified=False, tsa=False, usage=(True, True)):
    key = key or rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "IT"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Prova"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    parent, parent_key = (issuer[0].subject, issuer[1]) if issuer else (name, key)
    b = (x509.CertificateBuilder().subject_name(name).issuer_name(parent).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(start).not_valid_after(end)
         .add_extension(x509.BasicConstraints(ca, None), True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(parent_key.public_key()), False)
         .add_extension(x509.KeyUsage(usage[0] and not ca, usage[1] and not ca, not any(usage), False, False, ca, ca, False, False), True))
    if tsa:
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.TIME_STAMPING]), True)
    if qualified:
        b = b.add_extension(x509.UnrecognizedExtension(ObjectIdentifier("1.3.6.1.5.5.7.1.3"), QUALIFIED), False)
    return b.sign(parent_key, hashes.SHA256()), key


def der(c):
    return c.public_bytes(ser.Encoding.DER)


def store(*certs):
    s = SimpleCertificateStore()
    s.register_multiple([ax.Certificate.load(der(c)) for c in certs])
    return s


def signer(pair, *chain, pss=False):
    info = ak.PrivateKeyInfo.load(pair[1].private_bytes(ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
    return signers.SimpleSigner(ax.Certificate.load(der(pair[0])), info, store(*[c[0] for c in chain]), prefer_pss=pss)


def blank():
    w = writer.PdfFileWriter()
    font = generic.DictionaryObject({generic.pdf_name("/Type"): generic.pdf_name("/Font"), generic.pdf_name("/Subtype"): generic.pdf_name("/Type1"),
                                     generic.pdf_name("/BaseFont"): generic.pdf_name("/Helvetica")})
    res = generic.DictionaryObject({generic.pdf_name("/Font"): generic.DictionaryObject({generic.pdf_name("/F1"): font})})
    body = w.add_object(generic.StreamObject(stream_data=b"BT /F1 20 Tf 50 700 Td (Contratto di prova) Tj ET"))
    page = writer.PageObject(contents=body, media_box=generic.ArrayObject(map(generic.NumberObject, (0, 0, 595, 842))), resources=res)
    w.insert_page(page)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def sign(data, who, name="Firma1", stamper=None, md="sha256", sub=fields.SigSeedSubFilter.PADES, **kw):
    w = IncrementalPdfFileWriter(io.BytesIO(data))
    n = int(name[-1])
    fields.append_signature_field(w, fields.SigFieldSpec(name, box=(50, 100 * n, 250, 100 * n + 60)))
    meta = signers.PdfSignatureMetadata(field_name=name, md_algorithm=md, subfilter=sub, reason="Prova", location="Roma", **kw)
    return signers.sign_pdf(w, meta, signer=who, timestamper=stamper).getvalue()


def stamper(pair, *chain):
    info = ak.PrivateKeyInfo.load(pair[1].private_bytes(ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
    return timestamps.DummyTimeStamper(ax.Certificate.load(der(pair[0])), info, store(*[c[0] for c in chain]))


def later(data, change):
    w = IncrementalPdfFileWriter(io.BytesIO(data))
    change(w)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def add_note(w):
    page = w.root["/Pages"]["/Kids"][0]
    note = generic.DictionaryObject({generic.pdf_name("/Type"): generic.pdf_name("/Annot"), generic.pdf_name("/Subtype"): generic.pdf_name("/Text"),
                                     generic.pdf_name("/Rect"): generic.ArrayObject(map(generic.NumberObject, (300, 300, 320, 320))),
                                     generic.pdf_name("/Contents"): generic.pdf_string("aggiunta dopo")})
    page["/Annots"].append(w.add_object(note))
    w.update_container(page["/Annots"])


def with_field(data):
    def change(w):
        page = w.root["/Pages"]["/Kids"][0]
        N, D = generic.pdf_name, generic.DictionaryObject
        ref = w.add_object(D({N("/Type"): N("/Annot"), N("/Subtype"): N("/Widget"), N("/FT"): N("/Tx"), N("/T"): generic.pdf_string("nome"),
                              N("/Rect"): generic.ArrayObject(map(generic.NumberObject, (50, 500, 250, 520))), N("/F"): generic.NumberObject(4)}))
        page[N("/Annots")] = generic.ArrayObject([ref])
        w.update_container(page)
        w.root[N("/AcroForm")] = D({N("/Fields"): generic.ArrayObject([ref])})
        w.update_root()
    return later(data, change)


def fill(w):
    f = w.root["/AcroForm"]["/Fields"][0]
    f[generic.pdf_name("/V")] = generic.pdf_string("Ada")
    w.update_container(f)


def change_font(w):
    font = w.root["/Pages"]["/Kids"][0]["/Resources"]["/Font"]
    font["/F1"][generic.pdf_name("/BaseFont")] = generic.pdf_name("/Symbol")
    w.update_container(font["/F1"])


def add_page(w):
    body = w.add_object(generic.StreamObject(stream_data=b"q Q"))
    w.insert_page(writer.PageObject(contents=body, media_box=generic.ArrayObject(map(generic.NumberObject, (0, 0, 595, 842)))))


def rewrite_text(w):
    page = w.root["/Pages"]["/Kids"][0]
    page[generic.pdf_name("/Contents")] = w.add_object(generic.StreamObject(stream_data=b"BT /F1 20 Tf 50 700 Td (Contratto cambiato) Tj ET"))
    w.update_container(page)


def tl_service(cert, kind, periods):
    b64 = base64.b64encode(der(cert)).decode()

    def body(status, start):
        return (f"<ServiceTypeIdentifier>http://uri.etsi.org/TrstSvc/Svctype/{kind}</ServiceTypeIdentifier><ServiceName><Name xml:lang=\"it\">"
                f"CN={cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value}</Name></ServiceName><ServiceDigitalIdentity><DigitalId>"
                f"<X509Certificate>{b64}</X509Certificate></DigitalId></ServiceDigitalIdentity><ServiceStatus>http://uri.etsi.org/TrstSvc/"
                f"TrustedList/Svcstatus/{status}</ServiceStatus><StatusStartingTime>{start:%Y-%m-%dT%H:%M:%SZ}</StatusStartingTime>")

    head, *old = periods
    history = "".join(f"<ServiceHistoryInstance>{body(*p)}</ServiceHistoryInstance>" for p in old)
    return f"<TSPService><ServiceInformation>{body(*head)}</ServiceInformation><ServiceHistory>{history}</ServiceHistory></TSPService>"


def trust_list(*services):
    return ('<?xml version="1.0" encoding="UTF-8"?><TrustServiceStatusList xmlns="http://uri.etsi.org/02231/v2#"><SchemeInformation>'
            f"<TSLSequenceNumber>1</TSLSequenceNumber><ListIssueDateTime>{NOW:%Y-%m-%dT%H:%M:%SZ}</ListIssueDateTime><NextUpdate><dateTime>"
            f"{NOW + 900 * DAY:%Y-%m-%dT%H:%M:%SZ}</dateTime></NextUpdate></SchemeInformation><TrustServiceProviderList><TrustServiceProvider>"
            '<TSPInformation><TSPName><Name xml:lang="it">Prestatore di prova</Name></TSPName></TSPInformation><TSPServices>'
            + "".join(services) + "</TSPServices></TrustServiceProvider></TrustServiceProviderList></TrustServiceStatusList>").encode()


root = issue("Radice di prova", ca=True, start=NOW - 3000 * DAY, end=NOW + 3000 * DAY)
qca = issue("CA qualificata di prova", ca=True, start=NOW - 3000 * DAY, end=NOW + 3000 * DAY)
gone = issue("CA ritirata di prova", ca=True, start=NOW - 3000 * DAY, end=NOW + 3000 * DAY)
sub = issue("CA intermedia di prova", root, ca=True)
tsa = issue("TSA di prova", root, tsa=True, usage=(True, False))
qtsa_ca = issue("CA marche di prova", ca=True, start=NOW - 3000 * DAY, end=NOW + 3000 * DAY)
qtsa = issue("TSA qualificata di prova", qtsa_ca, tsa=True, usage=(True, False))
user = issue("Ada Prova", sub)
qualified = issue("Ada Qualificata", qca, qualified=True)
LIST = trust_list(tl_service(qca[0], "CA/QC", [("granted", NOW - 2000 * DAY)]),
                  tl_service(gone[0], "CA/QC", [("withdrawn", NOW - 10 * DAY), ("granted", NOW - 2000 * DAY)]),
                  tl_service(qtsa_ca[0], "TSA/QTST", [("granted", NOW - 2000 * DAY)]))
expired = issue("Ada Scaduta", root, start=NOW - 400 * DAY, end=NOW - 100 * DAY)
plain, one = blank(), None
one = sign(plain, signer(user, sub))

CASES = {
    "catena": one,
    "autofirmato": sign(plain, signer(issue("Ada Sola"))),
    "radice_ignota": sign(plain, signer(issue("Ada Ignota", (x := issue("Radice ignota", ca=True))), x)),
    "emittente_assente": sign(plain, signer(issue("Ada Orfana", x))),
    "alterato": one.replace(b"Contratto di prova", b"Contratto di truff", 1) if b"Contratto di prova" in one else None,
    "nota_aggiunta": later(one, add_note),
    "testo_cambiato": later(one, rewrite_text),
    "due_firme": sign(one, signer(qualified, qca), "Firma2"),
    "qualificata": sign(plain, signer(qualified, qca)),
    "ca_ritirata": sign(plain, signer(issue("Ada Ritirata", gone, qualified=True), gone)),
    "non_qualificata": sign(plain, signer(issue("Ada Avanzata", qca), qca)),
    "scaduto": sign(plain, signer(expired, root)),
    "marca": sign(plain, signer(user, sub), stamper=stamper(tsa, root)),
    "marca_qualificata": sign(plain, signer(qualified, qca), stamper=stamper(qtsa, qtsa_ca)),
    "marca_ignota": sign(plain, signer(user, sub), stamper=stamper(issue("TSA ignota", x, tsa=True), x)),
    "ecdsa": sign(plain, signer(issue("Ada Curva", root, key=ec.generate_private_key(ec.SECP256R1())), root)),
    "pss": sign(plain, signer(user, sub, pss=True), md="sha512"),
    "sha1": sign(plain, signer(user, sub), md="sha1", sub=fields.SigSeedSubFilter.ADOBE_PKCS7_DETACHED),
    "uso_errato": sign(plain, signer(issue("Ada Cifra", root, usage=(False, False)), root)),
    "marca_documento": asyncio.run(signers.PdfTimeStamper(stamper(tsa, root)).async_timestamp_pdf(
        IncrementalPdfFileWriter(io.BytesIO(one)), "sha256")).getvalue(),
    "certificazione": sign(plain, signer(user, sub), certify=True, docmdp_permissions=fields.MDPPerm.NO_CHANGES),
}
CASES["marca_ignota_scaduto"] = sign(plain, signer(expired, root), stamper=stamper(issue("TSA inventata", x, tsa=True), x))
form = sign(with_field(plain), signer(user, sub))
CASES["modulo_compilato"] = later(form, fill)
CASES["modulo_certificato"] = later(sign(with_field(plain), signer(user, sub), certify=True, docmdp_permissions=fields.MDPPerm.NO_CHANGES), fill)
CASES["modulo_ammesso"] = later(sign(with_field(plain), signer(user, sub), certify=True, docmdp_permissions=fields.MDPPerm.FILL_FORMS), fill)
CASES["certificazione_firmata"] = sign(sign(plain, signer(user, sub), certify=True, docmdp_permissions=fields.MDPPerm.FILL_FORMS), signer(qualified, qca), "Firma2")
CASES["certificazione_marca"] = asyncio.run(signers.PdfTimeStamper(stamper(tsa, root)).async_timestamp_pdf(
    IncrementalPdfFileWriter(io.BytesIO(CASES["certificazione"])), "sha256")).getvalue()
CASES["annotazioni_permesse"] = later(sign(plain, signer(user, sub), certify=True, docmdp_permissions=fields.MDPPerm.ANNOTATE), add_note)
CASES["annotazioni_permesse_testo"] = later(sign(plain, signer(user, sub), certify=True, docmdp_permissions=fields.MDPPerm.ANNOTATE), rewrite_text)
CASES["carattere_cambiato"] = later(one, change_font)
CASES["pagina_aggiunta"] = later(one, add_page)
CASES["certificazione_nota"] = later(CASES["certificazione"], add_note)



def envelope(data, who, detached=False, tst=None):
    return asyncio.run(who.async_sign_general_data(data, "sha256", detached=detached, timestamper=tst)).dump()


def counter(data, who, key):
    """Aggiunge una controfirma alla prima firma della busta. Per RFC 5652 non contiene l'attributo content-type."""
    ci = ac_cms.ContentInfo.load(data)
    si = ci["content"]["signer_infos"][0]
    inner = ac_cms.ContentInfo.load(envelope(si["signature"].native, who, True))["content"]["signer_infos"][0]
    inner["signed_attrs"] = [a for a in inner["signed_attrs"] if a["type"].native != "content_type"]
    signed = b"\x31" + inner["signed_attrs"].dump(force=True)[1:]
    inner["signature"] = key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    si["unsigned_attrs"] = [{"type": "1.2.840.113549.1.9.6", "values": [inner]}]
    known = {c.dump() for c in ci["content"]["certificates"]}
    for c in [who.signing_cert, *who.cert_registry]:
        if c.dump() not in known:
            ci["content"]["certificates"].append(ac_cms.CertificateChoices("certificate", c))
    return ci.dump(force=True)


ENVELOPES = {
    "busta": envelope(plain, signer(qualified, qca)),
    "busta_doppia": envelope(envelope(plain, signer(user, sub)), signer(qualified, qca)),
    "busta_base64": base64.encodebytes(envelope(plain, signer(user, sub))),
    "busta_marcata": envelope(plain, signer(user, sub), tst=stamper(tsa, root)),
    "busta_alterata": envelope(b"Paga 100 euro", signer(user, sub)).replace(b"Paga 100", b"Paga 900"),
    "busta_staccata": envelope(plain, signer(user, sub), True),
    "busta_controfirmata": counter(envelope(plain, signer(user, sub)), signer(qualified, qca), qualified[1]),
}

P.IMP.d["revoca"] = False
A = P.ARCHIVIO
A._tsl_letta = (*P.leggi_tsl(LIST), "prova", "")
A._di_sistema = [ax.Certificate.load(der(root[0]))]
A.scarica = lambda url: None
A.ricarica()

OUT.mkdir(parents=True, exist_ok=True)
expected = {"now": int(NOW.timestamp()) + 60, "files": {}}
names = P._per_nome()
for name, data in {**{f"{k}.pdf": v for k, v in CASES.items()}, **{f"{k}.p7m": v for k, v in ENVELOPES.items()}}.items():
    if data is None:
        raise SystemExit(f"caso {name} non costruito")
    path = OUT / name
    path.write_bytes(data)
    res = P.RisultatoDoc(percorso=str(path))
    asyncio.run(P.analizza_pdf(res) if name.endswith(".pdf") else P.analizza_p7m(res))
    if res.errore:
        raise SystemExit(f"{name}: {res.errore}")
    expected["files"][name] = [{
        "field": f.campo, "kind": f.tipo, "level": f.livello, "signer": f.firmatario, "state": f.stato, "indication": f.indicazione, "sub": f.sotto_indicazione,
        "checks": {(c.codice or names.get(c.nome, c.nome)): c.stato for c in f.controlli},
        "value": next((c.valore for c in f.controlli if c.codice == "qualificazione"), ""), "outcome": f.esito} for f in res.firme]
    print(name, [(f["state"], f["sub"], f["value"], f["outcome"][:90]) for f in expected["files"][name]])
(OUT / "attesi.json").write_text(json.dumps(expected, ensure_ascii=False, indent=1), encoding="utf-8")
(OUT / "lista.xml").write_bytes(LIST)
(OUT / "radice.der").write_bytes(der(root[0]))
services, meta = P.leggi_tsl((pathlib.Path(sys.argv[1]) / "TSL-IT.xml").read_bytes())
print("Trusted List", meta["numero"], len(services), sum(len(s.storia) for s in services))
