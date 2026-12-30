"""Ciò che il pannello Firme mostra oltre all'esito: dove sta una firma nella pagina, com'era il documento
quando è stata messa, e il certificato con la catena che il file porta con sé. Non decide nulla sulla validità:
quello resta al motore di verifica."""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import pymupdf

from .engine import PdfError
from .i18n import tr


@dataclass
class Place:
    """Un campo firma del PDF: `page` e `rect` mancano quando la firma non ha un aspetto visibile."""
    name: str
    page: int | None = None
    rect: pymupdf.Rect | None = None


@dataclass
class Signed:
    """La parte di file coperta da una firma."""
    name: str
    end: int                        # fin dove arrivano i byte firmati
    whole: bool                     # dopo non c'è altro: il documento è ancora quello firmato
    certs: list[bytes] = field(default_factory=list)       # i certificati chiusi nella firma, in DER


def places(doc: pymupdf.Document) -> dict[str, Place]:
    """I campi firma già firmati, per nome."""
    out: dict[str, Place] = {}
    if not doc.is_pdf:
        return out
    for i in range(doc.page_count):
        page = doc[i]
        for w in page.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
            if doc.xref_get_key(w.xref, "V")[0] == "null":
                continue
            seen = w.rect.width > 1 and w.rect.height > 1
            out[w.field_name or ""] = Place(w.field_name or "", i, pymupdf.Rect(w.rect)) if seen else Place(
                w.field_name or "")
    return out


def signed(data: bytes, password: str = "") -> dict[str, Signed]:
    """Per ogni firma del PDF: fin dove copre il file e quali certificati contiene."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    try:
        reader = PdfFileReader(io.BytesIO(data), strict=False)
        if reader.encrypted:
            reader.decrypt(password or "")
        found = list(reader.embedded_signatures)
    except Exception as exc:
        raise PdfError(tr("Non riesco a leggere le firme di questo file: {0}").format(exc)) from exc
    out: dict[str, Signed] = {}
    for sig in found:
        try:
            ranges = [int(v) for v in sig.byte_range]
            end = ranges[2] + ranges[3]
            certs = [c.chosen.dump() for c in sig.signed_data["certificates"] if c.name == "certificate"]
        except Exception:
            continue
        rest = data[end:].strip(b"\r\n\t \x00")
        out[str(sig.field_name or "")] = Signed(str(sig.field_name or ""), end, not rest, certs)
    return out


def revision(data: bytes, part: Signed) -> bytes:
    """Il documento com'era quando la firma è stata messa: i byte fino alla fine della parte firmata."""
    if part.end <= 0 or part.end > len(data):
        raise PdfError(tr("Questa firma indica una parte di file che non esiste: non posso ricostruire la versione "
                          "firmata."))
    return data[:part.end]


def chain(leaf: bytes | None, others: list[bytes]) -> list[bytes]:
    """Dal certificato di chi ha firmato in su, con i soli certificati che il file contiene."""
    from cryptography import x509
    loaded = []
    for der in dict.fromkeys(([leaf] if leaf else []) + list(others)):
        try:
            loaded.append((der, x509.load_der_x509_certificate(der)))
        except Exception:
            continue
    if not loaded:
        return []
    out = [loaded[0]]
    while len(out) < 10:
        cur = out[-1][1]
        if cur.issuer == cur.subject:
            break
        up = next((c for c in loaded if c[1].subject == cur.issuer and all(c[0] != o[0] for o in out)), None)
        if up is None:
            break
        out.append(up)
    return [der for der, _ in out]


def _name(name) -> str:
    from cryptography.x509.oid import NameOID
    order = (NameOID.COMMON_NAME, NameOID.ORGANIZATION_NAME, NameOID.ORGANIZATIONAL_UNIT_NAME,
             NameOID.SERIAL_NUMBER, NameOID.LOCALITY_NAME, NameOID.COUNTRY_NAME)
    parts = [a.value for oid in order for a in name.get_attributes_for_oid(oid)]
    return ", ".join(str(p) for p in parts) or name.rfc4514_string()


def title(der: bytes) -> str:
    """Il nome con cui elencare un certificato."""
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    cert = x509.load_der_x509_certificate(der)
    for oid in (NameOID.COMMON_NAME, NameOID.ORGANIZATION_NAME):
        found = cert.subject.get_attributes_for_oid(oid)
        if found:
            return str(found[0].value)
    return cert.subject.rfc4514_string()


USES = (("digital_signature", tr("firma digitale")), ("content_commitment", tr("non ripudio")),
        ("key_encipherment", tr("cifratura di chiavi")), ("data_encipherment", tr("cifratura di dati")),
        ("key_agreement", tr("accordo di chiavi")), ("key_cert_sign", tr("firma di certificati")),
        ("crl_sign", tr("firma di liste di revoca")))


def details(der: bytes) -> list[tuple[str, str]]:
    """I campi di un certificato, in parole: titolo e valore."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import dsa, ec, ed448, ed25519, rsa

    from .verifica import _engine
    date_time = _engine().fmt_dt
    cert = x509.load_der_x509_certificate(der)
    key = cert.public_key()
    if isinstance(key, rsa.RSAPublicKey):
        kind = tr("RSA a {0} bit").format(key.key_size)
    elif isinstance(key, ec.EllipticCurvePublicKey):
        kind = tr("Curva ellittica {0}").format(key.curve.name)
    elif isinstance(key, ed25519.Ed25519PublicKey | ed448.Ed448PublicKey):
        kind = "EdDSA"
    elif isinstance(key, dsa.DSAPublicKey):
        kind = tr("DSA a {0} bit").format(key.key_size)
    else:
        kind = type(key).__name__
    try:
        algo = cert.signature_hash_algorithm.name.upper() if cert.signature_hash_algorithm else ""
    except Exception:
        algo = ""
    out = [(tr("Intestato a"), _name(cert.subject)), (tr("Emesso da"), _name(cert.issuer)),
           (tr("Numero di serie"), format(cert.serial_number, "X")),
           (tr("Valido dal"), date_time(cert.not_valid_before_utc)),
           (tr("Valido fino al"), date_time(cert.not_valid_after_utc)),
           (tr("Chiave pubblica"), kind), (tr("Algoritmo di firma"), algo)]
    try:
        usage = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        names = [text for attr, text in USES if getattr(usage, attr)]
        out.append((tr("Usi consentiti"), ", ".join(names)))
    except x509.ExtensionNotFound:
        pass
    try:
        basic = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        out.append((tr("Tipo"), tr("Autorità di certificazione") if basic.ca else tr("Certificato finale")))
    except x509.ExtensionNotFound:
        pass
    try:
        policies = cert.extensions.get_extension_for_class(x509.CertificatePolicies).value
        out.append((tr("Politiche (OID)"), ", ".join(p.policy_identifier.dotted_string for p in policies)))
    except x509.ExtensionNotFound:
        pass
    if cert.issuer == cert.subject:
        out.append((tr("Autofirmato"), tr("sì: è una radice, oppure un certificato fatto in proprio")))
    for label, algorithm in (("SHA-256", hashes.SHA256()), ("SHA-1", hashes.SHA1())):      # noqa: S303
        digest = cert.fingerprint(algorithm).hex().upper()
        out.append((tr("Impronta {0}").format(label), " ".join(digest[k:k + 4] for k in range(0, len(digest), 4))))
    return [(k, v) for k, v in out if v]


def pem(ders: list[bytes]) -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding
    return b"".join(x509.load_der_x509_certificate(d).public_bytes(Encoding.PEM) for d in ders)
